# Sasria Risk & Actuarial Stewardship Analysis

**Project:** CampusAccompany AI (DIRISA Student Datathon 2026 · Team Overfitters)  
**Module:** `src/sasria_risk.py` (`run_sasria_risk_suite(...)`)  
**Generated Figures (`300 dpi`):**
- `outputs/figures/sasria_contagion_exposure.png`
- `outputs/figures/sasria_72h_calibration.png`
- `outputs/figures/sasria_calendar_windows.png`
- `outputs/figures/sasria_deescalation_lift.png`

---

## 1. Scientific Honesty, Scope & Governance Guardrails

1. **Zero Rand Insurance Payout or Repair-Cost Predictions:**  
   CampusAccompany AI does **not** predict exact Rand claim amounts, assessed loss values, or building repair costs. All Sasria-facing metrics are framed strictly as **early-warning risk stewardship**, **systemic multi-campus contagion exposure**, **72-hour calibrated disruption probabilities**, **academic calendar readiness windows**, and **asset-protection indicators** supporting preventive dialogue.
2. **Zero Individual Student Profiling:**  
   All risk indicators operate exclusively at aggregated campus-day (`campus, date`), campus-month (`campus_id, reporting_month`), or event (`event_id`) granularity. No individual students, handles, or user IDs are scored or tracked.
3. **Explicit Provenance Distinction (Historical vs. Simulated):**
   - **Real Historical Evidence:**
     - **SASM 2015–16 (HSRC Curated Twitter Archive):** `sasm_monthly_campus_summary.csv` (aggregated from `698,010` deduplicated tweets across 11 South African universities, 2015–2016).
     - **SCAD South Africa (`1990–2017`):** `scad_events_clean.csv` (`1,133` events, `sublocal == 1` enforced) and `scad_ops_clean.csv` (`1,086` matched rows). Numeric filters `npart > 0` (`n = 544`) and `ndeath >= 0` (`n = 1,128`) are enforced on participant/fatality subsets.
   - **Datathon Educational Simulation (`synthetic_data = True`):**
     - `protest_incidents_clean.csv` (`25,000` unique events), `sasria_claims_by_event.csv` (`4,203` event-level claim summaries), and `university_operations_clean.csv` (`21,449` valid campus-month rows after filtering `campus_id_valid == True`). These tables contain invented values attached to real university/campus names (`location_reference_clean.csv`) and must **never** be cited as empirical historical records of specific universities.
   - **In-Memory Synthetic Fallback:** When `data/cleaned/` is absent or `use_synthetic=True`, `src/sasria_risk.py` executes cleanly in-memory using `src/synth.py` and deterministic generators without modifying `data/raw/` or `data/cleaned/`.
4. **Strict Pre-Event Leakage & Join Hygiene:**
   - **Zero M:N Join Inflation:** `protest_incidents_clean.csv` is joined `1 : 0..1` onto pre-aggregated `sasria_claims_by_event.csv` on `event_id` (never directly to `sasria_claims_lines_clean.csv`).
   - **Pre-Event Only Predictors:** View 4 evaluates early dialogue using **only** `event_start_date` pre-event indicators (`prior_engagement_held`, `mediation_conducted`). Post-outcome fields (`agreement_reached`, `post_event_engagement`, `outcome_available_date`, `claim_status`, `paid_claim_amount`, `incurred_claim_amount`, `assessed_loss_amount`, `repair_cost`, `related_event_id`) are strictly excluded from pre-event stratification.

---

## 2. Analytical Findings & Non-Parametric Evidence

Every continuous distribution analysed here fails normality under Shapiro-Wilk and skewness diagnostics (`p < 1e-6`), justifying rank-based non-parametric tests (Spearman $\rho$, Mann-Whitney $U$ with rank-biserial $r$, Kruskal-Wallis $H$ with $\varepsilon^2$), Chi-Square $\chi^2$ with Cramér's $V$, Wilson 95% confidence intervals for proportions, and 1,000-resample bootstrap percentile 95% confidence intervals.

### View 1 — Multi-Campus Contagion Exposure (`sasria_contagion_exposure.png`)
- **Normality Diagnostic (`sasm_monthly_campus_weak_pos`, $n = 264$):** Shapiro-Wilk $W = 0.2971, p = 1.63 \times 10^{-30}$, skewness $= 5.52$ (severely non-normal).
- **Historical Synchronization (`SASM 2015–16` HSRC, 11 universities × 24 months):**
  - Across all $\binom{11}{2} = 55$ campus pairs, monthly escalation-tweet waves show strong cross-campus synchronization with **median pairwise Spearman $\rho = 0.667$** (IQR $[0.563, 0.734]$).
  - Top synchronized pair: **UWC–UFS**, Spearman $\rho = 0.979$ ($95\%$ Fisher-$z$ CI $[0.950, 0.991], p = 1.36 \times 10^{-16}$).
  - **Concurrent Exposure Peak:** In **October 2015** (`2015-10`, `#FeesMustFall`), **11 of 11** tracked universities simultaneously crossed $\ge 5$ escalation-flagged posts/month (`8/11` again in `2016-09` and `2016-10`), aligning with multi-city SCAD 2015–16 education wave markers.
  - **Co-Occurrence vs. Volume Coupling:** The number of simultaneously active campuses correlates strongly with national monthly escalation volume ($\rho = 0.868, 95\%$ CI $[0.715, 0.942], p = 3.87 \times 10^{-8}$).
- **Simulated 26-University Weekly Panel (`protest_incidents_clean.csv`, `synthetic_data = True`):** Cross-university weekly incident co-occurrence exhibits positive clustering (median pairwise Spearman $\rho = 0.181$, IQR $[0.132, 0.249]$).
- **Stewardship Takeaway:** For a national insurer and higher-education risk pool, campus protest risk is **systemically correlated rather than independent**—early warning triggers at one campus signal heightened near-term contagion exposure across peer institutions.

### View 2 — 72-Hour Calibrated Disruption Probabilities (`sasria_72h_calibration.png`)
- **Real-Mode Pipeline Evaluation (`artifacts/campus_day.csv`, `n = 7,249` SASM campus-days + 8-event `scad_campus_events_2015_2016.csv` bridge):**
  - **Normality Diagnostic (`campus_day_risk_score`, $n = 7,249$):** Shapiro-Wilk $W = 0.4052$ (5,000-row subsample), $p = 5.99 \times 10^{-84}$, skewness $= 4.07$ (severely non-normal).
  - **72-Hour Empirical Triage Gradient ($21$ forward 72h SCAD-bridge incident windows; baseline 72h rate $= 0.29\%, 95\%$ Wilson CI $[0.19\%, 0.44\%]$):**
    - **Low (`0–24`, $n = 6,929$):** $0.26\%$ ($k = 18$, Wilson $95\%$ CI $[0.16\%, 0.41\%]$; $0.90\times$ baseline)
    - **Medium (`25–49`, $n = 219$):** $1.37\%$ ($k = 3$, Wilson $95\%$ CI $[0.47\%, 3.95\%]$; $4.73\times$ baseline)
    - **High (`50–74`, $n = 95$):** $0.00\%$ ($k = 0$, Wilson $95\%$ CI $[0.00\%, 3.89\%]$)
    - **Critical (`75–100`, $n = 6$):** $0.00\%$ ($k = 0$, Wilson $95\%$ CI $[0.00\%, 39.03\%]$)
  - **Discrimination & Calibration (Real Mode):**
    - Across bands: $\chi^2 = 9.35, \text{dof} = 3, p = 0.0249$, Cramér's $V = 0.036$.
    - Continuous score separation (days followed by a 72h SCAD-bridge window vs. quiet days): Mann-Whitney $U = 89,929.5, p = 0.0665$, rank-biserial $r = 0.185$ (mean risk $8.97$ vs. $3.53$).
    - Platt logistic calibration (`coef = 0.695, intercept = -5.894`) achieves **Brier score $= 0.0029$** across 7,249 campus-days.
  - **Sparse-Bridge Caveat:** Because `scad_campus_events_2015_2016.csv` contains only $8$ city-to-campus SCAD education markers (`21` total 72h campus-day windows and $k = 0$ across the $95$ `High` and $6$ `Critical` days, yielding wide Wilson upper bounds of $3.89\%$ and $39.03\%$), real-mode upper-tail calibration power is inherently limited by the sparsity of historical campus-level ground-truth event dates.
- **Controlled Synthetic Validation Benchmark (`src/synth.py`, `n = 7,854` campus-days, `243` incident windows, baseline `3.09%`):**
  - Under denser simulated campus incidents (`use_synthetic=True`), the exact same `0.40 E + 0.25 V + 0.20 N + 0.15 H` score cleanly separates **Low** ($1.37\%$, $n = 5,040$) $\to$ **Medium** ($4.51\%$, $n = 2,085$) $\to$ **High** ($10.44\%$, $n = 699$) $\to$ **Critical** ($23.33\%$, $n = 30$; **Critical vs. Low lift $= 17.04\times$**, 1,000-resample bootstrap $95\%$ CI $[6.38\times, 30.30\times]$; $\chi^2 = 230.84, V = 0.171$; Mann-Whitney $r = 0.461, p = 1.90 \times 10^{-34}$; Platt `coef = 4.334, intercept = -4.803`, Brier $= 0.0290$).
- **Stewardship Takeaway:** The transparent composite risk score triggers early mediation outreach when multi-signal risk rises into `Medium`/`High`/`Critical`, while honestly disclosing real-mode SCAD event-date sparsity and never forecasting Rand insurance payouts.

### View 3 — Academic Calendar Risk Windows (`sasria_calendar_windows.png`)
- **Normality Diagnostics:** Monthly Datathon incident counts ($n = 180$ campus-system months: Shapiro-Wilk $W = 0.9293, p = 1.10 \times 10^{-7}$, skewness $= 0.96$) and operational `funding_delays_count` ($n = 21,449$: Shapiro-Wilk $W = 0.7906, p = 1.86 \times 10^{-62}$, skewness $= 2.45$) are non-normal.
- **Three Peak Stewardship Windows (`protest_incidents_clean.csv`, `synthetic_data = True`):**
  1. **Feb–Mar Registration Peak:** Median **$251.0$ incidents/month** (Feb $218.0$, Mar $267.0$); academic disruption reaches **$53.1\%–53.7\%$** and property damage **$22.8\%–23.5\%$**.
  2. **Mar–Apr NSFAS Allowance & Funding Delays:** Elevated carry-over into April (**$185.0$ median incidents/month**, **$51.7\%$** disruption, **$22.0\%$** property damage).
  3. **Sep–Oct Annual Fee Announcements:** Secondary surge (**$119.5$ median incidents/month**; **$50.9\%–51.3\%$** disruption, **$17.5\%–18.7\%$** property damage) vs. **$101.0$** median incidents/month and **$46.3\%$** disruption in baseline/recess months (July drops to $42.0$ incidents/month and $32.6\%$ disruption).
  - **Kruskal-Wallis across 4 mutually exclusive calendar phases:** $H = 93.67, \varepsilon^2 = 0.515, p = 3.57 \times 10^{-20}$.
- **Operational Funding Stress (`university_operations_clean.csv`, `synthetic_data = True`):**
  - `Registration` records median **$902.0$** funding delays/campus-month (IQR $[556, 1,431]$) vs. `Lectures` (**$528.0$**), `Examinations` (**$532.0$**), and `Recess` (**$405.0$**): **Kruskal-Wallis $H = 2,702.72, \varepsilon^2 = 0.126, p \approx 0$**.
- **Historical Corroboration (`SASM 2015–16` HSRC):** Known-campus escalation tweets mirror the **Mar–Apr** wave ($97$ escalation posts in April) and explode during **Sep–Oct** ($254$ in September, $1,095$ in October, $314$ in November).
- **Stewardship Takeaway:** Preventive dialogue capacity, NSFAS disbursement triage, and campus asset protection should be pre-positioned ahead of **Feb–Mar**, **Mar–Apr**, and **Sep–Oct**.

### View 4 — De-Escalation Lift (`sasria_deescalation_lift.png`)
- **Pre-Event Dialogue Tiers (`protest_incidents_clean.csv` + `sasria_claims_by_event.csv`, $n = 25,000$, `synthetic_data = True`, STRICTLY pre-event `prior_engagement_held` & `mediation_conducted`):**
  - **No Prior Engagement ($n = 7,118$):** Academic disruption $= 51.97\%$ ($[50.81\%, 53.13\%]$), Property damage $= 26.14\%$ ($[25.14\%, 27.18\%]$), Simulated asset-claim incidence $= 20.78\%$ ($[19.85\%, 21.74\%]$), Mean teaching days lost $= 1.70$ (median $1.0$).
  - **Prior Engagement Only ($n = 15,502$):** Academic disruption $= 49.61\%$ ($[48.82\%, 50.39\%]$), Property damage $= 18.19\%$ ($[17.59\%, 18.81\%]$), Asset-claim incidence $= 14.64\%$ ($[14.09\%, 15.20\%]$), Mean teaching days lost $= 1.49$ (median $0.0$).
  - **Prior Engagement + Mediation ($n = 2,380$):** Academic disruption $= 48.57\%$ ($[46.57\%, 50.58\%]$), Property damage $= 13.40\%$ ($[12.09\%, 14.83\%]$), Asset-claim incidence $= 10.59\%$ ($[9.41\%, 11.89\%]$), Mean teaching days lost $= 1.37$ (median $0.0$).
  - **Statistical Tests:**
    - Property damage across 3 tiers: $\chi^2 = 264.42, \text{dof} = 2, p = 3.82 \times 10^{-58}$, Cramér's $V = 0.103$.
    - **Mediation + Prior Engagement vs. No Prior Engagement:** **$-48.7\%$ relative reduction in property damage** ($-12.74$ percentage points; 1,000-resample bootstrap $95\%$ CI $[-53.9\%, -43.0\%]$) and **$-49.0\%$ relative reduction in simulated asset-claim incidence** ($20.78\% \to 10.59\%$; $\chi^2 = 194.22, p = 6.70 \times 10^{-43}$).
    - Academic disruption reduction (any dialogue vs. none): $-2.50$ pp ($95\%$ bootstrap CI $[-3.84, -1.12]$ pp; $\chi^2 = 13.59, p = 0.0011$).
    - Teaching days lost (non-normal: Shapiro-Wilk $W = 0.706, p = 4.41 \times 10^{-69}$, skewness $= 2.30$): Mann-Whitney $U = 8,997,337.0, p = 1.20 \times 10^{-6}$, rank-biserial $r = 0.062$.
- **Historical Counterfactual (`SCAD South Africa 1990–2017`, real historical $n = 1,133$):**
  - Events met with state/security repression (`repress > 0`, $n = 191$) escalated in **$35.60\%$** ($95\%$ Wilson CI $[29.16\%, 42.62\%]$) of cases vs. **$8.17\%$** ($95\%$ Wilson CI $[6.59\%, 10.10\%]$) without repression ($n = 942$) — a **$4.36\times$ escalation lift** (1,000-resample bootstrap $95\%$ CI $[3.23\times, 5.73\times]$; $\chi^2 = 104.60, p = 1.49 \times 10^{-24}$, Cramér's $V = 0.304$).
  - Event duration (Shapiro-Wilk $W = 0.331, p = 2.47 \times 10^{-53}$, skewness $= 6.83$) was also significantly longer under repression (mean $5.97$ vs. $3.91$ days; Mann-Whitney $U = 100,623.0, p = 0.0019$, rank-biserial $r = 0.119$).
- **Stewardship Takeaway:** Both historical South African conflict records and the Datathon simulation converge on the same risk-management lesson: **early, pre-event SRC–management dialogue and structured mediation substantially lower property-damage and asset-loss exposure**, whereas heavy-handed security/repressive responses are associated with multi-fold escalation and longer standoffs.

---

## 3. Notebook 1 (`notebooks/CampusAccompany_AI.ipynb`) Integration API

```python
from sasria_risk import run_sasria_risk_suite

sasria_results = run_sasria_risk_suite(
    root=ROOT,                  # repo root Path (auto-resolved if None)
    campus_day=cd,              # DataFrame with risk, band, incident_next3 (optional; falls back if None)
    config=CFG,                 # dict with risk_cal (optional; falls back if None)
    figures_dir=FIG_DIR,        # defaults to ROOT / "outputs" / "figures"
    use_synthetic=False,        # True forces full in-memory synthetic fallback
    seed=42,
    n_boot=1000,
)
```

Returned keys: `mode`, `using_synthetic_fallback`, `provenance`, `guardrails`, `figures` (`contagion_exposure`, `calibration_72h`, `calendar_windows`, `deescalation_lift`), and `metrics`.
