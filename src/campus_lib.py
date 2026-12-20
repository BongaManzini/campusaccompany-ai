"""
campus_lib.py  -  shared code for the CampusAccompany AI notebook and web app.

Design rules (ethics-by-design)
  * models only see TWEET-LEVEL text + engagement. No user ids, handles, followers.
  * outputs are AGGREGATED to campus-day; individual accounts are never scored.
  * the risk score is a transparent weighted sum (see risk_score) - no black box.
"""
import re, math, difflib, json
from collections import Counter
import numpy as np
import pandas as pd

# --------------------------------------------------------------------------
# 1. Reference tables
# --------------------------------------------------------------------------
CAMPUSES = {
    "UCT":         dict(full="University of Cape Town",           lat=-33.958, lon=18.461, mult=1.3, aliases=["uct", "university of cape town", "upper campus"]),
    "Wits":        dict(full="University of the Witwatersrand",   lat=-26.192, lon=28.030, mult=1.4, aliases=["wits", "witwatersrand"]),
    "UP":          dict(full="University of Pretoria",            lat=-25.753, lon=28.229, mult=0.7, aliases=["tuks", "university of pretoria"]),
    "UKZN":        dict(full="University of KwaZulu-Natal",       lat=-29.867, lon=30.981, mult=1.2, aliases=["ukzn", "howard college"]),
    "Stellenbosch":dict(full="Stellenbosch University",           lat=-33.932, lon=18.866, mult=1.0, aliases=["stellenbosch", "maties"]),
    "Rhodes":      dict(full="Rhodes University",                 lat=-33.311, lon=26.521, mult=1.1, aliases=["rhodes", "grahamstown"]),
    "UJ":          dict(full="University of Johannesburg",        lat=-26.181, lon=27.999, mult=0.9, aliases=["uj", "university of johannesburg"]),
    "UWC":         dict(full="University of the Western Cape",    lat=-33.933, lon=18.629, mult=0.9, aliases=["uwc", "western cape university"]),
    "CPUT":        dict(full="Cape Peninsula Univ. of Technology",lat=-33.931, lon=18.640, mult=0.8, aliases=["cput", "cape peninsula"]),
    "UNISA":       dict(full="University of South Africa",        lat=-25.769, lon=28.200, mult=0.9, aliases=["unisa", "university of south africa"]),
    "UFS":         dict(full="University of the Free State",      lat=-29.113, lon=26.186, mult=0.6, aliases=["ufs", "free state university", "bloemfontein"]),
}

TOPICS = {
    "NSFAS / funding":    ["nsfas", "bursary", "allowance", "funding", "financial aid", "stipend"],
    "Registration":       ["registration", "register", "registering", "queue", "queues", "admissions"],
    "Residence":          ["residence", "res ", "accommodation", "housing", "hostel", "res allocation"],
    "Historical debt":    ["historical debt", "debt", "owing", "blocked", "financial exclusion", "excluded", "outstanding fees"],
    "Fees":               ["fee", "fees", "tuition", "increase", "fee increase", "free education"],
    "Outsourcing":        ["outsourcing", "outsourced", "insourcing", "workers", "cleaners"],
    "Decolonisation":     ["decolonise", "decolonisation", "curriculum", "statue", "language policy", "afrikaans", "transformation"],
    "Safety & security":  ["security", "police", "rubber bullets", "safety", "stun", "private security", "arrest", "pepper spray"],
    "Wi-Fi / ICT":        ["wifi", "internet", "portal", "network", "data"],
    "Food":               ["food", "dining", "meal", "cafeteria", "hungry"],
    "Exams":              ["exam", "exams", "test", "timetable", "supplementary", "deferred"],
}

# naive escalation lexicon (used as the BASELINE the ML model has to beat)
ESC_TERMS = ["shutdown", "shut down", "shutting down", "boycott", "block the gate", "block the gates",
             "occupy", "march tomorrow", "no registration", "enough is enough", "barricade", "disrupt", "lock down"]

EMOTIONS = {
    "anger":        ["angry", "furious", "disgusted", "outrage", "outraged", "fed up", "sick of", "betrayed", "shame", "unacceptable", "lies"],
    "frustration":  ["frustrated", "still waiting", "again", "waited", "nothing", "no response", "ignored", "useless", "tired", "delay", "delayed", "hours", "weeks", "stuck"],
    "fear":         ["scared", "afraid", "unsafe", "fear", "worried", "anxious", "terrified", "violence", "tear gas", "rubber bullets"],
    "hope":         ["hope", "hopeful", "optimistic", "progress", "agreement", "breakthrough", "looking forward"],
    "trust":        ["thank", "thanks", "grateful", "appreciate", "trust", "engaged", "listening", "dialogue", "committed"],
    "satisfaction": ["resolved", "sorted", "happy", "great news", "pleased", "relieved", "approved", "extended"],
    "urgency":      ["now", "today", "tonight", "tomorrow", "immediately", "urgent", "asap", "dawn", "deadline", "monday"],
}

SLANG = {"pls": "please", "plz": "please", "2morrow": "tomorrow", "tomoro": "tomorrow", "tmrw": "tomorrow",
         "gatez": "gates", "u": "you", "ur": "your", "b4": "before", "abt": "about", "ppl": "people",
         "wid": "with", "thru": "through", "regstration": "registration", "registeration": "registration"}

DOMAIN_TERMS = {w for ws in TOPICS.values() for w in ws if " " not in w} | {w for w in ESC_TERMS if " " not in w} \
    | {"registration", "residence", "management", "students", "university", "tomorrow", "boycott", "shutdown", "occupy",
       "gates", "protest", "campus", "library", "admin", "council", "meeting", "statement"}

CAMPAIGNS = ["#FeesMustFall", "#RhodesMustFall", "#OpenStellenbosch", "#AfrikaansMustFall", "#EndOutsourcing", "#NationalShutDown"]

# --------------------------------------------------------------------------
# 2. Text cleaning primitives
# --------------------------------------------------------------------------
URL_RE = re.compile(r"https?://\S+|www\.\S+")
MENTION_RE = re.compile(r"@\w+")
RT_RE = re.compile(r"^\s*rt\s+@\w+:?\s*", re.I)
HASH_RE = re.compile(r"#(\w+)")

def normalise_text(s):
    """lower-case, strip URLs / RT prefix / @handles (privacy), keep hashtag words, squeeze spaces."""
    if not isinstance(s, str):
        return ""
    s = s.lower()
    s = RT_RE.sub("", s)
    s = URL_RE.sub(" ", s)
    s = MENTION_RE.sub(" ", s)                 # privacy: drop handles entirely
    s = HASH_RE.sub(r" \1 ", s)
    s = s.replace("wi-fi", "wifi")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    toks = [SLANG.get(t, t) for t in s.split()]
    return " ".join(toks)

def osa_distance(a, b, limit=3):
    """Optimal-string-alignment (Damerau-Levenshtein) edit distance; a swap of two neighbours costs 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]

def _max_edits(word):
    return 1 if len(word) <= 7 else 2          # short words: 1 edit; long words: up to 2

def build_vocab(clean_texts, min_count=15, dom_ratio=10):
    """Vocabulary of 'correctly spelled' tokens = frequent tokens that are not an edit-neighbour of a MUCH more frequent token."""
    cnt = Counter(t for s in clean_texts for t in s.split())
    cand = {w for w, c in cnt.items() if c >= min_count and len(w) >= 3 and w.isalpha()}
    keep = set()
    for w in cand:
        dominated = len(w) >= 4 and w not in DOMAIN_TERMS and any(
            v != w and cnt[v] >= dom_ratio * cnt[w] and v[0] == w[0] and osa_distance(w, v, 2) <= _max_edits(w) for v in cand)
        if not dominated:
            keep.add(w)
    return keep | DOMAIN_TERMS, cnt

class SpellFixer:
    """Corpus-driven spelling corrector: a non-vocabulary token is replaced by the nearest vocabulary word
    within 1 edit (<=7 letters) or 2 edits (longer); ties go to the more frequent word."""
    def __init__(self, vocab, counts=None, min_len=4):
        self.vocab, self.min_len, self.counts = set(vocab), min_len, counts or {}
        self.by_first = {}
        for w in self.vocab:
            self.by_first.setdefault(w[0], []).append(w)
        self.cache = {}
    def fix_token(self, t):
        if t in self.vocab or len(t) < self.min_len or not t.isalpha():
            return t
        if t in self.cache:
            return self.cache[t]
        best, key = t, None
        for w in self.by_first.get(t[0], []):
            d = osa_distance(t, w, 2)
            if d <= _max_edits(t):
                k = (d, -self.counts.get(w, 0))
                if key is None or k < key:
                    best, key = w, k
        self.cache[t] = best
        return best
    def fix(self, s):
        return " ".join(self.fix_token(t) for t in s.split())

def prepare_text(raw, fixer=None):
    s = normalise_text(raw)
    return fixer.fix(s) if fixer is not None else s

# --------------------------------------------------------------------------
# 3. Lexicon helpers: baseline flag, weak label, topics, emotions, campus
# --------------------------------------------------------------------------
def lexicon_flag(clean):
    """NAIVE baseline: any escalation keyword => flag. Ignores context."""
    return int(any(t in clean for t in ESC_TERMS))

_ACTION = re.compile(r"\b(tomorrow|tonight|until|we will|we are|everyone|nobody|no one|monday|dawn|from today|at \d|meet at|be there)\b")
_BENIGN = re.compile(r"\b(maintenance|ict|timetable|portal|hot water|study|snacks|library lawns? picnic|loadshedding|laptop|apolog|approved|marshals|sanctioned|permission|exam)\b")
def weak_label(clean):
    """Context-aware weak label used ONLY when real, un-annotated tweets are loaded (needs human validation)."""
    return int(lexicon_flag(clean) and _ACTION.search(clean) is not None and _BENIGN.search(clean) is None)

def detect_campus(raw, user_location=None):
    s = (raw or "").lower()
    for c, d in CAMPUSES.items():
        for a in d["aliases"]:
            if re.search(r"\b" + re.escape(a) + r"\b", s):
                return c
    ul = (user_location or "").lower() if isinstance(user_location, str) else ""
    for c, d in CAMPUSES.items():
        for a in d["aliases"]:
            if re.search(r"\b" + re.escape(a) + r"\b", ul):
                return c
    return "Unknown"

def detect_topics(clean):
    padded = f" {clean} "
    hits = [t for t, ws in TOPICS.items() if any(f" {w.strip()} " in padded or (w.endswith(" ") and w in padded) for w in ws)]
    return hits or ["Other"]

def emotion_scores(clean):
    padded = f" {clean} "
    out = {}
    for e, ws in EMOTIONS.items():
        hits = sum(1 for w in ws if f" {w} " in padded)
        out[e] = round(1 - math.exp(-0.9 * hits), 3)
    return out

def negativity(em):
    return max(em["anger"], em["frustration"], em["fear"])

# --------------------------------------------------------------------------
# 4. Model feature frame (tweet-level only)
# --------------------------------------------------------------------------
NUM_COLS = ["log_rt", "log_fav", "log_resp", "is_rt", "n_hashtags", "has_media", "n_exclaim"]
TEXT_COL = "clean_text"

def model_frame(df):
    """Build the exact frame the sklearn pipeline expects from a cleaned dataframe."""
    out = pd.DataFrame(index=df.index)
    out[TEXT_COL] = df["clean_text"].fillna("")
    out["log_rt"] = np.log1p(df["Retweets"].fillna(0).clip(lower=0))
    out["log_fav"] = np.log1p(df["Favorites"].fillna(0).clip(lower=0))
    out["log_resp"] = np.log1p(df["Responses"].fillna(0).clip(lower=0))
    out["is_rt"] = df["is_rt"].astype(int)
    out["n_hashtags"] = df["n_hashtags"]
    out["has_media"] = df["has_media"].astype(int)
    out["n_exclaim"] = df["n_exclaim"]
    return out

def single_text_frame(raw, fixer=None):
    clean = prepare_text(raw, fixer)
    row = dict(clean_text=clean, log_rt=0.0, log_fav=0.0, log_resp=0.0, is_rt=int(bool(RT_RE.match(raw or ""))),
               n_hashtags=len(HASH_RE.findall(raw or "")), has_media=0, n_exclaim=(raw or "").count("!"))
    return pd.DataFrame([row]), clean

# --------------------------------------------------------------------------
# 5. Campus-day aggregation and the Campus Protest Risk Score
# --------------------------------------------------------------------------
RISK_WEIGHTS = dict(E=0.40, V=0.25, N=0.20, H=0.15)   # expert-set, transparent
BANDS = [(0, 25, "Low"), (25, 50, "Medium"), (50, 75, "High"), (75, 101, "Critical")]
ALERTS = {"Low": "Normal", "Medium": "Rising concern", "High": "Escalating", "Critical": "Immediate engagement recommended"}

def band(score):
    for lo, hi, name in BANDS:
        if lo <= score < hi:
            return name
    return "Critical"

def campus_day_table(tw, thr, global_rate):
    """tw: scored tweets with date, campus, p_esc, neg. Returns campus-day frame with rolling features."""
    tw = tw[tw["campus"] != "Unknown"].copy()
    tw["is_esc"] = (tw["p_esc"] >= thr).astype(int)
    g = tw.groupby(["campus", "date"]).agg(n=("p_esc", "size"), n_esc=("is_esc", "sum"), neg_sum=("neg", "sum")).reset_index()
    days = pd.date_range(tw["date"].min(), tw["date"].max(), freq="D")
    idx = pd.MultiIndex.from_product([list(CAMPUSES), days], names=["campus", "date"])
    g = g.set_index(["campus", "date"]).reindex(idx, fill_value=0).reset_index()
    out = []
    for c, d in g.groupby("campus"):
        d = d.sort_values("date").copy()
        d["n3"] = d["n"].rolling(3, min_periods=1).sum()
        d["esc3"] = d["n_esc"].rolling(3, min_periods=1).sum()
        d["neg3"] = d["neg_sum"].rolling(3, min_periods=1).sum()
        base_mean = d["n"].shift(3).rolling(28, min_periods=7).mean()
        base_sd = d["n"].shift(3).rolling(28, min_periods=7).std()
        d["vol_z"] = ((d["n3"] / 3 - base_mean) / (base_sd + 1)).fillna(0)
        d["esc_rate3"] = (d["esc3"] + 3 * global_rate) / (d["n3"] + 3)
        d["neg_rate3"] = (d["neg3"] + 3 * 0.15) / (d["n3"] + 3)
        d["hist30"] = d["n_esc"].rolling(30, min_periods=1).sum()
        out.append(d)
    return pd.concat(out, ignore_index=True)

def fit_risk_scaler(cd):
    if "n3" in cd.columns and len(cd) > 0 and float((cd["n3"] == 0).mean()) > 0.25:
        active = cd[cd["n3"] > 0]
        empty = cd[cd["n3"] == 0]
        prior_esc = float(empty["esc_rate3"].median()) if len(empty) else 0.05
        prior_neg = float(empty["neg_rate3"].median()) if len(empty) else 0.15
        src = active if len(active) >= 20 else cd
        esc_hi = max(float(np.nanpercentile(src["esc_rate3"], 95)), prior_esc + 0.10)
        neg_hi = max(float(np.nanpercentile(src["neg_rate3"], 95)), prior_neg + 0.10)
        hist_lo = float(np.nanpercentile(cd["hist30"], 5))
        hist_hi = max(float(np.nanpercentile(cd["hist30"], 95)), 5.0)
        return dict(esc=(prior_esc, esc_hi), neg=(prior_neg, neg_hi), hist=(hist_lo, hist_hi), weights=RISK_WEIGHTS)
    q = lambda s: (float(np.nanpercentile(s, 5)), float(np.nanpercentile(s, 95)))
    return dict(esc=q(cd["esc_rate3"]), neg=q(cd["neg_rate3"]), hist=q(cd["hist30"]), weights=RISK_WEIGHTS)

def _mm(x, lo_hi):
    lo, hi = lo_hi
    return np.clip((x - lo) / (hi - lo + 1e-9), 0, 1)

def risk_components(cd, sc):
    comp = pd.DataFrame(index=cd.index)
    comp["E"] = _mm(cd["esc_rate3"], sc["esc"])
    comp["V"] = np.clip(cd["vol_z"] / 3.0, 0, 1)
    comp["N"] = _mm(cd["neg_rate3"], sc["neg"])
    comp["H"] = _mm(cd["hist30"], sc["hist"])
    return comp

def risk_score(cd, sc):
    comp = risk_components(cd, sc)
    w = sc["weights"]
    return 100 * (w["E"] * comp["E"] + w["V"] * comp["V"] + w["N"] * comp["N"] + w["H"] * comp["H"]), comp

def make_insight(campus, date, row, comp, topic_share, prev_neg=None):
    """Template-based narrative (swap for an LLM call in production; numbers stay deterministic)."""
    top = sorted(topic_share.items(), key=lambda kv: -kv[1])[:3]
    tops = ", ".join(f"{t} ({v:.0%})" for t, v in top) if top else "no dominant topic"
    lead = {"Low": "Conversation is within its normal range.",
            "Medium": "Concern is rising and warrants monitoring.",
            "High": "Several signals are elevated together; proactive engagement with student representatives is advisable.",
            "Critical": "Multiple strong signals coincide; immediate, dialogue-led engagement is recommended."}[row["band"]]
    drivers = sorted(comp.items(), key=lambda kv: -kv[1])
    names = {"E": "escalation language", "V": "conversation volume", "N": "negative emotion", "H": "recent protest history"}
    d1 = ", ".join(names[k] for k, v in drivers[:2] if v > 0.25) or "no single driver"
    return (f"Campus Insight - {campus}, {pd.Timestamp(date):%d %B %Y}. Risk score {row['risk']:.0f}/100 ({row['band']}). "
            f"Main topics in the last 72 hours: {tops}. Escalation language appears in {row['esc_rate3']:.0%} of recent campus posts "
            f"and volume is {row['vol_z']:+.1f} standard deviations from the 28-day norm. Main drivers: {d1}. {lead} "
            f"This is aggregated, public-conversation evidence to support dialogue, not a judgement about any individual; "
            f"a human should review before any action.")
