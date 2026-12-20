# CampusAccompany AI — Workspace Manifest

**Project:** CampusAccompany AI (DIRISA Student Datathon 2026 · Team Overfitters)  
**Workspace Root:** `/home/bongamanzini/Downloads/campusaccompany`  
**Custodian:** Agent 1 — Workspace Architect & Schema Custodian (Milestone 1, Phase 1)

---

## 1. Canonical Directory Structure

```text
/home/bongamanzini/Downloads/campusaccompany/
├── app/                          # Flask UI & server (READ-ONLY except rebuild_artifacts.py)
│   ├── app.py
│   ├── rebuild_artifacts.py      # Updated 1-line notebook path: "notebook" -> "notebooks"
│   ├── requirements.txt
│   ├── scenarios.py
│   ├── static/                   # CSS, JS, brand logos, favicon (UNCHANGED)
│   └── templates/
│       └── index.html            # Frontend UI template (UNCHANGED)
├── artifacts/                    # SINGLE canonical runtime output directory (8 prototype files)
│   ├── campus_day.csv
│   ├── clean_tweets.pkl
│   ├── config.json
│   ├── events.csv
│   ├── explainer.joblib
│   ├── feed.csv
│   ├── model.joblib
│   └── vocab.json
├── data/
│   ├── raw/
│   │   ├── sasm/                 # HSRC SASM 2015–16 raw archive (CSV + SPSS .sav)
│   │   ├── scad/                 # SCAD South Africa 1990–2017 raw CSVs
│   │   ├── datathon_sim/         # Datathon educational simulation package (synthetic_data=True)
│   │   └── reference/            # Campus/university reference lookup (120 locations, 26 universities)
│   ├── cleaned/                  # Standardized, deduplicated, PII-stripped CSVs + audit JSON (Agent 2)
│   └── dictionaries/             # Codebooks (PDF), SASM Readme/User Guide, CSV data dictionaries
├── dist/                         # Static Netlify production bundle (UNCHANGED)
├── docs/                         # Canonical documentation & contracts
│   ├── Student Datathon Brief.pdf
│   ├── WORKSPACE_MANIFEST.md
│   ├── SCHEMA_CONTRACT.json
│   ├── DATA_DICTIONARY.md        # Owned by Agent 2
│   └── SASRIA_RISK_ANALYSIS.md   # Owned by Agent 4
├── notebooks/                    # Relocated from legacy notebook/
│   ├── CampusAccompany_AI.ipynb          # Unified Notebook 1 (Agent 3 target)
│   └── CampusAccompany Notebook (1).ipynb # Original Notebook 2 (preserved untouched)
├── outputs/
│   └── figures/                  # High-DPI (300 dpi) analytical figures (Agent 3 & Agent 4)
├── scripts/
│   └── build_netlify.py          # Static bundle exporter (UNCHANGED)
├── src/                          # Shared Python modules
│   ├── campus_lib.py
│   ├── synth.py
│   ├── data_pipeline.py          # Owned by Agent 2
│   └── sasria_risk.py            # Owned by Agent 4
├── tests/                        # Automated verification suite (Milestone 4)
├── WORKSPACE_MANIFEST.md         # Relative symlink -> docs/WORKSPACE_MANIFEST.md
├── SCHEMA_CONTRACT.json          # Relative symlink -> docs/SCHEMA_CONTRACT.json
├── netlify.toml                  # UNCHANGED
└── README.md                     # UNCHANGED in Phases 1–3
```

---

## 2. Source-to-Target File Relocation Map

All 72 baseline files were preserved via `mv` (zero deletions, zero duplicate copies). Legacy empty directories (`data/data/`, `data/docs/`, `data/reference/`, `notebook/`) were removed only after verifying 0 files remained inside them.

| Legacy Path | Relocated Path | Category | Provenance / Status |
|---|---|---|---|
| `data/SAMS2015_16.csv` | `data/raw/sasm/SAMS2015_16.csv` | HSRC / SASM 2015–16 | Real historical (334 MB, 803,563 cases; CSV-first source) |
| `data/SAMS2015_16.sav` | `data/raw/sasm/SAMS2015_16.sav` | HSRC / SASM 2015–16 | Real historical SPSS archive (448 MB, preserved raw) |
| `data/SCAD_South_Africa_Events.csv` | `data/raw/scad/SCAD_South_Africa_Events.csv` | SCAD South Africa | Real historical (1990–2017, 1,133 rows × 48 cols, UTF-8 BOM) |
| `data/SCAD_OPs_South_Africa.csv` | `data/raw/scad/SCAD_OPs_South_Africa.csv` | SCAD-OPs South Africa | Real historical (1,086 rows × 53 cols, UTF-8 BOM) |
| `data/SCAD_South_Africa_Education_Candidates.csv` | `data/raw/scad/SCAD_South_Africa_Education_Candidates.csv` | SCAD Education Screen | Real historical (20 rows × 50 cols, UTF-8 BOM) |
| `data/data/protest_incidents.csv` | `data/raw/datathon_sim/protest_incidents.csv` | Datathon Simulation | Synthetic (`;`-delimited, 26,250 raw -> 25,000 unique `event_id`) |
| `data/data/sasria_claims.csv` | `data/raw/datathon_sim/sasria_claims.csv` | Datathon Simulation | Synthetic (`,`-delimited, 31,500 raw -> 30,000 unique `claim_line_id`) |
| `data/data/student_awareness_survey.csv` | `data/raw/datathon_sim/student_awareness_survey.csv` | Datathon Simulation | Synthetic (`;`-delimited, 105,000 raw -> 100,000 unique `response_id`) |
| `data/data/student_grievances.jsonl` | `data/raw/datathon_sim/student_grievances.jsonl` | Datathon Simulation | Synthetic (157,500 raw -> 150,000 unique `grievance_id`) |
| `data/data/university_operations.xlsx` | `data/raw/datathon_sim/university_operations.xlsx` | Datathon Simulation | Synthetic (`Operations` sheet, 22,680 rows × 120 campuses) |
| `data/reference/location_reference.csv` | `data/raw/reference/location_reference.csv` | Reference Lookup | Verified SA university/campus directory (120 rows, 26 universities) |
| `data/SCAD_33_Codebook.pdf` | `data/dictionaries/SCAD_33_Codebook.pdf` | Codebook | SCAD v3.3 official codebook (`issue1` codes `1..14`, `7 = education`) |
| `data/SCAD_OPs_codebook.pdf` | `data/dictionaries/SCAD_OPs_codebook.pdf` | Codebook | SCAD-OPs official codebook (domain `09` education actors/targets) |
| `data/SCAD_South_Africa_Data_Dictionary.csv` | `data/dictionaries/SCAD_South_Africa_Data_Dictionary.csv` | Dictionary | 31-row SCAD South Africa variable guide |
| `data/SASM 2015-16 Code book_b.pdf` | `data/dictionaries/SASM 2015-16 Code book_b.pdf` | HSRC Codebook | SASM 2015–16 variable codebook (27 columns) |
| `data/SASM 2015-16 Readme.txt` | `data/dictionaries/SASM 2015-16 Readme.txt` | HSRC Readme | Explicitly cites **Human Sciences Research Council (HSRC)** |
| `data/SASM 2015-16 User guide_b.pdf` | `data/dictionaries/SASM 2015-16 User guide_b.pdf` | HSRC User Guide | SASM 2015–16 collection & Mecodify harvest notes |
| `data/data_dictionary.csv` | `data/dictionaries/data_dictionary.csv` | Dictionary | 162-row field/key/leakage dictionary for Datathon sim tables |
| `data/docs/Student Datathon Brief.pdf` | `docs/Student Datathon Brief.pdf` | Brief | DIRISA Student Datathon 2026 brief |
| `notebook/CampusAccompany_AI.ipynb` | `notebooks/CampusAccompany_AI.ipynb` | Notebook 1 | Main NLP & early-warning modeling notebook (82 cells) |
| `notebook/CampusAccompany Notebook (1).ipynb` | `notebooks/CampusAccompany Notebook (1).ipynb` | Notebook 2 | SCAD-OPs EDA notebook (25 cells; preserved untouched) |

### Critical Provenance Note: HSRC Files = SASM 2015–16
- What the datathon brief refers to as **"HSRC files"** are the **SASM 2015–16** (*South African Student Movement 2015–16*) curated Twitter archive files deposited by the **Human Sciences Research Council (HSRC)** (`data/dictionaries/SASM 2015-16 Readme.txt`).
- Note the upstream archive filename spelling **`SAMS2015_16.csv`** and **`SAMS2015_16.sav`** (`SAMS*`, not `SASM*`). Downstream loaders must target `SAMS2015_16.csv` explicitly (not `SASM*` globs).
- Text column in `SAMS2015_16.csv` is **`Clear_text`** (not `Actual_tweet`), which must be mapped cleanly to `Actual_tweet` for downstream compatibility.
- Real historical datasets (`SCAD 1990–2017`, `SASM 2015–16`) must always be distinguished from the Datathon educational simulation package (`data/raw/datathon_sim/*`, `synthetic_data = True`).

---

## 3. Canonical Runtime Artifact Inventory (`artifacts/`)

`artifacts/` is the **single canonical directory** for all 8 files consumed by `app/app.py` and `scripts/build_netlify.py`. No duplicate `.joblib`, `.pkl`, or dataset artifacts may exist anywhere else in the repository.

| File | Format | Primary Consumers | Key Invariants |
|---|---|---|---|
| `artifacts/model.joblib` | joblib (`CalibratedClassifierCV`) | `app/app.py`, `scripts/build_netlify.py` | **MUST** retain exact nested `CalibratedClassifierCV(FrozenEstimator(Pipeline([('pre', ColumnTransformer([('w', TfidfVectorizer), ('c', TfidfVectorizer), ('num', StandardScaler)])), ('clf', CalibratedClassifierCV(LinearSVC))])))` structure |
| `artifacts/explainer.joblib` | joblib (`Pipeline`) | `app/app.py`, `scripts/build_netlify.py` | `Pipeline([('tf', TfidfVectorizer), ('lr', LogisticRegression)])` |
| `artifacts/vocab.json` | JSON `list[str]` | `app/app.py`, `scripts/build_netlify.py` | Sorted lowercase vocabulary array for `cl.SpellFixer` |
| `artifacts/config.json` | JSON object | `app/app.py`, `scripts/build_netlify.py` | Required keys including non-null `risk_cal` (`{"coef": float, "intercept": float}`) and all 4 `band_rates` (`Low`, `Medium`, `High`, `Critical`) |
| `artifacts/campus_day.csv` | CSV | `app/app.py`, `scripts/build_netlify.py` | 17 columns (`campus, date, n, n_esc, n3, esc3, vol_z, esc_rate3, neg_rate3, hist30, E, V, N, H, risk, band, incident_next3`) |
| `artifacts/feed.csv` | CSV | `app/app.py`, `scripts/build_netlify.py` | 16 columns; **zero** `@handles` (`@\w+`), **never `"@user"`**, **zero** user IDs in `text` or `clean_text` |
| `artifacts/events.csv` | CSV | `app/app.py`, `scripts/build_netlify.py` | Freshly written on every notebook execution (`campus, date, damage, est_cost_rm`) |
| `artifacts/clean_tweets.pkl` | pandas Pickle | `app/app.py`, `scripts/build_netlify.py` | Zero PII columns (`Tweet_ID`, `Tweet_permalink_path`, and all 16 user fields dropped); zero unredacted `@handles` in `Actual_tweet`/`raw_text` |

---

## 4. Verification & Zero-Duplicate Summary

- **Baseline SHA256 Check:** All **72 / 72** files in `baseline_sha256.txt` verified at their post-move locations with **0 missing files** and **0 SHA256 hash mismatches** prior to the 1-line edit in `app/rebuild_artifacts.py`.
- **Authorized Edit Outside Data/Docs:** `app/rebuild_artifacts.py` updated (`"notebook"` -> `"notebooks"`).
- **Read-Only Freeze Preserved:** `app/app.py`, `app/scenarios.py`, `app/templates/index.html`, `app/static/*`, `scripts/build_netlify.py`, `dist/*`, `netlify.toml`, and `README.md` are completely untouched.
- **Zero Duplicate Artifacts:** Repository scan confirmed `artifacts/model.joblib` and `artifacts/explainer.joblib` are the only `.joblib` files outside `.venv/`.

---

## 5. Handoff Notes for Agent 3 (`notebooks/CampusAccompany_AI.ipynb`)

1. **Dynamic Root & CSV-First Loading:** Resolve repository root dynamically (`Path.cwd()` vs `Path.cwd().parent`) and load `data/cleaned/sasm_modeling_corpus.csv` (or `data/raw/sasm/SAMS2015_16.csv`, never `.sav`, never `SASM*` glob), falling back in-memory to `src/synth.py` without writing files into `data/raw/` or overwriting `data/cleaned/`.
2. **`model.joblib` Structure Lock:** Benchmark all 6 candidate model families in CV tables/charts, but **always** export `artifacts/model.joblib` as the calibrated `Linear SVM (calibrated)` nested structure required by `scripts/build_netlify.py`:
   - `model.calibrated_classifiers_[0].estimator.estimator.named_steps["pre"].named_transformers_["w" | "c" | "num"]`
   - `model.calibrated_classifiers_[0].estimator.estimator.named_steps["clf"].calibrated_classifiers_[0].estimator.coef_` and `.calibrators[0].a_` / `.b_`
3. **`config.json` Non-Null Invariants:** `risk_cal` must always be `{"coef": float, "intercept": float}` (use deterministic fallback `{"coef": 4.333820618170455, "intercept": -4.802932114795955}` if `tr["incident_next3"].nunique() < 2`), and `band_rates` must always contain all 4 keys (`Low`, `Medium`, `High`, `Critical`).
4. **PII Redaction Remediation (Fixing Legacy Notebook 1 Cell 80):**
   - Legacy Notebook 1 replaced `@handles` with `"@user"` in `feed.csv` (`text`) and retained `Tweet_ID` and unredacted `@handles` inside `clean_tweets.pkl` (`Actual_tweet`, `raw_text`).
   - Updated Notebook 1 **must** redact all `@handles` (`cl.MENTION_RE`) using `"[redacted]"` or `""` (**never `"@user"`**) across `feed.csv` (`text`, `clean_text`) and `clean_tweets.pkl` (`Actual_tweet`, `raw_text`, `clean_text`), drop `Tweet_ID`, `Tweet_permalink_path`, and all 16 user PII columns, and set `gt_kind = "real"` on real SASM rows.
5. **Fresh `events.csv`:** Always overwrite `artifacts/events.csv` from `data/cleaned/scad_campus_events_2015_2016.csv` (or `src/synth.py` in synthetic mode) on every run.
6. **Exact Schemas:** Machine-readable schemas, column types, API endpoints, UI inputs, and cleaned dataset join keys are defined in `docs/SCHEMA_CONTRACT.json` (root symlink: `SCHEMA_CONTRACT.json`).
