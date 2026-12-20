/*
 * CampusAccompany AI — Serverless Browser ML & API Engine for Static CDN Hosting (Netlify)
 * Executes bit-exact Calibrated Linear SVM + Logistic Surrogate + SpellFixer inference
 * and serves all /api/* endpoints directly in-browser from /data/*.json with 0ms latency.
 */
(function () {
  const origFetch = window.fetch.bind(window);
  let BOOT_PROMISE = null;
  let DB = null;
  let LIVE_SEQ = 0;

  function loadBundle() {
    if (BOOT_PROMISE) return BOOT_PROMISE;
    BOOT_PROMISE = Promise.all([
      origFetch('/data/meta.json').then(r => r.json()),
      origFetch('/data/model.json').then(r => r.json()),
      origFetch('/data/corpus.json').then(r => r.json()),
      origFetch('/data/intelligence.json').then(r => r.json()),
      origFetch('/data/scenarios_meta.json').then(r => r.json()),
      origFetch('/data/raw_scenarios.json').then(r => r.json()),
      origFetch('/data/collab_seed.json').then(r => r.json()),
    ]).then(([meta, model, corpus, intel, scenMeta, rawScen, collabSeed]) => {
      const vocabSet = new Set(model.spell_vocab);
      const byFirst = {};
      for (const w of model.spell_vocab) {
        (byFirst[w[0]] = byFirst[w[0]] || []).push(w);
      }
      const dateToIdx = {};
      corpus.dates.forEach((d, i) => { dateToIdx[d] = i; });

      // Index campus_day rows by campus -> dateIdx
      const cdMap = {};
      for (const [camp, rows] of Object.entries(corpus.cd)) {
        const m = new Map();
        for (const row of rows) m.set(row[0], row);
        cdMap[camp] = { list: rows, byIdx: m };
      }

      let collabItems = null;
      try {
        const saved = sessionStorage.getItem('ca_collab_items');
        if (saved) collabItems = JSON.parse(saved);
      } catch (e) {}
      if (!collabItems) collabItems = JSON.parse(JSON.stringify(collabSeed.items || []));

      DB = { meta, model, corpus, intel, scenMeta, rawScen, vocabSet, byFirst, spellCache: {}, dateToIdx, cdMap, collabItems };
      return DB;
    });
    return BOOT_PROMISE;
  }

  /* --- Text Normalisation & OSA Damerau-Levenshtein SpellFixer --- */
  function osaDistance(a, b, limit) {
    if (Math.abs(a.length - b.length) > limit) return limit + 1;
    let prev2 = null;
    let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const cur = new Array(b.length + 1).fill(0);
      cur[0] = i;
      for (let j = 1; j <= b.length; j++) {
        const cost = a[i - 1] === b[j - 1] ? 0 : 1;
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
          cur[j] = Math.min(cur[j], prev2[j - 2] + 1);
        }
      }
      prev2 = prev;
      prev = cur;
    }
    return prev[b.length];
  }

  function fixToken(db, t) {
    if (db.vocabSet.has(t) || t.length < 4 || !/^[a-z]+$/.test(t)) return t;
    if (db.spellCache[t]) return db.spellCache[t];
    const maxEd = t.length <= 7 ? 1 : 2;
    let best = t, bestD = 99;
    const cands = db.byFirst[t[0]] || [];
    for (const w of cands) {
      const d = osaDistance(t, w, 2);
      if (d <= maxEd && d < bestD) {
        best = w;
        bestD = d;
      }
    }
    db.spellCache[t] = best;
    return best;
  }

  function prepareText(db, raw) {
    let s = String(raw || '').toLowerCase();
    s = s.replace(/^\s*rt\s+@\w+:?\s*/i, '');
    s = s.replace(/https?:\/\/\S+|www\.\S+/g, ' ');
    s = s.replace(/@\w+/g, ' ');
    s = s.replace(/#(\w+)/g, ' $1 ');
    s = s.replace(/wi-fi/g, 'wifi');
    s = s.replace(/[^a-z0-9\s]/g, ' ');
    const toks = s.trim().split(/\s+/).filter(Boolean).map(t => db.model.slang[t] || t);
    return toks.map(t => fixToken(db, t)).join(' ');
  }

  /* --- TF-IDF Vectorizers & Calibrated Linear SVM Inference --- */
  function computeWordTfidf(clean, spec) {
    const words = (clean.match(/[a-z0-9_]{2,}/g) || []);
    const counts = new Map();
    const maxN = spec.ngram ? spec.ngram[1] : 2;
    for (let i = 0; i < words.length; i++) {
      const w1 = words[i];
      if (w1 in spec.vocab) {
        const idx = spec.vocab[w1];
        counts.set(idx, (counts.get(idx) || 0) + 1);
      }
      if (maxN >= 2 && i + 1 < words.length) {
        const w2 = w1 + ' ' + words[i + 1];
        if (w2 in spec.vocab) {
          const idx = spec.vocab[w2];
          counts.set(idx, (counts.get(idx) || 0) + 1);
        }
      }
    }
    return normaliseTfidf(counts, spec.idf);
  }

  function computeCharWbTfidf(clean, spec) {
    const words = clean.trim().split(/\s+/).filter(Boolean);
    const counts = new Map();
    const [minN, maxN] = spec.ngram;
    for (const w of words) {
      const pad = ' ' + w + ' ';
      const L = pad.length;
      for (let n = minN; n <= maxN; n++) {
        for (let i = 0; i + n <= L; i++) {
          const ng = pad.slice(i, i + n);
          if (ng in spec.vocab) {
            const idx = spec.vocab[ng];
            counts.set(idx, (counts.get(idx) || 0) + 1);
          }
        }
      }
    }
    return normaliseTfidf(counts, spec.idf);
  }

  function normaliseTfidf(counts, idf) {
    const vec = new Map();
    let normSq = 0;
    for (const [idx, c] of counts.entries()) {
      const v = (1 + Math.log(c)) * idf[idx];
      vec.set(idx, v);
      normSq += v * v;
    }
    const norm = Math.sqrt(normSq) || 1;
    for (const [idx, v] of vec.entries()) vec.set(idx, v / norm);
    return vec;
  }

  function sigmoid(z) {
    return 1 / (1 + Math.exp(-z));
  }

  function scoreRawText(db, raw) {
    const m = db.model;
    const clean = prepareText(db, raw);
    const isRt = /^\s*rt\s+@\w+:?\s*/i.test(raw || '') ? 1 : 0;
    const nHash = ((raw || '').match(/#\w+/g) || []).length;
    const nExcl = ((raw || '').match(/!/g) || []).length;
    const rawNum = [0, 0, 0, isRt, nHash, 0, nExcl];
    const scaledNum = rawNum.map((v, i) => (v - m.num_scaler.mean[i]) / m.num_scaler.scale[i]);

    const wVec = computeWordTfidf(clean, m.word_tfidf);
    const cVec = computeCharWbTfidf(clean, m.char_tfidf);
    const wLen = m.word_tfidf.idf.length;
    const cLen = m.char_tfidf.idf.length;

    let innerSum = 0;
    for (const fold of m.inner_folds) {
      let dec = fold.intercept;
      for (const [idx, val] of wVec.entries()) dec += val * fold.coef[idx];
      for (const [idx, val] of cVec.entries()) dec += val * fold.coef[wLen + idx];
      for (let j = 0; j < 7; j++) dec += scaledNum[j] * fold.coef[wLen + cLen + j];
      innerSum += sigmoid(-(fold.a * dec + fold.b));
    }
    const innerP = innerSum / m.inner_folds.length;
    const p = sigmoid(-(m.outer_cal.a * innerP + m.outer_cal.b));

    // Word-level surrogate attribution
    const eVec = computeWordTfidf(clean, { vocab: m.explainer.vocab, idf: m.explainer.idf, ngram: [1, 2] });
    const contribs = [];
    for (const [idx, val] of eVec.entries()) {
      contribs.push([m.explainer.terms[idx], val * m.explainer.coef[idx]]);
    }
    contribs.sort((a, b) => b[1] - a[1]);

    return { p, clean, contribs };
  }

  function lexiconFlag(db, clean) {
    return db.model.esc_terms.some(t => clean.includes(t));
  }

  function detectCampus(db, raw) {
    const s = String(raw || '').toLowerCase();
    for (const [c, info] of Object.entries(db.model.campuses)) {
      for (const a of info.aliases) {
        const re = new RegExp('\\b' + a.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b');
        if (re.test(s)) return c;
      }
    }
    return 'Unknown';
  }

  function detectTopics(db, clean) {
    const padded = ' ' + clean + ' ';
    const hits = [];
    for (const [top, ws] of Object.entries(db.model.topics)) {
      if (ws.some(w => padded.includes(' ' + w.trim() + ' ') || (w.endsWith(' ') && padded.includes(w)))) {
        hits.push(top);
      }
    }
    return hits.length ? hits : ['Other'];
  }

  function emotionScores(db, clean) {
    const padded = ' ' + clean + ' ';
    const out = {};
    for (const [e, ws] of Object.entries(db.model.emotions)) {
      let hits = 0;
      for (const w of ws) if (padded.includes(' ' + w + ' ')) hits++;
      out[e] = Math.round((1 - Math.exp(-0.9 * hits)) * 1000) / 1000;
    }
    return out;
  }

  function bandFor(score) {
    if (score < 25) return 'Low';
    if (score < 50) return 'Medium';
    if (score < 75) return 'High';
    return 'Critical';
  }

  function plattProb(db, riskVal) {
    const rc = db.model.risk_cal;
    const z = rc.coef * (riskVal / 100) + rc.intercept;
    return Math.round(sigmoid(z) * 10000) / 10000;
  }

  function calendarPhase(dateStr) {
    const m = parseInt(dateStr.slice(5, 7), 10);
    if (m === 1 || m === 2) return 'Registration & Admissions Peak';
    if (m === 3 || m === 4) return 'First-Semester NSFAS Disbursement Window';
    if (m === 5 || m === 6) return 'Mid-Year Examination Period';
    if (m === 7 || m === 8) return 'Second-Semester Intake & Clearing';
    if (m === 9 || m === 10) return 'Annual Tuition Fee Announcement Window';
    return 'Year-End Examinations & Results';
  }

  function resolveDateIdx(db, dateParam) {
    const dates = db.corpus.dates;
    if (!dateParam) return dates.length - 1;
    if (dateParam in db.dateToIdx) return db.dateToIdx[dateParam];
    if (dateParam < dates[0]) return 0;
    return dates.length - 1;
  }

  function topTopicInWindow(db, campus, dIdx) {
    const posts = db.corpus.posts[campus] || [];
    const tc = {};
    for (const p of posts) {
      if (p[0] <= dIdx && p[0] > dIdx - 3) {
        for (const x of p[5].split('|')) {
          if (x && x !== 'Other') tc[x] = (tc[x] || 0) + 1;
        }
      }
    }
    const entries = Object.entries(tc);
    if (!entries.length) return ['General campus activity', 0];
    const tot = entries.reduce((s, [, v]) => s + v, 0) || 1;
    entries.sort((a, b) => b[1] - a[1]);
    return [entries[0][0], Math.round((entries[0][1] / tot) * 100) / 100];
  }

  /* --- Route Handlers matching Flask /api/* 1-to-1 --- */
  function handleOverview(db, urlObj) {
    const dIdx = resolveDateIdx(db, urlObj.searchParams.get('date'));
    const dStr = db.corpus.dates[dIdx];
    const alertsMap = db.rawScen.alerts_map;
    const out = [];

    for (const [c, info] of Object.entries(db.corpus.campuses_cfg)) {
      const row = db.cdMap[c] ? db.cdMap[c].byIdx.get(dIdx) : null;
      if (!row) continue;
      const [topT, topSh] = topTopicInWindow(db, c, dIdx);
      const rk = Math.round(row[1] * 10) / 10;
      out.push({
        campus: c, full: info.full, lat: info.lat, lon: info.lon,
        risk: rk, band: row[2], alert: alertsMap[row[2]],
        n3: row[3], vol_z: row[4], esc_rate3: Math.round(row[5] * 1000) / 1000,
        p_inc3d: plattProb(db, rk), top_topic: topT, top_topic_share: topSh,
      });
    }
    out.sort((a, b) => b.risk - a.risk);

    const alerts = [];
    for (const x of out) {
      if (x.band === 'Low') continue;
      const msg = (x.band === 'Critical' || x.band === 'High')
        ? `Elevated escalation rhetoric (${Math.round(x.esc_rate3 * 100)}%) around ${x.top_topic}; volume ${x.vol_z >= 0 ? '+' : ''}${x.vol_z.toFixed(1)}σ vs 28d baseline.`
        : `Rising student concern on ${x.top_topic} (${Math.round(x.top_topic_share * 100)}% share) over the last 72 hours.`;
      alerts.push({ campus: x.campus, band: x.band, status: x.alert, risk: x.risk, topic: x.top_topic, message: msg });
    }

    const meanRisk = out.length ? Math.round((out.reduce((s, x) => s + x.risk, 0) / out.length) * 10) / 10 : 0;
    return {
      date: dStr,
      campuses: out,
      alerts: alerts.slice(0, 6),
      summary: {
        mean_risk: meanRisk,
        elevated_count: out.filter(x => x.band === 'High' || x.band === 'Critical').length,
        medium_count: out.filter(x => x.band === 'Medium').length,
        total_posts_3d: out.reduce((s, x) => s + x.n3, 0),
        calendar_phase: calendarPhase(dStr),
      },
    };
  }

  function handleCampus(db, name, urlObj) {
    const dIdx = resolveDateIdx(db, urlObj.searchParams.get('date'));
    const dStr = db.corpus.dates[dIdx];
    const m = parseInt(dStr.slice(5, 7), 10);
    const cEntry = db.cdMap[name];
    if (!cEntry) return { error: 'unknown campus' };
    const r = cEntry.byIdx.get(dIdx);
    const prev = cEntry.byIdx.get(Math.max(0, dIdx - 2));
    const riskNow = r[1];
    const riskDelta = prev ? Math.round((riskNow - prev[1]) * 10) / 10 : 0;

    const w = db.corpus.weights;
    const comp = { E: r[6], V: r[7], N: r[8], H: r[9] };
    const names = db.rawScen.names;
    const factors = ['E', 'V', 'N', 'H'].map(k => ({
      key: k, name: names[k], value: Math.round(comp[k] * 1000) / 1000,
      weight: w[k], points: Math.round(100 * w[k] * comp[k] * 10) / 10,
    }));

    const timeline = [];
    for (let i = Math.max(0, dIdx - 74); i <= dIdx; i++) {
      const hr = cEntry.byIdx.get(i);
      if (hr) timeline.push({ d: db.corpus.dates[i], risk: Math.round(hr[1] * 10) / 10 });
    }
    const minDate = db.corpus.dates[Math.max(0, dIdx - 74)];
    const incidents = (db.corpus.events[name] || []).filter(ed => ed > minDate && ed <= dStr);

    const win = (db.corpus.posts[name] || []).filter(p => p[0] <= dIdx && p[0] > dIdx - 3);
    const tc = {};
    for (const p of win) {
      for (const x of p[5].split('|')) if (x && x !== 'Other') tc[x] = (tc[x] || 0) + 1;
    }
    const totT = Object.values(tc).reduce((a, b) => a + b, 0) || 1;
    const topics = Object.entries(tc).map(([topic, n]) => ({ topic, share: n / totT, n })).sort((a, b) => b.share - a.share).slice(0, 6);
    const topicMap = Object.fromEntries(topics.map(t => [t.topic, t.share]));

    const emotions = {};
    db.corpus.emo_keys.forEach((ek, idx) => {
      emotions[ek] = win.length ? Math.round((win.reduce((s, p) => s + p[6][idx], 0) / win.length) * 1000) / 1000 : 0;
    });

    const topFlag = [...win].sort((a, b) => b[2] - a[2]).slice(0, 5);
    const topRec = [...win].reverse().slice(0, 5);
    const seen = new Set();
    const posts = [];
    for (const p of [...topFlag, ...topRec]) {
      const key = p[1] + '|' + p[7];
      if (seen.has(key)) continue;
      seen.add(key);
      posts.push({
        time: p[1], text: p[7], p: p[2], flagged: Boolean(p[3]), keyword_safe: Boolean(p[4]),
        topics: p[5].split('|').filter(x => x && x !== 'Other').slice(0, 2),
      });
      if (posts.length >= 10) break;
    }

    // 7-day Stakeholder Communication Reception
    const w7 = (db.corpus.comm[name] || []).filter(x => x[0] <= dIdx && x[0] > dIdx - 7);
    const offs = w7.filter(x => x[1] === 1);
    const reps = w7.filter(x => x[1] === 0);
    const topTopicName = topics[0] ? topics[0].topic : 'Campus services';
    const stmt = offs.length
      ? offs[offs.length - 1][6]
      : `Notice: ${name} administration monitoring ${topTopicName}; student helpdesk active.`;
    const engVol = reps.length ? reps.reduce((s, x) => s + x[2], 0) + reps.length : win.length;
    const negSh = reps.length ? Math.round((reps.filter(x => x[4] === 1).length / reps.length) * 100) / 100 : 0;
    const posSh = reps.length ? Math.round((reps.filter(x => x[5] === 1).length / reps.length) * 100) / 100 : 0;
    const bestRep = reps.length ? [...reps].sort((a, b) => b[3] - a[3])[0][6] : '';
    const commReception = {
      official_statement: stmt,
      engagement_volume: engVol,
      reply_posts: reps.length,
      neg_share: negSh,
      pos_share: posSh,
      top_concerns: topics.slice(0, 3).map(t => t.topic).concat(topics.length ? [] : ['General enquiries']),
      sample_reply: bestRep,
    };

    const calPhase = calendarPhase(dStr);
    const band = r[2];
    const operational = [
      { label: 'Academic Calendar Phase', status: calPhase, active: [1, 2, 3, 9, 10].includes(m) },
      { label: 'NSFAS / Stipend Delays', status: `${Math.round((topicMap['NSFAS / funding'] || 0) * 100)}% of 72h discussion`, active: (topicMap['NSFAS / funding'] || 0) >= 0.14 },
      { label: 'Registration Queues', status: `${Math.round((topicMap['Registration'] || 0) * 100)}% of 72h discussion`, active: (topicMap['Registration'] || 0) >= 0.15 || m === 1 || m === 2 },
      { label: 'Residence Allocation', status: `${Math.round((topicMap['Residence'] || 0) * 100)}% of 72h discussion`, active: (topicMap['Residence'] || 0) >= 0.14 },
      { label: 'Historical Debt Blocks', status: `${Math.round((topicMap['Historical debt'] || 0) * 100)}% of 72h discussion`, active: (topicMap['Historical debt'] || 0) >= 0.14 },
      { label: 'Communication Reception', status: (negSh >= 0.35 || r[4] >= 1.2) ? 'Strained reply sentiment' : 'Within baseline reception', active: negSh >= 0.35 || r[4] >= 1.2 },
    ];

    const eventChain = [
      { step: 'Context', label: calPhase, state: 'done' },
      { step: 'Grievance', label: `${topTopicName} (${Math.round((topics[0] ? topics[0].share : 0) * 100)}% share)`, state: win.length ? 'done' : 'idle' },
      { step: 'Reception', label: `${Math.round(negSh * 100)}% negative reply tone`, state: negSh >= 0.35 ? 'warn' : 'done' },
      { step: 'Signal', label: `${Math.round(r[5] * 100)}% escalation rhetoric`, state: (band === 'High' || band === 'Critical') ? 'crit' : 'done' },
      { step: 'Response', label: (band === 'High' || band === 'Critical') ? '24h SRC-Management Dialogue' : 'Routine FAQ & Listening', state: 'action' },
    ];

    const topDriverKey = ['E', 'V', 'N', 'H'].sort((a, b) => (w[b] * comp[b]) - (w[a] * comp[a]))[0];
    const topsStr = topics.slice(0, 3).map(t => `${t.topic} (${Math.round(t.share * 100)}%)`).join(', ') || 'no dominant topic';
    const leads = {
      Low: 'Conversation is within its normal range.',
      Medium: 'Concern is rising and warrants monitoring.',
      High: 'Several signals are elevated together; proactive engagement with student representatives is advisable.',
      Critical: 'Multiple strong signals coincide; immediate, dialogue-led engagement is recommended.',
    };
    const insight = `Campus Insight - ${name}, ${dStr}. Risk score ${Math.round(riskNow)}/100 (${band}). Main topics in the last 72 hours: ${topsStr}. Escalation language appears in ${Math.round(r[5] * 100)}% of recent campus posts and volume is ${r[4] >= 0 ? '+' : ''}${r[4].toFixed(1)} standard deviations from the 28-day norm. ${leads[band]} Aggregated public-conversation evidence to support dialogue; human review required.`;

    const br = db.corpus.band_rates[band] || {};
    const action = db.rawScen.actions[band];
    return {
      campus: name, full: db.corpus.campuses_cfg[name].full, date: dStr,
      risk: Math.round(riskNow * 10) / 10, risk_delta_48h: riskDelta, p_inc3d: plattProb(db, riskNow),
      band, alert: db.rawScen.alerts_map[band], action,
      brief: {
        top_topic: topTopicName, top_topic_share: topics[0] ? Math.round(topics[0].share * 1000) / 1000 : 0,
        primary_driver: names[topDriverKey], driver_points: Math.round(100 * w[topDriverKey] * comp[topDriverKey] * 10) / 10,
        action, risk_delta_48h: riskDelta, p_inc3d: plattProb(db, riskNow),
      },
      operational, comm_reception: commReception, event_chain: eventChain,
      factors, topics, emotions, posts, insight,
      n_posts_3d: win.length, esc_share: Math.round(r[5] * 1000) / 1000, vol_z: r[4],
      band_rate: br.rate, band_n: br.n, timeline, incidents,
    };
  }

  function handleAnalyze(db, body) {
    const text = String((body && body.text) || '').trim().slice(0, 600);
    if (!text) return { error: 'Please paste text to analyse.' };
    const { p, clean, contribs } = scoreRawText(db, text);
    const thr = db.model.threshold;
    const kw = lexiconFlag(db, clean);
    const flagged = p >= thr;
    let verdict, note;
    if (flagged) {
      verdict = 'Escalation Signal — Human Review Required';
      note = 'Mobilisation context detected. Route to Student Affairs and SRC for early dialogue.';
    } else if (kw) {
      verdict = 'False Alarm Suppressed — Benign Context';
      note = 'Escalation keyword present, but surrounding context indicates routine notice, sanctioned march, or discussion.';
    } else {
      verdict = 'Protected Grievance / Expression — No Alert';
      note = 'Criticism and grievance expression are legitimate speech and do not raise threat scores.';
    }
    return {
      p: Math.round(p * 10000) / 10000, threshold: thr, flagged, keyword_hit: kw,
      verdict, note, clean, campus: detectCampus(db, text), topics: detectTopics(db, clean),
      emotions: emotionScores(db, clean),
      up: contribs.filter(x => x[1] > 0).slice(0, 6).map(([term, w]) => ({ term, w: Math.round(w * 1000) / 1000 })),
      down: [...contribs].reverse().filter(x => x[1] < 0).slice(0, 5).map(([term, w]) => ({ term, w: Math.round(w * 1000) / 1000 })),
    };
  }

  function handleScenario(db, sid, urlObj) {
    const sc = db.rawScen.scenarios[sid];
    if (!sc) return { error: 'unknown scenario' };
    let camp = urlObj.searchParams.get('campus') || 'UNISA';
    if (!(camp in db.model.campuses)) camp = 'UNISA';
    const thr = db.model.threshold;
    const events = [], flags = [], negs = [];
    sc.events.forEach((ev, idx) => {
      const [eid, rawAuth, role, rawTxt, parent] = ev;
      const author = rawAuth.replace(/\{C\}/g, camp);
      const text = rawTxt.replace(/\{C\}/g, camp);
      const { p, clean } = scoreRawText(db, text);
      const fl = p >= thr;
      const em = emotionScores(db, clean);
      flags.push(fl ? 1 : 0);
      negs.push(Math.max(em.anger || 0, em.frustration || 0, em.fear || 0));
      const wf = flags.slice(-6), wn = negs.slice(-6);
      const E = Math.min(1, (wf.reduce((a, b) => a + b, 0) / wf.length) / 0.30);
      const V = Math.min(1, (idx + 1) / 10.0);
      const N = Math.min(1, (wn.reduce((a, b) => a + b, 0) / wn.length) / 0.50);
      const H = 0.3;
      let risk = 100 * (0.40 * E + 0.25 * V + 0.20 * N + 0.15 * H);
      if (wf.reduce((a, b) => a + b, 0) === 0) risk = Math.min(risk, 45.0);
      const band = bandFor(risk);
      events.push({
        id: eid, author, role, text, parent,
        p: Math.round(p * 1000) / 1000, flagged: fl, keyword_hit: lexiconFlag(db, clean),
        topics: detectTopics(db, clean), emotions: em,
        risk: Math.round(risk * 10) / 10, band,
        alert: db.rawScen.alerts_map[band], action: db.rawScen.actions[band],
      });
    });
    return { id: sid, title: sc.title, campus: camp, threshold: thr, events };
  }

  function handleLiveTick(db) {
    const pool = db.rawScen.live_pool;
    const item = pool[LIVE_SEQ % pool.length];
    LIVE_SEQ++;
    const { p, clean } = scoreRawText(db, item.text);
    const fl = p >= db.model.threshold;
    const kw = lexiconFlag(db, clean);
    const em = emotionScores(db, clean);
    const topEmo = Object.entries(em).sort((a, b) => b[1] - a[1])[0];
    const now = new Date();
    const ts = now.toTimeString().slice(0, 8);
    return {
      seq: LIVE_SEQ, timestamp: ts, campus: item.campus, source: item.source, role: item.role,
      text: item.text, p: Math.round(p * 1000) / 1000, threshold: Math.round(db.model.threshold * 1000) / 1000,
      flagged: fl, keyword_safe: Boolean(kw && !fl),
      topics: detectTopics(db, clean).filter(t => t !== 'Other').slice(0, 2),
      dominant_emotion: (topEmo && topEmo[1] > 0) ? topEmo[0] : 'neutral',
    };
  }

  function handleCollab(db, method, body) {
    if (method === 'GET') return { items: db.collabItems };
    const stages = ['signal', 'review', 'dialogue', 'action', 'resolved'];
    if (body.mode === 'advance') {
      for (const it of db.collabItems) {
        if (it.id === body.id) {
          const idx = stages.indexOf(it.stage);
          it.stage = stages[Math.min(stages.length - 1, idx + 1)];
          it.updated = 'Just now';
          break;
        }
      }
    } else {
      const role = body.role || 'SRC';
      db.collabItems.unshift({
        id: 'act-' + Date.now(),
        campus: body.campus || 'UNISA',
        topic: body.topic || 'Registration',
        title: String(body.title || '').slice(0, 120),
        stage: ['SRC', 'University Management', 'Student Affairs'].includes(role) ? 'review' : 'signal',
        priority: body.priority || 'High',
        stakeholder: role,
        lead: `${role} & Student Affairs`,
        sla: '24h Dialogue SLA',
        updated: 'Just now',
        notes: [{ role, text: String(body.note || 'Logged for collaborative review.').slice(0, 200) }],
      });
    }
    try { sessionStorage.setItem('ca_collab_items', JSON.stringify(db.collabItems)); } catch (e) {}
    return { ok: true, items: db.collabItems };
  }

  function jsonResponse(obj) {
    return new Response(JSON.stringify(obj), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }

  /* Intercept /api/* requests seamlessly on Netlify CDN */
  window.fetch = async function (input, init) {
    const reqUrl = typeof input === 'string' ? input : input.url;
    const urlObj = new URL(reqUrl, window.location.origin);
    if (!urlObj.pathname.startsWith('/api/')) {
      return origFetch(input, init);
    }
    const db = await loadBundle();
    const path = urlObj.pathname;
    const method = ((init && init.method) || 'GET').toUpperCase();
    const body = (init && init.body) ? JSON.parse(init.body) : {};

    if (path === '/api/meta') return jsonResponse(db.meta);
    if (path === '/api/overview') return jsonResponse(handleOverview(db, urlObj));
    if (path.startsWith('/api/campus/')) return jsonResponse(handleCampus(db, decodeURIComponent(path.slice(12)), urlObj));
    if (path === '/api/intelligence') return jsonResponse(db.intel);
    if (path === '/api/live_tick') return jsonResponse(handleLiveTick(db));
    if (path === '/api/analyze') return jsonResponse(handleAnalyze(db, body));
    if (path === '/api/scenarios') return jsonResponse(db.scenMeta);
    if (path.startsWith('/api/scenario/')) return jsonResponse(handleScenario(db, decodeURIComponent(path.slice(14)), urlObj));
    if (path === '/api/collaboration') return jsonResponse(handleCollab(db, method, body));
    return origFetch(input, init);
  };
})();
