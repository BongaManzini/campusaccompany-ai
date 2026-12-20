/* CampusAccompany AI — Institutional Decision-Support Client (Emoji-Free Editorial Build) */
const COL = { Low: '#10b981', Medium: '#f59e0b', High: '#d97706', Critical: '#ef4444' };
const TOPIC_PALETTE = ['#06b6d4', '#2563eb', '#6366f1'];
const $ = id => document.getElementById(id);
const pct = x => Math.round((x || 0) * 100) + '%';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

let META = null;
let DATES = [];
let SEL = 'Wits';
let CUR_OVERVIEW = null;
let CUR_CAMPUS = null;
let MAP_ZOOM = 'sa';
let FEED_FILTER = 'all';
let INTEL = null;
let INTEL_CAMP_FILTER = 'ALL';
let COLLAB_ITEMS = [];
let COLLAB_FILTER = 'ALL';

/* Live Telemetry Stream State */
let LIVE_ON = true;
let LIVE_TIMER = null;
let LIVE_ITEMS = [];

/* 1. Theme & Section Navigation */
function toggleTheme() {
  const html = document.documentElement;
  const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  html.setAttribute('data-theme', next);
  $('theme-btn').textContent = next === 'dark' ? 'Light Theme' : 'Dark Theme';
  if (CUR_OVERVIEW) drawSAMap(CUR_OVERVIEW.campuses);
  if (CUR_CAMPUS) {
    drawTimeline(CUR_CAMPUS.timeline, CUR_CAMPUS.incidents);
    drawEmoRadar(CUR_CAMPUS.emotions);
  }
  if (INTEL) {
    drawMonthlyChart();
    updateTauExplorer();
  }
}

const TECH_LABELS = {
  analytics: 'Technical: GIS & Risk',
  lab: 'Technical: NLP Lab',
  intel: 'Technical: Model Proof',
  ethics: 'Technical: Data Audit'
};

function switchTab(tabId) {
  document.querySelectorAll('.tab-btn[data-tab]').forEach(b => b.classList.toggle('active', b.dataset.tab === tabId));
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + tabId));
  document.querySelectorAll('.nav-menu-item[data-tab]').forEach(b => b.classList.toggle('active', b.dataset.tab === tabId));

  const isTech = Object.prototype.hasOwnProperty.call(TECH_LABELS, tabId);
  const tb = $('nav-tech-btn');
  const tl = $('nav-tech-lbl');
  if (tb) tb.classList.toggle('active', isTech);
  if (tl) tl.textContent = isTech ? TECH_LABELS[tabId] : 'For Technical Users';

  const ticker = $('ticker-bar');
  if (ticker) ticker.hidden = !isTech;

  const tbGlobal = $('global-timebar');
  if (tbGlobal) tbGlobal.hidden = !(tabId === 'cmd' || tabId === 'analytics');

  window.scrollTo({ top: 0 });
  if (tabId === 'cmd' || tabId === 'analytics') {
    if (CUR_OVERVIEW) drawSAMap(CUR_OVERVIEW.campuses);
    if (CUR_CAMPUS) {
      if (tabId === 'analytics') {
        drawTimeline(CUR_CAMPUS.timeline, CUR_CAMPUS.incidents);
        drawEmoRadar(CUR_CAMPUS.emotions);
      }
      renderSurroundings(CUR_CAMPUS);
    }
  }
  if ((tabId === 'intel' || tabId === 'ethics') && !INTEL) {
    loadIntelligence();
  }
}

async function pickHomeMoment(date, campus, btn) {
  document.querySelectorAll('.moment-pill').forEach(b => b.classList.toggle('active', b === btn));
  await jumpWave(date, campus);
}

function jumpToTweetAnalyzer() {
  switchTab('lab');
  if (!$('nlp-input').value.trim()) {
    runSample(0);
  }
  setTimeout(() => {
    const card = $('card-nlp');
    if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    $('nlp-input').focus();
  }, 60);
}

/* 2. Bootstrap */
async function init() {
  META = await (await fetch('/api/meta')).json();
  const a = new Date(META.dates[0]), b = new Date(META.dates[1]);
  for (let d = new Date(a); d <= b; d.setDate(d.getDate() + 1)) {
    DATES.push(d.toISOString().slice(0, 10));
  }
  if (META.synthetic) $('syn-badge').style.display = '';

  const campKeys = Object.keys(META.campuses);
  $('m-campus').innerHTML = campKeys.map(k => `<option value="${esc(k)}">${esc(k)} — ${esc(META.campuses[k].full)}</option>`).join('');
  $('simple-campus').innerHTML = campKeys.map(k => `<option value="${esc(k)}">${esc(META.campuses[k].full)} (${esc(k)})</option>`).join('');
  $('simple-campus').addEventListener('change', e => pickCampus(e.target.value));

  $('wave-presets').innerHTML = (META.presets || []).map(p =>
    `<button class="seg-btn" data-date="${p.date}" onclick="jumpWave('${p.date}','${p.focus}')">${esc(p.label)}</button>`
  ).join('');

  const slider = $('date-slider');
  slider.max = DATES.length - 1;
  const defIdx = DATES.indexOf('2015-10-29');
  slider.value = defIdx >= 0 ? defIdx : DATES.length - 1;
  SEL = defIdx >= 0 ? 'Wits' : 'UNISA';
  slider.oninput = () => refreshOverview();

  await refreshOverview();
  loadIntelligence();
  simInit();
  loadCollab();
  renderChecklist();
  renderSupport('all');

  // Seed 3 live stream items immediately, then continue streaming every 4.2s
  await pollLiveTick();
  await pollLiveTick();
  await pollLiveTick();
  startLiveLoop();
}

/* 3. Live Telemetry Stream */
function startLiveLoop() {
  if (LIVE_TIMER) clearInterval(LIVE_TIMER);
  if (!LIVE_ON) return;
  LIVE_TIMER = setInterval(() => {
    if (LIVE_ON) pollLiveTick();
  }, 4200);
}

function toggleLiveStream() {
  LIVE_ON = !LIVE_ON;
  const btn = $('live-btn');
  btn.classList.toggle('paused', !LIVE_ON);
  $('live-lbl').textContent = LIVE_ON ? 'LIVE: ON' : 'LIVE: PAUSED';
  $('tk-status').textContent = LIVE_ON ? 'NEW MESSAGE' : 'PAUSED';
  $('tk-status').style.color = LIVE_ON ? 'var(--low)' : 'var(--mut)';
  if (LIVE_ON) startLiveLoop();
  else if (LIVE_TIMER) { clearInterval(LIVE_TIMER); LIVE_TIMER = null; }
}

async function pollLiveTick() {
  try {
    const item = await (await fetch('/api/live_tick')).json();
    LIVE_ITEMS.unshift(item);
    if (LIVE_ITEMS.length > 18) LIVE_ITEMS.pop();

    const statusTag = item.flagged
      ? `[ESCALATION SIGNAL ${pct(item.p)}]`
      : (item.keyword_safe ? `[FALSE ALARM SUPPRESSED ${pct(item.p)}]` : `[BENIGN ${pct(item.p)}]`);

    $('tk-body').innerHTML = `<span class="mono">[${esc(item.timestamp)}]</span> <b>${esc(item.campus)}</b> (${esc(item.source)}): "${esc(item.text)}" — <span class="mono" style="color:${item.flagged ? 'var(--crit)' : 'var(--low)'}">${statusTag}</span>`;
    renderLiveStreamPanel();
  } catch (e) {}
}

function renderLiveStreamPanel() {
  const el = $('live-stream-list');
  if (!el) return;
  $('live-stream-count').textContent = `${LIVE_ITEMS.length} recent signals`;
  el.innerHTML = LIVE_ITEMS.slice(0, 8).map(it => {
    const cls = it.flagged ? 'flagged' : (it.keyword_safe ? 'safe' : '');
    const badge = it.flagged
      ? `<span class="chip Critical">Signal ${pct(it.p)}</span>`
      : (it.keyword_safe ? `<span class="chip Low">Keyword Safe ${pct(it.p)}</span>` : `<span class="chip neutral">Score ${pct(it.p)}</span>`);
    return `<div class="post-card ${cls}">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px" class="mut">
        <span><b style="color:var(--ink)">${esc(it.campus)}</b> · ${esc(it.source)} · <span class="mono">${esc(it.timestamp)}</span></span>
        ${badge}
      </div>
      <div>${esc(it.text)}</div>
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span class="mono small mut">${it.topics.map(esc).join(' · ')} | affect: ${esc(it.dominant_emotion)}</span>
        <button class="seg-btn" style="padding:1px 6px;font-size:10.5px" onclick="inspectTextInNlp('${esc(it.text.replace(/'/g, "\\'"))}')">Explain</button>
      </div>
    </div>`;
  }).join('');
}

function inspectTextInNlp(txt) {
  switchTab('lab');
  $('nlp-input').value = txt;
  analyzePost();
  $('card-nlp').scrollIntoView({ behavior: 'smooth', block: 'center' });
}

/* 4. Overview & Early Warning */
function jumpWave(dateStr, focusCampus) {
  const idx = DATES.indexOf(dateStr);
  if (idx >= 0) $('date-slider').value = idx;
  if (focusCampus) SEL = focusCampus;
  refreshOverview();
}

function stepDate(delta) {
  const slider = $('date-slider');
  slider.value = Math.min(DATES.length - 1, Math.max(0, parseInt(slider.value, 10) + delta));
  refreshOverview();
}

async function refreshOverview() {
  const d = DATES[parseInt($('date-slider').value, 10)];
  $('date-pill').textContent = d;
  if ($('simple-date')) $('simple-date').textContent = d;
  document.querySelectorAll('#wave-presets .seg-btn').forEach(b => b.classList.toggle('active', b.dataset.date === d));

  const ov = await (await fetch('/api/overview?date=' + d)).json();
  CUR_OVERVIEW = ov;
  if (!SEL || !ov.campuses.some(c => c.campus === SEL)) SEL = ov.campuses[0].campus;

  const sum = ov.summary || { mean_risk: 0, elevated_count: 0, medium_count: 0, total_posts_3d: 0, calendar_phase: '' };
  $('kpi-nat-risk').textContent = sum.mean_risk.toFixed(1) + ' / 100';
  $('kpi-elev-txt').innerHTML = `<b style="color:${sum.elevated_count ? 'var(--high)' : 'var(--low)'}">${sum.elevated_count} High/Critical</b> · ${sum.medium_count} Medium`;
  $('kpi-cal-phase').textContent = sum.calendar_phase;
  $('nav-elev').textContent = sum.elevated_count;
  $('total-3d-posts').textContent = sum.total_posts_3d + ' posts (72h)';

  // Render Alert Centre (PDF 1 Module 7)
  const alerts = ov.alerts || [];
  $('alert-count').textContent = `${alerts.length} active`;
  $('alert-centre').innerHTML = alerts.length
    ? alerts.slice(0, 4).map(a => `
        <div class="alert-item ${a.band}" onclick="pickCampus('${a.campus}')">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px">
            <span style="font-weight:700;font-size:12px">${esc(a.campus)} · ${esc(a.status)}</span>
            <span class="chip ${a.band}">${a.risk.toFixed(0)}</span>
          </div>
          <div class="small mut">${esc(a.message)}</div>
        </div>`).join('')
    : '<div class="mut small">All 11 monitored campuses within normal conversation range.</div>';

  // Ranked institution table
  $('campus-list').innerHTML = ov.campuses.map(c => {
    const r = c.risk ?? 0;
    const col = COL[c.band] || '#94a3b8';
    return `<div class="campus-row ${c.campus === SEL ? 'sel' : ''}" onclick="pickCampus('${c.campus}')">
      <div style="font-weight:600;font-size:12.5px">${esc(c.campus)}${c.campus === 'UNISA' ? ' <span class="mono small mut">[UNISA]</span>' : ''}</div>
      <div class="mini-track"><div class="mini-fill" style="width:${Math.min(100, r)}%;background:${col}"></div></div>
      <div style="text-align:right"><span class="chip ${c.band}">${c.risk == null ? '—' : r.toFixed(0) + ' ' + c.band.slice(0, 4)}</span></div>
    </div>`;
  }).join('');

  drawSAMap(ov.campuses);
  await loadCampusDetail(d);
}

function pickCampus(c) {
  SEL = c;
  if ($('sim-campus') && $('sim-campus').value !== c) {
    $('sim-campus').value = c;
    simReset();
  }
  refreshOverview();
}

function setMapZoom(mode, btn) {
  MAP_ZOOM = mode;
  document.querySelectorAll('.map-zoom-btn').forEach(b => b.classList.toggle('active', b.dataset.zoom === mode));
  if (btn && !btn.classList.contains('map-zoom-btn')) {
    btn.parentElement.querySelectorAll('.seg-btn').forEach(b => b.classList.toggle('active', b === btn));
  }
  if (CUR_OVERVIEW) drawSAMap(CUR_OVERVIEW.campuses);
}

/* Surrounding Suburbs, Arterial Roads & Student Precincts for All 11 SA Campuses */
const CAMPUS_SURROUNDS = {
  Wits: [
    { name: 'Braamfontein CBD (Jorissen St)', dist: '0.6 km E', lat: -26.193, lon: 28.037, type: 'Student Precinct & Shops', sens: 1.00, act: 'Deploy unarmed peer marshals & alert retail corridor' },
    { name: 'Jan Smuts Ave & Empire Rd', dist: '0.7 km N', lat: -26.185, lon: 28.031, type: 'Main Commuter & Bus Arterial', sens: 0.94, act: 'Post Rea Vaya & commuter traffic reroute advisories' },
    { name: 'Parktown Res & Health Corridor', dist: '1.4 km NE', lat: -26.181, lon: 28.041, type: 'Residences & Hospital Link', sens: 0.80, act: 'Keep medical & residence shuttle corridor open' },
    { name: 'Newtown / M1 Bridge Approach', dist: '1.1 km S', lat: -26.202, lon: 28.029, type: 'City Entry & Rail Link', sens: 0.72, act: 'Monitor pedestrian bridge & metro access safely' }
  ],
  UJ: [
    { name: 'Auckland Park (Kingsway Ave)', dist: '0.5 km E', lat: -26.180, lon: 28.006, type: 'Main Gate & Rea Vaya Hub', sens: 1.00, act: 'Open dialogue table at gate & reroute Kingsway buses' },
    { name: 'Melville Student Precinct', dist: '1.1 km NE', lat: -26.174, lon: 28.007, type: 'Off-Campus Student Housing', sens: 0.86, act: 'Keep off-campus residence walk routes lit & open' },
    { name: 'Brixton Commune Corridor', dist: '1.1 km S', lat: -26.191, lon: 28.002, type: 'Walk-In Student Housing', sens: 0.78, act: 'Share safe evening shuttle times with communes' },
    { name: 'Hursthill / Helen Joseph Rd', dist: '1.1 km W', lat: -26.183, lon: 27.988, type: 'Western Taxi & Bus Route', sens: 0.70, act: 'Keep western commuter drop-off clear' }
  ],
  UP: [
    { name: 'Hatfield (Burnett & Hilda St)', dist: '0.6 km NE', lat: -25.749, lon: 28.236, type: 'High-Density Student Housing', sens: 1.00, act: 'Coordinate with Hatfield CID & Gautrain feeder buses' },
    { name: 'Lynnwood Rd & Roper St Gates', dist: '0.5 km S', lat: -25.759, lon: 28.230, type: 'Main Gates & Arterial Road', sens: 0.94, act: 'Keep secondary pedestrian gates open for commuters' },
    { name: 'Hillcrest Boulevard Precinct', dist: '1.2 km E', lat: -25.754, lon: 28.242, type: 'Retail & Eastern Residences', sens: 0.78, act: 'Advise residences on safe access windows' },
    { name: 'Arcadia / Loftus Approach', dist: '1.0 km W', lat: -25.752, lon: 28.218, type: 'Western Commuter Link', sens: 0.70, act: 'Maintain normal municipal bus flow' }
  ],
  UNISA: [
    { name: 'Muckleneuk Ridge & Preller St', dist: '0.4 km NW', lat: -25.765, lon: 28.195, type: 'Main Entrance & Admin Hill', sens: 1.00, act: 'Shift registration queries online & staff walk-in desk' },
    { name: 'Sunnyside (Robert Sobukwe St)', dist: '1.3 km NE', lat: -25.758, lon: 28.207, type: 'Sunnyside Registration Hub', sens: 0.92, act: 'Open extra financial aid & registration triage booths' },
    { name: 'Fountains Circle & R21 Link', dist: '1.0 km S', lat: -25.779, lon: 28.201, type: 'Southern Highway Interchange', sens: 0.76, act: 'Alert staff & bus commuters on R21 approach' },
    { name: 'Pretoria CBD / Burgers Park', dist: '1.5 km N', lat: -25.756, lon: 28.192, type: 'Rail & Taxi Commuter Link', sens: 0.72, act: 'Share live campus status via SMS before travel' }
  ],
  UCT: [
    { name: 'M3 Rhodes Drive Frontage', dist: '0.5 km E', lat: -33.957, lon: 18.467, type: 'Highway & Upper-Lower Link', sens: 0.96, act: 'Keep Jammie shuttle & M3 emergency lanes clear' },
    { name: 'Rondebosch Main Rd Precinct', dist: '1.1 km E', lat: -33.961, lon: 18.474, type: 'Shuttle, Rail & Retail Hub', sens: 0.90, act: 'Update Rondebosch shuttle stops & commuter alerts' },
    { name: 'Mowbray Bus & Rail Terminus', dist: '1.5 km NE', lat: -33.947, lon: 18.472, type: 'Student Transit Interchange', sens: 0.82, act: 'Post live Jammie shuttle schedule at Mowbray' },
    { name: 'Observatory / Lower Campus', dist: '2.1 km N', lat: -33.940, lon: 18.468, type: 'Residences & Health Campus', sens: 0.74, act: 'Ensure safe inter-campus residence transport' }
  ],
  UWC: [
    { name: 'Robert Sobukwe Rd (Main Gate)', dist: '0.6 km W', lat: -33.931, lon: 18.621, type: 'Primary Gate & Arterial Road', sens: 1.00, act: 'Engage SRC marshals at Modderdam gate & alert traffic' },
    { name: 'Symphony Way Shared Corridor', dist: '0.7 km E', lat: -33.934, lon: 18.636, type: 'UWC–CPUT Shared Boundary Rd', sens: 0.96, act: 'Joint UWC–CPUT Student Affairs & shuttle coordination' },
    { name: 'Belhar Student Housing Zone', dist: '1.1 km S', lat: -33.943, lon: 18.631, type: 'Residences & Off-Campus Digs', sens: 0.84, act: 'Keep residence dining, clinic & safe walk routes open' },
    { name: 'Unibell Rail & Bellville South', dist: '0.9 km N', lat: -33.924, lon: 18.632, type: 'Metrorail & Taxi Feeder', sens: 0.78, act: 'Notify train & taxi commuters of gate status' }
  ],
  CPUT: [
    { name: 'Symphony Way (Bellville Gate)', dist: '0.5 km W', lat: -33.932, lon: 18.635, type: 'CPUT–UWC Shared Corridor', sens: 1.00, act: 'Coordinate joint mediation & shuttle access with UWC' },
    { name: 'Belhar & Erica Dr Residences', dist: '1.1 km S', lat: -33.942, lon: 18.643, type: 'Student Housing Precinct', sens: 0.88, act: 'Provide safe residence transport & welfare standby' },
    { name: 'Sacks Circle / Kasselsvlei Rd', dist: '1.0 km N', lat: -33.922, lon: 18.644, type: 'Northern Bus & Taxi Route', sens: 0.76, act: 'Keep northern commuter drop-off accessible' },
    { name: 'District Six City Link', dist: '1.2 km NW', lat: -33.926, lon: 18.629, type: 'Inter-Campus Shuttle Corridor', sens: 0.82, act: 'Sync city-to-Bellville campus shuttle advisories' }
  ],
  Stellenbosch: [
    { name: 'Victoria St & Rooiplein Core', dist: '0.3 km W', lat: -33.932, lon: 18.861, type: 'Central Lecture & Walk Zone', sens: 1.00, act: 'Host open executive–SRC dialogue on central plaza' },
    { name: 'Merriman Ave & Bird St', dist: '0.6 km NW', lat: -33.926, lon: 18.860, type: 'Town Traffic & Residences', sens: 0.88, act: 'Keep pedestrian crossings calm with peer marshals' },
    { name: 'R44 Adam Tas Commuter Route', dist: '1.2 km W', lat: -33.935, lon: 18.852, type: 'Regional Road & Rail Link', sens: 0.76, act: 'Share travel updates with commuting students' },
    { name: 'Cloetesville / Helshoogte Rd', dist: '1.2 km NE', lat: -33.922, lon: 18.874, type: 'Northern Residence Corridor', sens: 0.72, act: 'Maintain safe evening campus shuttle loop' }
  ],
  UKZN: [
    { name: 'Rick Turner Rd (Howard Gates)', dist: '0.5 km E', lat: -29.866, lon: 30.987, type: 'Main Gates & Bus Route', sens: 1.00, act: 'Convene SRC mediation before gate traffic backs up' },
    { name: 'Glenwood & Umbilo Digs', dist: '0.9 km SE', lat: -29.874, lon: 30.988, type: 'Off-Campus Student Housing', sens: 0.88, act: 'Keep off-campus residence shuttles & clinics running' },
    { name: 'Cato Manor / Bellair Rd', dist: '1.1 km NW', lat: -29.860, lon: 30.971, type: 'Western Commuter Approach', sens: 0.80, act: 'Keep western pedestrian & taxi access safe' },
    { name: 'Berea / M13 Westville Link', dist: '1.5 km NE', lat: -29.856, lon: 30.991, type: 'Inter-Campus Shuttle Corridor', sens: 0.76, act: 'Sync Howard–Westville shuttle timetable updates' }
  ],
  Rhodes: [
    { name: 'Drostdy Arch & High St', dist: '0.3 km E', lat: -33.310, lon: 26.525, type: 'Main Arch & CBD Thoroughfare', sens: 1.00, act: 'Receive student memorandum peacefully at Drostdy Arch' },
    { name: 'Somerset & Prince Alfred St', dist: '0.4 km N', lat: -33.306, lon: 26.519, type: 'Residences & Dining Precinct', sens: 0.90, act: 'Keep residence dining & student wellness open' },
    { name: 'Lucas Ave & African St', dist: '0.5 km SW', lat: -33.316, lon: 26.516, type: 'Southern Residence Zone', sens: 0.78, act: 'Maintain calm pedestrian access to residences' },
    { name: 'Makhanda CBD & N2 Link', dist: '1.0 km NE', lat: -33.305, lon: 26.531, type: 'Town & Regional Transit', sens: 0.70, act: 'Share clear joint updates with local commuters' }
  ],
  UFS: [
    { name: 'Nelson Mandela Dr (Main Gate)', dist: '0.6 km NE', lat: -29.108, lon: 26.193, type: 'Main Gate & City Arterial', sens: 1.00, act: 'Keep dialogue open at main gate & advise motorists' },
    { name: 'Universitas Student Suburb', dist: '0.8 km SW', lat: -29.119, lon: 26.179, type: 'Off-Campus Communes', sens: 0.88, act: 'Run safe evening commune shuttle & helpline' },
    { name: 'Brandwag & Mimosa Precinct', dist: '1.0 km N', lat: -29.103, lon: 26.187, type: 'Student Flats & Retail Hub', sens: 0.82, act: 'Coordinate safe pedestrian corridor with student reps' },
    { name: 'Park West & Willows Link', dist: '1.2 km E', lat: -29.115, lon: 26.199, type: 'Eastern Bus & Taxi Route', sens: 0.72, act: 'Keep commuter bus stops informed' }
  ]
};

function distKm(la1, lo1, la2, lo2) {
  const R = 6371, toR = Math.PI / 180;
  const dLa = (la2 - la1) * toR, dLo = (lo2 - lo1) * toR;
  const a = Math.sin(dLa / 2) ** 2 + Math.cos(la1 * toR) * Math.cos(la2 * toR) * Math.sin(dLo / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

function zoneLevel(score) {
  if (score >= 56) return { label: 'In Danger', cls: 'Critical', col: '#ef4444' };
  if (score >= 36) return { label: 'Caution', cls: 'High', col: '#f59e0b' };
  if (score >= 22) return { label: 'Watch', cls: 'Medium', col: '#06b6d4' };
  return { label: 'Safe', cls: 'Low', col: '#10b981' };
}

function computeSurroundingExposure(campusKey) {
  const cs = (CUR_OVERVIEW && CUR_OVERVIEW.campuses) || [];
  const cur = cs.find(c => c.campus === campusKey) || CUR_CAMPUS;
  if (!cur) return { zones: [], nearby: [], dangerCount: 0, cautionCount: 0 };

  const nearby = cs
    .filter(c => c.campus !== campusKey && c.risk != null)
    .map(c => ({ ...c, km: distKm(cur.lat, cur.lon, c.lat, c.lon) }))
    .filter(c => c.km <= 35)
    .sort((a, b) => a.km - b.km);

  // Adjacent metro campus contagion boost (strongest under 6 km, mild up to 25 km)
  const spillBoost = nearby.reduce((mx, n) => {
    if ((n.risk || 0) < 45) return mx;
    const w = n.km <= 5 ? 0.18 : (n.km <= 18 ? 0.10 : 0.05);
    return Math.max(mx, n.risk * w);
  }, 0);

  const rawZones = CAMPUS_SURROUNDS[campusKey] || [];
  const zones = rawZones.map(z => {
    const score = Math.min(100, Math.round((cur.risk || 0) * z.sens + spillBoost));
    return { ...z, score, level: zoneLevel(score) };
  });

  const dangerCount = zones.filter(z => z.level.label === 'In Danger').length;
  const cautionCount = zones.filter(z => z.level.label === 'Caution').length;
  return { cur, zones, nearby, dangerCount, cautionCount };
}

/* 9-Province Cartographic GIS Projection with Regional Zoom Viewports */
const SA_COAST = [
  [16.45,-28.63],[16.88,-29.25],[17.25,-30.35],[17.88,-31.70],[18.32,-32.32],[17.92,-32.78],
  [18.34,-33.92],[18.48,-34.35],[18.85,-34.15],[19.63,-34.78],[20.02,-34.83],[20.92,-34.42],
  [22.15,-34.18],[23.38,-34.08],[24.85,-34.05],[25.68,-33.98],[26.55,-33.72],[27.92,-33.02],
  [28.92,-32.18],[30.18,-31.08],[30.88,-30.12],[31.05,-29.85],[31.65,-29.10],[32.28,-28.78],
  [32.58,-27.95],[32.88,-26.85],[32.12,-26.82],[31.98,-25.95],[31.88,-24.35],[31.32,-22.42],
  [29.95,-22.15],[29.05,-22.22],[28.02,-22.82],[27.12,-23.68],[26.15,-24.65],[25.55,-25.48],
  [24.65,-25.68],[23.42,-25.52],[22.58,-26.12],[21.55,-26.75],[20.68,-26.78],[20.00,-24.78],
  [20.00,-28.45],[19.15,-28.88],[17.55,-28.72],[16.45,-28.63]
];

const SA_PROVINCE_LINES = [
  // Western Cape / Northern & Eastern Cape border
  [[18.28,-31.65],[19.45,-31.55],[20.52,-32.28],[22.25,-32.35],[23.85,-33.15],[23.95,-34.06]],
  // Northern Cape / Free State & North West & Eastern Cape
  [[24.65,-25.68],[24.75,-28.05],[24.35,-29.55],[24.85,-30.55],[23.85,-33.15]],
  // Eastern Cape / Free State & KZN
  [[24.85,-30.55],[27.25,-30.55],[28.85,-30.12],[30.18,-31.08]],
  // Free State / North West, Gauteng, Mpumalanga, KZN
  [[24.75,-28.05],[26.55,-27.05],[27.85,-26.75],[29.25,-27.35],[29.65,-28.65],[28.85,-30.12]],
  // Gauteng box (Pretoria/Joburg)
  [[27.35,-26.62],[27.38,-25.52],[28.72,-25.42],[28.65,-26.68],[27.35,-26.62]],
  // North West / Limpopo
  [[26.15,-24.65],[27.38,-25.52]],
  // Limpopo / Mpumalanga
  [[28.72,-25.42],[29.85,-24.55],[31.88,-24.35]],
  // Mpumalanga / KZN
  [[29.25,-27.35],[30.85,-27.32],[32.12,-26.82]]
];

function buildMapSVG(cs, H) {
  const W = 400;
  const cur = cs.find(c => c.campus === SEL) || cs[0];

  // Local Precinct Zoom ("Surrounds"): shows campus + 4 surrounding streets/suburbs + nearby campuses
  if (MAP_ZOOM === 'local' && cur) {
    const exp = computeSurroundingExposure(cur.campus);
    const padLo = 0.020, padLa = 0.015;
    const lo0 = cur.lon - padLo, lo1 = cur.lon + padLo;
    const la0 = cur.lat - padLa, la1 = cur.lat + padLa;
    const X = lo => ((lo - lo0) / (lo1 - lo0)) * (W - 36) + 18;
    const Y = la => ((la1 - la) / (la1 - la0)) * (H - 34) + 20;
    const cx0 = X(cur.lon), cy0 = Y(cur.lat);
    const cCol = COL[cur.band] || '#10b981';

    let s = `<rect x="0" y="0" width="${W}" height="${H}" fill="var(--panel-alt)"/>`;
    // Concentric radius rings (~0.6 km, ~1.2 km, ~1.8 km)
    [36, 74, 112].forEach((rad, idx) => {
      const lbl = ['0.6 km', '1.2 km', '1.8 km'][idx];
      const ringCol = idx === 0 && (cur.risk || 0) >= 55 ? '#ef4444' : (idx === 1 && (cur.risk || 0) >= 38 ? '#f59e0b' : 'var(--line-strong)');
      s += `<circle cx="${cx0.toFixed(1)}" cy="${cy0.toFixed(1)}" r="${rad}" fill="${idx === 0 && (cur.risk || 0) >= 50 ? cCol : 'none'}" fill-opacity="0.08" stroke="${ringCol}" stroke-width="${idx < 2 && (cur.risk || 0) >= 45 ? '1.2' : '0.8'}" stroke-dasharray="4,3"/>`;
      s += `<text x="${(cx0 + 4).toFixed(1)}" y="${(cy0 - rad + 9).toFixed(1)}" font-size="7.8" fill="var(--mut)">${lbl}</text>`;
    });
    // Crosshair compass lines
    s += `<line x1="14" y1="${cy0.toFixed(1)}" x2="${W - 14}" y2="${cy0.toFixed(1)}" stroke="var(--line)" stroke-width="0.8"/>`;
    s += `<line x1="${cx0.toFixed(1)}" y1="18" x2="${cx0.toFixed(1)}" y2="${H - 12}" stroke="var(--line)" stroke-width="0.8"/>`;
    s += `<text x="10" y="13" font-size="8.5" font-weight="700" fill="var(--mut)" letter-spacing="0.05em">PRECINCT SURROUNDS · ${esc(cur.campus.toUpperCase())} (2 KM RADIUS)</text>`;

    // Plot surrounding streets / suburbs
    exp.zones.forEach(z => {
      const zx = Math.min(W - 26, Math.max(26, X(z.lon)));
      const zy = Math.min(H - 20, Math.max(26, Y(z.lat)));
      const zCol = z.level.col;
      const anchor = zx >= cx0 ? 'start' : 'end';
      const tx = zx >= cx0 ? Math.min(W - 8, zx + 11) : Math.max(8, zx - 11);
      const shortName = z.name.split(' (')[0];

      s += `<line x1="${cx0.toFixed(1)}" y1="${cy0.toFixed(1)}" x2="${zx.toFixed(1)}" y2="${zy.toFixed(1)}" stroke="${zCol}" stroke-width="1.6" stroke-dasharray="3,2" opacity="0.8"/>`;
      if (z.level.label === 'In Danger' || z.level.label === 'Caution') {
        s += `<circle cx="${zx.toFixed(1)}" cy="${zy.toFixed(1)}" r="14" fill="${zCol}" opacity="0.18"/>`;
      }
      s += `<circle cx="${zx.toFixed(1)}" cy="${zy.toFixed(1)}" r="6.5" fill="${zCol}" stroke="var(--panel)" stroke-width="1.5">
        <title>${esc(z.name)} (${z.dist}) — ${z.level.label} (${z.score}/100)</title>
      </circle>`;
      s += `<text x="${tx.toFixed(1)}" y="${(zy - 2).toFixed(1)}" text-anchor="${anchor}" font-size="8.8" font-weight="700" fill="var(--ink)">${esc(shortName)}</text>`;
      s += `<text x="${tx.toFixed(1)}" y="${(zy + 8.5).toFixed(1)}" text-anchor="${anchor}" font-size="7.8" font-weight="700" fill="${zCol}">${z.level.label.toUpperCase()} · ${z.dist}</text>`;
    });

    // Plot central selected university hub
    s += `<circle cx="${cx0.toFixed(1)}" cy="${cy0.toFixed(1)}" r="14" fill="#06b6d4" opacity="0.22"/>`;
    s += `<circle cx="${cx0.toFixed(1)}" cy="${cy0.toFixed(1)}" r="9.5" fill="${cCol}" stroke="var(--panel)" stroke-width="2"/>`;
    s += `<text x="${cx0.toFixed(1)}" y="${(cy0 + 22).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="800" fill="var(--ink)">${esc(cur.campus)} (${Math.round(cur.risk || 0)})</text>`;
    return s;
  }

  const boxes = {
    sa: { lo0: 15.8, lo1: 33.6, la0: -35.3, la1: -21.8, title: 'SOUTH AFRICA · 11 UNIVERSITIES & DANGER HALOS' },
    gp: { lo0: 27.45, lo1: 28.65, la0: -26.48, la1: -25.52, title: 'GAUTENG CLUSTER & METRO SPILLOVER (WITS · UJ · UNISA · UP)' },
    wc: { lo0: 18.28, lo1: 19.08, la0: -34.16, la1: -33.72, title: 'WESTERN CAPE CLUSTER & SPILLOVER (UCT · UWC · CPUT · SU)' }
  };
  const b = boxes[MAP_ZOOM] || boxes.sa;
  const X = lo => ((lo - b.lo0) / (b.lo1 - b.lo0)) * (W - 24) + 12;
  const Y = la => ((b.la1 - la) / (b.la1 - b.la0)) * (H - 28) + 16;

  let s = `<rect x="0" y="0" width="${W}" height="${H}" fill="var(--panel-alt)"/>`;

  const lonSteps = MAP_ZOOM === 'sa' ? [18, 22, 26, 30] : [b.lo0 + (b.lo1 - b.lo0) * 0.3, b.lo0 + (b.lo1 - b.lo0) * 0.7];
  const latSteps = MAP_ZOOM === 'sa' ? [-24, -28, -32] : [b.la0 + (b.la1 - b.la0) * 0.35, b.la0 + (b.la1 - b.la0) * 0.7];
  lonSteps.forEach(lo => {
    const xx = X(lo).toFixed(1);
    s += `<line x1="${xx}" y1="0" x2="${xx}" y2="${H}" stroke="var(--line)" stroke-width="0.6" stroke-dasharray="2,3"/>`;
    s += `<text x="${xx}" y="${H - 4}" font-size="8" fill="var(--mut)" text-anchor="middle">${lo.toFixed(1)}°E</text>`;
  });
  latSteps.forEach(la => {
    const yy = Y(la).toFixed(1);
    s += `<line x1="0" y1="${yy}" x2="${W}" y2="${yy}" stroke="var(--line)" stroke-width="0.6" stroke-dasharray="2,3"/>`;
    s += `<text x="4" y="${yy - 2}" font-size="8" fill="var(--mut)">${Math.abs(la).toFixed(1)}°S</text>`;
  });

  s += `<polygon points="${SA_COAST.map(p => X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1)).join(' ')}" fill="var(--well)" stroke="var(--line-strong)" stroke-width="1.3" stroke-linejoin="round"/>`;
  SA_PROVINCE_LINES.forEach(ln => {
    s += `<polyline points="${ln.map(p => X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1)).join(' ')}" fill="none" stroke="var(--line-strong)" stroke-width="0.8" stroke-dasharray="3,2"/>`;
  });

  s += `<text x="10" y="13" font-size="8.2" font-weight="700" fill="var(--mut)" letter-spacing="0.05em">${b.title}</text>`;

  const valid = cs.filter(c => c.risk != null);

  // Draw regional spillover corridors between nearby universities (< 32 km) when elevated
  for (let i = 0; i < valid.length; i++) {
    for (let j = i + 1; j < valid.length; j++) {
      const a = valid[i], c = valid[j];
      const km = distKm(a.lat, a.lon, c.lat, c.lon);
      if (km <= 32 && (a.risk >= 48 || c.risk >= 48)) {
        const x1 = X(a.lon), y1 = Y(a.lat), x2 = X(c.lon), y2 = Y(c.lat);
        if (x1 < -15 || x1 > W + 15 || x2 < -15 || x2 > W + 15) continue;
        const hot = a.risk >= 65 || c.risk >= 65;
        s += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="${hot ? '#ef4444' : '#f59e0b'}" stroke-width="${MAP_ZOOM === 'sa' ? '1.5' : '2.2'}" stroke-dasharray="4,2.5" opacity="0.85">
          <title>Metro spillover corridor: ${esc(a.campus)} ↔ ${esc(c.campus)} (${km.toFixed(1)} km)</title>
        </line>`;
      }
    }
  }

  const saOffsets = {
    UCT: [-34, 17], CPUT: [-38, -11], UWC: [14, 18], Stellenbosch: [16, -4],
    UJ: [-28, 14], Wits: [15, 14], UNISA: [-42, -12], UP: [14, -11],
    UKZN: [-36, 4], Rhodes: [12, 12], UFS: [10, 4]
  };

  valid.forEach(c => {
    const cx = X(c.lon), cy = Y(c.lat);
    if (cx < -10 || cx > W + 10 || cy < -10 || cy > H + 10) return;
    const r = (MAP_ZOOM === 'sa' ? 4.8 : 7.5) + c.risk / 13;
    const col = COL[c.band];
    const isSel = c.campus === SEL;
    const [dx, dy] = MAP_ZOOM === 'sa' ? (saOffsets[c.campus] || [r + 5, 4]) : [r + 6, 4];
    const lx = cx + dx, ly = cy + dy;

    s += `<g style="cursor:pointer" onclick="pickCampus('${c.campus}')">`;
    // Surrounding danger / caution halo ring for Medium/High/Critical campuses
    if (c.risk >= 50) {
      const haloR = r + (MAP_ZOOM === 'sa' ? 8.5 : 15);
      s += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${haloR.toFixed(1)}" fill="${col}" opacity="0.17"/>`;
      s += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${haloR.toFixed(1)}" fill="none" stroke="${col}" stroke-width="1.2" stroke-dasharray="3,2" opacity="0.85"/>`;
    } else if (c.risk >= 28) {
      const haloR = r + (MAP_ZOOM === 'sa' ? 5.5 : 10);
      s += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${haloR.toFixed(1)}" fill="${col}" opacity="0.11"/>`;
    }
    if (isSel) {
      s += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(r + 3.4).toFixed(1)}" fill="none" stroke="#06b6d4" stroke-width="2.3"/>`;
    }
    if (MAP_ZOOM === 'sa' && Math.hypot(dx, dy) > 15) {
      s += `<line x1="${cx.toFixed(1)}" y1="${cy.toFixed(1)}" x2="${(lx + (dx < 0 ? 18 : -2)).toFixed(1)}" y2="${(ly - 3).toFixed(1)}" stroke="${isSel ? '#06b6d4' : 'var(--line-strong)'}" stroke-width="${isSel ? '1.3' : '0.8'}"/>`;
    }
    s += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${col}" stroke="var(--panel)" stroke-width="1.4">
      <title>${esc(c.full)}: ${c.risk} (${c.band}) — Click to inspect</title>
    </circle>
    <text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" font-size="${MAP_ZOOM === 'sa' ? '9' : '10.5'}" font-weight="${isSel ? '800' : '600'}" fill="var(--ink)">${esc(c.campus)}${MAP_ZOOM !== 'sa' ? ' (' + c.risk.toFixed(0) + ')' : ''}</text>
    </g>`;
  });

  return s;
}

function drawSAMap(cs) {
  if (!cs) return;
  if ($('sa-map')) $('sa-map').innerHTML = buildMapSVG(cs, 290);
  if ($('home-sa-map')) $('home-sa-map').innerHTML = buildMapSVG(cs, 245);
}

function renderSurroundings(r) {
  if (!r) return;
  const exp = computeSurroundingExposure(r.campus);
  const { zones, nearby, dangerCount, cautionCount } = exp;

  let badgeCls = 'Low', badgeTxt = 'All Surrounds Safe';
  if (dangerCount > 0) {
    badgeCls = 'Critical';
    badgeTxt = `${dangerCount} Area${dangerCount > 1 ? 's' : ''} in Danger`;
  } else if (cautionCount > 0) {
    badgeCls = 'High';
    badgeTxt = `${cautionCount} Caution Area${cautionCount > 1 ? 's' : ''}`;
  } else if (r.band === 'Medium') {
    badgeCls = 'Medium';
    badgeTxt = 'Watch Gates & Roads';
  }

  // 1. Home view compact surrounding areas list
  const hb = $('home-surr-badge');
  if (hb) { hb.className = 'chip ' + badgeCls; hb.textContent = badgeTxt; }

  const hs = $('home-surrounds');
  if (hs) {
    hs.innerHTML = zones.map(z => `
      <div class="surr-item ${z.level.cls}">
        <div class="surr-item-top">
          <b>${esc(z.name.split(' (')[0])}</b>
          <span class="chip ${z.level.cls}">${esc(z.level.label)}</span>
        </div>
        <div class="surr-item-sub">${esc(z.dist)} &middot; ${esc(z.type)}</div>
      </div>`).join('');
  }

  const hSpill = $('home-nearby-spill');
  if (hSpill) {
    const hotNear = nearby.filter(n => (n.risk || 0) >= 40);
    if (hotNear.length) {
      hSpill.innerHTML = `<b>Nearby campus spillover:</b> ` + hotNear.map(n =>
        `<span class="spill-link" onclick="pickCampus('${n.campus}')">${esc(n.campus)} (${n.km.toFixed(1)} km &middot; ${Math.round(n.risk)} ${esc(n.band)})</span>`
      ).join(' &middot; ');
    } else if (nearby.length) {
      hSpill.innerHTML = `<span class="mut">Nearby campuses calm: ${nearby.map(n => `${esc(n.campus)} (${n.km.toFixed(1)} km)`).join(', ')}</span>`;
    } else {
      hSpill.innerHTML = `<span class="mut">No other monitored university within 35 km (regional standalone campus).</span>`;
    }
  }

  // 2. Technical view full surrounding precinct exposure & spillover matrix
  const tb = $('tech-surr-badge');
  if (tb) { tb.className = 'chip ' + badgeCls; tb.textContent = badgeTxt; }

  const ts = $('tech-surrounds');
  if (ts) {
    const nearHtml = nearby.length
      ? `<div class="tech-spill-strip"><b>Metro Inter-Campus Proximity (&le; 35 km):</b> ` +
        nearby.map(n => `<button class="seg-btn" onclick="pickCampus('${n.campus}')">${esc(n.campus)} &middot; ${n.km.toFixed(1)} km &middot; <b style="color:${COL[n.band]}">${n.risk.toFixed(0)} (${esc(n.band)})</b></button>`).join(' ') +
        `</div>`
      : `<div class="tech-spill-strip mut">Standalone regional campus — no neighbouring monitored university within 35 km.</div>`;

    ts.innerHTML = `
      <table class="data-table" style="margin-bottom:8px">
        <thead>
          <tr>
            <th>Surrounding Street / Suburb</th>
            <th>Distance</th>
            <th>Corridor Type</th>
            <th>Exposure</th>
            <th>Status</th>
            <th>Recommended Perimeter / Transit Action</th>
          </tr>
        </thead>
        <tbody>
          ${zones.map(z => `
            <tr>
              <td><b>${esc(z.name)}</b></td>
              <td class="mono">${esc(z.dist)}</td>
              <td>${esc(z.type)}</td>
              <td class="mono"><b>${z.score}</b> / 100</td>
              <td><span class="chip ${z.level.cls}">${esc(z.level.label)}</span></td>
              <td class="small">${esc(z.act)}</td>
            </tr>`).join('')}
        </tbody>
      </table>
      ${nearHtml}`;
  }
}

async function loadCampusDetail(d) {
  const r = await (await fetch(`/api/campus/${SEL}?date=${d}`)).json();
  if (r.error) return;
  CUR_CAMPUS = r;
  const br = r.brief || {};

  // Primary KPIs
  $('kpi-camp-risk').textContent = r.risk.toFixed(1);
  $('kpi-camp-band').className = 'chip ' + r.band;
  $('kpi-camp-band').textContent = r.band;
  $('kpi-camp-name').textContent = r.campus;
  $('kpi-top-topic').textContent = br.top_topic || 'General';
  $('kpi-top-share').textContent = pct(br.top_topic_share || 0) + ' share';
  $('kpi-platt').textContent = ((r.p_inc3d || 0) * 100).toFixed(1) + '%';
  $('kpi-esc-share').textContent = pct(r.esc_share);
  $('kpi-vol-z').textContent = (r.vol_z >= 0 ? '+' : '') + r.vol_z.toFixed(1) + 'σ vol';

  // AI Analyst Executive Readout (PDF 1 Module 8)
  $('focus-title').textContent = `${r.full} (${r.campus})`;
  const delta = r.risk_delta_48h || 0;
  $('br-delta').textContent = `48h Delta: ${delta >= 0 ? '+' : ''}${delta.toFixed(1)} pts`;
  $('br-delta').style.color = delta > 3 ? 'var(--high)' : (delta < -3 ? 'var(--low)' : 'var(--mut)');
  $('br-narrative').textContent = r.insight;

  $('br-topic').textContent = br.top_topic || 'Routine discussion';
  $('br-posts').textContent = `${r.n_posts_3d} posts (72h)`;
  $('br-topic-pct').textContent = pct(br.top_topic_share || 0) + ' share';
  $('br-driver').textContent = br.primary_driver || 'Baseline';
  $('br-pts').textContent = `${br.driver_points || 0} / 100 pts`;
  $('br-action').textContent = r.action;
  $('br-hist').textContent = r.band_rate != null
    ? `Empirical 72h incident rate in ${r.band} band: ${pct(r.band_rate)} (n=${r.band_n})`
    : '';

  // Composite Risk Gauge
  $('gauge-chip').className = 'chip ' + r.band;
  $('gauge-chip').textContent = r.band;
  $('gauge-alert').textContent = r.alert;
  $('gauge-alert').style.color = COL[r.band];
  drawGauge(r.risk, r.band);

  // 4-Factor Breakdown + Operational Indicators
  const fCols = { E: '#ef4444', V: '#06b6d4', N: '#f59e0b', H: '#334155' };
  $('factor-stacked').innerHTML = r.factors.map(f =>
    `<div class="stacked-seg" style="width:${Math.max(1, f.points)}%;background:${fCols[f.key]}" title="${esc(f.name)}: ${f.points} pts"></div>`
  ).join('');

  $('factor-bars').innerHTML = r.factors.map(f => `
    <div class="bar-row">
      <span class="bar-label"><b class="mono" style="color:${fCols[f.key]}">${f.key}</b> · ${esc(f.name)}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, f.value * 100)}%;background:${fCols[f.key]}"></div></div>
      <span class="bar-val mono">${f.points}/${Math.round(f.weight * 100)}</span>
    </div>`).join('');

  $('op-indicators').innerHTML = (r.operational || []).map(op => `
    <div class="op-item ${op.active ? 'on' : ''}">
      <div style="font-size:10.5px;font-weight:700;text-transform:uppercase;color:var(--mut)">${esc(op.label)}</div>
      <div style="font-size:11.5px;font-weight:600;margin-top:1px">${esc(op.status)}</div>
    </div>`).join('');

  // Stakeholder Communication Reception (PDF 1 Module 5)
  const cr = r.comm_reception || {};
  $('comm-vol').textContent = `${cr.reply_posts || 0} replies · ${cr.engagement_volume || 0} interactions`;
  $('comm-stmt').textContent = `"${cr.official_statement || ''}"`;
  $('comm-concerns').innerHTML = (cr.top_concerns || []).map(c => `<span class="chip neutral">${esc(c)}</span>`).join('');
  const negW = Math.round((cr.neg_share || 0) * 100);
  const posW = Math.round((cr.pos_share || 0) * 100);
  const neuW = Math.max(0, 100 - negW - posW);
  $('comm-bar').innerHTML = `
    <div class="stacked-seg" style="width:${negW}%;background:#ef4444" title="Negative ${negW}%"></div>
    <div class="stacked-seg" style="width:${neuW}%;background:#94a3b8" title="Neutral ${neuW}%"></div>
    <div class="stacked-seg" style="width:${posW}%;background:#10b981" title="Positive ${posW}%"></div>`;
  $('comm-neg-lbl').style.color = '#ef4444';
  $('comm-pos-lbl').style.color = '#10b981';
  $('comm-neg-lbl').textContent = `Negative: ${negW}%`;
  $('comm-pos-lbl').textContent = `Positive / Constructive: ${posW}%`;
  $('comm-sample').textContent = cr.sample_reply ? `"${cr.sample_reply}"` : 'No student replies in window.';

  // Escalation Evolution Chain (PDF 1 Module 9) & Timeline
  $('event-chain').innerHTML = (r.event_chain || []).map(( node, idx ) => `
    <div class="chain-node ${node.state}">
      <div class="section-kicker">0${idx + 1} · ${esc(node.step)}</div>
      <div style="font-weight:600;margin-top:2px">${esc(node.label)}</div>
    </div>`).join('');

  drawTimeline(r.timeline, r.incidents);

  // Topics & 7-Axis Emotion Radar (Topic Modelling: Cyan, Blue, Purple)
  $('topic-bars').innerHTML = r.topics.length
    ? r.topics.map((t, idx) => `<div class="bar-row" style="grid-template-columns:138px 1fr 48px">
        <span class="bar-label">${esc(t.topic)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, t.share * 100)}%;background:${TOPIC_PALETTE[idx % TOPIC_PALETTE.length]}"></div></div>
        <span class="bar-val mono">${pct(t.share)}</span>
      </div>`).join('')
    : '<div class="mut small">No dominant grievance topics in 72h window.</div>';

  drawEmoRadar(r.emotions);
  renderFeedCards();
  renderSimple(r);
  renderSurroundings(r);
  if (CUR_OVERVIEW) drawSAMap(CUR_OVERVIEW.campuses);
}

/* ---- Plain-language home view: Traffic Light + 3-Step Solution ---- */
const SIMPLE_TEXT = {
  Low: {
    status: 'All calm',
    color: 'var(--low)',
    sla: 'Routine Listening',
    act: 'Keep normal helpdesks and student feedback channels open.',
    mgmt: 'Answer routine student queries promptly so small bottlenecks never pile up.',
    src: 'Share weekly student feedback with Student Affairs during normal check-ins.',
    sup: 'Keep regular counselling, funding, and residence advice desks accessible.',
    why: 'Early everyday listening keeps trust high and stops small problems becoming crises.'
  },
  Medium: {
    status: 'Some worry',
    color: 'var(--med)',
    sla: 'Respond within 48 hours',
    act: 'Publish a clear update within 48 hours explaining how this issue is being fixed.',
    mgmt: 'Share an honest status FAQ and timeline on the main concern within 48 hours.',
    src: 'Collect affected students\' cases and verify the university\'s status update.',
    sup: 'Extend helpdesk hours for affected students so nobody feels ignored.',
    why: 'Clear answers within 48 hours stop rumours and frustration from turning into protests.'
  },
  High: {
    status: 'Getting heated',
    color: 'var(--high)',
    sla: 'Meet within 24 hours',
    act: 'Bring university leaders and SRC into one room within 24 hours to agree on a fix.',
    mgmt: 'Convene a joint meeting today with concrete 24–48 hour relief steps.',
    src: 'Bring urgent student cases to the table and keep student updates calm and factual.',
    sup: 'Put Ombud mediation, financial/housing triage, and unarmed peer marshals on standby.',
    why: 'Sitting down within 24 hours solves real grievances before gate blockades start.'
  },
  Critical: {
    status: 'Talk right now',
    color: 'var(--crit)',
    sla: 'Immediate — Act Today',
    act: 'Start executive–SRC mediation immediately and open emergency student relief desks today.',
    mgmt: 'Meet student leaders today, pause exclusions during talks, and commit in writing.',
    src: 'Lead structured memorandum talks and guide peaceful, unarmed student assembly.',
    sup: 'Deploy unarmed dialogue marshals, trauma care, and safety protection — never force first.',
    why: 'Immediate mediation and relief desks protect students and prevent campus shutdowns or damage.'
  }
};

const TOPIC_SOLUTIONS = {
  'NSFAS / funding': {
    fix: 'Open a fast-track NSFAS allowance & funding clearance desk and publish exact payout dates.',
    desk: 'NSFAS & Financial Aid Triage Desk + Emergency Meal Vouchers'
  },
  'Fees': {
    fix: 'Hold transparent fee consultations, pause fee blocks during talks, and expand payment relief.',
    desk: 'Tuition Fee Consultation Table + Financial Aid Relief Desk'
  },
  'Historical debt': {
    fix: 'Allow structured debt-payment agreements so qualifying students are not blocked from studying.',
    desk: 'Historical Debt Mediation Desk + Registration Clearance Support'
  },
  'Registration': {
    fix: 'Extend registration deadlines, add walk-in clearance staff, and remove temporary admin blocks.',
    desk: 'Extended Registration Triage Desk + Financial Clearance Helpdesk'
  },
  'Residence': {
    fix: 'Audit unplaced residence lists today and provide safe temporary transit beds and transport.',
    desk: 'Emergency Transit Accommodation + Residence Placement Triage'
  },
  'Safety & security': {
    fix: 'Stand down aggressive security postures, investigate safety complaints, and use unarmed marshals.',
    desk: 'University Ombud, Legal Clinic & 24/7 Student Trauma Support'
  },
  'Food': {
    fix: 'Release emergency meal vouchers immediately while delayed stipend batches are processed.',
    desk: 'Campus Food Security Programme + Immediate Meal Relief'
  },
  'Exams': {
    fix: 'Review exam timetable clashes and offer fair catch-up or deferred assessment options.',
    desk: 'Academic Concession Desk + Student Wellness Counselling'
  },
  'Wi-Fi / ICT': {
    fix: 'Publish live portal/Wi-Fi repair times and extend online submission deadlines affected by outages.',
    desk: 'ICT Campus Helpdesk + Academic Deadline Protection'
  },
  'Outsourcing': {
    fix: 'Convene executive, worker, and student representatives with transparent insourcing milestones.',
    desk: 'University Ombud Multi-Party Dialogue Table'
  },
  'Decolonisation': {
    fix: 'Host open senate, student, and faculty forums with clear transformation commitments and dates.',
    desk: 'Transformation & Institutional Dialogue Forum + Ombud Support'
  }
};

function renderSimple(r) {
  const t = SIMPLE_TEXT[r.band] || SIMPLE_TEXT.Low;
  const br = r.brief || {};
  const topic = br.top_topic && br.top_topic !== 'General campus activity' ? br.top_topic : null;
  const topicLow = topic ? topic.toLowerCase() : 'campus life';

  $('simple-campus').value = r.campus;
  $('simple-light').dataset.state = r.band;
  $('simple-status').textContent = t.status;
  $('simple-status').style.color = t.color;

  let sentence;
  if (r.band === 'Low') sentence = `${r.full} looks calm. Students are talking the way they normally do.`;
  else if (r.band === 'Medium') sentence = `Students at ${r.full} are getting worried about ${topicLow}. Early clarity now stops rumours growing.`;
  else if (r.band === 'High') sentence = `Many students at ${r.full} are upset about ${topicLow}. Leaders should meet today before tension rises.`;
  else sentence = `Students at ${r.full} are very upset about ${topicLow} and shutdown calls are rising. Talking today can defuse it peacefully.`;
  $('simple-sentence').textContent = sentence;

  const d = r.risk_delta_48h || 0;
  $('simple-trend').textContent = d > 3 ? `Rising: +${d.toFixed(0)} pts over last 2 days`
    : d < -3 ? `Easing: -${Math.abs(d).toFixed(0)} pts over last 2 days`
    : 'Steady over last 2 days';

  $('simple-topic').textContent = topic || 'Everyday campus life';
  $('simple-topic-sub').textContent = topic
    ? `${pct(br.top_topic_share || 0)} of recent campus posts`
    : 'No single grievance dominating';
  $('simple-score').textContent = Math.round(r.risk);
  $('simple-score-bar').style.left = Math.min(97, Math.max(0, r.risk)) + '%';

  // Populate the side-by-side 3-Step Solution panel
  const ts = (topic && TOPIC_SOLUTIONS[topic]) || {
    fix: r.band === 'Low'
      ? 'No urgent grievance detected — keep walk-in student support and SRC dialogue channels open.'
      : 'Address the main student concern openly and publish a clear 24–48 hour resolution schedule.',
    desk: 'Student Affairs Walk-In Helpdesk + SRC Liaison & Wellness Support'
  };

  if ($('sol-campus')) $('sol-campus').textContent = `${r.full} (${r.campus})`;
  const slaEl = $('sol-sla');
  if (slaEl) {
    slaEl.className = 'chip ' + r.band;
    slaEl.textContent = t.sla;
  }
  $('simple-action').textContent = t.act;
  if ($('sol-fix-detail')) {
    $('sol-fix-detail').textContent = topic
      ? `Specific fix for ${topic}: ${ts.fix}`
      : ts.fix;
  }
  if ($('sol-role-mgmt')) $('sol-role-mgmt').textContent = t.mgmt;
  if ($('sol-role-src')) $('sol-role-src').textContent = t.src;
  if ($('sol-role-sup')) $('sol-role-sup').textContent = t.sup;
  if ($('sol-help-desk')) $('sol-help-desk').textContent = ts.desk;
  if ($('sol-outcome')) $('sol-outcome').textContent = t.why;

  // Sync active state on quick moment pills
  document.querySelectorAll('.moment-pill').forEach(b => {
    const oc = b.getAttribute('onclick') || '';
    b.classList.toggle('active', oc.includes(`'${r.date}'`) && oc.includes(`'${r.campus}'`));
  });
}

function toggleDetail(force) {
  if (force !== false) switchTab('analytics');
}

function drawGauge(v, band) {
  const cx = 120, cy = 110, R = 84;
  const pt = (a, r = R) => [cx + r * Math.cos(Math.PI - a), cy - r * Math.sin(Math.PI - a)];
  let s = '';
  [[0, 25, 'Low'], [25, 50, 'Medium'], [50, 75, 'High'], [75, 100, 'Critical']].forEach(([a, b, k]) => {
    const p1 = pt(a / 100 * Math.PI), p2 = pt(b / 100 * Math.PI);
    s += `<path d="M${p1[0].toFixed(1)} ${p1[1].toFixed(1)} A${R} ${R} 0 0 1 ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}" stroke="${COL[k]}" stroke-width="14" fill="none" opacity="${k === band ? 1 : 0.22}"/>`;
  });
  const n = pt(Math.min(100, Math.max(0, v)) / 100 * Math.PI, 64);
  s += `<line x1="${cx}" y1="${cy}" x2="${n[0].toFixed(1)}" y2="${n[1].toFixed(1)}" stroke="var(--ink)" stroke-width="2.5"/>
        <circle cx="${cx}" cy="${cy}" r="4.5" fill="var(--ink)"/>
        <text x="${cx}" y="${cy + 27}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="25" font-weight="700" fill="var(--ink)">${v.toFixed(1)}</text>`;
  $('risk-gauge').innerHTML = s;
}

function drawTimeline(tl, inc) {
  const svg = $('tl-svg');
  if (!tl || !tl.length) { svg.innerHTML = ''; return; }
  const W = 820, H = 195, L = 34, R = 14, T = 10, B = 22;
  const x = i => L + (i / (tl.length - 1 || 1)) * (W - L - R);
  const y = v => T + (1 - v / 100) * (H - T - B);

  let s = '';
  [[0, 25, 'Low'], [25, 50, 'Medium'], [50, 75, 'High'], [75, 100, 'Critical']].forEach(([a, b, k]) => {
    s += `<rect x="${L}" y="${y(b)}" width="${W - L - R}" height="${y(a) - y(b)}" fill="${COL[k]}" opacity="0.06"/>`;
  });
  [0, 25, 50, 75, 100].forEach(v => {
    s += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" stroke-width="0.6"/>`;
    s += `<text x="4" y="${y(v) + 3.5}" font-size="9" fill="var(--mut)">${v}</text>`;
  });

  const idx = {};
  tl.forEach((p, i) => { idx[p.d] = i; });
  (inc || []).forEach(d => {
    if (d in idx) {
      const ix = x(idx[d]);
      s += `<line x1="${ix}" x2="${ix}" y1="${T}" y2="${H - B}" stroke="#ef4444" stroke-width="1.8" stroke-dasharray="4,2"/>
            <rect x="${ix - 3}" y="${T + 2}" width="6" height="6" fill="#ef4444"><title>Recorded Incident: ${d}</title></rect>`;
    }
  });

  const pts = tl.map((p, i) => `${x(i).toFixed(1)},${y(p.risk).toFixed(1)}`).join(' ');
  s += `<polygon points="${x(0)},${y(0)} ${pts} ${x(tl.length - 1)},${y(0)}" fill="#06b6d4" opacity="0.14"/>`;
  s += `<polyline points="${pts}" fill="none" stroke="#06b6d4" stroke-width="2.2"/>`;

  const last = tl[tl.length - 1];
  s += `<circle cx="${x(tl.length - 1)}" cy="${y(last.risk)}" r="4" fill="#06b6d4" stroke="var(--panel)" stroke-width="1.5"/>`;

  [0, Math.floor(tl.length / 3), Math.floor(2 * tl.length / 3), tl.length - 1].forEach(i => {
    if (tl[i]) {
      const anchor = i === 0 ? 'start' : (i === tl.length - 1 ? 'end' : 'middle');
      s += `<text x="${x(i)}" y="${H - 5}" font-size="9.5" fill="var(--mut)" text-anchor="${anchor}">${tl[i].d}</text>`;
    }
  });

  s += `<line id="tl-hover-line" x1="0" x2="0" y1="${T}" y2="${H - B}" stroke="var(--ink)" stroke-width="1" opacity="0"/>`;
  s += `<rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent" style="cursor:crosshair" onmousemove="onTlHover(event)" onmouseleave="hideTlTip()"/>`;
  svg.innerHTML = s;
}

function onTlHover(ev) {
  if (!CUR_CAMPUS || !CUR_CAMPUS.timeline.length) return;
  const tl = CUR_CAMPUS.timeline;
  const svg = $('tl-svg');
  const rect = svg.getBoundingClientRect();
  const relX = (ev.clientX - rect.left) / rect.width * 820;
  const L = 34, R = 14, W = 820;
  const i = Math.round(Math.min(1, Math.max(0, (relX - L) / (W - L - R))) * (tl.length - 1));
  const pt = tl[i];
  const ix = L + (i / (tl.length - 1 || 1)) * (W - L - R);

  const hl = $('tl-hover-line');
  if (hl) { hl.setAttribute('x1', ix); hl.setAttribute('x2', ix); hl.setAttribute('opacity', '0.45'); }

  const isInc = (CUR_CAMPUS.incidents || []).includes(pt.d);
  const tip = $('tl-tip');
  tip.style.display = 'block';
  tip.innerHTML = `${pt.d} | Risk: ${pt.risk}${isInc ? ' | RECORDED INCIDENT' : ''}`;
  tip.style.left = Math.min(rect.width - 190, Math.max(10, ev.clientX - rect.left - 65)) + 'px';
  tip.style.top = '72px';
}

function hideTlTip() {
  $('tl-tip').style.display = 'none';
  const hl = $('tl-hover-line');
  if (hl) hl.setAttribute('opacity', '0');
}

function drawEmoRadar(emotions) {
  const keys = ['anger', 'frustration', 'fear', 'urgency', 'hope', 'trust', 'satisfaction'];
  const labels = ['Anger', 'Frustr.', 'Fear', 'Urgency', 'Hope', 'Trust', 'Satisf.'];
  const cx = 100, cy = 102, R = 66, N = keys.length;
  const pt = (i, val) => {
    const ang = -Math.PI / 2 + (i * 2 * Math.PI) / N;
    return [cx + R * val * Math.cos(ang), cy + R * val * Math.sin(ang)];
  };

  let s = '';
  [0.33, 0.66, 1.0].forEach(lv => {
    s += `<polygon points="${keys.map((_, i) => pt(i, lv).map(n => n.toFixed(1)).join(',')).join(' ')}" fill="none" stroke="var(--line)" stroke-width="0.8"/>`;
  });
  keys.forEach((k, i) => {
    const [ox, oy] = pt(i, 1.0), [lx, ly] = pt(i, 1.25);
    s += `<line x1="${cx}" y1="${cy}" x2="${ox.toFixed(1)}" y2="${oy.toFixed(1)}" stroke="var(--line)" stroke-width="0.7"/>`;
    s += `<text x="${lx.toFixed(1)}" y="${(ly + 3).toFixed(1)}" font-size="8.5" font-weight="600" fill="var(--mut)" text-anchor="middle">${labels[i]}</text>`;
  });

  const poly = keys.map((k, i) => pt(i, Math.min(1, (emotions[k] || 0) * 1.45)).map(n => n.toFixed(1)).join(',')).join(' ');
  s += `<polygon points="${poly}" fill="#06b6d4" fill-opacity="0.18" stroke="#06b6d4" stroke-width="1.9"/>`;
  keys.forEach((k, i) => {
    const [px, py] = pt(i, Math.min(1, (emotions[k] || 0) * 1.45));
    const dotCol = ['hope', 'trust', 'satisfaction'].includes(k) ? '#10b981' : (k === 'urgency' ? '#f59e0b' : '#ef4444');
    s += `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="3" fill="${dotCol}"/>`;
  });
  $('emo-radar').innerHTML = s;

  $('emo-bars').innerHTML = keys.map((k, i) => {
    const v = emotions[k] || 0;
    const barCol = ['hope', 'trust', 'satisfaction'].includes(k) ? '#10b981' : (k === 'urgency' ? '#f59e0b' : '#ef4444');
    return `<div class="bar-row" style="grid-template-columns:64px 1fr 38px;margin:4px 0;font-size:11px">
      <span class="bar-label">${labels[i]}</span>
      <div class="bar-track" style="height:6px"><div class="bar-fill" style="width:${Math.min(100, v * 100)}%;background:${barCol}"></div></div>
      <span class="bar-val mono" style="font-size:10.5px">${pct(v)}</span>
    </div>`;
  }).join('');

  const distress = ((emotions.anger || 0) + (emotions.frustration || 0) + (emotions.fear || 0)) / 3;
  const constr = ((emotions.hope || 0) + (emotions.trust || 0) + (emotions.satisfaction || 0)) / 3;
  $('emo-balance').innerHTML = `Distress ${pct(distress)} | Constructive ${pct(constr)}`;
}

function filterFeed(flt, btn) {
  FEED_FILTER = flt;
  if (btn) btn.parentElement.querySelectorAll('.seg-btn').forEach(b => b.classList.toggle('active', b === btn));
  renderFeedCards();
}

function renderFeedCards() {
  if (!CUR_CAMPUS) return;
  let posts = CUR_CAMPUS.posts || [];
  if (FEED_FILTER === 'flagged') posts = posts.filter(p => p.flagged);
  if (FEED_FILTER === 'safe') posts = posts.filter(p => p.keyword_safe || !p.flagged);

  $('feed-cards').innerHTML = posts.length
    ? posts.map((p, idx) => {
        const cls = p.flagged ? 'flagged' : (p.keyword_safe ? 'safe' : '');
        const badge = p.flagged
          ? `<span class="chip High">Signal ${pct(p.p)}</span>`
          : (p.keyword_safe ? `<span class="chip Low">Keyword Safe ${pct(p.p)}</span>` : `<span class="chip neutral">Score ${pct(p.p)}</span>`);
        return `<div class="post-card ${cls}">
          <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px" class="mut">
            <span class="mono">${esc(p.time)}</span>${badge}
          </div>
          <div>${esc(p.text)}</div>
          <div style="display:flex;justify-content:space-between;align-items:center">
            <span class="mono small mut">${(p.topics || []).map(esc).join(' · ') || 'General'}</span>
            <button class="seg-btn" style="padding:1px 6px;font-size:10.5px" onclick="inspectFeedPost(${idx})">Explain</button>
          </div>
        </div>`;
      }).join('')
    : '<div class="mut small" style="padding:6px">No posts match this filter in the 72h window.</div>';
}

function inspectFeedPost(idx) {
  if (!CUR_CAMPUS) return;
  let posts = CUR_CAMPUS.posts || [];
  if (FEED_FILTER === 'flagged') posts = posts.filter(p => p.flagged);
  if (FEED_FILTER === 'safe') posts = posts.filter(p => p.keyword_safe || !p.flagged);
  if (posts[idx]) inspectTextInNlp(posts[idx].text);
}

function escalateToCollab() {
  if (!CUR_CAMPUS) return;
  const br = CUR_CAMPUS.brief || {};
  openCollabModal();
  $('m-campus').value = CUR_CAMPUS.campus;
  const tSel = $('m-topic');
  if ([...tSel.options].some(o => o.value === br.top_topic)) tSel.value = br.top_topic;
  $('m-prio').value = CUR_CAMPUS.band;
  $('m-title').value = `${CUR_CAMPUS.campus}: Early engagement on ${br.top_topic || 'emerging concerns'} (${CUR_CAMPUS.date})`;
  $('m-note').value = CUR_CAMPUS.action;
}

/* 5. Thread Simulator & NLP Context Sandbox */
let SCL = [], SIM = null, simTimer = null, simI = 0, simHistory = [];

async function simInit() {
  const l = await (await fetch('/api/scenarios')).json();
  SCL = l.scenarios;
  $('sim-scen').innerHTML = SCL.map(x => `<option value="${esc(x.id)}">${esc(x.title)}</option>`).join('');
  $('sim-campus').innerHTML = l.campuses.map(x => `<option value="${esc(x.id)}">${esc(x.id)} — ${esc(x.full)}</option>`).join('');
  $('sim-campus').value = SEL || 'UNISA';
  $('sim-scen').onchange = simReset;
  $('sim-campus').onchange = simReset;
  await simReset();
}

async function simReset() {
  simPause();
  simI = 0;
  simHistory = [0];
  $('sim-thread').innerHTML = `<div class="mut small" style="padding:12px;text-align:center">Click <b>Play Thread</b> or <b>Step +1</b> to evaluate incoming posts and replies through the trained SVM classifier.</div>`;
  $('sim-alert').style.display = 'none';
  SIM = await (await fetch(`/api/scenario/${$('sim-scen').value}?campus=${$('sim-campus').value}`)).json();
  const found = SCL.find(x => x.id === SIM.id) || {};
  $('sim-blurb').textContent = `${found.blurb || ''} [Institution: ${SIM.campus}]`;
  updateSimMeter({ risk: 0, band: 'Low', alert: 'Normal', action: 'Ready to evaluate thread.' }, 0, 0, 0);
  drawSimSpark();
}

function simPause() {
  if (simTimer) { clearTimeout(simTimer); simTimer = null; }
}

function simPlay() {
  if (!SIM || simTimer) return;
  if (simI >= SIM.events.length) { simReset().then(simPlay); return; }
  if (simI === 0) $('sim-thread').innerHTML = '';
  simTick();
}

function simStep() {
  simPause();
  if (!SIM) return;
  if (simI >= SIM.events.length) { simReset(); return; }
  if (simI === 0) $('sim-thread').innerHTML = '';
  appendSimEvent(SIM.events[simI]);
  simI++;
}

function simTick() {
  if (simI >= SIM.events.length) { simTimer = null; return; }
  appendSimEvent(SIM.events[simI]);
  simI++;
  simTimer = setTimeout(() => { simTimer = null; simTick(); }, 1900 / parseFloat($('sim-speed').value));
}

function appendSimEvent(e) {
  const th = $('sim-thread');
  const el = document.createElement('div');
  el.className = `tw ${e.parent ? 'reply' : ''} ${e.flagged ? 'flag' : ''}`;
  el.dataset.id = e.id;
  el.dataset.root = e.parent || e.id;

  const roleLabels = { univ: 'Official', src: 'SRC', student: 'Student', news: 'News' };
  const sigBadge = e.flagged
    ? `<span class="chip Critical">Escalation Signal · ${pct(e.p)}</span>`
    : (e.keyword_hit
      ? `<span class="chip Low">Keyword Present · Benign Context (${pct(e.p)})</span>`
      : `<span class="chip neutral">SVM ${pct(e.p)}</span>`);

  el.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px;margin-bottom:4px">
      <span><b>${esc(e.author)}</b> <span class="mut">· ${e.parent ? 'reply' : 'post'}</span></span>
      <span class="role-badge role-${esc(e.role)}">${roleLabels[e.role] || e.role}</span>
    </div>
    <div style="margin-bottom:5px">${esc(e.text)}</div>
    <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center">
      ${sigBadge}
      ${(e.topics || []).filter(t => t !== 'Other').slice(0, 2).map(t => `<span class="chip neutral">${esc(t)}</span>`).join('')}
    </div>`;

  if (e.parent) {
    const sibs = [...th.querySelectorAll(`[data-root="${e.parent}"]`)];
    const last = sibs[sibs.length - 1];
    if (last) last.after(el); else th.prepend(el);
    el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  } else {
    th.prepend(el);
    th.scrollTop = 0;
  }

  simHistory.push(e.risk);
  const shown = SIM.events.slice(0, simI + 1);
  const fl = shown.filter(x => x.flagged).length;
  const kwSaved = shown.filter(x => x.keyword_hit && !x.flagged).length;
  updateSimMeter(e, shown.length, fl, kwSaved);
  drawSimSpark();

  const bar = $('sim-alert');
  if (e.flagged) {
    bar.style.display = 'block';
    bar.style.borderLeftColor = 'var(--crit)';
    bar.textContent = `ALERT [${SIM.campus} · ${e.alert.toUpperCase()}]: ${e.action}`;
  } else if ((e.role === 'univ' || e.role === 'src') && simHistory.length > 2 && e.risk < simHistory[simHistory.length - 2]) {
    bar.style.display = 'block';
    bar.style.borderLeftColor = 'var(--low)';
    bar.textContent = `DE-ESCALATION [${SIM.campus}]: Joint SRC-Management communication lowering thread risk (${Math.round(e.risk)}/100).`;
  }
}

function updateSimMeter(e, n, fl, kw) {
  $('sim-risk').textContent = Math.round(e.risk);
  $('sim-band').textContent = e.band;
  $('sim-band').className = 'chip ' + e.band;
  $('sim-status').textContent = e.alert;
  $('sim-needle').style.left = Math.min(98, Math.max(0, e.risk)) + '%';
  $('sim-c1').textContent = n;
  $('sim-c2').textContent = fl;
  $('sim-c3').textContent = kw;
  $('sim-action').textContent = e.action || '';
}

function drawSimSpark() {
  const W = 320, H = 72, P = 8;
  const pts = simHistory.map((v, i) => {
    const x = P + (i / Math.max(12, simHistory.length - 1)) * (W - 2 * P);
    const y = P + (1 - v / 100) * (H - 2 * P);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const y50 = P + 0.5 * (H - 2 * P);
  $('sim-spark').innerHTML = `
    <line x1="${P}" x2="${W - P}" y1="${y50}" y2="${y50}" stroke="#f59e0b" stroke-dasharray="3,3" stroke-width="0.9"/>
    <polyline points="${pts}" fill="none" stroke="#06b6d4" stroke-width="2.2"/>`;
}

const NLP_SAMPLES = [
  "Shutdown UCT tomorrow. Nobody enters the gates until fees fall. #FeesMustFall",
  "Wi-Fi shutdown at UCT tonight for maintenance, ICT apologises for the inconvenience",
  "Peaceful sanctioned march at Wits approved by management, safety marshals in place",
  "Study group will occupy the library 3rd floor tonight at UNISA, bring snacks",
  "NSFAS allowances at UKZN still not sorted. Three weeks now and students are anxious!",
  "Class boycott from Monday at Rhodes until residence allocation is fixed. Spread the word"
];

function runSample(i) {
  $('nlp-input').value = NLP_SAMPLES[i];
  analyzePost();
}

async function analyzePost() {
  const text = $('nlp-input').value.trim();
  if (!text) return;
  const res = await fetch('/api/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text })
  });
  const r = await res.json();
  if (r.error) return;

  $('nlp-meta-chips').innerHTML = `
    <span class="chip neutral">Institution: ${esc(r.campus)}</span>
    ${(r.topics || []).map(t => `<span class="chip neutral">Topic: ${esc(t)}</span>`).join('')}
    <div class="small mut mono" style="width:100%;margin-top:2px">Normalised tokens: "${esc(r.clean)}"</div>`;

  const mlCol = r.flagged ? 'var(--crit)' : 'var(--low)';
  const kwVerdict = r.keyword_hit
    ? (r.flagged ? '<span class="chip High">Keyword Triggered</span>' : '<span class="chip Critical">FALSE ALARM (Keyword Hit)</span>')
    : '<span class="chip Low">No Keyword Hit</span>';

  const topEmo = Object.entries(r.emotions || {}).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 3);

  $('nlp-output').innerHTML = `
    <div class="grid g-2" style="margin-bottom:8px">
      <div class="sub-tile" style="border-left:3px solid ${mlCol}">
        <div class="section-kicker">Calibrated Linear SVM</div>
        <div style="display:flex;align-items:baseline;gap:8px;margin:3px 0">
          <span class="num" style="font-size:25px;font-weight:700;color:${mlCol}">${pct(r.p)}</span>
          <span class="mut small mono">τ = ${pct(r.threshold)}</span>
        </div>
        <div style="font-weight:700;font-size:12px;color:${mlCol}">${esc(r.verdict)}</div>
      </div>

      <div class="sub-tile">
        <div class="section-kicker">Static Keyword Baseline</div>
        <div style="margin:7px 0">${kwVerdict}</div>
        <div class="small mut">${r.keyword_hit && !r.flagged ? 'Fires blindly on word match without reading benign context.' : 'Matches 13 static escalation phrases only.'}</div>
      </div>
    </div>

    <div class="sub-tile">
      <div class="small" style="margin-bottom:5px"><b>Assessment:</b> ${esc(r.note)}</div>
      <div>
        ${r.up.map(u => `<span class="token-pill token-up">+ ${esc(u.term)} (${u.w.toFixed(2)})</span>`).join('')}
        ${r.down.map(d => `<span class="token-pill token-dn">− ${esc(d.term)} (${d.w.toFixed(2)})</span>`).join('')}
        ${(!r.up.length && !r.down.length) ? '<span class="mut small">Neutral token weights</span>' : ''}
      </div>
      ${topEmo.length ? `<div class="small mut mono" style="margin-top:5px">Affect: ${topEmo.map(([k, v]) => `${k} ${pct(v)}`).join(' | ')}</div>` : ''}
    </div>`;
}

/* 6. Protest Intelligence, Notebook Model Diagnostics & Dataset Readiness */
async function loadIntelligence() {
  if (INTEL) return;
  INTEL = await (await fetch('/api/intelligence')).json();

  // A. Interactive Threshold Lab (Held-out Test Set n=3,510)
  const diag = INTEL.diagnostics || {};
  if (diag.thresholds && diag.thresholds.length) {
    $('tau-slider').max = diag.thresholds.length - 1;
    resetTau();
  }

  // B. SASM Oct 2015 3-day surge chart
  const pk = INTEL.sasm_audit.peak_days;
  const maxPk = 150000;
  $('oct15-chart').innerHTML = pk.map(d => `
    <div class="bar-row" style="grid-template-columns:96px 1fr 78px;margin:8px 0">
      <span class="bar-label mono" style="font-weight:600">${esc(d.date)}</span>
      <div class="bar-track" style="height:12px">
        <div class="bar-fill" style="width:${(d.tweets / maxPk * 100).toFixed(1)}%;background:linear-gradient(90deg,#2563eb,#06b6d4,#f59e0b)"></div>
      </div>
      <span class="bar-val mono">${d.tweets.toLocaleString()}</span>
    </div>
    <div class="mut small" style="margin:-4px 0 6px 106px">${esc(d.label)}</div>
  `).join('');

  // C. Band Lift & Candidate Classifiers CV
  const br = INTEL.band_rates || {};
  $('band-lift-bars').innerHTML = ['Low', 'Medium', 'High', 'Critical'].map(b => {
    const rate = (br[b] && br[b].rate) || 0;
    return `<div class="bar-row" style="grid-template-columns:64px 1fr 46px">
      <span class="chip ${b}" style="justify-content:center">${b}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, rate * 400)}%;background:${COL[b]}"></div></div>
      <span class="bar-val mono">${(rate * 100).toFixed(1)}%</span>
    </div>`;
  }).join('');

  $('cv-cand-table').innerHTML = `<table class="data-table">
    <thead><tr><th>Candidate</th><th>PR-AUC</th><th>Prec.</th></tr></thead>
    <tbody>${(INTEL.benchmarks.candidates || []).map(c => `
      <tr>
        <td style="font-weight:${c.model.includes('Selected') ? '700' : '400'}">${esc(c.model.replace(' [Selected]', '*'))}</td>
        <td class="mono">${c.pr_auc.toFixed(3)}</td>
        <td class="mono">${pct(c.precision)}</td>
      </tr>`).join('')}
    </tbody></table>`;

  // D. Monthly Campaign Chart
  const campTags = ['ALL', ...INTEL.campaigns.map(c => c.tag)];
  $('camp-filter-chips').innerHTML = campTags.map(t =>
    `<button class="seg-btn ${t === 'ALL' ? 'active' : ''}" onclick="setIntelCamp('${t}',this)">${t === 'ALL' ? 'All Posts' : esc(t)}</button>`
  ).join('');
  drawMonthlyChart();

  // E. Topic Matrix & Formal Statistical Tests
  renderIntelTopics();
  $('stat-tests-table').innerHTML = `
    <thead><tr><th>Statistical Test</th><th>Statistic</th><th>Key Finding</th></tr></thead>
    <tbody>${(diag.stat_tests || []).map(st => `
      <tr>
        <td style="font-weight:600">${esc(st.test)}</td>
        <td class="mono small">${esc(st.stat)}</td>
        <td class="small mut">${esc(st.finding)}</td>
      </tr>`).join('')}
    </tbody>`;

  // F. Dataset Readiness Checklists (PDF 2: "Proceed with conditions")
  const rd = INTEL.readiness || {};
  const badgeFor = lv => lv === 'ok' ? 'Low' : (lv === 'warn' ? 'Medium' : 'Critical');
  if ($('rd-scad')) {
    $('rd-scad').innerHTML = (rd.scad || []).map(r => `
      <tr><td>${esc(r.item)}</td><td style="text-align:right"><span class="chip ${badgeFor(r.level)}">${esc(r.status)}</span></td></tr>`).join('');
    $('rd-sasm').innerHTML = (rd.sasm || []).map(r => `
      <tr><td>${esc(r.item)}</td><td style="text-align:right"><span class="chip ${badgeFor(r.level)}">${esc(r.status)}</span></td></tr>`).join('');
    $('rd-can').innerHTML = (rd.can_answer || []).map(x => `<li style="margin-bottom:4px">${esc(x)}</li>`).join('');
    $('rd-cannot').innerHTML = (rd.cannot_claim || []).map(x => `<li style="margin-bottom:4px">${esc(x)}</li>`).join('');
  }
}

function resetTau() {
  if (!INTEL || !INTEL.diagnostics.thresholds.length) return;
  const ths = INTEL.diagnostics.thresholds;
  let bestIdx = 0, bestDiff = 99;
  ths.forEach((t, i) => {
    const d = Math.abs(t.tau - INTEL.diagnostics.operating_tau);
    if (d < bestDiff) { bestDiff = d; bestIdx = i; }
  });
  $('tau-slider').value = bestIdx;
  updateTauExplorer();
}

function updateTauExplorer() {
  if (!INTEL || !INTEL.diagnostics.thresholds.length) return;
  const diag = INTEL.diagnostics;
  const idx = parseInt($('tau-slider').value, 10);
  const cur = diag.thresholds[idx] || diag.thresholds[0];
  $('tau-val').textContent = cur.tau.toFixed(3);

  // Draw PR Curve SVG with live operating dot
  const W = 320, H = 190, L = 36, R = 14, T = 14, B = 26;
  const X = rec => L + rec * (W - L - R);
  const Y = prec => T + (1 - prec) * (H - T - B);
  let s = '';
  [0.25, 0.5, 0.75, 1.0].forEach(v => {
    s += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)" stroke-width="0.6" stroke-dasharray="2,2"/>`;
    s += `<text x="${L - 5}" y="${Y(v) + 3}" font-size="8.5" fill="var(--mut)" text-anchor="end">${Math.round(v * 100)}%</text>`;
  });
  [0, 0.5, 1.0].forEach(v => {
    s += `<text x="${X(v)}" y="${H - 6}" font-size="8.5" fill="var(--mut)" text-anchor="middle">Recall ${Math.round(v * 100)}%</text>`;
  });
  const pts = diag.pr_curve.map(p => `${X(p.recall).toFixed(1)},${Y(p.precision).toFixed(1)}`).join(' ');
  s += `<polyline points="${pts}" fill="none" stroke="#06b6d4" stroke-width="2.2"/>`;
  s += `<circle cx="${X(cur.recall).toFixed(1)}" cy="${Y(cur.precision).toFixed(1)}" r="5" fill="#f59e0b" stroke="var(--panel)" stroke-width="1.5"/>`;
  $('pr-svg').innerHTML = s;

  $('tau-metrics').innerHTML = [
    ['Precision', cur.precision, 'var(--low)'],
    ['Recall', cur.recall, 'var(--accent-2)'],
    ['F2 Score (Recall-weighted)', cur.f2, 'var(--ink)'],
    ['Benign Keyword FP Rate', cur.hard_fp_rate, cur.hard_fp_rate > 0.05 ? 'var(--crit)' : 'var(--low)']
  ].map(([lbl, v, col]) => `
    <div class="bar-row" style="grid-template-columns:145px 1fr 46px;margin:7px 0">
      <span class="bar-label" style="font-size:11.5px">${lbl}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.max(1, v * 100)}%;background:${col}"></div></div>
      <span class="bar-val mono">${(v * 100).toFixed(1)}%</span>
    </div>`).join('') + `<div class="small mut mono" style="margin-top:8px">Alert load: ${cur.alerts_per_1k} per 1,000 posts</div>`;

  $('tau-cm').innerHTML = `
    <div class="grid g-2" style="gap:6px;text-align:center;margin-bottom:8px">
      <div class="card" style="padding:8px"><div class="section-kicker">True Pos (TP)</div><div class="mono" style="font-size:17px;font-weight:700;color:var(--low)">${cur.tp}</div></div>
      <div class="card" style="padding:8px"><div class="section-kicker">False Pos (FP)</div><div class="mono" style="font-size:17px;font-weight:700;color:var(--crit)">${cur.fp}</div></div>
      <div class="card" style="padding:8px"><div class="section-kicker">False Neg (FN)</div><div class="mono" style="font-size:17px;font-weight:700;color:var(--med)">${cur.fn}</div></div>
      <div class="card" style="padding:8px"><div class="section-kicker">True Neg (TN)</div><div class="mono" style="font-size:17px;font-weight:700">${cur.tn}</div></div>
    </div>
    <div class="small mut">Naive keyword baseline on benign keyword posts: <b>77.2% false alarms</b> vs. SVM <b>${(cur.hard_fp_rate * 100).toFixed(1)}%</b> at τ=${cur.tau.toFixed(2)}.</div>`;
}

function setIntelCamp(tag, btn) {
  INTEL_CAMP_FILTER = tag;
  document.querySelectorAll('#camp-filter-chips .seg-btn').forEach(b => b.classList.toggle('active', b === btn));
  drawMonthlyChart();
}

function drawMonthlyChart() {
  if (!INTEL) return;
  const ms = INTEL.monthly;
  const W = 900, H = 200, L = 42, R = 16, T = 12, B = 28;
  const vals = ms.map(m => INTEL_CAMP_FILTER === 'ALL' ? m.total : (m.campaigns[INTEL_CAMP_FILTER] || 0));
  const maxV = Math.max(10, ...vals);
  const bw = (W - L - R) / ms.length;

  let s = '';
  [0, 0.5, 1].forEach(f => {
    const yy = T + (1 - f) * (H - T - B);
    s += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" stroke="var(--line)" stroke-width="0.6" stroke-dasharray="2,2"/>`;
    s += `<text x="${L - 6}" y="${yy + 3.5}" font-size="9" fill="var(--mut)" text-anchor="end">${Math.round(maxV * f)}</text>`;
  });

  const isHashtag = INTEL_CAMP_FILTER !== 'ALL';
  ms.forEach((m, i) => {
    const v = vals[i];
    const bh = (v / maxV) * (H - T - B);
    const xx = L + i * bw + 3;
    const yy = H - B - bh;
    s += `<rect x="${xx.toFixed(1)}" y="${yy.toFixed(1)}" width="${Math.max(4, bw - 6).toFixed(1)}" height="${bh.toFixed(1)}" fill="${isHashtag ? '#f59e0b' : '#06b6d4'}" opacity="0.88">
      <title>${m.month}: ${v} posts (${m.flagged} escalation signals)</title>
    </rect>`;
    if (!isHashtag) {
      const fh = (m.flagged / maxV) * (H - T - B);
      s += `<rect x="${xx.toFixed(1)}" y="${(H - B - fh).toFixed(1)}" width="${Math.max(4, bw - 6).toFixed(1)}" height="${fh.toFixed(1)}" fill="#f59e0b"/>`;
    }
    if (i % 2 === 0) {
      s += `<text x="${(xx + (bw - 6) / 2).toFixed(1)}" y="${H - 8}" font-size="9" fill="var(--mut)" text-anchor="middle">${m.month}</text>`;
    }
  });
  $('monthly-svg').innerHTML = s;
}

function renderIntelTopics() {
  if (!INTEL) return;
  const key = $('topic-sort').value;
  const rows = [...INTEL.topics].sort((a, b) => b[key] - a[key]);
  const maxCnt = Math.max(1, ...rows.map(r => r.count));
  $('intel-topic-matrix').innerHTML = rows.map((r, idx) => `
    <div class="bar-row" style="grid-template-columns:132px 1fr 142px;margin:6px 0">
      <span class="bar-label"><b>${esc(r.topic)}</b></span>
      <div class="bar-track"><div class="bar-fill" style="width:${(r.count / maxCnt * 100).toFixed(1)}%;background:${TOPIC_PALETTE[idx % TOPIC_PALETTE.length]}"></div></div>
      <span class="bar-val mono" style="font-size:10.5px">${r.count} | Esc ${pct(r.esc_share)}</span>
    </div>`).join('');
}

/* 7. Stakeholder Collaboration Board */
async function loadCollab() {
  const res = await (await fetch('/api/collaboration')).json();
  COLLAB_ITEMS = res.items || [];
  renderCollabBoard();
}

function filterCollab(role, btn) {
  COLLAB_FILTER = role;
  if (btn) btn.parentElement.querySelectorAll('.seg-btn').forEach(b => b.classList.toggle('active', b === btn));
  renderCollabBoard();
}

function renderCollabBoard() {
  $('nav-collab').textContent = COLLAB_ITEMS.filter(i => i.stage !== 'resolved').length;
  const cols = [
    { id: 'signal', title: '01 · Emerging Signal' },
    { id: 'review', title: '02 · SRC–Affairs Review' },
    { id: 'dialogue', title: '03 · Active Dialogue' },
    { id: 'done_grp', title: '04 · Action & Resolved', match: ['action', 'resolved'] }
  ];

  const filtered = COLLAB_ITEMS.filter(it => {
    if (COLLAB_FILTER === 'ALL') return true;
    const blob = (it.lead + ' ' + (it.stakeholder || '') + ' ' + it.notes.map(n => n.role).join(' ')).toLowerCase();
    return blob.includes(COLLAB_FILTER.toLowerCase());
  });

  $('collab-board').innerHTML = cols.map(col => {
    const items = filtered.filter(it => col.match ? col.match.includes(it.stage) : it.stage === col.id);
    return `<div class="k-col">
      <div class="k-head"><span>${col.title}</span><span class="count-tag">${items.length}</span></div>
      ${items.map(it => {
        const lastNote = it.notes[it.notes.length - 1];
        const canAdv = it.stage !== 'resolved';
        return `<div class="k-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px">
            <span class="chip neutral">${esc(it.campus)} · ${esc(it.topic)}</span>
            <span class="chip ${it.priority}">${it.priority}</span>
          </div>
          <div style="font-weight:700;font-size:12.5px">${esc(it.title)}</div>
          <div class="small mut">${esc(it.lead)} | ${esc(it.sla)}</div>
          ${lastNote ? `<div class="k-note"><b>${esc(lastNote.role)}:</b> ${esc(lastNote.text)}</div>` : ''}
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:2px">
            <span class="mut mono" style="font-size:10.5px">${it.stage === 'resolved' ? 'RESOLVED' : esc(it.updated)}</span>
            ${canAdv ? `<button class="btn btn-sm" onclick="advanceCollab('${it.id}')">Advance Stage</button>` : ''}
          </div>
        </div>`;
      }).join('') || '<div class="mut small" style="padding:10px;text-align:center">No items</div>'}
    </div>`;
  }).join('');
}

async function advanceCollab(id) {
  const res = await fetch('/api/collaboration', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode: 'advance', id })
  });
  const data = await res.json();
  if (data.items) { COLLAB_ITEMS = data.items; renderCollabBoard(); }
}

function openCollabModal() { $('collab-modal').classList.add('open'); }
function closeCollabModal() { $('collab-modal').classList.remove('open'); }

async function submitCollabItem() {
  const title = $('m-title').value.trim();
  if (!title) { $('m-title').focus(); return; }
  const res = await fetch('/api/collaboration', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      mode: 'create',
      campus: $('m-campus').value,
      role: $('m-role').value,
      topic: $('m-topic').value,
      priority: $('m-prio').value,
      title,
      note: $('m-note').value.trim() || 'Logged for collaborative SRC-Management dialogue.'
    })
  });
  const data = await res.json();
  if (data.items) {
    COLLAB_ITEMS = data.items;
    renderCollabBoard();
    closeCollabModal();
    $('m-title').value = '';
    $('m-note').value = '';
    switchTab('collab');
  }
}

/* 8. Student Rights & Support Hub */
const CHECKLIST = [
  { text: 'Section 17 Right Verified: Assembly is peaceful and unarmed.', done: true },
  { text: 'SRC & Institutional Notice: Route, timing and assembly point communicated.', done: true },
  { text: 'Unarmed Student Marshals: Peer marshals briefed on de-escalation.', done: true },
  { text: 'Executive Receiver Confirmed: Memorandum handover representative scheduled.', done: false },
  { text: 'Welfare Standby: Campus clinic, trauma counselling & legal aid contacts shared.', done: false },
  { text: 'Written Response Commitment: 24–48h feedback milestone agreed.', done: false }
];

function toggleCheck(i) {
  CHECKLIST[i].done = !CHECKLIST[i].done;
  renderChecklist();
}

function renderChecklist() {
  const doneCnt = CHECKLIST.filter(c => c.done).length;
  const p = Math.round((doneCnt / CHECKLIST.length) * 100);
  $('chk-pct').textContent = `${p}% Ready`;

  const R = 46, C = 2 * Math.PI * R, off = C * (1 - p / 100);
  $('chk-ring').innerHTML = `
    <circle cx="60" cy="60" r="${R}" fill="none" stroke="var(--well)" stroke-width="9"/>
    <circle cx="60" cy="60" r="${R}" fill="none" stroke="var(--low)" stroke-width="9"
      stroke-dasharray="${C.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}" transform="rotate(-90 60 60)"/>
    <text x="60" y="65" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="18" font-weight="700" fill="var(--ink)">${doneCnt}/${CHECKLIST.length}</text>`;

  $('chk-list').innerHTML = CHECKLIST.map((c, i) => `
    <div class="check-item ${c.done ? 'done' : ''}" onclick="toggleCheck(${i})">
      <div class="check-box">${c.done ? '✓' : ''}</div>
      <div class="small" style="font-weight:500">${esc(c.text)}</div>
    </div>`).join('');
}

const SUPPORT_CHANNELS = [
  { cat: 'fin', title: 'NSFAS & Financial Aid Triage', tag: 'Allowances & Appeals', desc: 'Priority resolution for delayed book/meal stipends and registration financial blocks.' },
  { cat: 'fin', title: 'Historical Debt Mediation Desk', tag: 'Payment Agreements', desc: 'Structured debt-clearance agreements preventing academic exclusion.' },
  { cat: 'well', title: '24/7 Student Trauma & Counselling', tag: 'Confidential Care', desc: 'Psychological debriefing and crisis support during periods of campus tension.' },
  { cat: 'gov', title: 'University Ombud & Legal Clinic', tag: 'Protected Rights', desc: 'Independent grievance mediation and guidance on lawful peaceful assembly.' },
  { cat: 'res', title: 'Emergency Transit Accommodation', tag: 'Housing Relief', desc: 'Temporary safe beds and evening transport while residence placements clear.' },
  { cat: 'res', title: 'Campus Food Security Programme', tag: 'Nutrition Relief', desc: 'Immediate meal vouchers while allowance batches process.' }
];

function filterSupport(cat, btn) {
  if (btn) btn.parentElement.querySelectorAll('.seg-btn').forEach(b => b.classList.toggle('active', b === btn));
  renderSupport(cat);
}

function renderSupport(cat) {
  const items = cat === 'all' ? SUPPORT_CHANNELS : SUPPORT_CHANNELS.filter(s => s.cat === cat);
  $('support-grid').innerHTML = items.map(s => `
    <div class="sub-tile">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
        <span class="section-kicker" style="margin:0">${esc(s.tag)}</span>
      </div>
      <div style="font-weight:700;margin-bottom:3px">${esc(s.title)}</div>
      <div class="small mut">${esc(s.desc)}</div>
    </div>`).join('');
}

/* ========================================================================= */
/* 9. AUTOMATED GUIDED DEMO WALKTHROUGH ENGINE (7 LIVE STEPS)                */
/* ========================================================================= */
let DEMO_ACTIVE = false;
let DEMO_STEP = 0;
let DEMO_PAUSED = false;
let DEMO_TIMER = null;

const DEMO_STEPS = [
  {
    title: 'National Early-Warning & Gauteng GIS Cluster',
    desc: 'Monitoring 11 SA universities during the Oct 2015 #FeesMustFall wave. Zooming GIS monitor into Gauteng (Wits 80.7 Critical, UJ, UNISA, UP) and surfacing active alerts.',
    duration: 6500,
    run: async () => {
      switchTab('analytics');
      await jumpWave('2015-10-29', 'Wits');
      const gpBtn = document.querySelectorAll('#card-map .seg-btn')[1];
      setMapZoom('gp', gpBtn);
      spotlightCard('card-map');
    }
  },
  {
    title: 'Glass-Box Formula, Operational Stressors & Reply Reception',
    desc: 'Inspecting transparent 0.40E + 0.25V + 0.20N + 0.15H weights, academic calendar stressors, and how official university statements are received in student replies.',
    duration: 6500,
    run: async () => {
      switchTab('analytics');
      spotlightCard('card-reception');
      $('card-factors').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  },
  {
    title: 'Live Conversation Stream & Escalation Simulator',
    desc: 'Streaming a registration bottleneck thread through the trained SVM: routine complaints and Wi-Fi shutdown notices stay benign, while blockade mobilisation raises an early dialogue alert.',
    duration: 7500,
    run: async () => {
      switchTab('lab');
      $('sim-scen').value = 'unisa_registration';
      $('sim-campus').value = 'UNISA';
      $('sim-speed').value = '2';
      await simReset();
      spotlightCard('sim-card');
      $('sim-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
      simPlay();
    }
  },
  {
    title: 'Context-Aware NLP vs. Static Keyword False Alarms',
    desc: 'Testing "Wi-Fi shutdown tonight for maintenance" (SVM suppresses false alarm at 7%) followed by an actual gate blockade call (flagged at 92% with word-level coefficients).',
    duration: 7000,
    run: async () => {
      simPause();
      switchTab('lab');
      spotlightCard('card-nlp');
      $('card-nlp').scrollIntoView({ behavior: 'smooth', block: 'center' });
      runSample(1);
      setTimeout(() => { if (DEMO_ACTIVE && DEMO_STEP === 3) runSample(0); }, 3200);
    }
  },
  {
    title: 'Notebook Model Diagnostics & Live Threshold Calibration',
    desc: 'Evaluating all 3,510 held-out test posts from CampusAccompany_AI.ipynb: sweeping decision threshold τ across the Precision–Recall curve and returning to calibrated τ = 0.198.',
    duration: 7000,
    run: async () => {
      switchTab('intel');
      await loadIntelligence();
      window.scrollTo({ top: 0, behavior: 'smooth' });
      spotlightCard('card-modellab');
      $('tau-slider').value = 18;
      updateTauExplorer();
      setTimeout(() => { if (DEMO_ACTIVE && DEMO_STEP === 4) resetTau(); }, 3000);
    }
  },
  {
    title: 'Multi-Stakeholder Coordination (Management, SRC, Affairs, Sasria, DHET)',
    desc: 'Coordinating early 24-hour constructive dialogue across all six DIRISA stakeholder groups instead of reactive or punitive intervention.',
    duration: 6000,
    run: async () => {
      switchTab('collab');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  },
  {
    title: 'Section 17 Student Rights & Honest Dataset Readiness ("Proceed with Conditions")',
    desc: 'Auditing SCAD & SASM capabilities transparently — zero student profiling (16 PII columns dropped), protecting peaceful protest, and documenting the Sasria loss-data gap.',
    duration: 7000,
    run: async () => {
      switchTab('ethics');
      window.scrollTo({ top: 0, behavior: 'smooth' });
      spotlightCard('card-readiness');
    }
  }
];

function spotlightCard(id) {
  document.querySelectorAll('.card.demo-focus').forEach(el => el.classList.remove('demo-focus'));
  if (id && $(id)) $(id).classList.add('demo-focus');
}

function startGuidedDemo() {
  DEMO_ACTIVE = true;
  DEMO_PAUSED = false;
  DEMO_STEP = 0;
  $('demo-dock').classList.add('open');
  $('demo-pause-btn').textContent = 'Pause';
  runDemoStep();
}

function stopGuidedDemo() {
  DEMO_ACTIVE = false;
  if (DEMO_TIMER) { clearTimeout(DEMO_TIMER); DEMO_TIMER = null; }
  simPause();
  spotlightCard(null);
  $('demo-dock').classList.remove('open');
  const saBtn = document.querySelectorAll('#card-map .seg-btn')[0];
  if (saBtn) setMapZoom('sa', saBtn);
}

function demoTogglePause() {
  if (!DEMO_ACTIVE) return;
  DEMO_PAUSED = !DEMO_PAUSED;
  $('demo-pause-btn').textContent = DEMO_PAUSED ? 'Resume' : 'Pause';
  if (DEMO_PAUSED) {
    if (DEMO_TIMER) { clearTimeout(DEMO_TIMER); DEMO_TIMER = null; }
    simPause();
  } else {
    scheduleNextDemoStep(3500);
  }
}

function demoNext() {
  if (!DEMO_ACTIVE) return;
  if (DEMO_TIMER) { clearTimeout(DEMO_TIMER); DEMO_TIMER = null; }
  if (DEMO_STEP >= DEMO_STEPS.length - 1) {
    stopGuidedDemo();
    switchTab('cmd');
    return;
  }
  DEMO_STEP++;
  runDemoStep();
}

function demoPrev() {
  if (!DEMO_ACTIVE) return;
  if (DEMO_TIMER) { clearTimeout(DEMO_TIMER); DEMO_TIMER = null; }
  DEMO_STEP = Math.max(0, DEMO_STEP - 1);
  runDemoStep();
}

function demoJump(i) {
  if (!DEMO_ACTIVE) return;
  if (DEMO_TIMER) { clearTimeout(DEMO_TIMER); DEMO_TIMER = null; }
  DEMO_STEP = i;
  runDemoStep();
}

function scheduleNextDemoStep(ms) {
  if (DEMO_TIMER) clearTimeout(DEMO_TIMER);
  if (DEMO_PAUSED || !DEMO_ACTIVE) return;
  DEMO_TIMER = setTimeout(() => {
    if (!DEMO_ACTIVE || DEMO_PAUSED) return;
    if (DEMO_STEP < DEMO_STEPS.length - 1) {
      DEMO_STEP++;
      runDemoStep();
    } else {
      stopGuidedDemo();
      switchTab('cmd');
    }
  }, ms);
}

async function runDemoStep() {
  if (!DEMO_ACTIVE) return;
  const st = DEMO_STEPS[DEMO_STEP];
  $('demo-step-tag').textContent = `STEP ${DEMO_STEP + 1} / ${DEMO_STEPS.length}`;
  $('demo-title').textContent = st.title;
  $('demo-desc').textContent = st.desc;
  $('demo-prog').innerHTML = DEMO_STEPS.map((_, i) =>
    `<div class="demo-seg ${i < DEMO_STEP ? 'done' : (i === DEMO_STEP ? 'cur' : '')}" onclick="demoJump(${i})"></div>`
  ).join('');

  await st.run();
  scheduleNextDemoStep(st.duration);
}

init();

/* Navbar Technical Dropdown Controls */
function toggleTechMenu(e) {
  e.stopPropagation();
  const m = $('nav-more');
  if (!m) return;
  const open = m.classList.toggle('open');
  $('nav-tech-btn').setAttribute('aria-expanded', String(open));
}
function closeTechMenu() {
  const m = $('nav-more');
  if (m) {
    m.classList.remove('open');
    const btn = $('nav-tech-btn');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
}
document.addEventListener('click', closeTechMenu);
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeTechMenu(); });
