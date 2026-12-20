"""
sasria_risk.py — Sasria Risk & Actuarial Stewardship Context Module.

Provides four non-parametric, leakage-guarded analytical views and 300-DPI
publication figures for CampusAccompany AI:
  1. Multi-campus contagion exposure across South African universities
  2. 72-hour calibrated disruption probabilities across risk bands
  3. Academic calendar risk windows (Feb–Mar registration, Mar–Apr NSFAS delays,
     Sep–Oct annual fee announcements)
  4. De-escalation lift (strictly pre-event SRC/management dialogue vs absence
     of dialogue, paired with historical SCAD repression vs non-repression)

Scientific honesty & governance guardrails:
  - Explicitly distinguishes real historical datasets (SCAD 1990–2017,
    SASM 2015–16 HSRC Twitter archive) from Datathon simulation tables
    (synthetic_data = True).
  - Uses ONLY pre-event indicators (prior_engagement_held, mediation_conducted)
    for pre-event dialogue evaluation; NEVER uses post-outcome fields
    (agreement_reached, outcome_available_date, claim_status, paid_claim_amount,
    related_event_id) as pre-event predictors.
  - Never claims to predict exact Rand insurance payout amounts or repair costs,
    and never scores or profiles individual students.
  - Falls back cleanly in-memory to synthetic equivalents (via src/synth.py and
    deterministic generators) when data/cleaned/ files are absent or
    use_synthetic=True, never writing into data/raw/ or overwriting data/cleaned/.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd
import seaborn as sns
from scipy import stats

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import campus_lib as cl
from synth import make_synthetic

# Institutional visual palette matching notebooks/CampusAccompany_AI.ipynb
PALETTE = {
    "ink": "#1f2a44",
    "accent": "#e4572e",
    "teal": "#17a398",
    "gold": "#f2a541",
    "grey": "#8d99ae",
    "soft": "#dfe6ee",
    "slate": "#4a5568",
}

BAND_ORDER = ["Low", "Medium", "High", "Critical"]
BAND_COLORS = {
    "Low": PALETTE["teal"],
    "Medium": PALETTE["gold"],
    "High": PALETTE["accent"],
    "Critical": "#9b1c1c",
}

FALLBACK_RISK_CAL = {"coef": 4.333820618170455, "intercept": -4.802932114795955}

LEAKAGE_QUARANTINED_COLUMNS = [
    "agreement_reached",
    "post_event_engagement",
    "outcome_available_date",
    "claim_status",
    "paid_claim_amount",
    "incurred_claim_amount",
    "assessed_loss_amount",
    "repair_cost",
    "related_event_id",
]

REQUIRED_CLEANED_FILES = [
    "scad_events_clean.csv",
    "scad_ops_clean.csv",
    "sasm_monthly_campus_summary.csv",
    "protest_incidents_clean.csv",
    "sasria_claims_by_event.csv",
    "university_operations_clean.csv",
    "location_reference_clean.csv",
]


def _apply_plot_style() -> None:
    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update(
        {
            "figure.dpi": 120,
            "savefig.dpi": 300,
            "axes.titleweight": "bold",
            "axes.titlesize": 11.5,
            "axes.labelsize": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "font.size": 9.5,
            "axes.prop_cycle": plt.cycler(
                color=[
                    PALETTE["ink"],
                    PALETTE["accent"],
                    PALETTE["teal"],
                    PALETTE["gold"],
                    PALETTE["grey"],
                ]
            ),
        }
    )


def resolve_project_root(root: str | Path | None = None) -> Path:
    """Resolve repository root dynamically regardless of cwd (root vs notebooks/)."""
    if root is not None:
        return Path(root).resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "src").is_dir() and (cwd / "data").is_dir():
        return cwd
    if (cwd.parent / "src").is_dir() and (cwd.parent / "data").is_dir():
        return cwd.parent
    return _SRC_DIR.parent


# ---------------------------------------------------------------------------
# Statistical helpers (Normality diagnostics, Non-parametric tests, 95% CIs)
# ---------------------------------------------------------------------------

def check_normality(values: Any, name: str = "", seed: int = 42) -> dict[str, Any]:
    """Run Shapiro-Wilk (capped at 5,000 deterministic points) + skewness/kurtosis."""
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n < 3:
        return {
            "name": name,
            "n": n,
            "shapiro_stat": float("nan"),
            "shapiro_p": float("nan"),
            "skewness": float("nan"),
            "kurtosis": float("nan"),
            "is_normal": False,
        }
    if np.all(arr == arr[0]):
        return {
            "name": name,
            "n": n,
            "shapiro_stat": 1.0,
            "shapiro_p": 1.0,
            "skewness": 0.0,
            "kurtosis": 0.0,
            "is_normal": False,
        }
    sample = arr
    if n > 5000:
        rng = np.random.default_rng(seed)
        idx = rng.choice(n, size=5000, replace=False)
        sample = arr[idx]
    stat, pval = stats.shapiro(sample)
    skew = float(stats.skew(arr, bias=False))
    kurt = float(stats.kurtosis(arr, bias=False))
    is_norm = bool(pval >= 0.05 and abs(skew) < 1.0)
    return {
        "name": name,
        "n": n,
        "shapiro_n": int(sample.size),
        "shapiro_stat": float(stat),
        "shapiro_p": float(pval),
        "skewness": skew,
        "kurtosis": kurt,
        "is_normal": is_norm,
    }


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float, float]:
    """Exact Wilson score interval for a binomial proportion."""
    if n <= 0:
        return 0.0, 0.0, 0.0
    k = max(0, min(int(k), int(n)))
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    lo = 0.0 if k == 0 else min(p, max(0.0, center - half))
    hi = 1.0 if k == n else max(p, min(1.0, center + half))
    return float(p), float(lo), float(hi)


def spearman_ci(x: Any, y: Any, z: float = 1.959963984540054) -> dict[str, float]:
    """Spearman rank correlation with Fisher-z 95% confidence interval."""
    xa = np.asarray(x, dtype=float)
    ya = np.asarray(y, dtype=float)
    mask = np.isfinite(xa) & np.isfinite(ya)
    xa, ya = xa[mask], ya[mask]
    n = int(xa.size)
    if n < 4 or np.std(xa) == 0 or np.std(ya) == 0:
        return {"n": n, "rho": 0.0, "p_value": 1.0, "ci_low": 0.0, "ci_high": 0.0}
    rho, pval = stats.spearmanr(xa, ya)
    rho = float(rho)
    clipped = max(-0.999999, min(0.999999, rho))
    fz = 0.5 * math.log((1.0 + clipped) / (1.0 - clipped))
    se = 1.0 / math.sqrt(max(n - 3, 1))
    lo = math.tanh(fz - z * se)
    hi = math.tanh(fz + z * se)
    return {
        "n": n,
        "rho": rho,
        "p_value": float(pval),
        "ci_low": float(lo),
        "ci_high": float(hi),
    }


def mann_whitney_with_r(x: Any, y: Any) -> dict[str, float]:
    """Two-sided Mann-Whitney U test + rank-biserial correlation r."""
    xa = np.asarray(x, dtype=float)
    ya = np.asarray(y, dtype=float)
    xa = xa[np.isfinite(xa)]
    ya = ya[np.isfinite(ya)]
    n1, n2 = int(xa.size), int(ya.size)
    if n1 == 0 or n2 == 0:
        return {
            "n1": n1,
            "n2": n2,
            "u_stat": 0.0,
            "p_value": 1.0,
            "rank_biserial_r": 0.0,
            "median_1": 0.0,
            "median_2": 0.0,
        }
    u_stat, pval = stats.mannwhitneyu(xa, ya, alternative="two-sided")
    # Signed rank-biserial: positive when group 1 tends larger than group 2
    r_rb = float((2.0 * u_stat) / (n1 * n2) - 1.0)
    return {
        "n1": n1,
        "n2": n2,
        "u_stat": float(u_stat),
        "p_value": float(pval),
        "rank_biserial_r": r_rb,
        "median_1": float(np.median(xa)),
        "median_2": float(np.median(ya)),
        "mean_1": float(np.mean(xa)),
        "mean_2": float(np.mean(ya)),
    }


def kruskal_with_eps2(groups: list[np.ndarray]) -> dict[str, float]:
    """Kruskal-Wallis H test + epsilon-squared effect size."""
    clean_groups = [np.asarray(g, dtype=float) for g in groups if len(g) > 0]
    clean_groups = [g[np.isfinite(g)] for g in clean_groups if np.isfinite(g).any()]
    k = len(clean_groups)
    n_tot = sum(int(g.size) for g in clean_groups)
    if k < 2 or n_tot <= k:
        return {"k": k, "n": n_tot, "h_stat": 0.0, "p_value": 1.0, "epsilon_sq": 0.0}
    h_stat, pval = stats.kruskal(*clean_groups)
    eps2 = max(0.0, min(1.0, float((h_stat - k + 1) / (n_tot - k))))
    return {
        "k": int(k),
        "n": int(n_tot),
        "h_stat": float(h_stat),
        "p_value": float(pval),
        "epsilon_sq": eps2,
    }


def chi2_with_cramers_v(table: np.ndarray) -> dict[str, float]:
    """Pearson Chi-Square test of independence + Cramer's V (safe on sparse/empty margins)."""
    arr = np.asarray(table, dtype=float)
    row_mask = arr.sum(axis=1) > 0
    col_mask = arr.sum(axis=0) > 0
    arr_nz = arr[np.ix_(row_mask, col_mask)]
    n_tot = float(arr.sum())
    if arr_nz.shape[0] < 2 or arr_nz.shape[1] < 2 or arr_nz.sum() <= 0:
        return {"n": int(n_tot), "chi2": 0.0, "dof": 0, "p_value": 1.0, "cramers_v": 0.0}
    chi2, pval, dof, _ = stats.chi2_contingency(arr_nz)
    n = float(arr_nz.sum())
    min_dim = max(min(arr_nz.shape) - 1, 1)
    v = math.sqrt(chi2 / (n * min_dim)) if n > 0 else 0.0
    return {
        "n": int(n),
        "chi2": float(chi2),
        "dof": int(dof),
        "p_value": float(pval),
        "cramers_v": float(v),
    }


def bootstrap_diff_ci(
    a: Any, b: Any, stat: str = "mean", n_boot: int = 1000, seed: int = 42
) -> dict[str, float]:
    """Bootstrap percentile 95% CI for difference (a - b) and relative change."""
    xa = np.asarray(a, dtype=float)
    xb = np.asarray(b, dtype=float)
    xa = xa[np.isfinite(xa)]
    xb = xb[np.isfinite(xb)]
    if xa.size == 0 or xb.size == 0:
        return {"diff": 0.0, "ci_low": 0.0, "ci_high": 0.0, "rel_change": 0.0}
    rng = np.random.default_rng(seed)
    fn = np.mean if stat == "mean" else np.median
    obs_a, obs_b = float(fn(xa)), float(fn(xb))
    diffs = np.empty(n_boot, dtype=float)
    rels = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        sa = fn(xa[rng.integers(0, xa.size, size=xa.size)])
        sb = fn(xb[rng.integers(0, xb.size, size=xb.size)])
        diffs[i] = sa - sb
        rels[i] = (sa - sb) / sb if sb != 0 else 0.0
    return {
        "val_a": obs_a,
        "val_b": obs_b,
        "diff": obs_a - obs_b,
        "ci_low": float(np.percentile(diffs, 2.5)),
        "ci_high": float(np.percentile(diffs, 97.5)),
        "rel_change": (obs_a - obs_b) / obs_b if obs_b != 0 else 0.0,
        "rel_ci_low": float(np.percentile(rels, 2.5)),
        "rel_ci_high": float(np.percentile(rels, 97.5)),
    }


def bootstrap_rate_lift_ci(
    k_high: int, n_high: int, k_low: int, n_low: int, n_boot: int = 1000, seed: int = 42
) -> dict[str, float]:
    """1,000-resample bootstrap percentile 95% CI for rate difference and lift ratio."""
    if n_high <= 0 or n_low <= 0:
        return {
            "rate_high": 0.0,
            "rate_low": 0.0,
            "rate_diff": 0.0,
            "diff_ci_low": 0.0,
            "diff_ci_high": 0.0,
            "lift_ratio": 0.0,
            "lift_ci_low": 0.0,
            "lift_ci_high": 0.0,
        }
    p_hi = min(1.0, max(0.0, k_high / n_high))
    p_lo = min(1.0, max(0.0, k_low / n_low))
    rng = np.random.default_rng(seed)
    hi_draws = rng.binomial(n=n_high, p=p_hi, size=n_boot) / n_high
    lo_draws = rng.binomial(n=n_low, p=p_lo, size=n_boot) / n_low
    diff_draws = hi_draws - lo_draws
    if p_lo > 0:
        ratio_draws = hi_draws / np.maximum(lo_draws, 1e-6)
        lift_ratio = float(p_hi / p_lo)
        lift_lo = float(np.percentile(ratio_draws, 2.5))
        lift_hi = float(np.percentile(ratio_draws, 97.5))
    else:
        lift_ratio = 0.0
        lift_lo = 0.0
        lift_hi = 0.0
    return {
        "rate_high": float(p_hi),
        "rate_low": float(p_lo),
        "rate_diff": float(p_hi - p_lo),
        "diff_ci_low": float(np.percentile(diff_draws, 2.5)),
        "diff_ci_high": float(np.percentile(diff_draws, 97.5)),
        "lift_ratio": lift_ratio,
        "lift_ci_low": lift_lo,
        "lift_ci_high": lift_hi,
    }


# ---------------------------------------------------------------------------
# In-memory synthetic fallback dataset builders (zero disk writes to data/)
# ---------------------------------------------------------------------------

def _build_synthetic_campus_day(seed: int = 42) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build in-memory campus_day table + risk_cal from src/synth.py."""
    tw_raw, ev = make_synthetic(seed=seed)
    df = tw_raw.copy()
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], format="mixed", errors="coerce")
    df = df.dropna(subset=["Timestamp"]).copy()
    df["date"] = df["Timestamp"].dt.normalize()
    df["clean_text"] = df["Actual_tweet"].map(cl.normalise_text)
    df["campus"] = df["gt_campus"].where(df["gt_campus"].isin(cl.CAMPUSES), "Unknown")
    em = df["clean_text"].map(cl.emotion_scores)
    df["neg"] = em.map(cl.negativity)
    # Deterministic proxy probabilities matching tweet escalation signal
    wl = df["clean_text"].map(cl.weak_label)
    df["p_esc"] = np.clip(0.08 + 0.72 * wl + 0.15 * df["neg"], 0.01, 0.99)
    global_rate = float(df["gt_escalation"].mean())
    cd = cl.campus_day_table(df, thr=0.50, global_rate=global_rate)
    sc = cl.fit_risk_scaler(cd)
    scores, comp = cl.risk_score(cd, sc)
    cd = pd.concat([cd, comp], axis=1)
    cd["risk"] = scores
    cd["band"] = cd["risk"].map(cl.band)

    ev_dates = {
        c: sorted(pd.to_datetime(g["date"]).dt.normalize().unique())
        for c, g in ev.groupby("campus")
    }
    inc_next3 = np.zeros(len(cd), dtype=int)
    for idx, row in cd.iterrows():
        c_dates = ev_dates.get(row["campus"], [])
        d0 = pd.Timestamp(row["date"])
        if any(0 <= (ed - d0).days <= 3 for ed in c_dates):
            inc_next3[idx] = 1
    cd["incident_next3"] = inc_next3

    from sklearn.linear_model import LogisticRegression
    if cd["incident_next3"].nunique() == 2:
        lr = LogisticRegression(C=1.0).fit(cd[["risk"]].values / 100.0, cd["incident_next3"].values)
        risk_cal = {"coef": float(lr.coef_[0][0]), "intercept": float(lr.intercept_[0])}
    else:
        risk_cal = dict(FALLBACK_RISK_CAL)
    cfg = {"risk_cal": risk_cal, "using_synthetic": True, "global_rate": global_rate}
    return cd, cfg


def _build_synthetic_cleaned_bundle(seed: int = 42) -> dict[str, pd.DataFrame]:
    """Generate in-memory synthetic tables matching data/cleaned/ schemas."""
    rng = np.random.default_rng(seed)
    tw_raw, ev = make_synthetic(seed=seed)
    tw_raw["Timestamp"] = pd.to_datetime(tw_raw["Timestamp"], format="mixed", errors="coerce")
    tw_raw = tw_raw.dropna(subset=["Timestamp"]).copy()
    tw_raw["year_month"] = tw_raw["Timestamp"].dt.strftime("%Y-%m")
    tw_raw["clean_text"] = tw_raw["Actual_tweet"].map(cl.normalise_text)
    tw_raw["weak_pos"] = tw_raw["clean_text"].map(cl.weak_label)
    sasm_monthly = (
        tw_raw.groupby(["year_month", "gt_campus", "Campaign"])
        .agg(
            n_tweets=("Actual_tweet", "count"),
            n_weak_pos=("weak_pos", "sum"),
        )
        .reset_index()
        .rename(columns={"gt_campus": "campus", "Campaign": "campaign"})
    )

    # Synthetic SCAD historical events
    n_scad = 600
    scad_dates = pd.to_datetime("1995-01-01") + pd.to_timedelta(
        rng.integers(0, 22 * 365, size=n_scad), unit="D"
    )
    repress = rng.choice([0, 1, 2], size=n_scad, p=[0.83, 0.13, 0.04])
    p_esc = np.where(repress > 0, 0.35, 0.08)
    esc_flag = rng.random(n_scad) < p_esc
    esc_val = np.where(esc_flag, rng.integers(1, 5, size=n_scad), 0)
    dur = np.where(
        repress > 0,
        rng.integers(1, 14, size=n_scad),
        rng.integers(1, 6, size=n_scad),
    )
    scad_df = pd.DataFrame(
        {
            "eventid": 5600001 + np.arange(n_scad),
            "startdate_iso": scad_dates.strftime("%Y-%m-%d"),
            "stmo": scad_dates.month,
            "styr": scad_dates.year,
            "duration": dur,
            "repress": repress,
            "escalation": esc_val,
            "npart": rng.choice([1, 2, 3, 4, 5], size=n_scad, p=[0.1, 0.15, 0.35, 0.3, 0.1]),
            "ndeath": np.where(repress == 2, rng.integers(1, 4, size=n_scad), 0),
            "sublocal": 1,
            "is_education_issue": rng.random(n_scad) < 0.08,
            "has_education_domain_09": rng.random(n_scad) < 0.05,
            "education_candidate_flag": (scad_dates.year >= 2015) & (rng.random(n_scad) < 0.15),
            "elocal": rng.choice(
                ["Cape Town", "Johannesburg", "Pretoria", "Durban", "Grahamstown"], size=n_scad
            ),
            "synthetic_data": True,
        }
    )

    # Synthetic location reference (26 universities, 52 campuses)
    uni_ids = [f"UNI_{i:02d}" for i in range(1, 27)]
    cam_rows = []
    for i, uid in enumerate(uni_ids):
        for j in range(2):
            cam_rows.append(
                {
                    "campus_id": f"CAM_{i*2 + j + 1:03d}",
                    "university_id": uid,
                    "university_name": f"SA University {i+1}",
                    "campus_name": f"Campus {j+1}",
                    "province": ["Gauteng", "Western Cape", "KwaZulu-Natal", "Eastern Cape", "Free State"][i % 5],
                }
            )
    loc_df = pd.DataFrame(cam_rows)

    # Synthetic Datathon protest_incidents + sasria_claims_by_event + university_operations
    n_inc = 6000
    months = rng.choice(
        np.arange(1, 13),
        size=n_inc,
        p=[0.08, 0.14, 0.16, 0.12, 0.08, 0.05, 0.03, 0.05, 0.08, 0.09, 0.07, 0.05],
    )
    years = rng.integers(2015, 2026, size=n_inc)
    days = rng.integers(1, 28, size=n_inc)
    inc_dates = pd.to_datetime(
        [f"{y:04d}-{m:02d}-{d:02d}" for y, m, d in zip(years, months, days)]
    )
    cam_pick = rng.integers(0, len(loc_df), size=n_inc)
    prior_eng = rng.random(n_inc) < 0.72
    med_cond = prior_eng & (rng.random(n_inc) < 0.13)

    # Calendar + dialogue risk structure
    reg_boost = np.isin(months, [2, 3, 4]).astype(float) * 0.05
    fee_boost = np.isin(months, [9, 10]).astype(float) * 0.03
    p_disrupt = 0.50 + reg_boost + fee_boost - 0.025 * prior_eng - 0.015 * med_cond
    p_dmg = 0.24 + reg_boost - 0.08 * prior_eng - 0.05 * med_cond
    disrupt = rng.random(n_inc) < np.clip(p_disrupt, 0.05, 0.95)
    prop_dmg = rng.random(n_inc) < np.clip(p_dmg, 0.03, 0.90)
    td_lost = np.where(disrupt, rng.integers(1, 8, size=n_inc), 0)

    inc_df = pd.DataFrame(
        {
            "event_id": [f"EVT_{i:06d}" for i in range(1, n_inc + 1)],
            "university_id": loc_df["university_id"].values[cam_pick],
            "campus_id": loc_df["campus_id"].values[cam_pick],
            "event_start_date": inc_dates.strftime("%Y-%m-%d"),
            "prior_engagement_held": prior_eng,
            "mediation_conducted": med_cond,
            "academic_disruption": disrupt,
            "property_damage_occurred": prop_dmg,
            "teaching_days_lost": td_lost,
            "campus_id_valid": True,
            "synthetic_data": True,
        }
    )

    claim_mask = prop_dmg & (rng.random(n_inc) < 0.80)
    clm_df = pd.DataFrame(
        {
            "event_id": inc_df.loc[claim_mask, "event_id"].values,
            "campus_id": inc_df.loc[claim_mask, "campus_id"].values,
            "campus_id_valid": True,
            "n_claims": rng.choice([1, 2], size=int(claim_mask.sum()), p=[0.8, 0.2]),
            "n_claim_lines": rng.integers(2, 12, size=int(claim_mask.sum())),
            "synthetic_data": True,
        }
    )

    # Operations panel
    op_months = pd.date_range("2018-01-01", "2025-12-01", freq="MS")
    op_rows = []
    period_map = {
        1: "Registration",
        2: "Registration",
        3: "Registration",
        4: "Lectures",
        5: "Examinations",
        6: "Recess",
        7: "Recess",
        8: "Lectures",
        9: "Lectures",
        10: "Lectures",
        11: "Examinations",
        12: "Recess",
    }
    for _, cr in loc_df.iterrows():
        for dt in op_months:
            m = dt.month
            base_del = 950 if m in (1, 2, 3) else (540 if m in (4, 5, 8, 9, 10, 11) else 410)
            op_rows.append(
                {
                    "university_id": cr["university_id"],
                    "campus_id": cr["campus_id"],
                    "reporting_month": dt.strftime("%Y-%m-%d"),
                    "academic_period": period_map[m],
                    "funding_delays_count": int(max(20, rng.normal(base_del, base_del * 0.28))),
                    "campus_id_valid": True,
                    "synthetic_data": True,
                }
            )
    ops_df = pd.DataFrame(op_rows)

    return {
        "scad_events": scad_df,
        "sasm_monthly": sasm_monthly,
        "protest_incidents": inc_df,
        "sasria_claims_by_event": clm_df,
        "university_operations": ops_df,
        "location_reference": loc_df,
    }


def _load_datasets(
    root: Path,
    cleaned_dir: Path | None = None,
    use_synthetic: bool = False,
    seed: int = 42,
) -> tuple[dict[str, pd.DataFrame], bool]:
    """Load data/cleaned/ datasets or fall back cleanly in-memory."""
    cdir = cleaned_dir or (root / "data" / "cleaned")
    all_present = all((cdir / fn).is_file() for fn in REQUIRED_CLEANED_FILES)
    if use_synthetic or not all_present:
        return _build_synthetic_cleaned_bundle(seed=seed), True

    scad_ev = pd.read_csv(cdir / "scad_events_clean.csv", low_memory=False)
    sasm_m = pd.read_csv(cdir / "sasm_monthly_campus_summary.csv", low_memory=False)
    inc = pd.read_csv(cdir / "protest_incidents_clean.csv", low_memory=False)
    clm = pd.read_csv(cdir / "sasria_claims_by_event.csv", low_memory=False)
    ops = pd.read_csv(cdir / "university_operations_clean.csv", low_memory=False)
    loc = pd.read_csv(cdir / "location_reference_clean.csv", low_memory=False)

    # Mandatory hygiene filters per Schema Contract & Data Dictionary
    if "sublocal" in scad_ev.columns:
        scad_ev = scad_ev[scad_ev["sublocal"] == 1].copy()
    if "campus_id_valid" in inc.columns:
        inc = inc[inc["campus_id_valid"] == True].copy()  # noqa: E712
    if "campus_id_valid" in clm.columns:
        clm = clm[clm["campus_id_valid"] == True].copy()  # noqa: E712
    if "campus_id_valid" in ops.columns:
        ops = ops[ops["campus_id_valid"] == True].copy()  # noqa: E712

    return {
        "scad_events": scad_ev,
        "sasm_monthly": sasm_m,
        "protest_incidents": inc,
        "sasria_claims_by_event": clm,
        "university_operations": ops,
        "location_reference": loc,
    }, False


# ---------------------------------------------------------------------------
# View 1: Multi-Campus Contagion Exposure
# ---------------------------------------------------------------------------

def analyze_contagion_exposure(
    data: dict[str, pd.DataFrame],
    fig_path: Path,
    using_synthetic_fallback: bool,
    seed: int = 42,
) -> dict[str, Any]:
    sasm = data["sasm_monthly"].copy()
    scad = data["scad_events"].copy()
    inc = data["protest_incidents"].copy()

    sasm_k = sasm[sasm["campus"] != "Unknown"].copy()
    sasm_agg = (
        sasm_k.groupby(["year_month", "campus"], as_index=False)["n_weak_pos"]
        .sum()
    )
    piv_sasm = sasm_agg.pivot(index="year_month", columns="campus", values="n_weak_pos").fillna(0.0)
    # Order campuses by total escalation volume descending
    campus_order = piv_sasm.sum().sort_values(ascending=False).index.tolist()
    piv_sasm = piv_sasm[campus_order]

    # Normality diagnostic on campus monthly counts
    norm_sasm = check_normality(piv_sasm.values.ravel(), name="sasm_monthly_campus_weak_pos", seed=seed)

    # Pairwise Spearman correlation across 11 campuses
    corr_mat = piv_sasm.corr(method="spearman")
    pair_rows = []
    cols = list(piv_sasm.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            res = spearman_ci(piv_sasm[cols[i]].values, piv_sasm[cols[j]].values)
            pair_rows.append({"c1": cols[i], "c2": cols[j], **res})
    pair_df = pd.DataFrame(pair_rows).sort_values("rho", ascending=False)
    med_rho = float(pair_df["rho"].median()) if len(pair_df) else 0.0
    iqr_rho = (
        float(pair_df["rho"].quantile(0.25)),
        float(pair_df["rho"].quantile(0.75)),
    ) if len(pair_df) else (0.0, 0.0)
    top_pair = pair_df.iloc[0].to_dict() if len(pair_df) else {}

    # Wave synchronicity: concurrent active campuses (>= 5 escalation posts/mo) vs total national escalation volume
    active_campuses = (piv_sasm >= 5).sum(axis=1)
    nat_esc_vol = piv_sasm.sum(axis=1)
    sync_spearman = spearman_ci(active_campuses.values, nat_esc_vol.values)

    # Datathon sim weekly cross-university co-occurrence (26 universities, synthetic_data=True)
    inc["dt"] = pd.to_datetime(inc["event_start_date"], errors="coerce")
    inc["week"] = inc["dt"].dt.to_period("W").astype(str)
    wk_uni = inc.groupby(["week", "university_id"]).size().unstack(fill_value=0)
    wk_corr = wk_uni.corr(method="spearman").values
    wk_vals = wk_corr[np.triu_indices_from(wk_corr, k=1)]
    wk_vals = wk_vals[np.isfinite(wk_vals)]
    sim_med_rho = float(np.median(wk_vals)) if wk_vals.size else 0.0
    sim_iqr = (
        float(np.percentile(wk_vals, 25)),
        float(np.percentile(wk_vals, 75)),
    ) if wk_vals.size else (0.0, 0.0)

    # SCAD 2015-2016 education markers
    scad["dt"] = pd.to_datetime(scad["startdate_iso"], errors="coerce")
    edu_mask = (
        scad.get("is_education_issue", pd.Series(False, index=scad.index)).fillna(False).astype(bool)
        | scad.get("has_education_domain_09", pd.Series(False, index=scad.index)).fillna(False).astype(bool)
        | scad.get("education_candidate_flag", pd.Series(False, index=scad.index)).fillna(False).astype(bool)
    )
    scad_1516 = scad[(scad["styr"].isin([2015, 2016])) & edu_mask].copy()
    scad_1516["ym"] = scad_1516["dt"].dt.strftime("%Y-%m")
    scad_ym_counts = scad_1516.groupby("ym").size().to_dict()

    # Plot 1: 2-panel institutional contagion figure
    _apply_plot_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.8), gridspec_kw={"width_ratios": [1.05, 1.15]})

    mask_upper = np.triu(np.ones_like(corr_mat, dtype=bool), k=1)
    sns.heatmap(
        corr_mat,
        mask=mask_upper,
        ax=ax1,
        cmap="YlOrRd",
        vmin=0.0,
        vmax=1.0,
        annot=True,
        fmt=".2f",
        annot_kws={"size": 7.5},
        linewidths=0.5,
        cbar_kws={"label": "Spearman ρ (monthly escalation waves)", "shrink": 0.85},
    )
    src_tag_hist = "Synthetic Fallback" if using_synthetic_fallback else "SASM 2015–16 HSRC (Real Historical)"
    ax1.set_title(f"Cross-Campus Wave Synchronization ({src_tag_hist})")
    ax1.set_xlabel("")
    ax1.set_ylabel("")
    ax1.tick_params(axis="x", rotation=42)
    for lbl in ax1.get_xticklabels():
        lbl.set_horizontalalignment("right")
    ax1.tick_params(axis="y", rotation=0)
    ax1.text(
        0.98,
        0.96,
        f"Median pairwise ρ = {med_rho:.2f}\nIQR [{iqr_rho[0]:.2f}, {iqr_rho[1]:.2f}]\n"
        f"Top pair: {top_pair.get('c1', '')}–{top_pair.get('c2', '')}\n"
        f"ρ = {top_pair.get('rho', 0):.2f} (95% CI {top_pair.get('ci_low', 0):.2f}–{top_pair.get('ci_high', 0):.2f})",
        transform=ax1.transAxes,
        ha="right",
        va="top",
        fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="white", edgecolor=PALETTE["soft"], alpha=0.95),
    )

    x_idx = np.arange(len(piv_sasm.index))
    bar_colors = [
        PALETTE["accent"] if c >= 6 else (PALETTE["gold"] if c >= 3 else PALETTE["teal"])
        for c in active_campuses.values
    ]
    ax2.bar(x_idx, active_campuses.values, color=bar_colors, alpha=0.88, label="Campuses with ≥5 escalation posts")
    ax2.set_ylabel("Simultaneously Active Universities (of 11)", color=PALETTE["ink"])
    ax2.set_ylim(0, 15.8)
    ax2.set_xticks(x_idx[::2])
    ax2.set_xticklabels(piv_sasm.index[::2], rotation=38, ha="right", fontsize=8.5)

    ax2_r = ax2.twinx()
    ax2_r.spines["top"].set_visible(False)
    ax2_r.plot(
        x_idx,
        nat_esc_vol.values,
        color=PALETTE["ink"],
        marker="o",
        markersize=4,
        linewidth=2.0,
        label="Total escalation posts (11 campuses)",
    )
    ax2_r.set_ylabel("Monthly Escalation-Flagged Posts", color=PALETTE["ink"])
    ax2_r.set_ylim(0, max(float(nat_esc_vol.max()) * 1.38, 10.0))

    # Overlay SCAD 2015-16 education-wave months
    for i, ym in enumerate(piv_sasm.index):
        if ym in scad_ym_counts:
            ax2.scatter(
                [i],
                [active_campuses.iloc[i] + 0.55],
                marker="D",
                s=44,
                color="#7f1d1d",
                zorder=5,
                label="SCAD edu event month" if ym == min(scad_ym_counts) else "",
            )

    ax2.set_title("Multi-Campus Contagion Co-Occurrence Timeline (2015–2016)")
    ax2.text(
        0.02,
        0.97,
        f"Active campuses vs volume: ρ = {sync_spearman['rho']:.2f} "
        f"(95% CI {sync_spearman['ci_low']:.2f}–{sync_spearman['ci_high']:.2f}, p={sync_spearman['p_value']:.1e})\n"
        f"Datathon Sim (26 unis, synthetic_data=True): weekly median ρ = {sim_med_rho:.2f} "
        f"(IQR [{sim_iqr[0]:.2f}, {sim_iqr[1]:.2f}])",
        transform=ax2.transAxes,
        ha="left",
        va="top",
        fontsize=8.0,
        bbox=dict(boxstyle="round,pad=0.32", facecolor="white", edgecolor=PALETTE["soft"], alpha=0.95),
    )

    # Combined legend cleanly placed in whitespace above low months
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    by_lbl = dict(zip(l1 + l2, h1 + h2))
    ax2.legend(by_lbl.values(), by_lbl.keys(), loc="upper left", bbox_to_anchor=(0.01, 0.80), fontsize=7.8, frameon=True)

    fig.suptitle(
        "Sasria View 1 — Multi-Campus Contagion Exposure & Synchronous Protest Waves",
        fontsize=13,
        fontweight="bold",
        color=PALETTE["ink"],
        y=1.01,
    )
    fig.text(
        0.5,
        -0.01,
        "Early-warning systemic risk stewardship indicator only (no Rand payout prediction, no individual student profiling). "
        f"Historical: {src_tag_hist} + SCAD | Sim: Datathon 26-university weekly panel.",
        ha="center",
        fontsize=8.3,
        color=PALETTE["slate"],
    )
    fig.tight_layout()
    fig.savefig(fig_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    peak_month = str(active_campuses.idxmax()) if len(active_campuses) else ""
    return {
        "normality_sasm_monthly": norm_sasm,
        "sasm_median_pairwise_rho": med_rho,
        "sasm_iqr_pairwise_rho": list(iqr_rho),
        "sasm_top_pair": top_pair,
        "active_campuses_vs_volume_spearman": sync_spearman,
        "peak_concurrent_month": peak_month,
        "peak_concurrent_campuses": int(active_campuses.max()) if len(active_campuses) else 0,
        "datathon_sim_26uni_weekly_median_rho": sim_med_rho,
        "datathon_sim_26uni_weekly_iqr": list(sim_iqr),
        "scad_2015_2016_edu_months": scad_ym_counts,
    }


# ---------------------------------------------------------------------------
# View 2: 72-Hour Calibrated Disruption Probabilities
# ---------------------------------------------------------------------------

def analyze_72h_calibration(
    campus_day: pd.DataFrame,
    config: dict[str, Any],
    fig_path: Path,
    using_synthetic_cd: bool,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    cd = campus_day.copy()
    if "band" not in cd.columns:
        cd["band"] = cd["risk"].map(cl.band)
    if "incident_next3" not in cd.columns:
        raise ValueError("campus_day must contain 'incident_next3' column for 72h calibration.")

    cd["incident_next3"] = cd["incident_next3"].astype(int)
    norm_risk = check_normality(cd["risk"].values, name="campus_day_risk_score", seed=seed)

    total_n = int(len(cd))
    total_k = int(cd["incident_next3"].sum())
    base_rate, base_lo, base_hi = wilson_ci(total_k, total_n)

    band_stats = {}
    for b in BAND_ORDER:
        sub = cd[cd["band"] == b]
        nb = int(len(sub))
        kb = int(sub["incident_next3"].sum())
        p, lo, hi = wilson_ci(kb, nb)
        band_stats[b] = {
            "n": nb,
            "k": kb,
            "rate": p,
            "ci_low": lo,
            "ci_high": hi,
            "lift_vs_baseline": float(p / base_rate) if base_rate > 0 and nb > 0 else 0.0,
        }

    # Bootstrap 95% CIs for High vs Low and Critical vs Low lifts
    low_s = band_stats["Low"]
    high_s = band_stats["High"]
    crit_s = band_stats["Critical"]
    boot_high_vs_low = bootstrap_rate_lift_ci(
        high_s["k"], high_s["n"], low_s["k"], low_s["n"], n_boot=n_boot, seed=seed
    )
    boot_crit_vs_low = bootstrap_rate_lift_ci(
        crit_s["k"], crit_s["n"], low_s["k"], low_s["n"], n_boot=n_boot, seed=seed + 1
    )

    # Mann-Whitney U: risk score on days WITH vs WITHOUT incident in next 72h
    pos_risk = cd.loc[cd["incident_next3"] == 1, "risk"].values
    neg_risk = cd.loc[cd["incident_next3"] == 0, "risk"].values
    mw_risk = mann_whitney_with_r(pos_risk, neg_risk)

    # Chi-Square across 4 risk bands
    ct_band = np.array([[band_stats[b]["k"], max(band_stats[b]["n"] - band_stats[b]["k"], 0)] for b in BAND_ORDER])
    chi2_band = chi2_with_cramers_v(ct_band)

    # Continuous Platt curve from risk_cal
    rc = (config or {}).get("risk_cal") or dict(FALLBACK_RISK_CAL)
    coef = float(rc.get("coef", FALLBACK_RISK_CAL["coef"]))
    intercept = float(rc.get("intercept", FALLBACK_RISK_CAL["intercept"]))
    logits = intercept + coef * (cd["risk"].values / 100.0)
    p_pred = 1.0 / (1.0 + np.exp(-np.clip(logits, -30.0, 30.0)))
    brier = float(np.mean((p_pred - cd["incident_next3"].values) ** 2))

    # Binned empirical reliability points (6 bins across [0, 100])
    bins = [0, 15, 25, 37.5, 50, 75, 101]
    cd["_rbin"] = pd.cut(cd["risk"], bins=bins, right=False)
    rel_rows = []
    for interval, grp in cd.groupby("_rbin", observed=False):
        if len(grp) == 0:
            continue
        k_b = int(grp["incident_next3"].sum())
        n_b = int(len(grp))
        p_b, lo_b, hi_b = wilson_ci(k_b, n_b)
        mid_r = float(grp["risk"].mean())
        p_platt_b = float(1.0 / (1.0 + math.exp(-(intercept + coef * (mid_r / 100.0)))))
        rel_rows.append(
            {
                "bin": str(interval),
                "mean_risk": mid_r,
                "n": n_b,
                "k": k_b,
                "empirical_rate": p_b,
                "ci_low": lo_b,
                "ci_high": hi_b,
                "platt_pred": p_platt_b,
            }
        )

    # Plot 2: 2-panel 72h calibration figure
    _apply_plot_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.0, 5.6))

    x_b = np.arange(len(BAND_ORDER))
    rates = np.array([band_stats[b]["rate"] * 100.0 for b in BAND_ORDER], dtype=float)
    err_lo = np.clip(np.array([(band_stats[b]["rate"] - band_stats[b]["ci_low"]) * 100.0 for b in BAND_ORDER], dtype=float), 0.0, None)
    err_hi = np.clip(np.array([(band_stats[b]["ci_high"] - band_stats[b]["rate"]) * 100.0 for b in BAND_ORDER], dtype=float), 0.0, None)
    colors_b = [BAND_COLORS[b] for b in BAND_ORDER]

    ax1.bar(x_b, rates, color=colors_b, alpha=0.88, width=0.58, edgecolor=PALETTE["ink"], linewidth=0.7)
    ax1.errorbar(
        x_b, rates, yerr=[err_lo, err_hi], fmt="none", ecolor=PALETTE["ink"], elinewidth=1.6, capsize=5, zorder=5
    )
    ax1.axhline(base_rate * 100.0, color=PALETTE["ink"], linestyle="--", linewidth=1.3, label=f"Baseline 72h rate ({base_rate:.1%})")
    for i, b in enumerate(BAND_ORDER):
        bs = band_stats[b]
        top_y = max(bs["ci_high"] * 100.0 + 0.9, base_rate * 100.0 + 1.2)
        lift_txt = f"{bs['lift_vs_baseline']:.1f}×" if bs["lift_vs_baseline"] > 0 else "0.0×"
        ax1.text(
            i,
            top_y,
            f"{bs['rate']:.1%}\n({lift_txt} base)\nn={bs['n']:,}",
            ha="center",
            va="bottom",
            fontsize=8.3,
            fontweight="bold" if b in ("High", "Critical") else "normal",
            color=PALETTE["ink"],
        )
    ax1.set_xticks(x_b)
    ax1.set_xticklabels([f"{b}\n({lo}–{hi-1})" for (lo, hi, b) in cl.BANDS])
    ax1.set_ylabel("Observed 72h Disruption Incidence (%)")
    ax1.set_ylim(0, max([r + h for r, h in zip(rates, err_hi)] + [12.0]) * 1.28)
    ax1.set_title("72-Hour Disruption Probability by Risk Band (Wilson 95% CI)")
    ax1.legend(loc="upper left", fontsize=8.5)
    ax1.text(
        0.02,
        0.84,
        f"χ² = {chi2_band['chi2']:.1f}, Cramér's V = {chi2_band['cramers_v']:.3f} (p={chi2_band['p_value']:.1e})\n"
        f"Critical vs Low lift: {boot_crit_vs_low['lift_ratio']:.1f}× "
        f"(95% boot CI {boot_crit_vs_low['lift_ci_low']:.1f}–{boot_crit_vs_low['lift_ci_high']:.1f}×)",
        transform=ax1.transAxes,
        va="top",
        fontsize=8.2,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="white", edgecolor=PALETTE["soft"], alpha=0.95),
    )

    # Panel 2: Continuous Platt calibration curve + binned observed points
    r_grid = np.linspace(0, 100, 200)
    p_grid = 1.0 / (1.0 + np.exp(-np.clip(intercept + coef * (r_grid / 100.0), -30, 30))) * 100.0
    ax2.plot(r_grid, p_grid, color=PALETTE["ink"], linewidth=2.2, label="Platt logistic calibration curve")
    if rel_rows:
        rx = [r["mean_risk"] for r in rel_rows]
        ry = [r["empirical_rate"] * 100.0 for r in rel_rows]
        rlo = np.clip(np.array([(r["empirical_rate"] - r["ci_low"]) * 100.0 for r in rel_rows], dtype=float), 0.0, None)
        rhi = np.clip(np.array([(r["ci_high"] - r["empirical_rate"]) * 100.0 for r in rel_rows], dtype=float), 0.0, None)
        ax2.errorbar(
            rx,
            ry,
            yerr=[rlo, rhi],
            fmt="o",
            color=PALETTE["accent"],
            ecolor=PALETTE["accent"],
            markersize=6.5,
            capsize=4,
            linewidth=1.5,
            label="Binned observed 72h rate (Wilson 95% CI)",
            zorder=5,
        )
    for lo, hi, bname in cl.BANDS:
        ax2.axvspan(lo, min(hi, 100), color=BAND_COLORS[bname], alpha=0.06)
    ax2.set_xlabel("Composite Campus-Day Risk Score (0–100)")
    ax2.set_ylabel("Calibrated 72h Disruption Probability (%)")
    ax2.set_xlim(0, 100)
    ax2.set_ylim(0, max(p_grid.max(), max([r["ci_high"] * 100 for r in rel_rows] or [30])) * 1.15)
    ax2.set_title("Continuous 72h Probability Calibration & Discrimination")
    ax2.legend(loc="upper left", fontsize=8.4)
    ax2.text(
        0.03,
        0.78,
        f"Brier score = {brier:.4f} (base rate {base_rate:.1%})\n"
        f"Mann-Whitney U (incident vs quiet): r = {mw_risk['rank_biserial_r']:.3f} (p={mw_risk['p_value']:.1e})\n"
        "Scope: 72h disruption probability ONLY — zero Rand payout forecasts",
        transform=ax2.transAxes,
        va="top",
        fontsize=8.2,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#fffaf0", edgecolor=PALETTE["gold"], alpha=0.95),
    )

    src_cd = "Synthetic Campus-Day Fallback" if using_synthetic_cd else "CampusAccompany Pipeline (artifacts/campus_day.csv)"
    fig.suptitle(
        "Sasria View 2 — 72-Hour Calibrated Disruption Probability & Asset-Stewardship Triage",
        fontsize=13,
        fontweight="bold",
        color=PALETTE["ink"],
        y=1.01,
    )
    fig.text(
        0.5,
        -0.01,
        f"Source: {src_cd} (n={total_n:,} campus-days, {total_k:,} 72h incident windows). "
        "Designed strictly for preventive dialogue & campus readiness; never predicts Rand claim payouts.",
        ha="center",
        fontsize=8.3,
        color=PALETTE["slate"],
    )
    fig.tight_layout()
    fig.savefig(fig_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    return {
        "normality_risk_score": norm_risk,
        "total_campus_days": total_n,
        "total_72h_incident_windows": total_k,
        "baseline_72h_rate": base_rate,
        "baseline_72h_ci": [base_lo, base_hi],
        "band_stats": band_stats,
        "bootstrap_high_vs_low_1000": boot_high_vs_low,
        "bootstrap_critical_vs_low_1000": boot_crit_vs_low,
        "chi2_across_bands": chi2_band,
        "mann_whitney_risk_incident_vs_quiet": mw_risk,
        "platt_risk_cal": {"coef": coef, "intercept": intercept},
        "brier_score": brier,
        "reliability_bins": rel_rows,
    }


# ---------------------------------------------------------------------------
# View 3: Academic Calendar Risk Windows
# ---------------------------------------------------------------------------

def analyze_calendar_windows(
    data: dict[str, pd.DataFrame],
    fig_path: Path,
    using_synthetic_fallback: bool,
    seed: int = 42,
) -> dict[str, Any]:
    inc = data["protest_incidents"].copy()
    ops = data["university_operations"].copy()
    sasm = data["sasm_monthly"].copy()

    inc["dt"] = pd.to_datetime(inc["event_start_date"], errors="coerce")
    inc = inc.dropna(subset=["dt"]).copy()
    inc["month"] = inc["dt"].dt.month
    inc["ym"] = inc["dt"].dt.to_period("M").astype(str)

    # Monthly incident panel across all years (Datathon sim, synthetic_data=True)
    monthly_panel = (
        inc.groupby(["ym", "month"], as_index=False)
        .agg(
            n_events=("event_id", "count"),
            disrupt_rate=("academic_disruption", "mean"),
            dmg_rate=("property_damage_occurred", "mean"),
            mean_days_lost=("teaching_days_lost", "mean"),
        )
    )

    def _cal_phase(m: int) -> str:
        if m in (2, 3):
            return "Feb–Mar: Registration"
        if m == 4:
            return "Apr: NSFAS Delay Tail"
        if m in (9, 10):
            return "Sep–Oct: Fee Announcements"
        return "Other Months"

    monthly_panel["phase"] = monthly_panel["month"].map(_cal_phase)
    phase_order = [
        "Feb–Mar: Registration",
        "Apr: NSFAS Delay Tail",
        "Sep–Oct: Fee Announcements",
        "Other Months",
    ]
    norm_monthly = check_normality(monthly_panel["n_events"].values, name="monthly_incident_counts", seed=seed)
    kw_incidents = kruskal_with_eps2(
        [monthly_panel.loc[monthly_panel["phase"] == p, "n_events"].values for p in phase_order]
    )

    # Monthly aggregated profile across 1..12 with Wilson 95% CIs for disruption & damage rates
    m_summary = []
    for m in range(1, 13):
        sub = inc[inc["month"] == m]
        nm = int(len(sub))
        kd = int(sub["academic_disruption"].sum())
        kg = int(sub["property_damage_occurred"].sum())
        pd_r, pd_lo, pd_hi = wilson_ci(kd, nm)
        pg_r, pg_lo, pg_hi = wilson_ci(kg, nm)
        med_ev = float(monthly_panel.loc[monthly_panel["month"] == m, "n_events"].median()) if nm else 0.0
        m_summary.append(
            {
                "month": m,
                "n_events": nm,
                "median_events_per_month": med_ev,
                "disrupt_rate": pd_r,
                "disrupt_ci": [pd_lo, pd_hi],
                "damage_rate": pg_r,
                "damage_ci": [pg_lo, pg_hi],
            }
        )
    m_df = pd.DataFrame(m_summary)

    # University Operations stress across academic_period (Kruskal-Wallis H + epsilon^2)
    ops_clean = ops.dropna(subset=["funding_delays_count", "academic_period"]).copy()
    norm_ops = check_normality(ops_clean["funding_delays_count"].values, name="ops_funding_delays_count", seed=seed)
    ap_order = ["Registration", "Lectures", "Examinations", "Recess"]
    ap_present = [p for p in ap_order if p in ops_clean["academic_period"].unique()]
    kw_ops = kruskal_with_eps2(
        [ops_clean.loc[ops_clean["academic_period"] == p, "funding_delays_count"].values for p in ap_present]
    )
    ops_period_stats = {
        p: {
            "n": int((ops_clean["academic_period"] == p).sum()),
            "median_funding_delays": float(ops_clean.loc[ops_clean["academic_period"] == p, "funding_delays_count"].median()),
            "q25": float(ops_clean.loc[ops_clean["academic_period"] == p, "funding_delays_count"].quantile(0.25)),
            "q75": float(ops_clean.loc[ops_clean["academic_period"] == p, "funding_delays_count"].quantile(0.75)),
        }
        for p in ap_present
    }

    # Historical SASM 2015-16 monthly corroboration
    sasm_k = sasm[sasm["campus"] != "Unknown"].copy()
    sasm_k["cal_month"] = sasm_k["year_month"].astype(str).str.slice(5, 7).astype(int)
    sasm_cal = (
        sasm_k.groupby("cal_month", as_index=False)
        .agg(n_tweets=("n_tweets", "sum"), n_weak_pos=("n_weak_pos", "sum"))
    )
    all_m = pd.DataFrame({"cal_month": range(1, 13)})
    sasm_cal = all_m.merge(sasm_cal, on="cal_month", how="left").fillna(0)

    # Plot 3: 2-panel calendar risk windows
    _apply_plot_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.8))

    months_lbl = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    xm = np.arange(1, 13)

    # Shaded peak risk windows on ax1
    ax1.axvspan(1.55, 3.35, color=PALETTE["accent"], alpha=0.12, label="Feb–Mar: Registration")
    ax1.axvspan(2.85, 4.45, color=PALETTE["gold"], alpha=0.14, label="Mar–Apr: NSFAS Delays")
    ax1.axvspan(8.55, 10.45, color=PALETTE["teal"], alpha=0.13, label="Sep–Oct: Fee Announcements")

    ax1.bar(xm, m_df["median_events_per_month"], color=PALETTE["ink"], alpha=0.78, width=0.58, label="Median incidents / month")
    ax1.set_xticks(xm)
    ax1.set_xticklabels(months_lbl)
    ax1.set_ylabel("Median Monthly Incidents (Datathon Sim)")
    ax1.set_ylim(0, max(m_df["median_events_per_month"].max() * 1.50, 10))

    ax1_r = ax1.twinx()
    ax1_r.spines["top"].set_visible(False)
    ax1_r.plot(xm, m_df["disrupt_rate"] * 100, color=PALETTE["accent"], marker="o", linewidth=2.0, label="Academic disruption (%)")
    ax1_r.plot(xm, m_df["damage_rate"] * 100, color="#7f1d1d", marker="s", linestyle="--", linewidth=1.8, label="Property damage (%)")
    ax1_r.set_ylabel("Disruption / Property Damage Rate (%)")
    ax1_r.set_ylim(0, 88)

    sim_src = "Synthetic Fallback" if using_synthetic_fallback else "Datathon Sim (synthetic_data=True)"
    ax1.set_title(f"Academic Calendar Risk Windows ({sim_src})")
    ax1.text(
        0.98,
        0.97,
        f"Kruskal-Wallis (4 calendar phases):\nH = {kw_incidents['h_stat']:.1f}, ε² = {kw_incidents['epsilon_sq']:.3f} (p={kw_incidents['p_value']:.1e})",
        transform=ax1.transAxes,
        ha="right",
        va="top",
        fontsize=8.0,
        bbox=dict(boxstyle="round,pad=0.30", facecolor="white", edgecolor=PALETTE["soft"], alpha=0.95),
    )
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1_r.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", bbox_to_anchor=(0.01, 0.99), fontsize=7.4, ncol=2, frameon=True)

    # Panel 2: Operational Funding Delays by Academic Period + Historical SASM monthly confirmation
    ap_medians = [ops_period_stats[p]["median_funding_delays"] for p in ap_present]
    ap_q25 = np.clip(np.array([ops_period_stats[p]["median_funding_delays"] - ops_period_stats[p]["q25"] for p in ap_present], dtype=float), 0.0, None)
    ap_q75 = np.clip(np.array([ops_period_stats[p]["q75"] - ops_period_stats[p]["median_funding_delays"] for p in ap_present], dtype=float), 0.0, None)
    xp = np.arange(len(ap_present))
    ap_colors = [PALETTE["accent"] if p == "Registration" else PALETTE["teal"] if p == "Lectures" else PALETTE["grey"] for p in ap_present]

    ax2.bar(xp, ap_medians, color=ap_colors, alpha=0.88, width=0.52, edgecolor=PALETTE["ink"], linewidth=0.7)
    ax2.errorbar(xp, ap_medians, yerr=[ap_q25, ap_q75], fmt="none", ecolor=PALETTE["ink"], elinewidth=1.5, capsize=5)
    for i, p in enumerate(ap_present):
        ax2.text(
            i,
            ops_period_stats[p]["q75"] + 25,
            f"med={ops_period_stats[p]['median_funding_delays']:.0f}\nn={ops_period_stats[p]['n']:,}",
            ha="center",
            va="bottom",
            fontsize=8.2,
            fontweight="bold" if p == "Registration" else "normal",
        )
    ax2.set_xticks(xp)
    ax2.set_xticklabels(ap_present)
    ax2.set_ylabel("Funding Delays per Campus-Month (Median & IQR)")
    ax2.set_ylim(0, max([ops_period_stats[p]["q75"] for p in ap_present] or [1000]) * 1.48)
    ax2.set_title("Operational Funding Stress by Academic Phase")
    ax2.text(
        0.98,
        0.97,
        f"Kruskal-Wallis H = {kw_ops['h_stat']:.1f}, ε² = {kw_ops['epsilon_sq']:.3f} (p={kw_ops['p_value']:.1e})",
        transform=ax2.transAxes,
        ha="right",
        va="top",
        fontsize=8.1,
        bbox=dict(boxstyle="round,pad=0.30", facecolor="white", edgecolor=PALETTE["soft"], alpha=0.95),
    )

    # Inset showing historical SASM 2015-16 monthly confirmation (Mar-Apr & Sep-Oct)
    ax_in = ax2.inset_axes([0.50, 0.56, 0.46, 0.31])
    ax_in.bar(sasm_cal["cal_month"], sasm_cal["n_weak_pos"], color=PALETTE["ink"], alpha=0.82)
    ax_in.axvspan(2.6, 4.4, color=PALETTE["gold"], alpha=0.22)
    ax_in.axvspan(8.6, 10.4, color=PALETTE["teal"], alpha=0.22)
    ax_in.set_xticks([2, 4, 6, 8, 10, 12])
    ax_in.set_xticklabels(["Feb", "Apr", "Jun", "Aug", "Oct", "Dec"], fontsize=7.2)
    ax_in.tick_params(axis="y", labelsize=7.2)
    ax_in.set_title("Historical SASM 2015–16 Esc. Tweets", fontsize=8.0, fontweight="bold")
    ax_in.spines["top"].set_visible(False)
    ax_in.spines["right"].set_visible(False)

    fig.suptitle(
        "Sasria View 3 — Academic Calendar Risk Windows & Operational Funding Stress",
        fontsize=13,
        fontweight="bold",
        color=PALETTE["ink"],
        y=1.01,
    )
    fig.text(
        0.5,
        -0.01,
        "Highlights peak stewardship readiness windows: Feb–Mar registration, Mar–Apr NSFAS delays, and Sep–Oct annual fee announcements.",
        ha="center",
        fontsize=8.3,
        color=PALETTE["slate"],
    )
    fig.tight_layout()
    fig.savefig(fig_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    phase_medians = {
        p: float(monthly_panel.loc[monthly_panel["phase"] == p, "n_events"].median())
        for p in phase_order
        if (monthly_panel["phase"] == p).any()
    }
    return {
        "normality_monthly_incidents": norm_monthly,
        "kruskal_calendar_phases_incidents": kw_incidents,
        "calendar_phase_median_monthly_events": phase_medians,
        "monthly_profile": m_summary,
        "normality_ops_funding_delays": norm_ops,
        "kruskal_ops_academic_period": kw_ops,
        "ops_period_stats": ops_period_stats,
        "sasm_historical_calendar_totals": sasm_cal.to_dict(orient="records"),
    }


# ---------------------------------------------------------------------------
# View 4: De-Escalation Lift (Pre-Event Dialogue vs Absence & Historical SCAD)
# ---------------------------------------------------------------------------

def analyze_deescalation_lift(
    data: dict[str, pd.DataFrame],
    fig_path: Path,
    using_synthetic_fallback: bool,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    inc = data["protest_incidents"].copy()
    clm = data["sasria_claims_by_event"].copy()
    scad = data["scad_events"].copy()

    # Safe 1:0..1 event-level join (NEVER join raw claim lines directly)
    clm_dedup = clm.drop_duplicates(subset=["event_id"])[["event_id", "n_claims", "n_claim_lines"]]
    inc_j = inc.merge(clm_dedup, on="event_id", how="left")
    inc_j["has_claim"] = inc_j["n_claims"].notna().astype(int)

    # STRICT LEAKAGE GUARDRAIL: use ONLY pre-event event_start_date indicators
    pe = inc_j["prior_engagement_held"].fillna(False).astype(bool)
    med = inc_j["mediation_conducted"].fillna(False).astype(bool)

    tier = np.where(
        ~pe & ~med,
        "No Prior Engagement",
        np.where(pe & med, "Prior Engagement + Mediation", "Prior Engagement Only"),
    )
    inc_j["dialogue_tier"] = tier
    tier_order = ["No Prior Engagement", "Prior Engagement Only", "Prior Engagement + Mediation"]

    tier_stats = {}
    for t in tier_order:
        sub = inc_j[inc_j["dialogue_tier"] == t]
        nt = int(len(sub))
        kd = int(sub["academic_disruption"].sum())
        kg = int(sub["property_damage_occurred"].sum())
        kc = int(sub["has_claim"].sum())
        pd_r, pd_lo, pd_hi = wilson_ci(kd, nt)
        pg_r, pg_lo, pg_hi = wilson_ci(kg, nt)
        pc_r, pc_lo, pc_hi = wilson_ci(kc, nt)
        tier_stats[t] = {
            "n": nt,
            "disruption": {"k": kd, "rate": pd_r, "ci_low": pd_lo, "ci_high": pd_hi},
            "property_damage": {"k": kg, "rate": pg_r, "ci_low": pg_lo, "ci_high": pg_hi},
            "claim_incidence": {"k": kc, "rate": pc_r, "ci_low": pc_lo, "ci_high": pc_hi},
            "teaching_days_lost_mean": float(sub["teaching_days_lost"].mean()) if nt else 0.0,
            "teaching_days_lost_median": float(sub["teaching_days_lost"].median()) if nt else 0.0,
        }

    # Chi-Square + Cramer's V across the 3 pre-event tiers
    chi2_dmg = chi2_with_cramers_v(
        np.array([[tier_stats[t]["property_damage"]["k"], tier_stats[t]["n"] - tier_stats[t]["property_damage"]["k"]] for t in tier_order])
    )
    chi2_dis = chi2_with_cramers_v(
        np.array([[tier_stats[t]["disruption"]["k"], tier_stats[t]["n"] - tier_stats[t]["disruption"]["k"]] for t in tier_order])
    )
    chi2_clm = chi2_with_cramers_v(
        np.array([[tier_stats[t]["claim_incidence"]["k"], tier_stats[t]["n"] - tier_stats[t]["claim_incidence"]["k"]] for t in tier_order])
    )

    # Non-parametric Mann-Whitney U + 1,000-resample bootstrap CI for Mediation+Dialogue vs No Engagement
    no_eng = inc_j[inc_j["dialogue_tier"] == "No Prior Engagement"]
    full_med = inc_j[inc_j["dialogue_tier"] == "Prior Engagement + Mediation"]
    any_eng = inc_j[inc_j["dialogue_tier"] != "No Prior Engagement"]

    norm_td = check_normality(inc_j["teaching_days_lost"].values, name="teaching_days_lost", seed=seed)
    mw_td_med_vs_none = mann_whitney_with_r(no_eng["teaching_days_lost"].values, full_med["teaching_days_lost"].values)
    boot_dmg_med_vs_none = bootstrap_diff_ci(
        full_med["property_damage_occurred"].astype(float).values,
        no_eng["property_damage_occurred"].astype(float).values,
        stat="mean",
        n_boot=n_boot,
        seed=seed,
    )
    boot_dis_any_vs_none = bootstrap_diff_ci(
        any_eng["academic_disruption"].astype(float).values,
        no_eng["academic_disruption"].astype(float).values,
        stat="mean",
        n_boot=n_boot,
        seed=seed + 2,
    )

    # Historical SCAD South Africa repression vs non-repression contrast (1990–2017)
    scad["repress_bin"] = (scad["repress"] > 0).astype(int)
    scad["esc_bin"] = (scad["escalation"] > 0).astype(int)
    norm_scad_dur = check_normality(scad["duration"].values, name="scad_duration", seed=seed)

    scad_no_rep = scad[scad["repress_bin"] == 0]
    scad_rep = scad[scad["repress_bin"] == 1]

    k0, n0 = int(scad_no_rep["esc_bin"].sum()), int(len(scad_no_rep))
    k1, n1 = int(scad_rep["esc_bin"].sum()), int(len(scad_rep))
    p0_e, lo0_e, hi0_e = wilson_ci(k0, n0)
    p1_e, lo1_e, hi1_e = wilson_ci(k1, n1)
    chi2_scad_esc = chi2_with_cramers_v(np.array([[k0, n0 - k0], [k1, n1 - k1]]))
    mw_scad_dur = mann_whitney_with_r(scad_rep["duration"].values, scad_no_rep["duration"].values)
    boot_scad_esc = bootstrap_rate_lift_ci(k1, n1, k0, n0, n_boot=n_boot, seed=seed + 3)

    # Filtered SCAD npart > 0 & ndeath >= 0 check
    scad_np = scad[scad["npart"] > 0]
    scad_nd = scad[scad["ndeath"] >= 0]
    mw_scad_npart = mann_whitney_with_r(
        scad_np.loc[scad_np["repress_bin"] == 1, "npart"].values,
        scad_np.loc[scad_np["repress_bin"] == 0, "npart"].values,
    )

    # Plot 4: 2-panel De-escalation Lift figure
    _apply_plot_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.8), gridspec_kw={"width_ratios": [1.22, 0.95]})

    metrics_spec = [
        ("disruption", "Academic Disruption (%)", PALETTE["ink"]),
        ("property_damage", "Property Damage (%)", PALETTE["accent"]),
        ("claim_incidence", "Simulated Asset Claim Incidence (%)", PALETTE["gold"]),
    ]
    xt = np.arange(len(tier_order))
    w = 0.25
    for idx_m, (m_key, m_lbl, m_col) in enumerate(metrics_spec):
        vals = [tier_stats[t][m_key]["rate"] * 100.0 for t in tier_order]
        lo_e = np.clip(np.array([(tier_stats[t][m_key]["rate"] - tier_stats[t][m_key]["ci_low"]) * 100.0 for t in tier_order], dtype=float), 0.0, None)
        hi_e = np.clip(np.array([(tier_stats[t][m_key]["ci_high"] - tier_stats[t][m_key]["rate"]) * 100.0 for t in tier_order], dtype=float), 0.0, None)
        pos = xt + (idx_m - 1) * w
        ax1.bar(pos, vals, width=w, color=m_col, alpha=0.88, edgecolor=PALETTE["ink"], linewidth=0.6, label=m_lbl)
        ax1.errorbar(pos, vals, yerr=[lo_e, hi_e], fmt="none", ecolor=PALETTE["ink"], elinewidth=1.3, capsize=3.5)
        for px, val, hi in zip(pos, vals, hi_e):
            ax1.text(px, val + hi + 0.7, f"{val:.1f}%", ha="center", va="bottom", fontsize=7.8, fontweight="bold")

    ax1.set_xticks(xt)
    ax1.set_xticklabels([f"{t}\n(n={tier_stats[t]['n']:,})" for t in tier_order], fontsize=9.0)
    ax1.set_ylabel("Post-Event Outcome Incidence (%, Wilson 95% CI)")
    ax1.set_ylim(0, 74)
    sim_tag = "Synthetic Fallback" if using_synthetic_fallback else "Datathon Sim (synthetic_data=True)"
    ax1.set_title(f"Pre-Event Dialogue Lift — Strictly Pre-Event Indicators ({sim_tag})")
    ax1.legend(loc="upper right", fontsize=7.9, frameon=True)
    ax1.text(
        0.02,
        0.97,
        f"Property damage χ²={chi2_dmg['chi2']:.1f}, V={chi2_dmg['cramers_v']:.3f} (p={chi2_dmg['p_value']:.1e})\n"
        f"Mediation vs None: {boot_dmg_med_vs_none['rel_change']*100:.1f}% dmg\n"
        f"(95% boot CI {boot_dmg_med_vs_none['rel_ci_low']*100:.1f}% to {boot_dmg_med_vs_none['rel_ci_high']*100:.1f}%)\n"
        f"Days lost MW-U p={mw_td_med_vs_none['p_value']:.1e} (r={mw_td_med_vs_none['rank_biserial_r']:.3f})",
        transform=ax1.transAxes,
        va="top",
        fontsize=7.8,
        bbox=dict(boxstyle="round,pad=0.32", facecolor="white", edgecolor=PALETTE["soft"], alpha=0.95),
    )

    # Panel 2: Historical SCAD Repression vs Non-Repression Escalation & Duration
    scad_lbls = [f"No Repression\n(n={n0:,})", f"Security/State\nRepression (n={n1:,})"]
    scad_rates = [p0_e * 100.0, p1_e * 100.0]
    scad_lo = np.clip(np.array([(p0_e - lo0_e) * 100.0, (p1_e - lo1_e) * 100.0], dtype=float), 0.0, None)
    scad_hi = np.clip(np.array([(hi0_e - p0_e) * 100.0, (hi1_e - p1_e) * 100.0], dtype=float), 0.0, None)
    xs = np.arange(2)
    ax2.bar(xs, scad_rates, width=0.52, color=[PALETTE["teal"], "#9b1c1c"], alpha=0.88, edgecolor=PALETTE["ink"], linewidth=0.7)
    ax2.errorbar(xs, scad_rates, yerr=[scad_lo, scad_hi], fmt="none", ecolor=PALETTE["ink"], elinewidth=1.6, capsize=5)
    for i, (r, hi) in enumerate(zip(scad_rates, scad_hi)):
        ax2.text(i, r + hi + 1.0, f"{r:.1f}%", ha="center", va="bottom", fontsize=9.5, fontweight="bold")

    ax2.set_xticks(xs)
    ax2.set_xticklabels(scad_lbls, fontsize=9.2)
    ax2.set_ylabel("Event Escalation Rate (%, Wilson 95% CI)")
    ax2.set_ylim(0, max(scad_rates) * 1.42)
    scad_tag = "Synthetic Fallback" if using_synthetic_fallback else "SCAD South Africa 1990–2017 (Real Historical)"
    ax2.set_title(f"Historical Counterfactual: Repression vs Escalation\n({scad_tag})")
    ax2.text(
        0.03,
        0.96,
        f"Escalation lift under repression: {boot_scad_esc['lift_ratio']:.2f}× "
        f"(95% boot CI {boot_scad_esc['lift_ci_low']:.2f}–{boot_scad_esc['lift_ci_high']:.2f}×)\n"
        f"χ² = {chi2_scad_esc['chi2']:.1f}, Cramér's V = {chi2_scad_esc['cramers_v']:.3f} (p={chi2_scad_esc['p_value']:.1e})\n"
        f"Duration (days): mean {mw_scad_dur['mean_1']:.1f} vs {mw_scad_dur['mean_2']:.1f} "
        f"(MW-U p={mw_scad_dur['p_value']:.1e}, r={mw_scad_dur['rank_biserial_r']:.3f})",
        transform=ax2.transAxes,
        va="top",
        fontsize=8.0,
        bbox=dict(boxstyle="round,pad=0.33", facecolor="#fff5f5", edgecolor=PALETTE["accent"], alpha=0.95),
    )

    fig.suptitle(
        "Sasria View 4 — De-Escalation Lift: Early SRC/Management Dialogue vs Heavy-Handed Repression",
        fontsize=13,
        fontweight="bold",
        color=PALETTE["ink"],
        y=1.01,
    )
    fig.text(
        0.5,
        -0.01,
        "Leakage Guard: Left panel uses ONLY pre-event indicators (prior_engagement_held, mediation_conducted); "
        "post-outcome fields (agreement_reached, claim_status, paid_claim_amount) excluded.",
        ha="center",
        fontsize=8.3,
        color=PALETTE["slate"],
    )
    fig.tight_layout()
    fig.savefig(fig_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    return {
        "tier_stats": tier_stats,
        "chi2_property_damage": chi2_dmg,
        "chi2_academic_disruption": chi2_dis,
        "chi2_claim_incidence": chi2_clm,
        "normality_teaching_days_lost": norm_td,
        "mann_whitney_teaching_days_none_vs_mediation": mw_td_med_vs_none,
        "bootstrap_property_damage_mediation_vs_none": boot_dmg_med_vs_none,
        "bootstrap_disruption_any_dialogue_vs_none": boot_dis_any_vs_none,
        "scad_normality_duration": norm_scad_dur,
        "scad_repression_escalation": {
            "no_repression": {"n": n0, "k": k0, "rate": p0_e, "ci": [lo0_e, hi0_e]},
            "repression": {"n": n1, "k": k1, "rate": p1_e, "ci": [lo1_e, hi1_e]},
            "chi2": chi2_scad_esc,
            "bootstrap_lift": boot_scad_esc,
            "mann_whitney_duration": mw_scad_dur,
            "mann_whitney_npart_filtered": mw_scad_npart,
            "npart_gt0_count": int(len(scad_np)),
            "ndeath_ge0_count": int(len(scad_nd)),
        },
    }


# ---------------------------------------------------------------------------
# Public Entrypoint (importable by Notebook 1 & CLI-executable)
# ---------------------------------------------------------------------------

def run_sasria_risk_suite(
    root: str | Path | None = None,
    campus_day: pd.DataFrame | None = None,
    config: dict[str, Any] | None = None,
    figures_dir: str | Path | None = None,
    cleaned_dir: str | Path | None = None,
    use_synthetic: bool = False,
    seed: int = 42,
    n_boot: int = 1000,
) -> dict[str, Any]:
    """
    Execute all 4 Sasria risk & actuarial stewardship analyses and save 300-DPI PNGs.

    Returns a structured dictionary with:
      - mode, provenance, guardrails
      - figures: dict of saved figure paths
      - metrics: dict of all statistical tests, normality diagnostics, and 95% CIs
    """
    proj_root = resolve_project_root(root)
    fig_dir = Path(figures_dir) if figures_dir is not None else (proj_root / "outputs" / "figures")
    fig_dir.mkdir(parents=True, exist_ok=True)

    cdir = Path(cleaned_dir) if cleaned_dir is not None else (proj_root / "data" / "cleaned")
    data, used_synth_data = _load_datasets(proj_root, cleaned_dir=cdir, use_synthetic=use_synthetic, seed=seed)

    used_synth_cd = False
    if campus_day is None:
        cd_path = proj_root / "artifacts" / "campus_day.csv"
        cfg_path = proj_root / "artifacts" / "config.json"
        if (not use_synthetic) and cd_path.is_file():
            campus_day = pd.read_csv(cd_path)
            if config is None and cfg_path.is_file():
                config = json.loads(cfg_path.read_text(encoding="utf-8"))
            elif config is None:
                config = {"risk_cal": dict(FALLBACK_RISK_CAL)}
        else:
            campus_day, config = _build_synthetic_campus_day(seed=seed)
            used_synth_cd = True
    else:
        if config is None:
            config = {"risk_cal": dict(FALLBACK_RISK_CAL)}

    f_contagion = fig_dir / "sasria_contagion_exposure.png"
    f_cal72 = fig_dir / "sasria_72h_calibration.png"
    f_calendar = fig_dir / "sasria_calendar_windows.png"
    f_deesc = fig_dir / "sasria_deescalation_lift.png"

    m_contagion = analyze_contagion_exposure(data, f_contagion, used_synth_data, seed=seed)
    m_cal72 = analyze_72h_calibration(campus_day, config, f_cal72, used_synth_cd or use_synthetic, n_boot=n_boot, seed=seed)
    m_calendar = analyze_calendar_windows(data, f_calendar, used_synth_data, seed=seed)
    m_deesc = analyze_deescalation_lift(data, f_deesc, used_synth_data, n_boot=n_boot, seed=seed)

    return {
        "mode": "synthetic_fallback" if (used_synth_data or used_synth_cd) else "cleaned_real_plus_datathon_sim",
        "using_synthetic_fallback": bool(used_synth_data or used_synth_cd),
        "provenance": {
            "historical_real": [] if used_synth_data else ["SCAD South Africa (1990–2017)", "SASM 2015–16 (HSRC Twitter Archive)"],
            "datathon_simulation_synthetic_data_true": [] if used_synth_data else [
                "protest_incidents_clean.csv",
                "sasria_claims_by_event.csv",
                "university_operations_clean.csv",
            ],
            "in_memory_synthetic_fallback": bool(used_synth_data or used_synth_cd),
        },
        "guardrails": {
            "no_rand_payout_prediction": True,
            "no_individual_student_profiling": True,
            "pre_event_only_predictors": True,
            "leakage_quarantined_columns_excluded": list(LEAKAGE_QUARANTINED_COLUMNS),
        },
        "figures": {
            "contagion_exposure": str(f_contagion),
            "calibration_72h": str(f_cal72),
            "calendar_windows": str(f_calendar),
            "deescalation_lift": str(f_deesc),
        },
        "metrics": {
            "contagion_exposure": m_contagion,
            "calibration_72h": m_cal72,
            "calendar_windows": m_calendar,
            "deescalation_lift": m_deesc,
        },
    }


def _cli() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Run CampusAccompany AI Sasria Risk & Actuarial Context Suite.")
    parser.add_argument("--root", type=str, default=None, help="Repository root path (auto-detected if omitted).")
    parser.add_argument("--figures-dir", type=str, default=None, help="Output directory for 300-DPI figures.")
    parser.add_argument("--synthetic", action="store_true", help="Force in-memory synthetic fallback mode.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for bootstrap/fallback.")
    args = parser.parse_args()

    res = run_sasria_risk_suite(
        root=args.root,
        figures_dir=args.figures_dir,
        use_synthetic=args.synthetic,
        seed=args.seed,
    )
    print(json.dumps(
        {
            "mode": res["mode"],
            "provenance": res["provenance"],
            "guardrails": res["guardrails"],
            "figures": res["figures"],
            "summary": {
                "contagion_median_rho": round(res["metrics"]["contagion_exposure"]["sasm_median_pairwise_rho"], 4),
                "peak_concurrent_month": res["metrics"]["contagion_exposure"]["peak_concurrent_month"],
                "peak_concurrent_campuses": res["metrics"]["contagion_exposure"]["peak_concurrent_campuses"],
                "calibration_72h_bands": {
                    b: {
                        "n": v["n"],
                        "rate": round(v["rate"], 4),
                        "ci": [round(v["ci_low"], 4), round(v["ci_high"], 4)],
                        "lift_vs_base": round(v["lift_vs_baseline"], 2),
                    }
                    for b, v in res["metrics"]["calibration_72h"]["band_stats"].items()
                },
                "calendar_kw_incidents": {
                    "H": round(res["metrics"]["calendar_windows"]["kruskal_calendar_phases_incidents"]["h_stat"], 2),
                    "eps2": round(res["metrics"]["calendar_windows"]["kruskal_calendar_phases_incidents"]["epsilon_sq"], 4),
                    "p": res["metrics"]["calendar_windows"]["kruskal_calendar_phases_incidents"]["p_value"],
                },
                "calendar_kw_ops_funding": {
                    "H": round(res["metrics"]["calendar_windows"]["kruskal_ops_academic_period"]["h_stat"], 2),
                    "eps2": round(res["metrics"]["calendar_windows"]["kruskal_ops_academic_period"]["epsilon_sq"], 4),
                    "p": res["metrics"]["calendar_windows"]["kruskal_ops_academic_period"]["p_value"],
                },
                "deescalation_property_damage_rates": {
                    t: round(v["property_damage"]["rate"], 4)
                    for t, v in res["metrics"]["deescalation_lift"]["tier_stats"].items()
                },
                "scad_repression_escalation_rates": {
                    "no_repression": round(res["metrics"]["deescalation_lift"]["scad_repression_escalation"]["no_repression"]["rate"], 4),
                    "repression": round(res["metrics"]["deescalation_lift"]["scad_repression_escalation"]["repression"]["rate"], 4),
                    "lift": round(res["metrics"]["deescalation_lift"]["scad_repression_escalation"]["bootstrap_lift"]["lift_ratio"], 2),
                },
            },
        },
        indent=2,
    ))


if __name__ == "__main__":
    _cli()
