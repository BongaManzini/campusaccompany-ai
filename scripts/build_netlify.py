"""
Build self-contained Netlify production bundle (`dist/`) from CampusAccompany AI
artefacts, exporting bit-exact trained Calibrated Linear SVM + Logistic Surrogate
weights, SpellFixer vocabulary, and pre-indexed 2015-2016 campus datasets.
"""
import json, shutil, sys
from pathlib import Path
import joblib, numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))
import campus_lib as cl
import app as webapp

DIST = ROOT / "dist"
if DIST.exists():
    shutil.rmtree(DIST)
(DIST / "static").mkdir(parents=True)
(DIST / "data").mkdir(parents=True)

# 1. Copy static assets (CSS, JS, transparent PNG logos, favicon)
for p in (ROOT / "app" / "static").iterdir():
    if p.is_file():
        shutil.copy2(p, DIST / "static" / p.name)

# 2. Export bit-exact MODEL + EXPLAINER + VOCAB weights
m = webapp.MODEL
e = webapp.EXPLAINER
outer_cc = m.calibrated_classifiers_[0]
outer_cal = outer_cc.calibrators[0]
pipe = outer_cc.estimator.estimator
pre = pipe.named_steps["pre"]

tf_w = pre.named_transformers_["w"]
tf_c = pre.named_transformers_["c"]
scaler = pre.named_transformers_["num"]
inner_clf = pipe.named_steps["clf"]

def export_tfidf(tf):
    # Sort terms by index so idf array aligns with index 0..V-1
    inv = sorted(tf.vocabulary_.items(), key=lambda kv: kv[1])
    return dict(
        vocab={k: int(v) for k, v in inv},
        idf=[round(float(x), 7) for x in tf.idf_],
        ngram=list(tf.ngram_range),
        sublinear=bool(tf.sublinear_tf),
    )

folds = []
for icc in inner_clf.calibrated_classifiers_:
    svc = icc.estimator
    cal = icc.calibrators[0]
    folds.append(dict(
        coef=[round(float(x), 7) for x in svc.coef_[0]],
        intercept=round(float(svc.intercept_[0]), 7),
        a=round(float(cal.a_), 7),
        b=round(float(cal.b_), 7),
    ))

tf_e = e.named_steps["tf"]
lr_e = e.named_steps["lr"]
inv_e = sorted(tf_e.vocabulary_.items(), key=lambda kv: kv[1])

model_json = dict(
    threshold=round(float(webapp.THR), 7),
    risk_cal=webapp.RISK_CAL,
    spell_vocab=sorted(list(webapp.VOCAB)),
    slang=cl.SLANG,
    campuses={k: dict(full=v["full"], lat=v["lat"], lon=v["lon"], aliases=v["aliases"]) for k, v in cl.CAMPUSES.items()},
    topics=cl.TOPICS,
    esc_terms=cl.ESC_TERMS,
    emotions=cl.EMOTIONS,
    word_tfidf=export_tfidf(tf_w),
    char_tfidf=export_tfidf(tf_c),
    num_scaler=dict(
        mean=[round(float(x), 7) for x in scaler.mean_],
        scale=[round(float(x), 7) for x in scaler.scale_],
    ),
    inner_folds=folds,
    outer_cal=dict(a=round(float(outer_cal.a_), 7), b=round(float(outer_cal.b_), 7)),
    explainer=dict(
        vocab={k: int(v) for k, v in inv_e},
        idf=[round(float(x), 7) for x in tf_e.idf_],
        coef=[round(float(x), 7) for x in lr_e.coef_[0]],
        terms=[k for k, _ in inv_e],
    ),
)
with open(DIST / "data" / "model.json", "w") as f:
    json.dump(model_json, f, separators=(",", ":"))

# 3. Export /api/meta, /api/intelligence, /api/scenarios, /api/collaboration seeds
client = webapp.app.test_client()
for route, fname in [
    ("/api/meta", "meta.json"),
    ("/api/intelligence", "intelligence.json"),
    ("/api/scenarios", "scenarios_meta.json"),
    ("/api/collaboration", "collab_seed.json"),
]:
    data = client.get(route).get_json()
    with open(DIST / "data" / fname, "w") as f:
        json.dump(data, f, separators=(",", ":"))

with open(DIST / "data" / "raw_scenarios.json", "w") as f:
    json.dump(dict(scenarios=webapp.SCENARIOS, live_pool=webapp.LIVE_POOL, actions=webapp.ACTIONS, alerts_map=cl.ALERTS, names=webapp.NAMES), f, separators=(",", ":"))

# 4. Export compact corpus (campus_days + events + feed + official statements)
dates = webapp.DATES
date_idx = {d: i for i, d in enumerate(dates)}

cd_by_campus = {}
for c, grp in webapp.CD.sort_values("date").groupby("campus"):
    rows = []
    for _, r in grp.iterrows():
        d_str = r["date"].strftime("%Y-%m-%d")
        rows.append([
            date_idx[d_str],
            round(float(r["risk"]), 2),
            r["band"],
            int(r["n3"]),
            round(float(r["vol_z"]), 2),
            round(float(r["esc_rate3"]), 4),
            round(float(r["E"]), 4),
            round(float(r["V"]), 4),
            round(float(r["N"]), 4),
            round(float(r["H"]), 4),
        ])
    cd_by_campus[c] = rows

events_by_campus = {}
if len(webapp.EVENTS):
    for c, grp in webapp.EVENTS.sort_values("date").groupby("campus"):
        events_by_campus[c] = sorted(grp["date"].dt.strftime("%Y-%m-%d").tolist())

# Compact non-RT campus posts for 3-day window queries
posts_by_campus = {}
for c, grp in webapp.FEED.sort_values("Timestamp").groupby("campus"):
    plist = []
    for _, r in grp.iterrows():
        d_str = r["date"].strftime("%Y-%m-%d")
        kw = int(bool(cl.lexicon_flag(str(r["clean_text"]))))
        fl = int(float(r["p_esc"]) >= webapp.THR)
        emos = [round(float(r["emo_" + em]), 3) for em in webapp.EMO]
        plist.append([
            date_idx[d_str],
            r["Timestamp"].strftime("%d %b %H:%M"),
            round(float(r["p_esc"]), 3),
            fl,
            int(kw and not fl),
            str(r["topics"] or "Other"),
            emos,
            str(r["text"]),
        ])
    posts_by_campus[c] = plist

# Compact 7-day communication reception records from CLEAN_PKL
comm_by_campus = {}
if webapp.CLEAN_PKL is not None:
    non_rt = webapp.CLEAN_PKL[(~webapp.CLEAN_PKL["is_rt"].astype(bool)) & (webapp.CLEAN_PKL["campus"] != "Unknown")].sort_values("Timestamp")
    for c, grp in non_rt.groupby("campus"):
        recs = []
        for _, r in grp.iterrows():
            d_str = r["date"].strftime("%Y-%m-%d")
            if d_str not in date_idx:
                continue
            is_off = 1 if str(r.get("gt_kind", "")) == "official" else 0
            eng = int((r["Responses"] if pd.notna(r["Responses"]) else 0) + (r["Retweets"] if pd.notna(r["Retweets"]) else 0))
            pos_flag = 1 if (float(r["emo_hope"]) + float(r["emo_trust"]) + float(r["emo_satisfaction"])) > 0.3 else 0
            neg_flag = 1 if float(r["neg"]) >= 0.4 else 0
            recs.append([
                date_idx[d_str],
                is_off,
                eng,
                int(r["Retweets"] if pd.notna(r["Retweets"]) else 0),
                neg_flag,
                pos_flag,
                str(r["Actual_tweet"]),
            ])
        comm_by_campus[c] = recs

corpus_json = dict(
    dates=dates,
    emo_keys=webapp.EMO,
    weights=webapp.CFG["scaler"]["weights"],
    band_rates=webapp.CFG.get("band_rates", {}),
    campuses_cfg=webapp.CFG["campuses"],
    cd=cd_by_campus,
    events=events_by_campus,
    posts=posts_by_campus,
    comm=comm_by_campus,
)
with open(DIST / "data" / "corpus.json", "w") as f:
    json.dump(corpus_json, f, separators=(",", ":"))

# 5. Render index.html with live-engine.js injected before app.js
html = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
html = html.replace(
    '<script src="/static/app.js',
    '<script src="/static/live-engine.js?v=1"></script>\n  <script src="/static/app.js',
)
(DIST / "index.html").write_text(html, encoding="utf-8")
(DIST / "_redirects").write_text("/*  /index.html  200\n", encoding="utf-8")

sizes = {p.name: round(p.stat().st_size / 1024, 1) for p in (DIST / "data").iterdir()}
print("Built dist/ successfully! Data sizes (KB):", sizes)
