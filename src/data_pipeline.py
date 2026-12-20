"""
src/data_pipeline.py — Reproducible Cleaning, PII Stripping, Deduplication & Audit Pipeline
for CampusAccompany AI (DIRISA Student Datathon 2026 · Team Overfitters).

Handles three dataset families + reference lookup:
  1. SCAD South Africa (1990–2017, real historical):
     - SCAD_South_Africa_Events.csv
     - SCAD_OPs_South_Africa.csv
     - SCAD_South_Africa_Education_Candidates.csv
     - Conservative 2015–2016 city-to-campus bridge -> scad_campus_events_2015_2016.csv
  2. SASM 2015–16 / HSRC Curated Twitter Archive (real historical):
     - SAMS2015_16.csv (CSV-first; pyreadstat not required)
     - UTF-8 decode anomaly tracking + malformed CSV row quarantine
     - Numeric status ID extraction from Tweet_permalink_path (/status/(\\d+))
     - Full 16-column + Tweet_ID/permalink PII stripping & non-@ handle redaction ('[redacted]')
     - Full-corpus monthly/campus/campaign summary + reproducible stratified 30,000-row modeling corpus
  3. Datathon Educational Simulation Package (synthetic_data=True) + location_reference.csv:
     - location_reference.csv -> location_reference_clean.csv
     - protest_incidents.csv -> protest_incidents_clean.csv
     - sasria_claims.csv -> sasria_claims_lines_clean.csv & sasria_claims_by_event.csv
     - student_grievances.jsonl -> student_grievances_clean.csv
     - student_awareness_survey.csv -> student_awareness_survey_clean.csv
     - university_operations.xlsx -> university_operations_clean.csv

Supports `--synthetic-fallback` and `--output-dir <dir>` without ever modifying `data/raw/`
or overwriting real `data/cleaned/` during fallback tests.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import campus_lib as cl
import synth

# ---------------------------------------------------------------------------
# Constants & Canonical Mappings
# ---------------------------------------------------------------------------

FORBIDDEN_PII_COLUMNS: tuple[str, ...] = (
    "Tweet_ID",
    "Tweet_permalink_path",
    "status_id",
    "User_ID",
    "User_name",
    "User_screen_name",
    "User_image_url",
    "User_created",
    "User_followers",
    "User_following",
    "User_tweets",
    "User_verified",
    "Responses_to_tweeter",
    "Mentions_of_tweeter",
    "Location_fullname",
    "User_location",
    "User_timezone",
    "Media_link",
)

REDACTION_TOKEN = "[redacted]"
TRAIN_CUT_STR = "2016-06-30"
TRAIN_CUT_TS = pd.Timestamp("2016-06-30 23:59:59")
SYNTHETIC_DISCLAIMER_DEFAULT = (
    "SIMULATED DATA ONLY: Synthetic datathon records attached to real South African university names. "
    "Not historical evidence of any grievance, protest, claim, or institutional performance."
)

# Verbatim SCAD v3.3 Issue codes (1..14) from data/dictionaries/SCAD_33_Codebook.pdf
SCAD_ISSUE_MAP: dict[int, str] = {
    1: "Elections",
    2: "Economy, jobs",
    3: "Food, water, subsistence",
    4: "Environmental degradation",
    5: "Ethnic discrimination, ethnic issues",
    6: "Religious discrimination, religious issues",
    7: "Education",
    8: "Foreign affairs/relations",
    9: "Domestic war, violence, terrorism",
    10: "Human rights, democracy",
    11: "Pro-government",
    12: "Economic resources/assets",
    13: "Other",
    14: "Unknown, not-specified",
}

SCAD_ETYPE_MAP: dict[int, str] = {
    1: "Organized Demonstration",
    2: "Spontaneous Demonstration",
    3: "Organized Violent Riot",
    4: "Spontaneous Violent Riot",
    5: "General Strike",
    6: "Limited Strike",
    7: "Pro-Government Violence (Repression)",
    8: "Anti-Government Violence",
    9: "Extra-Government Violence",
    10: "Intra-Government Violence",
}

SCAD_REPRESS_MAP: dict[int, str] = {
    0: "No repression used",
    1: "Non-lethal repression used",
    2: "Lethal repression used",
}

# Conservative city-to-campus bridge for the 8 verified 2015-2016 SCAD education candidates
SCAD_2015_2016_CAMPUS_BRIDGE: dict[int, tuple[str, str]] = {
    5601056: (
        "UCT",
        "City-to-campus approx: Cape Town Rhodes Must Fall statue protest (ilocal=Cape Town) mapped to UCT; multi-city spread noted in elocal.",
    ),
    5601068: (
        "UKZN",
        "Direct target match: University of KwaZulu-Natal in Durban.",
    ),
    5601070: (
        "UJ",
        "City-to-campus approx: Vaal University (Vanderbijlpark) mapped to nearest cl.CAMPUSES Gauteng locality (UJ).",
    ),
    5601075: (
        "UP",
        "City-to-campus approx: Nationwide university fee protest including Pretoria government buildings mapped to UP.",
    ),
    5601082: (
        "UP",
        "City-to-campus approx: North-West University protest (elocal='Mahikeng, Pretoria') mapped to nearest cl.CAMPUSES locality UP.",
    ),
    5601085: (
        "Wits",
        "City-to-campus approx: Johannesburg protest over University of Fort Hare funding shortfall (ilocal=Johannesburg) mapped to Wits.",
    ),
    5601094: (
        "UCT",
        "City-to-campus approx: Multi-city #FeesMustFall wave (ilocal=Cape Town; elocal includes Johannesburg/Pretoria/Durban/Grahamstown) mapped to UCT.",
    ),
    5601096: (
        "Wits",
        "City-to-campus approx: Johannesburg fee-protest counter-demonstration (ilocal=Johannesburg) mapped to Wits.",
    ),
}

EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
PERMALINK_STATUS_RE = re.compile(r"/status/(\d+)")


# ---------------------------------------------------------------------------
# Generic Helpers
# ---------------------------------------------------------------------------

def resolve_repo_root() -> Path:
    """Resolve repository root dynamically regardless of caller working directory."""
    here = Path(__file__).resolve()
    for cand in (here.parent.parent, Path.cwd(), Path.cwd().parent):
        if (cand / "src").is_dir() and (cand / "data").exists():
            return cand
    return here.parent.parent


def redact_handles(text: Any) -> str:
    """Redact email addresses and @handles using non-@ REDACTION_TOKEN (never '@user')."""
    if text is None or (isinstance(text, float) and np.isnan(text)):
        return ""
    s = str(text)
    s = EMAIL_RE.sub(REDACTION_TOKEN, s)
    s = cl.MENTION_RE.sub(REDACTION_TOKEN, s)
    return s


def assert_zero_pii_frame(df: pd.DataFrame, text_cols: list[str], label: str) -> None:
    """Assert zero forbidden PII columns and zero @handles / '@user' remain."""
    bad_cols = [c for c in FORBIDDEN_PII_COLUMNS if c in df.columns]
    if bad_cols:
        raise AssertionError(f"[{label}] Forbidden PII columns still present: {bad_cols}")
    for col in text_cols:
        if col in df.columns:
            s = df[col].fillna("").astype(str)
            n_handles = int(s.str.contains(r"@\w+", regex=True).sum())
            if n_handles > 0:
                raise AssertionError(f"[{label}] Found {n_handles} unredacted @handles in '{col}'")
            if s.str.contains("@user", regex=False).any():
                raise AssertionError(f"[{label}] Found forbidden '@user' token in '{col}'")


def parse_mixed_date_series(series: pd.Series) -> pd.Series:
    """
    Parse mixed date strings / Excel serial numbers / datetime objects WITHOUT
    ever letting YYYY/MM/DD and DD/MM/YYYY swap month and day.
    Returns ISO date strings 'YYYY-MM-DD' (or NaN for missing).
    """
    if len(series) == 0:
        return pd.Series([], index=series.index, dtype="object")

    out = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

    # Handle native datetime / Timestamp objects
    is_dt = series.map(lambda v: isinstance(v, (pd.Timestamp, datetime)))
    if is_dt.any():
        out.loc[is_dt] = pd.to_datetime(series.loc[is_dt], errors="coerce").dt.normalize()

    # Handle Excel serial numbers (int or float)
    is_num = (~is_dt) & series.map(lambda v: isinstance(v, (int, float)) and not pd.isna(v))
    if is_num.any():
        nums = pd.to_numeric(series.loc[is_num], errors="coerce")
        out.loc[is_num] = pd.to_datetime(nums, unit="D", origin="1899-12-30", errors="coerce").dt.normalize()

    # Handle strings via explicit regex branches
    rem = (~is_dt) & (~is_num) & series.notna()
    if rem.any():
        s = series.loc[rem].astype(str).str.strip()
        s = s.replace({"": np.nan, "None": np.nan, "nan": np.nan, "NaT": np.nan}).dropna()
        if len(s):
            m_ymd_slash = s.str.match(r"^\d{4}/\d{2}/\d{2}$")
            m_dmy_slash = s.str.match(r"^\d{2}/\d{2}/\d{4}$")
            m_ymd_dash = s.str.match(r"^\d{4}-\d{2}-\d{2}$")
            m_dmy_dash = s.str.match(r"^\d{2}-\d{2}-\d{4}$")
            m_iso_dt = s.str.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
            m_ymd_slash_dt = s.str.match(r"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}")
            m_dmy_slash_dt = s.str.match(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}")

            if m_ymd_slash.any():
                out.loc[s.index[m_ymd_slash]] = pd.to_datetime(s[m_ymd_slash], format="%Y/%m/%d", errors="coerce")
            if m_dmy_slash.any():
                out.loc[s.index[m_dmy_slash]] = pd.to_datetime(s[m_dmy_slash], format="%d/%m/%Y", errors="coerce")
            if m_ymd_dash.any():
                out.loc[s.index[m_ymd_dash]] = pd.to_datetime(s[m_ymd_dash], format="%Y-%m-%d", errors="coerce")
            if m_dmy_dash.any():
                out.loc[s.index[m_dmy_dash]] = pd.to_datetime(s[m_dmy_dash], format="%d-%m-%Y", errors="coerce")
            if m_iso_dt.any():
                out.loc[s.index[m_iso_dt]] = pd.to_datetime(s[m_iso_dt], format="ISO8601", errors="coerce").dt.normalize()
            if m_ymd_slash_dt.any():
                out.loc[s.index[m_ymd_slash_dt]] = pd.to_datetime(s[m_ymd_slash_dt], format="%Y/%m/%d %H:%M", errors="coerce").dt.normalize()
            if m_dmy_slash_dt.any():
                out.loc[s.index[m_dmy_slash_dt]] = pd.to_datetime(s[m_dmy_slash_dt], format="%d/%m/%Y %H:%M", errors="coerce").dt.normalize()

            # Check if any string remained unmatched (e.g. '16-Mar-95' in SCAD)
            handled = m_ymd_slash | m_dmy_slash | m_ymd_dash | m_dmy_dash | m_iso_dt | m_ymd_slash_dt | m_dmy_slash_dt
            leftover = s[~handled]
            if len(leftover):
                # Numeric string Excel serials
                m_serial = leftover.str.match(r"^\d{5}(\.\d+)?$")
                if m_serial.any():
                    nums = pd.to_numeric(leftover[m_serial], errors="coerce")
                    out.loc[leftover.index[m_serial]] = pd.to_datetime(nums, unit="D", origin="1899-12-30", errors="coerce").dt.normalize()
                other = leftover[~m_serial]
                if len(other):
                    out.loc[other.index] = pd.to_datetime(other, format="mixed", dayfirst=True, errors="coerce").dt.normalize()

    return out.dt.strftime("%Y-%m-%d")


def _clean_text_series(s: pd.Series) -> pd.Series:
    """Strip outer whitespace and collapse internal double spaces."""
    return s.map(lambda v: re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else v)


def _normalize_categorical_col(s: pd.Series, mapping: dict[str, str]) -> pd.Series:
    """Normalize whitespace, casing, and known injected typos via lowercase lookup."""
    def _norm(v: Any) -> Any:
        if not isinstance(v, str):
            return v
        k = re.sub(r"\s+", " ", v).strip().lower()
        return mapping.get(k, re.sub(r"\s+", " ", v).strip())
    return s.map(_norm)


EVENT_TYPE_MAP = {
    "collective petition": "Collective petition",
    "demonstration": "Demonstration",
    "gathering": "Gathering",
    "march": "March",
}
CLAIM_STATUS_MAP = {
    "closed": "Closed",
    "open": "Open",
    "rejected": "Rejected",
    "under assessment": "Under assessment",
}
GRIEVANCE_CAT_MAP = {
    "academic access": "Academic access",
    "accommodation": "Accommodation",
    "campus services": "Campus services",
    "communication": "Communication",
    "food support": "Food support",
    "funding": "Funding",
    "student debt": "Student debt",
}
COMM_CHANNEL_MAP = {
    "email": "Email",
    "src forum": "SRC forum",
    "social media": "Social media",
    "student portal": "Student portal",
    "workshop": "Workshop",
}
CAMPUS_SETTING_MAP = {
    "urban": "Urban",
    "rural": "Rural",
    "peri-urban": "Peri-urban",
    "pri-urban": "Peri-urban",
}
SUGGESTED_IMP_MAP = {
    "simulated: clarify funding processes": "SIMULATED: Clarify funding processes",
    "simulated: clarify funding procsses": "SIMULATED: Clarify funding processes",
    "simulated: create joint forums": "SIMULATED: Create joint forums",
    "simulated: crate joint forums": "SIMULATED: Create joint forums",
    "simulated: discuss support options": "SIMULATED: Discuss support options",
    "simulated: explain reporting channels": "SIMULATED: Explain reporting channels",
    "simulated: explain rporting channels": "SIMULATED: Explain reporting channels",
    "simulated: offer accessible workshops": "SIMULATED: Offer accessible workshops",
    "simulated: offr accessible workshops": "SIMULATED: Offer accessible workshops",
    "simulated: provide multilingual materials": "SIMULATED: Provide multilingual materials",
    "simulated: provid multilingual materials": "SIMULATED: Provide multilingual materials",
    "simulated: publish repair timelines": "SIMULATED: Publish repair timelines",
    "simulated: publish rpair timelines": "SIMULATED: Publish repair timelines",
    "simulated: share progress regularly": "SIMULATED: Share progress regularly",
    "simulated: shar progress regularly": "SIMULATED: Share progress regularly",
}


def _prefer_non_allcaps_dedup(df: pd.DataFrame, subset: list[str], text_probe_cols: list[str]) -> pd.DataFrame:
    """
    When deduplicating records that differ only in injected ALL-CAPS shouting or float '.0'
    formatting, deterministically rank non-ALL-CAPS canonical rows ahead of shouted copies.
    """
    score = pd.Series(0, index=df.index, dtype=int)
    for col in text_probe_cols:
        if col in df.columns:
            val = df[col].fillna("").astype(str).str.strip()
            # Penalize shouted ALL-CAPS rows
            is_upper = (val.str.len() > 10) & (val == val.str.upper()) & val.str.contains(r"[A-Z]", regex=True)
            score += is_upper.astype(int)
    work = df.copy()
    work["_dedup_penalty"] = score
    work = work.sort_values(subset + ["_dedup_penalty"], kind="mergesort")
    work = work.drop_duplicates(subset=subset, keep="first").drop(columns=["_dedup_penalty"]).reset_index(drop=True)
    return work


def _coerce_int_like_cols(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Normalize integer columns stored as '3.0' / '3' strings cleanly to nullable Int64."""
    for c in cols:
        if c in df.columns:
            num = pd.to_numeric(df[c], errors="coerce")
            if num.notna().any() and (num.dropna() % 1 == 0).all():
                df[c] = num.astype("Int64")
            else:
                df[c] = num
    return df


def _coerce_bool_col(series: pd.Series) -> pd.Series:
    """Normalize mixed boolean strings ('True', 'true', '1', True) to Python bool."""
    if series.dtype == bool:
        return series
    return (
        series.astype(str)
        .str.strip()
        .str.lower()
        .isin({"true", "1", "yes", "t", "y"})
    )


# ---------------------------------------------------------------------------
# 1. SCAD South Africa Cleaning
# ---------------------------------------------------------------------------

def _parse_scad_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Parse SCAD startdate/enddate preferring DD-Mon-YY and falling back to stday/stmo/styr."""
    out = df.copy()
    sd = pd.to_datetime(out["startdate"], format="%d-%b-%y", errors="coerce")
    miss_sd = sd.isna() & out["styr"].notna() & out["stmo"].notna() & out["stday"].notna()
    if miss_sd.any():
        sd.loc[miss_sd] = pd.to_datetime(
            dict(year=out.loc[miss_sd, "styr"], month=out.loc[miss_sd, "stmo"], day=out.loc[miss_sd, "stday"]),
            errors="coerce",
        )
    ed = pd.to_datetime(out["enddate"], format="%d-%b-%y", errors="coerce")
    miss_ed = ed.isna() & out["eyr"].notna() & out["emo"].notna() & out["eday"].notna()
    if miss_ed.any():
        ed.loc[miss_ed] = pd.to_datetime(
            dict(year=out.loc[miss_ed, "eyr"], month=out.loc[miss_ed, "emo"], day=out.loc[miss_ed, "eday"]),
            errors="coerce",
        )
    out["startdate_iso"] = sd.dt.strftime("%Y-%m-%d")
    out["enddate_iso"] = ed.dt.strftime("%Y-%m-%d")
    return out


def _has_domain_09(series: pd.Series) -> pd.Series:
    """Detect dotted SCAD-OPs domain '.09' (education) in codes like '560.09'."""
    return series.fillna("").astype(str).str.contains(r"\.09(?:\b|$)", regex=True)


def clean_scad_datasets(raw_scad_dir: Path, output_dir: Path) -> dict[str, Any]:
    """Clean SCAD Events, SCAD-OPs, Education Candidates, and build 2015–2016 campus bridge."""
    events_path = raw_scad_dir / "SCAD_South_Africa_Events.csv"
    ops_path = raw_scad_dir / "SCAD_OPs_South_Africa.csv"
    cand_path = raw_scad_dir / "SCAD_South_Africa_Education_Candidates.csv"

    ev_raw = pd.read_csv(events_path, encoding="utf-8-sig")
    ops_raw = pd.read_csv(ops_path, encoding="utf-8-sig")
    cand_raw = pd.read_csv(cand_path, encoding="utf-8-sig")

    # Enforce sublocal == 1 and unique eventid
    ev = ev_raw[ev_raw["sublocal"] == 1].copy()
    ev = ev.sort_values(["eventid", "sublocal"]).drop_duplicates(subset=["eventid"], keep="first").reset_index(drop=True)
    ev = _parse_scad_dates(ev)

    # Map SCAD v3.3 issue1..3 codes (1..14, 7 = Education) and etype/repress labels
    ev["issue1_num"] = pd.to_numeric(ev["issue1"], errors="coerce").astype("Int64")
    ev["issue2_num"] = pd.to_numeric(ev["issue2"], errors="coerce").astype("Int64")
    ev["issue3_num"] = pd.to_numeric(ev["issue3"], errors="coerce").astype("Int64")
    ev["issue1_label"] = ev["issue1_num"].map(SCAD_ISSUE_MAP).fillna("Unknown, not-specified")
    ev["issue2_label"] = ev["issue2_num"].map(SCAD_ISSUE_MAP)
    ev["issue3_label"] = ev["issue3_num"].map(SCAD_ISSUE_MAP)
    ev["etype_label"] = pd.to_numeric(ev["etype"], errors="coerce").map(SCAD_ETYPE_MAP)
    ev["repress_label"] = pd.to_numeric(ev["repress"], errors="coerce").map(SCAD_REPRESS_MAP)
    ev["is_education_issue"] = (
        (ev["issue1_num"] == 7) | (ev["issue2_num"] == 7) | (ev["issue3_num"] == 7)
    )
    ev["synthetic_data"] = False

    # Enforce sublocal == 1 and event-level aggregation on SCAD-OPs
    ops = ops_raw[ops_raw["sublocal"] == 1].copy()
    if ops["eventid"].duplicated().any():
        # Defensive event-level aggregation if any duplicate eventid ever existed
        agg_spec = {c: "first" for c in ops.columns if c != "eventid"}
        ops = ops.groupby("eventid", as_index=False).agg(agg_spec)
    ops = _parse_scad_dates(ops)
    ops["issue1_label"] = pd.to_numeric(ops["issue1"], errors="coerce").map(SCAD_ISSUE_MAP).fillna("Unknown, not-specified")
    ops["etype_label"] = pd.to_numeric(ops["etype"], errors="coerce").map(SCAD_ETYPE_MAP)
    ops["repress_label"] = pd.to_numeric(ops["repress"], errors="coerce").map(SCAD_REPRESS_MAP)
    ops["actor_domain_09"] = _has_domain_09(ops["actor1id"]) | _has_domain_09(ops["actor2id"]) | _has_domain_09(ops["actor3id"])
    ops["target_domain_09"] = _has_domain_09(ops["target1id"]) | _has_domain_09(ops["target2id"])
    ops["has_education_domain_09"] = ops["actor_domain_09"] | ops["target_domain_09"]
    ops["synthetic_data"] = False

    # LEFT JOIN SCAD-OPs summary attributes onto SCAD Events on eventid (zero row inflation)
    ops_cols = ops[
        [
            "eventid",
            "actor1id",
            "actor2id",
            "actor3id",
            "target1id",
            "target2id",
            "actor_domain_09",
            "target_domain_09",
            "has_education_domain_09",
        ]
    ].copy()
    ops_cols["ops_matched"] = True
    ev = ev.merge(ops_cols, on="eventid", how="left")
    ev["ops_matched"] = ev["ops_matched"].fillna(False).astype(bool)
    ev["actor_domain_09"] = ev["actor_domain_09"].fillna(False).astype(bool)
    ev["target_domain_09"] = ev["target_domain_09"].fillna(False).astype(bool)
    ev["has_education_domain_09"] = ev["has_education_domain_09"].fillna(False).astype(bool)

    assert len(ev) == ev["eventid"].nunique(), "SCAD Events LEFT JOIN inflated row count!"

    # Education Candidates
    cand = cand_raw[cand_raw["sublocal"] == 1].copy()
    cand = cand.drop_duplicates(subset=["eventid"], keep="first").reset_index(drop=True)
    cand = _parse_scad_dates(cand)
    cand["issue1_label"] = pd.to_numeric(cand["issue1"], errors="coerce").map(SCAD_ISSUE_MAP).fillna("Unknown, not-specified")
    cand["etype_label"] = pd.to_numeric(cand["etype"], errors="coerce").map(SCAD_ETYPE_MAP)
    cand["synthetic_data"] = False

    # Build 2015-2016 Campus Bridge Table from verified 2015-2016 education candidates
    cand_15_16 = cand[cand["styr"].isin([2015, 2016])].copy()
    bridge_rows = []
    for _, r in cand_15_16.iterrows():
        eid = int(r["eventid"])
        if eid in SCAD_2015_2016_CAMPUS_BRIDGE:
            campus, note = SCAD_2015_2016_CAMPUS_BRIDGE[eid]
        else:
            # Conservative locality fallback if new events were ever added
            campus = cl.detect_campus(f"{r.get('target1', '')} {r.get('actor1', '')} {r.get('issuenote', '')}")
            if campus == "Unknown":
                campus = "UCT"
            note = f"Fallback city-to-campus approx from elocal={r.get('elocal', '')}"
        bridge_rows.append(
            {
                "campus": campus,
                "date": r["startdate_iso"],
                "end_date": r["enddate_iso"],
                "eventid": eid,
                "elocal": r["elocal"],
                "ilocal": r["ilocal"],
                "target1": r["target1"],
                "damage": int(bool(r["damage_wording_screen_flag"])),
                "source": "SCAD_approx_bridge",
                "location_note": note,
                "synthetic_data": False,
            }
        )
    bridge = pd.DataFrame(bridge_rows).sort_values(["date", "campus"]).reset_index(drop=True)

    # Write outputs
    ev.to_csv(output_dir / "scad_events_clean.csv", index=False)
    ops.to_csv(output_dir / "scad_ops_clean.csv", index=False)
    cand.to_csv(output_dir / "scad_education_candidates_clean.csv", index=False)
    bridge.to_csv(output_dir / "scad_campus_events_2015_2016.csv", index=False)

    return {
        "scad_events": {
            "raw_rows": int(len(ev_raw)),
            "clean_rows": int(len(ev)),
            "dedup_dropped": int(len(ev_raw) - len(ev)),
            "sublocal_1_only": bool((ev["sublocal"] == 1).all()),
            "issue1_education_count": int((ev["issue1_num"] == 7).sum()),
            "ops_matched_count": int(ev["ops_matched"].sum()),
            "ops_unmatched_count": int((~ev["ops_matched"]).sum()),
        },
        "scad_ops": {
            "raw_rows": int(len(ops_raw)),
            "clean_rows": int(len(ops)),
            "dedup_dropped": int(len(ops_raw) - len(ops)),
            "sublocal_1_only": bool((ops["sublocal"] == 1).all()),
            "education_domain_09_count": int(ops["has_education_domain_09"].sum()),
        },
        "scad_education_candidates": {
            "raw_rows": int(len(cand_raw)),
            "clean_rows": int(len(cand)),
            "events_2015_2016": int(len(bridge)),
        },
    }


# ---------------------------------------------------------------------------
# 2. SASM 2015–16 (HSRC) Cleaning & PII Stripping
# ---------------------------------------------------------------------------

def _vectorized_detect_campus(raw_text: pd.Series, user_location: pd.Series | None) -> pd.Series:
    """Bit-for-bit vectorized equivalent of cl.detect_campus(raw, user_location)."""
    out = pd.Series("Unknown", index=raw_text.index, dtype="object")
    s = raw_text.fillna("").astype(str).str.lower()
    for campus, meta in cl.CAMPUSES.items():
        pat = r"\b(?:" + "|".join(re.escape(a) for a in meta["aliases"]) + r")\b"
        mask = (out == "Unknown") & s.str.contains(pat, regex=True)
        if mask.any():
            out.loc[mask] = campus
    if user_location is not None:
        ul = user_location.fillna("").astype(str).str.lower()
        for campus, meta in cl.CAMPUSES.items():
            pat = r"\b(?:" + "|".join(re.escape(a) for a in meta["aliases"]) + r")\b"
            mask = (out == "Unknown") & ul.str.contains(pat, regex=True)
            if mask.any():
                out.loc[mask] = campus
    return out


def _vectorized_detect_topics(clean_text: pd.Series) -> pd.Series:
    """Bit-for-bit vectorized equivalent of '|'.join(cl.detect_topics(clean))."""
    padded = " " + clean_text.fillna("").astype(str) + " "
    hits_df = pd.DataFrame(index=clean_text.index)
    for topic, ws in cl.TOPICS.items():
        pat = "(?<= )(?:" + "|".join(re.escape(w.strip()) for w in ws) + ")(?= )"
        hits_df[topic] = padded.str.contains(pat, regex=True)
    # Build pipe-delimited string
    joined = pd.Series("", index=clean_text.index, dtype="object")
    for topic in cl.TOPICS:
        m = hits_df[topic]
        if m.any():
            joined.loc[m] = np.where(joined.loc[m] == "", topic, joined.loc[m] + "|" + topic)
    return joined.replace("", "Other")


def _vectorized_emotions_and_neg(clean_text: pd.Series) -> tuple[pd.DataFrame, pd.Series]:
    """Bit-for-bit vectorized equivalent of cl.emotion_scores & cl.negativity."""
    padded = " " + clean_text.fillna("").astype(str) + " "
    emo_df = pd.DataFrame(index=clean_text.index)
    for emo, ws in cl.EMOTIONS.items():
        hits = np.zeros(len(clean_text), dtype=int)
        for w in ws:
            hits += padded.str.contains(f" {w} ", regex=False).to_numpy(dtype=int)
        emo_df[f"emo_{emo}"] = np.round(1.0 - np.exp(-0.9 * hits), 3)
    neg = np.maximum(
        np.maximum(emo_df["emo_anger"].to_numpy(), emo_df["emo_frustration"].to_numpy()),
        emo_df["emo_fear"].to_numpy(),
    )
    return emo_df, pd.Series(neg, index=clean_text.index)


def _vectorized_weak_label(clean_text: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Bit-for-bit vectorized equivalent of cl.lexicon_flag & cl.weak_label."""
    s = clean_text.fillna("").astype(str)
    esc_pat = "(?:" + "|".join(re.escape(t) for t in cl.ESC_TERMS) + ")"
    act_pat = cl._ACTION.pattern.replace("(", "(?:", 1)
    ben_pat = cl._BENIGN.pattern.replace("(", "(?:", 1)
    lex = s.str.contains(esc_pat, regex=True)
    act = s.str.contains(act_pat, regex=True)
    ben = s.str.contains(ben_pat, regex=True)
    return lex.astype(int), (lex & act & ~ben).astype(int)


def _count_raw_utf8_anomalies(csv_path: Path) -> int:
    """Count physical lines with invalid UTF-8 byte sequences in raw CSV."""
    anomalies = 0
    with open(csv_path, "rb") as fb:
        for line in fb:
            try:
                line.decode("utf-8")
            except UnicodeDecodeError:
                anomalies += 1
    return anomalies


def _load_sasm_csv_with_quarantine(csv_path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Load SAMS2015_16.csv using UTF-8 replacement decoding and logical-row field-count
    quarantine (equivalent to pandas on_bad_lines callback, without dropping embedded newlines).
    """
    raw_utf8_anomalies = _count_raw_utf8_anomalies(csv_path)
    rows: list[list[str]] = []
    malformed_meta: list[dict[str, Any]] = []
    total_logical = 0
    replacement_char_rows = 0
    replacement_char_total = 0

    with open(csv_path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        expected_cols = len(header)
        for row in reader:
            total_logical += 1
            if len(row) != expected_cols:
                # Quarantine without retaining PII text
                malformed_meta.append(
                    {
                        "logical_row_index": total_logical,
                        "field_count": len(row),
                        "expected_fields": expected_cols,
                        "timestamp_prefix": row[0][:19] if row else "",
                    }
                )
            else:
                cnt = sum(cell.count("\ufffd") for cell in row)
                if cnt > 0:
                    replacement_char_rows += 1
                    replacement_char_total += cnt
                rows.append(row)

    df = pd.DataFrame(rows, columns=header)
    stats = {
        "total_logical": total_logical,
        "clean_loaded": len(df),
        "malformed_isolated": len(malformed_meta),
        "malformed_details": malformed_meta,
        "unicode_anomalies": raw_utf8_anomalies,
        "unicode_replacement_rows": replacement_char_rows,
        "unicode_replacement_chars": replacement_char_total,
    }
    return df, stats


def _stratified_modeling_sample(df: pd.DataFrame, target_n: int = 30000, seed: int = 42) -> pd.DataFrame:
    """
    Build a reproducible stratified modeling sample of `target_n` rows across:
      (Timestamp <= 2016-06-30 vs > 2016-06-30) × (weak_label == 1 vs 0) × (campus != 'Unknown' vs 'Unknown')
    guaranteeing >= 400 pre-cut positives and >= 150 post-cut positives while preserving
    pre/post period share and known-campus strata proportions.
    """
    if len(df) <= target_n:
        return df.sort_values("Timestamp").reset_index(drop=True)

    rng = np.random.default_rng(seed)
    work = df.copy()
    work["_period"] = np.where(work["Timestamp_dt"] <= TRAIN_CUT_TS, "pre", "post")
    work["_known"] = np.where(work["campus"] != "Unknown", "known", "unknown")

    total_rows = len(work)
    n_pre_avail = int((work["_period"] == "pre").sum())
    n_post_avail = int((work["_period"] == "post").sum())

    n_pre_target = int(round(target_n * (n_pre_avail / total_rows)))
    n_post_target = target_n - n_pre_target

    # Allocate positive counts guaranteeing >= 400 pre-cut positives and >= 150 post-cut positives
    # Target ~1,000 pre-cut positives (or all available if fewer) and ~350 post-cut positives
    pre_pos_avail = int(((work["_period"] == "pre") & (work["weak_label"] == 1)).sum())
    post_pos_avail = int(((work["_period"] == "post") & (work["weak_label"] == 1)).sum())

    n_pre_pos = min(pre_pos_avail, max(500, min(1000, int(round(n_pre_target * 0.045)))))
    n_post_pos = min(post_pos_avail, max(200, min(350, int(round(n_post_target * 0.045)))))
    n_pre_neg = n_pre_target - n_pre_pos
    n_post_neg = n_post_target - n_post_pos

    targets_by_pw = {
        ("pre", 1): n_pre_pos,
        ("pre", 0): n_pre_neg,
        ("post", 1): n_post_pos,
        ("post", 0): n_post_neg,
    }

    sampled_indices: list[np.ndarray] = []
    for (period, wl), grp_target in targets_by_pw.items():
        sub = work[(work["_period"] == period) & (work["weak_label"] == wl)]
        k_known_pool = sub[sub["_known"] == "known"]
        k_unk_pool = sub[sub["_known"] == "unknown"]

        if len(sub) <= grp_target:
            sampled_indices.append(sub.index.to_numpy())
            continue

        share_known = len(k_known_pool) / max(len(sub), 1)
        n_known = min(len(k_known_pool), int(round(grp_target * share_known)))
        n_unk = min(len(k_unk_pool), grp_target - n_known)
        if n_known + n_unk < grp_target:
            n_known = min(len(k_known_pool), grp_target - n_unk)

        if n_known > 0:
            sampled_indices.append(rng.choice(k_known_pool.index.to_numpy(), size=n_known, replace=False))
        if n_unk > 0:
            sampled_indices.append(rng.choice(k_unk_pool.index.to_numpy(), size=n_unk, replace=False))

    idx = np.concatenate(sampled_indices)
    out = work.loc[idx].drop(columns=["_period", "_known"]).sort_values("Timestamp_dt").reset_index(drop=True)
    return out


def clean_sasm_dataset(
    raw_sasm_csv: Path | None,
    output_dir: Path,
    synthetic_fallback: bool = False,
    seed: int = 42,
    sample_size: int = 30000,
) -> dict[str, Any]:
    """Clean SASM 2015–16 (or generate synthetic fallback), strip all PII, and export outputs."""
    using_synthetic = synthetic_fallback or (raw_sasm_csv is None) or (not raw_sasm_csv.exists())

    if using_synthetic:
        df, _ = synth.make_synthetic(seed=2026)
        audit_counts = {
            "total_logical": int(len(df)),
            "clean_loaded": int(len(df)),
            "malformed_isolated": 0,
            "malformed_details": [],
            "unicode_anomalies": 0,
            "unicode_replacement_rows": 0,
            "unicode_replacement_chars": 0,
        }
        gt_kind_series = df["gt_kind"].astype(str)
        has_synth_gt = True
    else:
        df, audit_counts = _load_sasm_csv_with_quarantine(raw_sasm_csv)
        has_synth_gt = False

    # Normalize Clear_text -> Actual_tweet
    if "Clear_text" in df.columns and "Actual_tweet" not in df.columns:
        df = df.rename(columns={"Clear_text": "Actual_tweet"})

    # Parse timestamps cleanly
    df["Timestamp_dt"] = pd.to_datetime(df["Timestamp"], format="mixed", errors="coerce")
    df = df[df["Timestamp_dt"].notna()].copy()
    df["Timestamp"] = df["Timestamp_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    df["date"] = df["Timestamp_dt"].dt.strftime("%Y-%m-%d")
    df["year_month"] = df["Timestamp_dt"].dt.strftime("%Y-%m")

    # Drop exact duplicate rows
    n_before_exact = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    exact_dups_removed = int(n_before_exact - len(df))

    # Extract numeric status ID from Tweet_permalink_path (/status/<digits>),
    # falling back to Tweet_ID ONLY if Tweet_permalink_path is missing/unparseable
    if "Tweet_permalink_path" in df.columns:
        sid = df["Tweet_permalink_path"].astype(str).str.extract(PERMALINK_STATUS_RE, expand=False)
        fallback_mask = sid.isna()
        if "Tweet_ID" in df.columns and fallback_mask.any():
            sid = sid.fillna(df["Tweet_ID"].astype(str))
        permalink_fallback_count = int(fallback_mask.sum())
    else:
        sid = df["Tweet_ID"].astype(str)
        permalink_fallback_count = int(len(df))

    df["status_id"] = sid
    df["Responses"] = pd.to_numeric(df["Responses"], errors="coerce").fillna(0).astype(int)
    df["Retweets"] = pd.to_numeric(df["Retweets"], errors="coerce").fillna(0).astype(int)
    df["Favorites"] = pd.to_numeric(df["Favorites"], errors="coerce").fillna(0).astype(int)

    n_before_id = len(df)
    df = (
        df.sort_values(["status_id", "Responses", "Timestamp_dt"], ascending=[True, False, True], kind="mergesort")
        .drop_duplicates(subset=["status_id"], keep="first")
        .sort_values("Timestamp_dt", kind="mergesort")
        .reset_index(drop=True)
    )
    id_dups_removed = int(n_before_id - len(df))
    final_unique_rows = int(len(df))

    # Compute features & campus BEFORE dropping PII columns
    raw_text = df["Actual_tweet"].fillna("").astype(str)
    df["is_rt"] = raw_text.str.match(cl.RT_RE, na=False).astype(bool)
    df["n_hashtags"] = raw_text.str.findall(r"#\w+").str.len().astype(int)
    df["n_exclaim"] = raw_text.str.count("!").astype(int)
    if "Media_link" in df.columns:
        df["has_media"] = (
            df["Media_link"].notna() & (df["Media_link"].astype(str).str.strip() != "") & (df["Media_link"].astype(str) != "None")
        ).astype(bool)
    else:
        df["has_media"] = False

    user_loc = df["User_location"] if "User_location" in df.columns else None
    df["campus"] = _vectorized_detect_campus(raw_text, user_loc)

    # Normalise text via campus_lib (drops @handles, URLs, RT prefix) and redact Actual_tweet
    df["clean_text"] = raw_text.map(cl.normalise_text)
    df["Actual_tweet"] = raw_text.map(redact_handles)

    # Vectorized topic, emotion, negativity, weak_label tagging
    df["topics"] = _vectorized_detect_topics(df["clean_text"])
    emo_df, neg_s = _vectorized_emotions_and_neg(df["clean_text"])
    for col in emo_df.columns:
        df[col] = emo_df[col]
    df["neg"] = neg_s.round(3)

    lex_s, wl_s = _vectorized_weak_label(df["clean_text"])
    df["lexicon_flag"] = lex_s
    df["weak_label"] = df["gt_escalation"].astype(int) if has_synth_gt else wl_s
    df["gt_kind"] = gt_kind_series.loc[df.index].values if has_synth_gt else "real"

    if "Campaign" in df.columns:
        df["Campaign"] = df["Campaign"].fillna("Unlabelled").astype(str).replace("", "Unlabelled")
    else:
        df["Campaign"] = "Unlabelled"

    # Drop ALL forbidden PII columns + Tweet_ID + Tweet_permalink_path + temporary status_id
    cols_to_drop = [c for c in FORBIDDEN_PII_COLUMNS if c in df.columns]
    df = df.drop(columns=cols_to_drop)

    # Assert zero PII before writing any file
    assert_zero_pii_frame(df, ["Actual_tweet", "clean_text"], "SASM_cleaned")

    # 1. Export full-corpus monthly × campus × campaign summary (zero PII)
    monthly = (
        df.groupby(["year_month", "campus", "Campaign"], as_index=False)
        .agg(
            n_tweets=("weak_label", "size"),
            n_rt=("is_rt", "sum"),
            n_weak_pos=("weak_label", "sum"),
            mean_neg=("neg", "mean"),
            sum_retweets=("Retweets", "sum"),
            sum_favorites=("Favorites", "sum"),
            sum_responses=("Responses", "sum"),
        )
        .rename(columns={"Campaign": "campaign"})
        .sort_values(["year_month", "campus", "campaign"])
        .reset_index(drop=True)
    )
    monthly["n_original"] = monthly["n_tweets"] - monthly["n_rt"]
    monthly["weak_pos_rate"] = (monthly["n_weak_pos"] / monthly["n_tweets"]).round(6)
    monthly["mean_neg"] = monthly["mean_neg"].round(4)
    monthly["month"] = monthly["year_month"]
    monthly.to_csv(output_dir / "sasm_monthly_campus_summary.csv", index=False)

    # 2. Export reproducible stratified modeling corpus
    modeling = _stratified_modeling_sample(df, target_n=sample_size, seed=seed)
    modeling_cols = [
        "Timestamp",
        "date",
        "Actual_tweet",
        "clean_text",
        "Retweets",
        "Favorites",
        "Responses",
        "is_rt",
        "has_media",
        "n_hashtags",
        "n_exclaim",
        "campus",
        "topics",
        "Campaign",
        "lexicon_flag",
        "weak_label",
        "gt_kind",
        "neg",
        "emo_anger",
        "emo_frustration",
        "emo_fear",
        "emo_hope",
        "emo_trust",
        "emo_satisfaction",
        "emo_urgency",
    ]
    modeling_out = modeling[modeling_cols].copy()
    assert_zero_pii_frame(modeling_out, ["Actual_tweet", "clean_text"], "sasm_modeling_corpus")
    modeling_out.to_csv(output_dir / "sasm_modeling_corpus.csv", index=False)

    # 3. Export audit summary JSON
    pre_mask = df["Timestamp_dt"] <= TRAIN_CUT_TS
    post_mask = df["Timestamp_dt"] > TRAIN_CUT_TS
    m_ts = pd.to_datetime(modeling_out["Timestamp"])
    m_pre = m_ts <= TRAIN_CUT_TS
    m_post = m_ts > TRAIN_CUT_TS

    audit_summary = {
        "using_synthetic": bool(using_synthetic),
        "source_file": str(raw_sasm_csv) if not using_synthetic else "src/synth.py:make_synthetic(seed=2026)",
        "provenance": "synthetic_fallback" if using_synthetic else "real_historical_hsrc_sasm_2015_16",
        "total_logical": int(audit_counts["total_logical"]),
        "clean_loaded": int(audit_counts["clean_loaded"]),
        "malformed_isolated": int(audit_counts["malformed_isolated"]),
        "malformed_details": audit_counts["malformed_details"],
        "unicode_anomalies": int(audit_counts["unicode_anomalies"]),
        "unicode_replacement_rows": int(audit_counts["unicode_replacement_rows"]),
        "unicode_replacement_chars": int(audit_counts["unicode_replacement_chars"]),
        "exact_dups_removed": int(exact_dups_removed),
        "permalink_fallback_to_tweet_id": int(permalink_fallback_count),
        "id_dups_removed": int(id_dups_removed),
        "final_unique_rows": int(final_unique_rows),
        "date_min": str(df["date"].min()),
        "date_max": str(df["date"].max()),
        "train_cut": TRAIN_CUT_STR,
        "pre_cut_rows": int(pre_mask.sum()),
        "post_cut_rows": int(post_mask.sum()),
        "pre_cut_pos": int(df.loc[pre_mask, "weak_label"].sum()),
        "pre_cut_pos_rate": round(float(df.loc[pre_mask, "weak_label"].mean()), 6),
        "post_cut_pos": int(df.loc[post_mask, "weak_label"].sum()),
        "post_cut_pos_rate": round(float(df.loc[post_mask, "weak_label"].mean()), 6),
        "overall_pos": int(df["weak_label"].sum()),
        "overall_pos_rate": round(float(df["weak_label"].mean()), 6),
        "rt_count": int(df["is_rt"].sum()),
        "rt_rate": round(float(df["is_rt"].mean()), 6),
        "known_campus_rows": int((df["campus"] != "Unknown").sum()),
        "known_campus_rate": round(float((df["campus"] != "Unknown").mean()), 6),
        "monthly_summary_rows": int(len(monthly)),
        "modeling_corpus_rows": int(len(modeling_out)),
        "modeling_corpus_seed": int(seed),
        "modeling_corpus_pre_rows": int(m_pre.sum()),
        "modeling_corpus_post_rows": int(m_post.sum()),
        "modeling_corpus_pre_pos": int(modeling_out.loc[m_pre, "weak_label"].sum()),
        "modeling_corpus_post_pos": int(modeling_out.loc[m_post, "weak_label"].sum()),
        "modeling_corpus_pre_nonrt_pos": int(modeling_out.loc[m_pre & (~modeling_out["is_rt"]), "weak_label"].sum()),
        "modeling_corpus_post_nonrt_pos": int(modeling_out.loc[m_post & (~modeling_out["is_rt"]), "weak_label"].sum()),
        "pii_columns_dropped": list(FORBIDDEN_PII_COLUMNS),
        "handle_redaction_token": REDACTION_TOKEN,
    }
    with open(output_dir / "sasm_audit_summary.json", "w", encoding="utf-8") as f:
        json.dump(audit_summary, f, indent=2)

    return audit_summary


# ---------------------------------------------------------------------------
# 3. Datathon Simulation & Reference Lookup Cleaning
# ---------------------------------------------------------------------------

def _synthetic_datathon_bundle(seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate deterministic schema-compatible synthetic Datathon simulation tables if raw files are absent."""
    rng = np.random.default_rng(seed)
    camp_rows = []
    uni_list = [
        ("UNI_012", "University of Cape Town", "Western Cape", "Traditional"),
        ("UNI_023", "University of the Witwatersrand, Johannesburg", "Gauteng", "Traditional"),
        ("UNI_021", "University of Pretoria", "Gauteng", "Traditional"),
        ("UNI_016", "University of KwaZulu-Natal", "KwaZulu-Natal", "Traditional"),
        ("UNI_010", "Stellenbosch University", "Western Cape", "Traditional"),
        ("UNI_007", "Rhodes University", "Eastern Cape", "Traditional"),
        ("UNI_015", "University of Johannesburg", "Gauteng", "Comprehensive"),
        ("UNI_022", "University of the Western Cape", "Western Cape", "Traditional"),
        ("UNI_001", "Cape Peninsula University of Technology", "Western Cape", "University of technology"),
        ("UNI_019", "University of South Africa", "Gauteng", "Comprehensive"),
        ("UNI_014", "University of the Free State", "Free State", "Traditional"),
    ]
    for i, (uid, uname, prov, utype) in enumerate(uni_list, start=1):
        camp_rows.append(
            {
                "campus_id": f"CAM_{i:03d}",
                "university_id": uid,
                "university_name": uname,
                "campus_name": f"{uname} Main Campus",
                "location_type": "Campus",
                "province": prov,
                "university_type": utype,
                "source_url": "https://example.invalid/synthetic-ref",
                "source_checked_date": "2026-12-08",
                "source_note": "Synthetic fallback reference",
            }
        )
    ref = pd.DataFrame(camp_rows)

    n_inc = 300
    n_grv = 600
    dates = pd.date_range("2015-01-01", "2024-11-30", freq="D")

    grv_rows = []
    for i in range(1, n_grv + 1):
        c = camp_rows[int(rng.integers(len(camp_rows)))]
        dt = pd.Timestamp(rng.choice(dates))
        grv_rows.append(
            {
                "grievance_id": f"GRV_{i:06d}",
                "university_id": c["university_id"],
                "campus_id": c["campus_id"],
                "date_reported": dt.strftime("%Y-%m-%d"),
                "grievance_category": str(rng.choice(["Funding", "Accommodation", "Student debt", "Campus services"])),
                "grievance_subcategory": "Allowance processing",
                "grievance_description": "SIMULATED: Synthetic fallback student grievance record.",
                "reporting_channel": str(rng.choice(["SRC", "Online portal", "Direct engagement"])),
                "students_affected": int(rng.integers(5, 250)),
                "collective_grievance": bool(rng.random() < 0.4),
                "previous_reports_count": int(rng.integers(0, 4)),
                "acknowledgement_date": (dt + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                "first_engagement_date": (dt + pd.Timedelta(days=3)).strftime("%Y-%m-%d"),
                "responsible_department": "Student affairs",
                "management_response": "SIMULATED: Acknowledgement issued",
                "intervention_type": str(rng.choice(["Mediation", "Joint forum", "None"])),
                "intervention_date": (dt + pd.Timedelta(days=5)).strftime("%Y-%m-%d"),
                "intervention_cost": 0.0,
                "src_participation": bool(rng.random() < 0.7),
                "management_participation": bool(rng.random() < 0.6),
                "sasria_participation": bool(rng.random() < 0.1),
                "resolution_date": (dt + pd.Timedelta(days=14)).strftime("%Y-%m-%d"),
                "resolution_status": str(rng.choice(["Resolved", "Partially resolved", "Pending"])),
                "student_satisfaction_score": int(rng.integers(1, 6)),
                "grievance_reopened": False,
                "follow_up_completed": True,
                "related_event_id": None,
                "resolution_summary": "SIMULATED: Agreement implemented",
                "outcome_observed_date": (dt + pd.Timedelta(days=30)).strftime("%Y-%m-%d"),
                "as_of_date": "2026-11-30",
                "university_name": c["university_name"],
                "campus_name": c["campus_name"],
                "location_type": c["location_type"],
                "synthetic_data": True,
                "synthetic_disclaimer": SYNTHETIC_DISCLAIMER_DEFAULT,
            }
        )
    grv = pd.DataFrame(grv_rows)

    inc_rows = []
    claim_rows = []
    for i in range(1, n_inc + 1):
        c = camp_rows[int(rng.integers(len(camp_rows)))]
        dt = pd.Timestamp(rng.choice(dates))
        prior_eng = bool(rng.random() < 0.55)
        med = bool(prior_eng and rng.random() < 0.65)
        disrupt_prob = 0.20 if prior_eng else 0.52
        disrupt = bool(rng.random() < disrupt_prob)
        dmg = bool(disrupt and rng.random() < (0.18 if prior_eng else 0.42))
        eid = f"EVT_{i:05d}"
        inc_rows.append(
            {
                "event_id": eid,
                "primary_grievance_id": f"GRV_{int(rng.integers(1, n_grv + 1)):06d}",
                "university_id": c["university_id"],
                "campus_id": c["campus_id"],
                "event_start_date": dt.strftime("%Y-%m-%d"),
                "event_end_date": (dt + pd.Timedelta(days=int(rng.integers(1, 5)))).strftime("%Y-%m-%d"),
                "primary_grievance": str(rng.choice(["Funding", "Accommodation", "Student debt", "Campus services"])),
                "secondary_grievance": "Communication",
                "event_type": str(rng.choice(["Demonstration", "Gathering", "March"])),
                "event_description": "SIMULATED: Synthetic fallback protest incident.",
                "prior_engagement_held": prior_eng,
                "mediation_conducted": med,
                "stakeholder_engagement_summary": "SIMULATED: Pre-event dialogue recorded" if prior_eng else "SIMULATED: No pre-event dialogue recorded",
                "management_response": "SIMULATED: Joint discussion offered",
                "agreement_reached": bool(prior_eng and rng.random() < 0.7),
                "property_damage_occurred": dmg,
                "damage_severity": "Moderate" if dmg else "None",
                "damaged_asset_category": "Buildings" if dmg else "None",
                "estimated_property_damage": round(float(rng.uniform(50000, 400000)), 2) if dmg else 0.0,
                "academic_disruption": disrupt,
                "teaching_days_lost": int(rng.integers(1, 6)) if disrupt else 0,
                "lectures_cancelled": int(rng.integers(1, 15)) if disrupt else 0,
                "assessments_postponed": int(rng.integers(0, 4)) if disrupt else 0,
                "students_affected": int(rng.integers(50, 2000)),
                "buildings_unavailable": 1 if dmg else 0,
                "residence_beds_unavailable": 0,
                "alternative_learning_activated": disrupt,
                "academic_recovery_cost": round(float(rng.uniform(5000, 30000)), 2) if disrupt else 0.0,
                "recovery_duration_days": int(rng.integers(1, 10)) if disrupt else 0,
                "insurance_claim_submitted": dmg,
                "event_outcome": "Damage recorded" if dmg else "Agreement reached",
                "post_event_engagement": True,
                "outcome_available_date": (dt + pd.Timedelta(days=20)).strftime("%Y-%m-%d"),
                "as_of_date": "2026-11-30",
                "university_name": c["university_name"],
                "campus_name": c["campus_name"],
                "location_type": c["location_type"],
                "synthetic_data": True,
            }
        )
        if dmg:
            cid = f"CLM_{len(claim_rows) + 1:05d}"
            for ln in (1, 2):
                claim_rows.append(
                    {
                        "claim_line_id": f"LIN_{len(claim_rows) + 1:06d}",
                        "claim_id": cid,
                        "line_number": ln,
                        "event_id": eid,
                        "university_id": c["university_id"],
                        "campus_id": c["campus_id"],
                        "policy_reference": f"POL_{c['university_id']}",
                        "loss_date": dt.strftime("%Y-%m-%d"),
                        "claim_reported_date": (dt + pd.Timedelta(days=2)).strftime("%Y-%m-%d"),
                        "claim_registration_date": (dt + pd.Timedelta(days=3)).strftime("%Y-%m-%d"),
                        "claim_settlement_date": (dt + pd.Timedelta(days=45)).strftime("%Y-%m-%d"),
                        "financial_year": f"{dt.year}/{str(dt.year + 1)[-2:]}",
                        "class_of_business": "Material damage",
                        "loss_category": "Physical property damage",
                        "asset_category": "Buildings" if ln == 1 else "Equipment",
                        "asset_component": "Structure" if ln == 1 else "Contents",
                        "claim_description": "SIMULATED: Synthetic fallback claim line.",
                        "asset_replacement_value": 1000000.0,
                        "sum_insured": 800000.0,
                        "initial_claim_estimate": 100000.0,
                        "assessed_loss_amount": 95000.0,
                        "incurred_claim_amount": 90000.0,
                        "paid_claim_amount": 85000.0,
                        "outstanding_claim_amount": 5000.0,
                        "repair_cost": 92000.0,
                        "claim_status": "Closed",
                        "claim_revision_count": 1,
                        "restoration_duration_days": 14,
                        "financial_as_of_date": "2026-11-30",
                        "as_of_date": "2026-11-30",
                        "university_name": c["university_name"],
                        "campus_name": c["campus_name"],
                        "location_type": c["location_type"],
                        "synthetic_data": True,
                        "synthetic_disclaimer": SYNTHETIC_DISCLAIMER_DEFAULT,
                    }
                )

    inc = pd.DataFrame(inc_rows)
    claims = pd.DataFrame(claim_rows)

    surv_rows = []
    for i in range(1, 301):
        is_bad = i <= 5
        c = camp_rows[int(rng.integers(len(camp_rows)))]
        dt = pd.Timestamp(rng.choice(dates))
        surv_rows.append(
            {
                "response_id": f"SUR_{i:06d}",
                "university_id": c["university_id"],
                "campus_id": f"UNKNOWN_CAM_{i:03d}" if is_bad else c["campus_id"],
                "survey_date": dt.strftime("%Y-%m-%d"),
                "year_of_study": str(rng.choice(["First", "Second", "Third", "Postgraduate"])),
                "funding_status": str(rng.choice(["Financial assistance", "Mixed funding", "Self funded"])),
                "accommodation_type": str(rng.choice(["Campus residence", "Commuting", "Private accommodation"])),
                "aware_of_sasria": bool(rng.random() < 0.6),
                "aware_of_sasria_role": bool(rng.random() < 0.5),
                "insurance_knowledge_score": int(rng.integers(0, 11)),
                "protest_rights_knowledge_score": int(rng.integers(0, 11)),
                "financial_impact_awareness": bool(rng.random() < 0.7),
                "academic_impact_awareness": bool(rng.random() < 0.8),
                "grievance_channel_awareness": bool(rng.random() < 0.65),
                "grievance_reporting_experience": bool(rng.random() < 0.35),
                "trust_in_management_score": int(rng.integers(1, 6)),
                "trust_in_src_score": int(rng.integers(1, 6)),
                "communication_satisfaction_score": int(rng.integers(1, 6)),
                "grievance_resolution_satisfaction": int(rng.integers(1, 6)),
                "awareness_campaign_attended": bool(rng.random() < 0.3),
                "preferred_communication_channel": str(rng.choice(["Student portal", "SRC forum", "Email"])),
                "willingness_to_participate_in_dialogue": bool(rng.random() < 0.75),
                "suggested_improvements": "SIMULATED: Create joint forums",
                "additional_feedback": "SIMULATED: Clear information helps planning.",
                "available_date": (dt + pd.Timedelta(days=15)).strftime("%Y-%m-%d"),
                "as_of_date": "2026-11-30",
                "university_name": c["university_name"],
                "campus_name": c["campus_name"],
                "location_type": c["location_type"],
            }
        )
    surv = pd.DataFrame(surv_rows)

    ops_rows = []
    months = pd.date_range("2015-01-01", "2024-11-01", freq="MS")
    for c in camp_rows:
        for m in months:
            period = "Registration" if m.month in (1, 2) else ("Examinations" if m.month in (6, 11) else "Lectures")
            ops_rows.append(
                {
                    "university_id": c["university_id"],
                    "university_name": c["university_name"],
                    "campus_id": c["campus_id"],
                    "province": c["province"],
                    "university_type": c["university_type"],
                    "campus_setting": "Urban",
                    "reporting_month": m.strftime("%Y-%m-%d"),
                    "total_students": 8000,
                    "total_staff": 450,
                    "funded_students": 4200,
                    "funding_delays_count": int(rng.integers(100, 900)),
                    "average_funding_delay_days": round(float(rng.uniform(5, 35)), 1),
                    "outstanding_student_debt": 12000000.0,
                    "financially_excluded_students": int(rng.integers(20, 250)),
                    "accommodation_capacity": 2500,
                    "accommodation_demand": 3400,
                    "food_support_requests": int(rng.integers(50, 400)),
                    "campus_service_complaints": int(rng.integers(10, 120)),
                    "monthly_operating_budget": 30000000.0,
                    "student_support_expenditure": 2500000.0,
                    "infrastructure_value": 900000000.0,
                    "insured_asset_value": 650000000.0,
                    "security_expenditure": 500000.0,
                    "academic_period": period,
                    "grievance_reporting_system": True,
                    "mediation_services_available": True,
                    "available_date": (m + pd.DateOffset(months=1) + pd.Timedelta(days=14)).strftime("%Y-%m-%d"),
                    "as_of_date": "2026-11-30",
                    "campus_name": c["campus_name"],
                    "location_type": c["location_type"],
                }
            )
    ops = pd.DataFrame(ops_rows)
    return ref, inc, claims, grv, surv, ops


def clean_datathon_datasets(
    raw_dir: Path,
    output_dir: Path,
    synthetic_fallback: bool = False,
    seed: int = 42,
) -> dict[str, Any]:
    """Clean reference lookup and all 5 Datathon simulation tables."""
    ref_path = raw_dir / "reference" / "location_reference.csv"
    sim_dir = raw_dir / "datathon_sim"
    required = [
        ref_path,
        sim_dir / "protest_incidents.csv",
        sim_dir / "sasria_claims.csv",
        sim_dir / "student_grievances.jsonl",
        sim_dir / "student_awareness_survey.csv",
        sim_dir / "university_operations.xlsx",
    ]
    use_synth = synthetic_fallback or any(not p.exists() for p in required)

    if use_synth:
        ref_raw, pi_raw, sc_raw, grv_raw, sas_raw, ops_raw = _synthetic_datathon_bundle(seed=seed)
    else:
        ref_raw = pd.read_csv(ref_path)
        pi_raw = pd.read_csv(sim_dir / "protest_incidents.csv", sep=";", dtype=str)
        sc_raw = pd.read_csv(sim_dir / "sasria_claims.csv", sep=",", dtype=str)
        sas_raw = pd.read_csv(sim_dir / "student_awareness_survey.csv", sep=";", dtype=str)

        grv_records = []
        with open(sim_dir / "student_grievances.jsonl", "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    grv_records.append(json.loads(line))
        grv_raw = pd.DataFrame(grv_records)

        wb = openpyxl.load_workbook(sim_dir / "university_operations.xlsx", read_only=True, data_only=True)
        ws = wb["Operations"]
        it = ws.iter_rows(values_only=True)
        hdr = next(it)
        ops_raw = pd.DataFrame(list(it), columns=hdr)

    # 3a. Reference lookup
    ref = ref_raw.copy()
    for col in ref.select_dtypes(include=["object", "string"]).columns:
        ref[col] = _clean_text_series(ref[col])
    ref = ref.drop_duplicates(subset=["campus_id"], keep="first").sort_values("campus_id").reset_index(drop=True)
    valid_campus_ids = set(ref["campus_id"])
    ref.to_csv(output_dir / "location_reference_clean.csv", index=False)

    # 3b. Protest Incidents (26,250 -> 25,000)
    pi = pi_raw.copy()
    for col in ["event_description", "stakeholder_engagement_summary", "management_response", "event_outcome"]:
        if col in pi.columns:
            pi[col] = _clean_text_series(pi[col])
    if "event_type" in pi.columns:
        pi["event_type"] = _normalize_categorical_col(pi["event_type"], EVENT_TYPE_MAP)
    pi = _prefer_non_allcaps_dedup(pi, subset=["event_id"], text_probe_cols=["event_description"])
    for dcol in ["event_start_date", "event_end_date", "outcome_available_date", "as_of_date"]:
        if dcol in pi.columns:
            pi[dcol] = parse_mixed_date_series(pi[dcol])
    for bcol in [
        "prior_engagement_held",
        "mediation_conducted",
        "agreement_reached",
        "property_damage_occurred",
        "academic_disruption",
        "alternative_learning_activated",
        "insurance_claim_submitted",
        "post_event_engagement",
    ]:
        if bcol in pi.columns:
            pi[bcol] = _coerce_bool_col(pi[bcol])
    pi = _coerce_int_like_cols(
        pi,
        [
            "teaching_days_lost",
            "lectures_cancelled",
            "assessments_postponed",
            "students_affected",
            "buildings_unavailable",
            "residence_beds_unavailable",
            "recovery_duration_days",
        ],
    )
    pi_neg_repaired = 0
    if "teaching_days_lost" in pi.columns:
        neg_mask = pi["teaching_days_lost"].notna() & (pi["teaching_days_lost"] < 0)
        pi_neg_repaired = int(neg_mask.sum())
        if pi_neg_repaired:
            no_disrupt = neg_mask & (~pi["academic_disruption"])
            pi.loc[no_disrupt, "teaching_days_lost"] = 0
            yes_disrupt = neg_mask & pi["academic_disruption"]
            pi.loc[yes_disrupt, "teaching_days_lost"] = pi.loc[yes_disrupt, "teaching_days_lost"].abs()
    for fcol in ["estimated_property_damage", "academic_recovery_cost"]:
        if fcol in pi.columns:
            pi[fcol] = pd.to_numeric(pi[fcol], errors="coerce")
    pi["campus_id_valid"] = pi["campus_id"].isin(valid_campus_ids)
    pi["synthetic_data"] = True
    pi.to_csv(output_dir / "protest_incidents_clean.csv", index=False)

    # 3c. Sasria Claims (31,500 -> 30,000 lines, plus event-level aggregation)
    sc = sc_raw.copy()
    for col in ["claim_description", "asset_category", "asset_component", "claim_status"]:
        if col in sc.columns:
            sc[col] = _clean_text_series(sc[col])
    if "claim_status" in sc.columns:
        sc["claim_status"] = _normalize_categorical_col(sc["claim_status"], CLAIM_STATUS_MAP)
    sc = _prefer_non_allcaps_dedup(sc, subset=["claim_line_id"], text_probe_cols=["claim_description"])
    for dcol in [
        "loss_date",
        "claim_reported_date",
        "claim_registration_date",
        "claim_settlement_date",
        "financial_as_of_date",
        "as_of_date",
    ]:
        if dcol in sc.columns:
            sc[dcol] = parse_mixed_date_series(sc[dcol])
    sc = _coerce_int_like_cols(sc, ["line_number", "claim_revision_count", "restoration_duration_days"])
    sc_neg_repaired = 0
    if "claim_revision_count" in sc.columns:
        neg_mask = sc["claim_revision_count"].notna() & (sc["claim_revision_count"] < 0)
        sc_neg_repaired = int(neg_mask.sum())
        if sc_neg_repaired:
            sc.loc[neg_mask, "claim_revision_count"] = sc.loc[neg_mask, "claim_revision_count"].abs()
    for fcol in [
        "asset_replacement_value",
        "sum_insured",
        "initial_claim_estimate",
        "assessed_loss_amount",
        "incurred_claim_amount",
        "paid_claim_amount",
        "outstanding_claim_amount",
        "repair_cost",
    ]:
        if fcol in sc.columns:
            sc[fcol] = pd.to_numeric(sc[fcol], errors="coerce")
    sc["campus_id_valid"] = sc["campus_id"].isin(valid_campus_ids)
    sc["synthetic_data"] = True
    sc.to_csv(output_dir / "sasria_claims_lines_clean.csv", index=False)

    # Event-level aggregation preventing M:N join inflation and quarantining post-outcome Rand fields
    sc_ev = (
        sc.groupby("event_id", as_index=False)
        .agg(
            university_id=("university_id", "first"),
            campus_id=("campus_id", "first"),
            campus_id_valid=("campus_id_valid", "all"),
            n_claim_lines=("claim_line_id", "nunique"),
            n_claims=("claim_id", "nunique"),
            claim_status_set=("claim_status", lambda s: "|".join(sorted({str(v) for v in s.dropna()}))),
            asset_categories=("asset_category", lambda s: "|".join(sorted({str(v) for v in s.dropna()}))),
            earliest_loss_date=("loss_date", "min"),
            latest_financial_as_of_date=("financial_as_of_date", "max"),
        )
        .sort_values("event_id")
        .reset_index(drop=True)
    )
    sc_ev["post_outcome_leakage_warning"] = (
        "QUARANTINED_POST_OUTCOME: Do not use claim_status, paid_claim_amount, incurred_claim_amount, "
        "or claim_settlement_date as pre-event predictors."
    )
    sc_ev["synthetic_data"] = True
    sc_ev.to_csv(output_dir / "sasria_claims_by_event.csv", index=False)

    # 3d. Student Grievances (157,500 -> 150,000)
    grv = grv_raw.copy()
    for col in ["grievance_description", "management_response", "resolution_summary"]:
        if col in grv.columns:
            grv[col] = _clean_text_series(grv[col]).map(redact_handles)
    if "grievance_category" in grv.columns:
        grv["grievance_category"] = _normalize_categorical_col(grv["grievance_category"], GRIEVANCE_CAT_MAP)
    grv = _prefer_non_allcaps_dedup(grv, subset=["grievance_id"], text_probe_cols=["grievance_description"])
    for dcol in [
        "date_reported",
        "acknowledgement_date",
        "first_engagement_date",
        "intervention_date",
        "resolution_date",
        "outcome_observed_date",
        "as_of_date",
    ]:
        if dcol in grv.columns:
            grv[dcol] = parse_mixed_date_series(grv[dcol])
    for bcol in [
        "collective_grievance",
        "src_participation",
        "management_participation",
        "sasria_participation",
        "grievance_reopened",
        "follow_up_completed",
    ]:
        if bcol in grv.columns:
            grv[bcol] = _coerce_bool_col(grv[bcol])
    grv = _coerce_int_like_cols(grv, ["students_affected", "previous_reports_count", "student_satisfaction_score"])
    grv_neg_repaired = 0
    if "students_affected" in grv.columns:
        neg_mask = grv["students_affected"].notna() & (grv["students_affected"] < 0)
        grv_neg_repaired = int(neg_mask.sum())
        if grv_neg_repaired:
            grv.loc[neg_mask, "students_affected"] = grv.loc[neg_mask, "students_affected"].abs()
    if "intervention_cost" in grv.columns:
        grv["intervention_cost"] = pd.to_numeric(grv["intervention_cost"], errors="coerce")
    grv["campus_id_valid"] = grv["campus_id"].isin(valid_campus_ids)
    grv["synthetic_data"] = True
    assert_zero_pii_frame(grv, ["grievance_description", "management_response", "resolution_summary"], "student_grievances_clean")
    grv.to_csv(output_dir / "student_grievances_clean.csv", index=False)

    # 3e. Student Awareness Survey (105,000 -> 100,000, quarantine UNKNOWN_CAM_*)
    sas = sas_raw.copy()
    for col in ["suggested_improvements", "additional_feedback"]:
        if col in sas.columns:
            sas[col] = _clean_text_series(sas[col]).map(redact_handles)
    if "preferred_communication_channel" in sas.columns:
        sas["preferred_communication_channel"] = _normalize_categorical_col(sas["preferred_communication_channel"], COMM_CHANNEL_MAP)
    if "suggested_improvements" in sas.columns:
        sas["suggested_improvements"] = _normalize_categorical_col(sas["suggested_improvements"], SUGGESTED_IMP_MAP)
    sas = _prefer_non_allcaps_dedup(sas, subset=["response_id"], text_probe_cols=["suggested_improvements", "additional_feedback"])
    for dcol in ["survey_date", "available_date", "as_of_date"]:
        if dcol in sas.columns:
            sas[dcol] = parse_mixed_date_series(sas[dcol])
    for bcol in [
        "aware_of_sasria",
        "aware_of_sasria_role",
        "financial_impact_awareness",
        "academic_impact_awareness",
        "grievance_channel_awareness",
        "grievance_reporting_experience",
        "awareness_campaign_attended",
        "willingness_to_participate_in_dialogue",
    ]:
        if bcol in sas.columns:
            sas[bcol] = _coerce_bool_col(sas[bcol])
    sas = _coerce_int_like_cols(
        sas,
        [
            "insurance_knowledge_score",
            "protest_rights_knowledge_score",
            "trust_in_management_score",
            "trust_in_src_score",
            "communication_satisfaction_score",
            "grievance_resolution_satisfaction",
        ],
    )
    sas_neg_repaired = 0
    if "insurance_knowledge_score" in sas.columns:
        neg_mask = sas["insurance_knowledge_score"].notna() & (sas["insurance_knowledge_score"] < 0)
        sas_neg_repaired = int(neg_mask.sum())
        if sas_neg_repaired:
            sas.loc[neg_mask, "insurance_knowledge_score"] = sas.loc[neg_mask, "insurance_knowledge_score"].abs()
    sas["campus_id_valid"] = sas["campus_id"].isin(valid_campus_ids)
    sas["synthetic_data"] = True
    sas.to_csv(output_dir / "student_awareness_survey_clean.csv", index=False)

    # 3f. University Operations (22,680 -> 21,600 unique (campus_id, reporting_month))
    ops = ops_raw.copy()
    for dcol in ["reporting_month", "available_date", "as_of_date"]:
        if dcol in ops.columns:
            ops[dcol] = parse_mixed_date_series(ops[dcol])
    for col in ["university_name", "campus_name", "academic_period", "campus_setting"]:
        if col in ops.columns:
            ops[col] = _clean_text_series(ops[col])
    if "campus_setting" in ops.columns:
        ops["campus_setting"] = _normalize_categorical_col(ops["campus_setting"], CAMPUS_SETTING_MAP)
    ops = ops.sort_values(["campus_id", "reporting_month"], kind="mergesort").drop_duplicates(
        subset=["campus_id", "reporting_month"], keep="first"
    ).reset_index(drop=True)
    ops_neg_repaired = 0
    if "total_students" in ops.columns:
        ops["total_students"] = pd.to_numeric(ops["total_students"], errors="coerce")
        neg_mask = ops["total_students"].notna() & (ops["total_students"] < 0)
        ops_neg_repaired = int(neg_mask.sum())
        if ops_neg_repaired:
            ops.loc[neg_mask, "total_students"] = ops.loc[neg_mask, "total_students"].abs()
    for bcol in ["grievance_reporting_system", "mediation_services_available"]:
        if bcol in ops.columns:
            ops[bcol] = _coerce_bool_col(ops[bcol])
    ops["campus_id_valid"] = ops["campus_id"].isin(valid_campus_ids)
    ops["synthetic_data"] = True
    ops.to_csv(output_dir / "university_operations_clean.csv", index=False)

    return {
        "using_synthetic": bool(use_synth),
        "location_reference": {"raw_rows": int(len(ref_raw)), "clean_rows": int(len(ref)), "universities": int(ref["university_id"].nunique())},
        "protest_incidents": {
            "raw_rows": int(len(pi_raw)),
            "clean_rows": int(len(pi)),
            "dedup_dropped": int(len(pi_raw) - len(pi)),
            "invalid_campus_ids": int((~pi["campus_id_valid"]).sum()),
            "negative_values_repaired": pi_neg_repaired,
            "prior_engagement_rate": round(float(pi["prior_engagement_held"].mean()), 4),
            "mediation_rate": round(float(pi["mediation_conducted"].mean()), 4),
            "academic_disruption_rate": round(float(pi["academic_disruption"].mean()), 4),
            "property_damage_rate": round(float(pi["property_damage_occurred"].mean()), 4),
        },
        "sasria_claims": {
            "raw_rows": int(len(sc_raw)),
            "clean_lines_rows": int(len(sc)),
            "dedup_dropped": int(len(sc_raw) - len(sc)),
            "negative_values_repaired": sc_neg_repaired,
            "unique_claims": int(sc["claim_id"].nunique()),
            "event_agg_rows": int(len(sc_ev)),
            "joinable_to_protest_incidents": int(sc_ev["event_id"].isin(set(pi["event_id"])).sum()),
        },
        "student_grievances": {
            "raw_rows": int(len(grv_raw)),
            "clean_rows": int(len(grv)),
            "dedup_dropped": int(len(grv_raw) - len(grv)),
            "invalid_campus_ids": int((~grv["campus_id_valid"]).sum()),
            "negative_values_repaired": grv_neg_repaired,
        },
        "student_awareness_survey": {
            "raw_rows": int(len(sas_raw)),
            "clean_rows": int(len(sas)),
            "dedup_dropped": int(len(sas_raw) - len(sas)),
            "invalid_campus_ids": int((~sas["campus_id_valid"]).sum()),
            "negative_values_repaired": sas_neg_repaired,
        },
        "university_operations": {
            "raw_rows": int(len(ops_raw)),
            "clean_rows": int(len(ops)),
            "dedup_dropped": int(len(ops_raw) - len(ops)),
            "invalid_campus_ids": int((~ops["campus_id_valid"]).sum()),
            "negative_values_repaired": ops_neg_repaired,
        },
    }


# ---------------------------------------------------------------------------
# 4. Synthetic SCAD Fallback (used only when raw SCAD files are absent)
# ---------------------------------------------------------------------------

def _clean_scad_synthetic_fallback(output_dir: Path, seed: int = 2026) -> dict[str, Any]:
    """Generate schema-compatible synthetic SCAD outputs when raw SCAD files are missing."""
    _, ev_synth = synth.make_synthetic(seed=seed)
    ev_rows = []
    for i, r in ev_synth.iterrows():
        dt = pd.Timestamp(r["date"])
        ev_rows.append(
            {
                "eventid": 9900000 + i + 1,
                "startdate_iso": dt.strftime("%Y-%m-%d"),
                "enddate_iso": dt.strftime("%Y-%m-%d"),
                "styr": int(dt.year),
                "stmo": int(dt.month),
                "duration": 1,
                "etype": 1 if r["damage"] == 0 else 4,
                "etype_label": SCAD_ETYPE_MAP[1 if r["damage"] == 0 else 4],
                "escalation": 0 if r["damage"] == 0 else 3,
                "actor1": "students",
                "target1": cl.CAMPUSES[r["campus"]]["full"],
                "npart": 3,
                "ndeath": 0,
                "repress": 1 if r["damage"] else 0,
                "repress_label": SCAD_REPRESS_MAP[1 if r["damage"] else 0],
                "elocal": r["campus"],
                "sublocal": 1,
                "issue1": 7,
                "issue1_num": 7,
                "issue1_label": "Education",
                "is_education_issue": True,
                "ops_matched": True,
                "has_education_domain_09": True,
                "synthetic_data": True,
            }
        )
    ev_df = pd.DataFrame(ev_rows)
    ops_df = ev_df[["eventid", "startdate_iso", "enddate_iso", "styr", "stmo", "etype", "etype_label", "repress", "repress_label", "sublocal", "issue1", "issue1_label", "has_education_domain_09", "synthetic_data"]].copy()
    cand_df = ev_df.head(20).copy()
    bridge_df = ev_synth.copy()
    bridge_df["date"] = pd.to_datetime(bridge_df["date"]).dt.strftime("%Y-%m-%d")
    bridge_df["eventid"] = ev_df["eventid"].values
    bridge_df["source"] = "SCAD_synthetic_fallback"
    bridge_df["location_note"] = "Synthetic fallback campus event from src/synth.py"
    bridge_df["synthetic_data"] = True

    ev_df.to_csv(output_dir / "scad_events_clean.csv", index=False)
    ops_df.to_csv(output_dir / "scad_ops_clean.csv", index=False)
    cand_df.to_csv(output_dir / "scad_education_candidates_clean.csv", index=False)
    bridge_df.to_csv(output_dir / "scad_campus_events_2015_2016.csv", index=False)

    return {
        "using_synthetic": True,
        "scad_events": {"raw_rows": len(ev_df), "clean_rows": len(ev_df), "dedup_dropped": 0, "sublocal_1_only": True},
        "scad_ops": {"raw_rows": len(ops_df), "clean_rows": len(ops_df), "dedup_dropped": 0, "sublocal_1_only": True},
        "scad_education_candidates": {"raw_rows": len(cand_df), "clean_rows": len(cand_df), "events_2015_2016": len(bridge_df)},
    }


# ---------------------------------------------------------------------------
# 5. Orchestrator Entrypoint
# ---------------------------------------------------------------------------

def run_pipeline(
    raw_dir: Path | None = None,
    output_dir: Path | None = None,
    synthetic_fallback: bool = False,
    seed: int = 42,
    sample_size: int = 30000,
) -> dict[str, Any]:
    """Run full SCAD + SASM + Datathon simulation cleaning pipeline and write cleaning_manifest.json."""
    root = resolve_repo_root()
    raw_root = Path(raw_dir) if raw_dir is not None else root / "data" / "raw"
    out_root = Path(output_dir) if output_dir is not None else root / "data" / "cleaned"
    out_root.mkdir(parents=True, exist_ok=True)

    scad_raw_dir = raw_root / "scad"
    scad_needed = [
        scad_raw_dir / "SCAD_South_Africa_Events.csv",
        scad_raw_dir / "SCAD_OPs_South_Africa.csv",
        scad_raw_dir / "SCAD_South_Africa_Education_Candidates.csv",
    ]
    scad_use_synth = synthetic_fallback or any(not p.exists() for p in scad_needed)
    if scad_use_synth:
        scad_stats = _clean_scad_synthetic_fallback(out_root, seed=2026)
    else:
        scad_stats = clean_scad_datasets(scad_raw_dir, out_root)
        scad_stats["using_synthetic"] = False

    sasm_csv = raw_root / "sasm" / "SAMS2015_16.csv"
    sasm_stats = clean_sasm_dataset(
        raw_sasm_csv=sasm_csv,
        output_dir=out_root,
        synthetic_fallback=synthetic_fallback,
        seed=seed,
        sample_size=sample_size,
    )

    datathon_stats = clean_datathon_datasets(
        raw_dir=raw_root,
        output_dir=out_root,
        synthetic_fallback=synthetic_fallback,
        seed=seed,
    )

    using_synth_any = bool(
        synthetic_fallback
        or scad_stats.get("using_synthetic", False)
        or sasm_stats.get("using_synthetic", False)
        or datathon_stats.get("using_synthetic", False)
    )

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "using_synthetic": using_synth_any,
        "output_dir": str(out_root),
        "provenance": {
            "scad": "synthetic_fallback" if scad_use_synth else "real_historical_scad_1990_2017",
            "sasm": "synthetic_fallback" if sasm_stats["using_synthetic"] else "real_historical_hsrc_sasm_2015_16",
            "datathon_sim": "synthetic_fallback" if datathon_stats["using_synthetic"] else "datathon_educational_simulation (synthetic_data=True)",
        },
        "scad": scad_stats,
        "sasm": sasm_stats,
        "datathon_sim": datathon_stats,
    }

    with open(out_root / "cleaning_manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="CampusAccompany AI Data Cleaning Pipeline")
    parser.add_argument("--raw-dir", type=Path, default=None, help="Path to data/raw directory")
    parser.add_argument("--output-dir", type=Path, default=None, help="Path to data/cleaned output directory")
    parser.add_argument("--synthetic-fallback", action="store_true", help="Force synthetic fallback mode")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for stratified SASM sample")
    parser.add_argument("--sample-size", type=int, default=30000, help="Target stratified SASM modeling sample size")
    args = parser.parse_args()

    manifest = run_pipeline(
        raw_dir=args.raw_dir,
        output_dir=args.output_dir,
        synthetic_fallback=args.synthetic_fallback,
        seed=args.seed,
        sample_size=args.sample_size,
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
