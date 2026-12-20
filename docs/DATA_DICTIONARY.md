# CampusAccompany AI — Data Dictionary & Cleaning Audit Reference

**Project:** CampusAccompany AI (DIRISA Student Datathon 2026 · Team Overfitters)  
**Custodian:** Agent 2 — Data Explainer & Schema Custodian  
**Pipeline Module:** `src/data_pipeline.py` (CLI + importable; supports `--synthetic-fallback` and `--output-dir`)  
**Cleaned Output Directory:** `data/cleaned/`

---

## 1. Critical Provenance & Scientific Honesty Distinctions

1. **What "HSRC files" means (`HSRC` = `SASM 2015–16`):**
   - The DIRISA Datathon brief refers to **"HSRC files"**. As verified in `data/dictionaries/SASM 2015-16 Readme.txt`, these are the **South African Student Movement (SASM) 2015–16** curated Twitter archive files deposited by the **Human Sciences Research Council (HSRC)** (*Twitter campaigns from #RhodesMustFall to #FeesMustFall*, harvested via Mecodify).
   - On disk, the upstream filenames are spelled **`SAMS2015_16.csv`** (334 MB, preferred CSV-first loader; `pyreadstat` is **not** required) and **`SAMS2015_16.sav`** (448 MB, preserved raw archival SPSS source).
   - The upstream text field is **`Clear_text`** (normalized to **`Actual_tweet`** in `data/cleaned/`).
2. **Real Historical Datasets vs. Datathon Educational Simulation (`synthetic_data = True`):**
   - **Real Historical:**
     - **SCAD South Africa (`1990–2017`):** `SCAD_South_Africa_Events.csv`, `SCAD_OPs_South_Africa.csv`, `SCAD_South_Africa_Education_Candidates.csv`.
     - **SASM 2015–16 / HSRC Twitter Archive (`2015–2016`):** `SAMS2015_16.csv`.
   - **Simulated (`synthetic_data = True`):**
     - `protest_incidents.csv`, `sasria_claims.csv`, `student_grievances.jsonl`, `student_awareness_survey.csv`, `university_operations.xlsx` (`data/raw/datathon_sim/`).
     - These five files contain **invented values attached to real South African university and campus reference names** (`data/raw/reference/location_reference.csv`, 26 universities, 120 locations). They must **never** be interpreted as historical evidence of real grievances, incidents, claims, or institutional performance, and must **never** be used to claim prediction of exact Rand insurance payout amounts.
3. **Zero Individual Student Profiling & Zero PII:**
   - All 16 user/account columns plus `Tweet_ID`, `Tweet_permalink_path`, and temporary `status_id` are dropped before writing any cleaned SASM dataset.
   - All `@handles` (`@\w+`) and email addresses are redacted with `"[redacted]"` (never `"@user"`).
   - All model inputs and early-warning outputs operate strictly at tweet-text/engagement level or aggregated `(campus, date)` / `(campus_id, reporting_month)` level.

---

## 2. Valid Join Keys & Leakage Classification (`availability_and_leakage`)

### 2.1 Master Join Map (Preventing M:N Join Inflation)

| Left Table | Right Table | Join Key | Cardinality & Safe Join Rule | Empirical Coverage / Caveats |
|---|---|---|---|---|
| `scad_events_clean.csv` | `scad_ops_clean.csv` | `eventid` | **1 : 0..1** (`LEFT JOIN` from Events onto OPs after enforcing `sublocal == 1`) | `1,086 / 1,133` events match SCAD-OPs (`47` unmatched, `95.85%` coverage). Already pre-joined safely into `scad_events_clean.csv` (`ops_matched`). |
| `scad_education_candidates_clean.csv` | `scad_events_clean.csv` | `eventid` | **1 : 1** | `20 / 20` match (`17` higher-ed context, `3` contextual). |
| `protest_incidents_clean.csv` | `sasria_claims_by_event.csv` | `event_id` | **1 : 0..1** (`LEFT JOIN` onto pre-aggregated `sasria_claims_by_event.csv`) | **NEVER** join `protest_incidents` directly to `sasria_claims_lines_clean.csv` (1:N causes up to 16× row inflation). Note: `4,000 / 4,203` claim `event_id`s match `protest_incidents` (`203` orphan claim `event_id`s). |
| `sasria_claims_lines_clean.csv` | `protest_incidents_clean.csv` | `event_id` | **N : 0..1** (use only for line-level asset breakdowns; never sum event-level `restoration_duration_days` across lines) | `30,000` unique `claim_line_id` across `6,000` `claim_id`s (`1–2` claims per event, `1–16` lines per event). |
| `protest_incidents_clean.csv` | `student_grievances_clean.csv` | `primary_grievance_id` = `grievance_id` | **N : 0..1** (`LEFT JOIN`) | `24,825 / 25,000` (`99.3%`) match (`175` missing primary grievance IDs). |
| `student_grievances_clean.csv` | `protest_incidents_clean.csv` | `related_event_id` = `event_id` | **N : 0..1** (retrospective post-outcome link only) | `25,000 / 150,000` (`16.67%`) non-null; `100%` match `protest_incidents`. **Never** use as an intake predictor. |
| Any Datathon table | `location_reference_clean.csv` | `campus_id` | **N : 1** (filter `campus_id_valid == True` first) | Quarantine `UNKNOWN_CAM_*` rows (`700` survey, `1,050` grievances, `151` operations). |
| `protest_incidents_clean.csv` | `university_operations_clean.csv` | `campus_id` + **as-of date** (`available_date <= event_start_date`) | **N : 1** (point-in-time as-of join using `available_date`, never `reporting_month` alone) | `available_date` is the 15th of the following month (`reporting_month` metrics are unavailable prior to publication). |

### 2.2 Leakage Classification (`availability_and_leakage`)

Every analytical field falls into one of four strict temporal availability tiers:
1. **`reference_metadata`:** University/campus directory labels (`university_id`, `campus_id`, `university_name`, `campus_name`, `location_type`, `province`, `university_type`, `synthetic_data`). Static identifiers, not behavioral predictors.
2. **`pre_event_intake` (Safe for Pre-Event / Early-Warning Modeling):**
   - `SASM`: `Timestamp`, `Actual_tweet` (redacted), `clean_text`, tweet-level engagement/features, `campus`, `topics`, `emotions` (note `weak_label` circularity on real SASM text).
   - `student_grievances`: `date_reported`, `grievance_category`, `grievance_subcategory`, `grievance_description`, `reporting_channel`, `students_affected`, `collective_grievance`, `previous_reports_count`, `responsible_department`.
   - `protest_incidents`: `event_start_date`, `primary_grievance_id`, `primary_grievance`, `secondary_grievance`, `event_type`, `prior_engagement_held`, `mediation_conducted`, `stakeholder_engagement_summary`.
3. **`as_of_publication` (Safe ONLY when `available_date <= prediction_cutoff`):**
   - `university_operations`: all monthly operational/financial stress counts (`funding_delays_count`, `average_funding_delay_days`, `outstanding_student_debt`, `financially_excluded_students`, `accommodation_capacity`, `accommodation_demand`, `food_support_requests`, `campus_service_complaints`, etc.) become available on `available_date`.
   - `student_awareness_survey`: all cross-sectional survey indicators become available on `available_date`.
4. **`post_outcome_quarantined` (STRICTLY FORBIDDEN as Pre-Event Predictors — Outcomes / Targets Only):**
   - `protest_incidents`: `event_end_date`, `event_description`, `management_response`, `agreement_reached`, `property_damage_occurred`, `damage_severity`, `damaged_asset_category`, `estimated_property_damage`, `academic_disruption`, `teaching_days_lost`, `lectures_cancelled`, `assessments_postponed`, `students_affected`, `buildings_unavailable`, `residence_beds_unavailable`, `alternative_learning_activated`, `academic_recovery_cost`, `recovery_duration_days`, `insurance_claim_submitted`, `event_outcome`, `post_event_engagement`, `outcome_available_date`.
   - `sasria_claims`: **entire table** (`claim_status`, `assessed_loss_amount`, `incurred_claim_amount`, `paid_claim_amount`, `outstanding_claim_amount`, `repair_cost`, `claim_settlement_date`, `restoration_duration_days`, etc. — post-loss insurance outcomes, never pre-event predictors).
   - `student_grievances`: `acknowledgement_date`, `first_engagement_date`, `management_response`, `intervention_type`, `intervention_date`, `intervention_cost`, `src_participation`, `management_participation`, `sasria_participation`, `resolution_date`, `resolution_status`, `student_satisfaction_score`, `grievance_reopened`, `follow_up_completed`, `related_event_id`, `resolution_summary`, `outcome_observed_date`.

---

## 3. Cleaning Funnel & Empirical Audit Summary

| Dataset | Provenance | Raw Rows | Cleaned Rows | Dedup / Quarantine Summary |
|---|---|---|---|---|
| `SCAD_South_Africa_Events.csv` -> `scad_events_clean.csv` | Real Historical (1990–2017) | `1,133` | `1,133` | `sublocal == 1` verified across all 1,133 rows; `LEFT JOIN` SCAD-OPs (`1,086` matched, `47` unmatched). |
| `SCAD_OPs_South_Africa.csv` -> `scad_ops_clean.csv` | Real Historical (1990–2017) | `1,086` | `1,086` | `sublocal == 1` verified; `34` rows contain dotted education domain `.09` (e.g., `560.09`). |
| `SCAD_South_Africa_Education_Candidates.csv` -> `scad_education_candidates_clean.csv` | Real Historical (1995–2016) | `20` | `20` | `17` higher-ed context + `3` contextual candidates; `8` events in 2015–2016 bridged to `scad_campus_events_2015_2016.csv`. |
| `SAMS2015_16.csv` (HSRC SASM) -> `sasm_monthly_campus_summary.csv` & `sasm_modeling_corpus.csv` | Real Historical (2015-01-01 to 2016-12-31) | `803,563` logical | `698,010` unique (`30,000` modeling sample; `2,060` monthly summary rows) | `1` malformed row (`28` fields at `2015/10/22 09:13`) quarantined; `3` invalid UTF-8 byte anomalies (`0xb8`, `0xe0`, `0xe2`) + `5,385` `\ufffd` chars (`1,107` rows); `27,242` exact dups + `78,310` `/status/(\d+)` ID dups removed; `18` PII/ID columns dropped; all `@handles` redacted with `"[redacted]"`. |
| `location_reference.csv` -> `location_reference_clean.csv` | Verified Reference | `120` | `120` | `26` universities, `120` campuses/teaching sites/regional centres. |
| `protest_incidents.csv` -> `protest_incidents_clean.csv` | Datathon Sim (`synthetic_data=True`) | `26,250` | `25,000` | `1,250` `event_id` dups removed (preferring non-ALL-CAPS canonical rows); mixed `YYYY/MM/DD` & `DD/MM/YYYY` normalized to ISO; `event_type` standardized; `175` negative `teaching_days_lost` repaired. |
| `sasria_claims.csv` -> `sasria_claims_lines_clean.csv` & `sasria_claims_by_event.csv` | Datathon Sim (`synthetic_data=True`) | `31,500` | `30,000` lines / `4,203` events | `1,500` `claim_line_id` dups removed; `6,000` unique `claim_id`; `claim_status` standardized; `210` negative `claim_revision_count` repaired; aggregated safely to `event_id` PK. |
| `student_grievances.jsonl` -> `student_grievances_clean.csv` | Datathon Sim (`synthetic_data=True`) | `157,500` | `150,000` | `7,500` `grievance_id` dups removed; `grievance_category` standardized; `1,050` negative `students_affected` repaired; `1,050` `UNKNOWN_CAM_*` rows flagged (`campus_id_valid=False`). |
| `student_awareness_survey.csv` -> `student_awareness_survey_clean.csv` | Datathon Sim (`synthetic_data=True`) | `105,000` | `100,000` | `5,000` `response_id` dups removed; `preferred_communication_channel` & `suggested_improvements` typos fixed; `700` negative `insurance_knowledge_score` repaired; `700` `UNKNOWN_CAM_*` rows flagged (`campus_id_valid=False`). |
| `university_operations.xlsx` -> `university_operations_clean.csv` | Datathon Sim (`synthetic_data=True`) | `22,680` | `21,600` | `1,080` `(campus_id, reporting_month)` dups removed; Excel dates/mixed `DD/MM/YYYY` strings normalized to ISO; `'Pri-urban'` fixed to `'Peri-urban'`; `151` negative `total_students` repaired; `151` `UNKNOWN_CAM_*` rows flagged (`campus_id_valid=False`). |

---

## 4. Dataset-by-Dataset & Column-by-Column Reference

### 4.1 SCAD South Africa (`data/raw/scad/` -> `data/cleaned/scad_*.csv`)

#### A. `scad_events_clean.csv` (`1,133` rows × `69` cols, PK: `eventid`, Real Historical 1990–2017)
Purpose: Historical record of social conflict events in South Africa (`1990–2017`) used to establish long-run baselines, event-type repression contrasts, and 2015–2016 university protest markers.

| Column(s) | Type | Plain-Language Meaning & Statistical Importance | Missingness / Caveats & Empirical Bounds |
|---|---|---|---|
| `eventid` | int | Primary key (`ccode=560` + `id`). Links 1:0..1 to `scad_ops_clean.csv`. | `0%` missing; `1,133` unique values. |
| `startdate`, `enddate`, `startdate_iso`, `enddate_iso`, `stday`, `stmo`, `styr`, `eday`, `emo`, `eyr` | str / int | Event start and end dates (`DD-Mon-YY` raw; `YYYY-MM-DD` ISO cleaned). Enables temporal trend & calendar-window analysis. | `0%` missing; `styr` spans `1990` to `2017`. |
| `duration` | int | Event duration in days (`1` to `153`, median `1.0`). Heavily right-skewed -> use non-parametric tests (Spearman / Mann-Whitney / Kruskal-Wallis). | `0%` missing. |
| `etype`, `etype_label` | int / str | SCAD v3.3 event classification (`1` Organized Demonstration [208], `2` Spontaneous Demonstration [174], `3` Organized Violent Riot [13], `4` Spontaneous Violent Riot [144], `5` General Strike [22], `6` Limited Strike [166], `7` Pro-Government Violence/Repression [14], `8` Anti-Government Violence [29], `9` Extra-Government Violence [360], `10` Intra-Government Violence [3]). | `0%` missing. |
| `escalation` | float | Whether and how event escalated during its duration (`0` = no escalation; `1..10` = escalated form using `etype` codes). | `0%` missing. |
| `actor1`, `actor2`, `actor3`, `target1`, `target2` | str | Named social/political actors and targets involved in the event. | `actor2` `91.62%` null, `actor3` `98.23%` null, `target1` `0.09%` null (`1`), `target2` `90.03%` null. |
| `cgovtarget`, `rgovtarget` | int (0/1) | Dichotomous indicators for central (`cgovtarget`) and regional/local (`rgovtarget`) government targets. | `0%` missing. |
| `npart` | int | Participant scale code (`1`: <10 [49], `2`: 10–100 [58], `3`: 101–1,000 [167], `4`: 1,001–10,000 [162], `5`: 10,001–100,000 [78], `6`: 100,001–1M [21], `7`: >1M [9], `-99`: unknown [589]). | **Critical caveat:** `-99` (unknown) accounts for `52.0%` (`589/1,133`); filter `npart > 0` before ordinal analysis! |
| `ndeath` | int | Reported deaths; special negative missing codes (`-99` unknown, `-88` small <10, `-77` large >=10). | Filter `ndeath >= 0` before summing/averaging deaths! |
| `repress`, `repress_label` | int / str | State repression (`0` = No repression [942, `83.1%`], `1` = Non-lethal repression [143, `12.6%`], `2` = Lethal repression [48, `4.2%`]). Key outcome in de-escalation & repression-rate analyses. | `0%` missing. |
| `elocal`, `ilocal`, `sublocal`, `locnum`, `gislocnum` | str / int | Locality description & geographic coding. `sublocal == 1` verified for all `1,133` rows (prevents multi-location double-counting). | `0%` missing. |
| `issue1`, `issue1_num`, `issue1_label`, `issue2`, `issue3`, `issue2_label`, `issue3_label`, `is_education_issue` | int / str / bool | Official SCAD v3.3 issue codes `1..14`: `1` Elections (53), `2` Economy, jobs (238), `3` Food, water, subsistence (37), `4` Environmental degradation (2), `5` Ethnic discrimination/issues (240), `6` Religious discrimination/issues (7), **`7` Education (22)**, `8` Foreign affairs/relations (68), `9` Domestic war/violence/terrorism (30), `10` Human rights, democracy (118), `11` Pro-government (12), `12` Economic resources/assets (61), `13` Other (126), `14` Unknown, not-specified (119). | `issue1` `0%` missing; `issue2` `89.32%` null; `issue3` `98.85%` null. `is_education_issue` is `True` for `37` events (where `issue1`, `issue2`, or `issue3 == 7`). |
| `issuenote`, `nsource`, `notes`, `female_event`, `lgtbq_issue`, `coder`, `acd_questionable`, `latitude`, `longitude`, `geo_comments`, `location_precision` | mixed | Newswire narrative, source (`AFP`/`AP`/`Both`), coder notes, demographic/quality flags, and city-level coordinates. | `notes` `76.88%` null; `geo_comments` `95.76%` null; `location_precision` `88.44%` null. |
| `education_candidate_flag`, `education_candidate_type`, `damage_wording_screen_flag`, `damage_wording_review_note` | bool / str | Upstream candidate screening columns (`damage_wording_screen_flag` is a keyword screen only, NOT a ground-truth damage record). | `0%` missing. |
| `ops_matched`, `actor1id..3id`, `target1id..2id`, `actor_domain_09`, `target_domain_09`, `has_education_domain_09` | bool / str | Pre-joined 1:0..1 from `SCAD_OPs_South_Africa.csv` on `eventid`. Dotted domain `.09` (e.g., `560.09`) marks education-domain actors/targets (`34` events). | `actor1id`/`target1id` `4.15%` null (`47` events without SCAD-OPs rows). |

#### B. `scad_ops_clean.csv` (`1,086` rows × `62` cols, PK: `eventid`, FK: `eventid -> scad_events_clean.eventid`)
Contains SCAD-OPs organization/participant codes (`actor1id..3id`, `target1id..2id`, `*coherent`, `year`, `eventid_link_note`) plus `has_education_domain_09` (`34` `True`, `1,052` `False`). `sublocal == 1` enforced across all `1,086` rows.

#### C. `scad_education_candidates_clean.csv` (`20` rows × `55` cols, PK: `eventid`)
Screened subset (`17` higher-education-context candidates, `3` contextual candidates; `3` with `damage_wording_screen_flag=True`, `17` `False`).

#### D. `scad_campus_events_2015_2016.csv` (`8` rows × `11` cols, PK: `["campus", "date"]`)
Conservative bridge table mapping the 8 verified 2015–2016 SCAD education-candidate events (`5601056`, `5601068`, `5601070`, `5601075`, `5601082`, `5601085`, `5601094`, `5601096`) to nearest `cl.CAMPUSES` localities (`UCT`, `UKZN`, `UJ`, `UP`, `Wits`) with `source="SCAD_approx_bridge"` and explicit `location_note` documenting city-to-campus approximations.

---

### 4.2 SASM 2015–16 / HSRC Curated Twitter Archive (`data/raw/sasm/SAMS2015_16.csv` -> `data/cleaned/sasm_*`)

#### A. Raw Schema (`SAMS2015_16.csv`: `803,563` logical rows × `27` cols) & Dropped PII Columns
- **Dropped Forbidden PII / ID Columns (18 total, NEVER present in `data/cleaned/` or `artifacts/`):**
  `Tweet_ID` *(note: Excel-truncated scientific notation `5.51E+17` yielding only 265 unique values across 803k rows)*, `Tweet_permalink_path` *(used ONLY transiently to extract the exact 18-digit numeric status ID via `/status/(\d+)` with `0` missing fallbacks, then dropped)*, `status_id` *(temporary deduplication key)*, `User_ID`, `User_name`, `User_screen_name`, `User_image_url`, `User_created`, `User_followers`, `User_following`, `User_tweets`, `User_verified`, `Responses_to_tweeter`, `Mentions_of_tweeter`, `Location_fullname`, `User_location`, `User_timezone`, `Media_link` *(converted to boolean `has_media` before dropping)*.
- **Cleaning Funnel (`sasm_audit_summary.json`):**
  - `total_logical`: `803,563` -> `clean_loaded`: `803,562` (`1` malformed row with `28` fields at `2015/10/22 09:13` isolated).
  - `unicode_anomalies`: `3` invalid UTF-8 byte sequences (`0xb8`, `0xe0`, `0xe2`) replaced; additionally `5,385` literal `\ufffd` chars across `1,107` rows from upstream SPSS deposit.
  - `exact_dups_removed`: `27,242` (`803,562 -> 776,320`).
  - `id_dups_removed`: `78,310` (`776,320 -> 698,010` unique tweets, keeping max `Responses`).
  - Date range: `2015-01-01` to `2016-12-31` (`0` unparsed timestamps).
  - Chronological split (`train_cut = 2016-06-30`): `520,140` pre-cut unique rows (`6,448` `weak_label == 1`, `1.240%`) and `177,870` post-cut unique rows (`2,103` `weak_label == 1`, `1.182%`). Overall `weak_label == 1` rate = `1.225%` (`8,551 / 698,010`); `is_rt == True` rate = `0.497%` (`3,469`); known campus match rate = `13.39%` (`93,474`).

#### B. `sasm_monthly_campus_summary.csv` (`2,060` rows × `13` cols, PK: `["year_month", "campus", "campaign"]`, Zero PII)
Full `698,010`-tweet corpus aggregated by `year_month` (`YYYY-MM`), `campus` (`11` `cl.CAMPUSES` + `"Unknown"`), and `campaign` (`#FeesMustFall`, `#RhodesMustFall`, etc., or `"Unlabelled"`). Columns: `year_month`, `campus`, `campaign`, `n_tweets`, `n_rt`, `n_weak_pos`, `mean_neg`, `sum_retweets`, `sum_favorites`, `sum_responses`, `n_original`, `weak_pos_rate`, `month`.

#### C. `sasm_modeling_corpus.csv` (`30,000` rows × `25` cols, `seed=42`, Zero PII)
Reproducible stratified modeling corpus (`22,355` pre-cut with `1,000` positives [`996` non-RT]; `7,645` post-cut with `344` positives [`343` non-RT]).
**Circularity Disclosure:** In real SASM mode, `weak_label` (`1,344` positives = `4.48%` in sample vs `1.225%` in full corpus) is derived via `cl.weak_label(clean_text)` (context-gated escalation regex). Downstream classifiers trained on `weak_label` measure alignment with the contextual escalation heuristic rather than human-annotated ground truth.

| Column | Type | Plain-Language Meaning & Statistical Importance | Empirical Bounds / Missingness |
|---|---|---|---|
| `Timestamp`, `date` | datetime / str | Tweet UTC/SAST timestamp (`YYYY-MM-DD HH:MM:SS`) and ISO date (`YYYY-MM-DD`). Used for chronological `<= 2016-06-30` vs `> 2016-06-30` split. | `0%` missing; `2015-01-01` to `2016-12-31`. |
| `Actual_tweet` | str | Original tweet text (`Clear_text` renamed) with all `@handles` and emails redacted to `"[redacted]"`. | `0%` missing; zero `@\w+` matches. |
| `clean_text` | str | Lowercased, RT-prefix/URL/@handle-stripped, slang-normalized text from `cl.normalise_text()`. Primary TF-IDF input. | `0.05%` (`15` rows) empty/null when raw tweet contained only URLs/mentions/emojis (fillna `""` in `cl.model_frame`). |
| `Retweets`, `Favorites`, `Responses` | int | Engagement counts (`log1p`-transformed in `cl.model_frame`). `Responses` was used as tie-breaker during status-ID dedup. | `0%` missing; RT `0..1,402` (med `0`), Fav `0..418` (med `0`), Resp `0..23` (med `0`). |
| `is_rt`, `has_media`, `n_hashtags`, `n_exclaim` | bool / int | Tweet structural features (`is_rt` `156` True [`0.52%`], `29,844` False). Exclude `is_rt == True` from model fit/eval to prevent text leakage. | `0%` missing. |
| `campus` | str | Matched university from `cl.CAMPUSES` (`11` universities) or `"Unknown"` (`25,901` rows; top known: `Wits` `1,107`, `Rhodes` `788`, `UCT` `628`, `UJ` `364`, `UFS` `337`). | `0%` missing. |
| `topics`, `Campaign` | str | Pipe-delimited `cl.TOPICS` tags (or `"Other"`) and extracted hashtag campaign (`#FeesMustFall`, etc., or `"Unlabelled"`). | `0%` missing. |
| `lexicon_flag`, `weak_label`, `gt_kind` | int / str | Naive keyword baseline (`lexicon_flag`), context-aware weak label (`weak_label`, `1,344` positives), and provenance tag (`gt_kind = "real"` on all 30,000 real rows). | `0%` missing. |
| `neg`, `emo_anger`, `emo_frustration`, `emo_fear`, `emo_hope`, `emo_trust`, `emo_satisfaction`, `emo_urgency` | float | Lexicon emotion intensities in `[0, 1)` (`1 - exp(-0.9 * hits)`) and `neg = max(anger, frustration, fear)` (`0.0..0.933`, median `0.0`). | `0%` missing. |

---

### 4.3 Datathon Simulation & Reference Tables (`synthetic_data = True`)

#### A. `location_reference_clean.csv` (`120` rows × `10` cols, PK: `campus_id`)
Verified South African public higher-education directory (`26` universities, `120` locations: `Campus`, `Teaching site`, `Regional centre`) across all `9` provinces (`Traditional`, `Comprehensive`, `University of technology`). `0%` missing on core keys.

#### B. `protest_incidents_clean.csv` (`25,000` rows × `39` cols, PK: `event_id`, `synthetic_data = True`)
- **Pre-Event (`pre_event_intake`):** `event_id`, `primary_grievance_id` (`99.3%` joinable to grievances), `university_id`, `campus_id` (`100%` valid), `event_start_date` (`2011-04-11` to `2026-03-30`), `primary_grievance` (`Funding` 7,524, `Accommodation` 4,939, `Student debt` 3,524, `Campus services` 2,846, `Food support` 2,474, `Academic access` 2,139, `Communication` 1,554), `secondary_grievance` (`8.00%` null), `event_type` (`Demonstration`, `Gathering`, `March`, `Collective petition`), **`prior_engagement_held`** (`71.53%` True), **`mediation_conducted`** (`9.52%` True), `stakeholder_engagement_summary`.
- **Post-Outcome Quarantined (`post_outcome_quarantined` — NEVER pre-event predictors):** `event_end_date`, `event_description`, `management_response`, `agreement_reached`, `property_damage_occurred` (`20.00%` True), `damage_severity` (`80.00%` null when no damage; `Minor` 2,572, `Moderate` 1,798, `Severe` 630), `damaged_asset_category` (`80.00%` null), `estimated_property_damage` (`4.00%` null), `academic_disruption` (`50.18%` True), `teaching_days_lost` (`0..29`, median `0.0`, `175` injected negatives repaired), `lectures_cancelled`, `assessments_postponed`, `students_affected` (`0..17,727`, median `307.5`), `buildings_unavailable`, `residence_beds_unavailable`, `alternative_learning_activated`, `academic_recovery_cost`, `recovery_duration_days`, `insurance_claim_submitted`, `event_outcome`, `post_event_engagement`, `outcome_available_date`.

#### C. `sasria_claims_lines_clean.csv` (`30,000` rows × `36` cols, PK: `claim_line_id`) & `sasria_claims_by_event.csv` (`4,203` rows × `12` cols, PK: `event_id`, `synthetic_data = True`)
- **Entire claims table is `post_outcome_quarantined`.** Never use claim amounts or claim statuses as pre-event predictors or Rand payout targets.
- **`sasria_claims_lines_clean.csv`:** Component-level rows (`claim_id` repeated across `2–8` lines; `6,000` unique claims). Empirical nulls: `claim_settlement_date` (`5.35%` open/under assessment), `asset_component` (`8.00%`), `paid_claim_amount` (`4.00%`). `claim_status` normalized (`Closed`, `Rejected`, `Under assessment`, `Open`). `asset_category` balanced across `Residences`, `Vehicles`, `Buildings`, `Utilities`, `Equipment`. `loss_date` spans `2011-04-11` to `2026-03-28`.
- **`sasria_claims_by_event.csv`:** Safe 1:0..1 event-level summary (`n_claim_lines` `1..16` med `7`, `n_claims` `1..2` med `1`, `claim_status_set`, `asset_categories`, `earliest_loss_date`, `latest_financial_as_of_date`, `post_outcome_leakage_warning`, `synthetic_data=True`). Note: `4,000 / 4,203` rows join to `protest_incidents_clean.csv` (`203` orphan `event_id`s).

#### D. `student_grievances_clean.csv` (`150,000` rows × `36` cols, PK: `grievance_id`, `synthetic_data = True`)
- **Intake (`pre_event_intake`):** `grievance_id`, `university_id`, `campus_id` (`1,050` `UNKNOWN_CAM_*` flagged `campus_id_valid=False`), `date_reported` (`2011-04-01` to `2026-03-28`), `grievance_category` (7 normalized categories; `Funding` largest at `28.55%`), `grievance_subcategory` (21 subcategories), `grievance_description`, `reporting_channel` (`Direct engagement`, `Email`, `Online portal`, `SRC`), `students_affected` (`1,050` negatives repaired), `collective_grievance`, `previous_reports_count`, `responsible_department`.
- **Outcome (`post_outcome_quarantined`):** `acknowledgement_date`, `first_engagement_date` (`12.03%` null), `management_response`, `intervention_type` (`25.24%` null = none), `intervention_date` (`25.24%` null), `intervention_cost` (`4.00%` null), `src_participation` (`61.79%` True), `management_participation` (`87.97%` True), `sasria_participation` (`4.51%` True), `resolution_date` (`23.70%` null), `resolution_status` (`Resolved` `68.74%`, `Partially resolved` `17.43%`, `Unresolved` `13.39%`, `Pending` `0.44%`), `student_satisfaction_score` (`19.07%` null), `grievance_reopened`, `follow_up_completed`, `related_event_id` (`83.33%` null; `25,000` non-null retrospective event links), `resolution_summary`, `outcome_observed_date`.

#### E. `student_awareness_survey_clean.csv` (`100,000` rows × `31` cols, PK: `response_id`, `synthetic_data = True`)
Anonymous cross-sectional responses (`2011-04-01` to `2026-03-28`; `700` `UNKNOWN_CAM_*` rows flagged `campus_id_valid=False`). Key indicators: `aware_of_sasria` (`48.91%` True), `willingness_to_participate_in_dialogue` (`68.30%` True), `insurance_knowledge_score` (`0..10`, median `5.0`, `700` negatives repaired), `protest_rights_knowledge_score` (`0..10`), `trust_in_management_score` (`1..5`, median `3.0`, `8.00%` null), `trust_in_src_score` (`1..5`), `communication_satisfaction_score` (`1..5`), `grievance_resolution_satisfaction` (`62.02%` structurally null without reporting experience), `preferred_communication_channel` (5 normalized channels), `suggested_improvements` (typos fixed), `available_date` (`as_of_publication`).

#### F. `university_operations_clean.csv` (`21,600` rows × `32` cols, PK: `["campus_id", "reporting_month"]`, `synthetic_data = True`)
Monthly campus panel (`2011-04-01` to `2026-03-01`; `151` `UNKNOWN_CAM_*` rows flagged `campus_id_valid=False`). Contains `total_students` (median `7,830`, `151` negatives repaired), `total_staff`, `funded_students`, `funding_delays_count` (`17..9,412`, median `566`), `average_funding_delay_days` (`8.00%` null), `outstanding_student_debt`, `financially_excluded_students`, `accommodation_capacity`, `accommodation_demand`, `food_support_requests`, `campus_service_complaints`, `monthly_operating_budget`, `student_support_expenditure`, `infrastructure_value`, `insured_asset_value`, `security_expenditure`, `academic_period` (`Lectures` `33.3%`, `Recess` `25.0%`, `Registration` `25.0%`, `Examinations` `16.7%`), `grievance_reporting_system`, `mediation_services_available`, `campus_setting` (`Urban`/`Rural`/`Peri-urban`; `'Pri-urban'` fixed), and `available_date` (Conservative 15th-of-next-month key for as-of joins).

---

## 5. Handoff Notes for Agent 3 (`Notebook 1`) & Agent 4 (`src/sasria_risk.py`)

1. **Always consume `data/cleaned/`** (and support in-memory `src/synth.py` / `src/data_pipeline.py` fallback when `data/cleaned/` or `data/raw/` is absent without overwriting `data/cleaned/`).
2. **SASM Class Prevalence:** Full deduplicated corpus (`698,010`) has `1.225%` `weak_label == 1`; `sasm_modeling_corpus.csv` (`30,000`) is intentionally stratified (`4.48%` `weak_label == 1`, `1,000` pre-cut / `344` post-cut positives) to guarantee adequate positive support across `TimeSeriesSplit` CV and post-cut testing. Disclose both rates and `weak_label` circularity clearly.
3. **De-Escalation & Sasria Risk Modeling:** Use ONLY `prior_engagement_held` and `mediation_conducted` (`pre_event_intake`) in `protest_incidents_clean.csv` when testing early-dialogue lift on `academic_disruption` / `property_damage_occurred` — **never** `agreement_reached`, `post_event_engagement`, or `related_event_id`. Filter `campus_id_valid == True` on Datathon joins and `npart > 0` / `ndeath >= 0` on SCAD numeric analyses.
4. **Zero PII & Zero Rand Payout Claims:** All exported `artifacts/*` and figures must preserve zero `@handles`, zero user IDs, and strictly risk-stewardship / early-warning framing.
