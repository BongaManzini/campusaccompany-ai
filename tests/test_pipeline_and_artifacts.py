"""
Black-box acceptance & regression test suite for CampusAccompany AI (Phases 1-3).

Covers SPEC.md §5.2:
  1. Workspace layout, docs, root symlinks, and zero-duplicate artifacts
  2. Zero-PII & zero-@handle hygiene across data/cleaned/ and artifacts/
  3. Data pipeline primary key uniqueness & --synthetic-fallback non-pollution
  4. Sasria risk module execution (synthetic fallback), 4 figures, and scientific honesty
  5. Canonical 8 artifacts, build_netlify.py model structure lock, config.json, and Flask app.app smoke tests
  6. Unified notebook execution integrity (zero error outputs) & >= 10 PNG figures in outputs/figures/

Run via:
  .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
APP_DIR = ROOT / "app"
DATA_DIR = ROOT / "data"
CLEANED_DIR = DATA_DIR / "cleaned"
ARTIFACTS_DIR = ROOT / "artifacts"
DOCS_DIR = ROOT / "docs"
NOTEBOOKS_DIR = ROOT / "notebooks"
FIGURES_DIR = ROOT / "outputs" / "figures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import campus_lib as cl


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
FORBIDDEN_PII_LOWER: set[str] = {c.lower() for c in FORBIDDEN_PII_COLUMNS}

HANDLE_RE = re.compile(r"@\w+")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

CANONICAL_ARTIFACTS: tuple[str, ...] = (
    "model.joblib",
    "explainer.joblib",
    "vocab.json",
    "config.json",
    "campus_day.csv",
    "feed.csv",
    "events.csv",
    "clean_tweets.pkl",
)

SASRIA_FIGURES: tuple[str, ...] = (
    "sasria_contagion_exposure.png",
    "sasria_72h_calibration.png",
    "sasria_calendar_windows.png",
    "sasria_deescalation_lift.png",
)

EXPECTED_CLEANED_FILES: tuple[str, ...] = (
    "cleaning_manifest.json",
    "location_reference_clean.csv",
    "protest_incidents_clean.csv",
    "sasm_audit_summary.json",
    "sasm_modeling_corpus.csv",
    "sasm_monthly_campus_summary.csv",
    "sasria_claims_by_event.csv",
    "sasria_claims_lines_clean.csv",
    "scad_campus_events_2015_2016.csv",
    "scad_education_candidates_clean.csv",
    "scad_events_clean.csv",
    "scad_ops_clean.csv",
    "student_awareness_survey_clean.csv",
    "student_grievances_clean.csv",
    "university_operations_clean.csv",
)


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _scan_csv_for_pii_and_handles(csv_path: Path, chunksize: int = 25000) -> tuple[list[str], list[tuple[str, int]]]:
    """Return (forbidden_columns_found, [(col_name, handle_hit_count), ...])."""
    header_df = pd.read_csv(csv_path, nrows=0)
    bad_cols = [c for c in header_df.columns if c.lower() in FORBIDDEN_PII_LOWER]

    handle_hits: dict[str, int] = {}
    for chunk in pd.read_csv(csv_path, chunksize=chunksize, low_memory=False):
        obj_cols = chunk.select_dtypes(include=["object", "string"]).columns
        for col in obj_cols:
            series = chunk[col].dropna().astype(str)
            if series.empty:
                continue
            matches = int(series.str.contains(HANDLE_RE, regex=True).sum())
            user_token = int(series.str.contains("@user", case=False, regex=False).sum())
            total = max(matches, user_token)
            if total > 0:
                handle_hits[col] = handle_hits.get(col, 0) + total

    return bad_cols, sorted(handle_hits.items())


def _snapshot_tree(base_dir: Path) -> dict[str, tuple[int, int]]:
    """Capture relative file path -> (size, mtime_ns) for non-pollution verification."""
    if not base_dir.exists():
        return {}
    snap: dict[str, tuple[int, int]] = {}
    for p in sorted(base_dir.rglob("*")):
        if p.is_file():
            st = p.stat()
            snap[str(p.relative_to(base_dir))] = (st.st_size, st.st_mtime_ns)
    return snap


# ===========================================================================
# 1. Workspace Layout, Docs, Symlinks & Zero-Duplicate Artifacts
# ===========================================================================


class TestWorkspaceLayoutAndDocs(unittest.TestCase):
    def test_canonical_directories_exist(self) -> None:
        required_dirs = [
            DATA_DIR / "raw",
            DATA_DIR / "raw" / "sasm",
            DATA_DIR / "raw" / "scad",
            DATA_DIR / "raw" / "datathon_sim",
            DATA_DIR / "raw" / "reference",
            CLEANED_DIR,
            DATA_DIR / "dictionaries",
            NOTEBOOKS_DIR,
            SRC_DIR,
            ARTIFACTS_DIR,
            FIGURES_DIR,
            DOCS_DIR,
        ]
        for d in required_dirs:
            self.assertTrue(d.is_dir(), f"Missing canonical directory: {d}")

    def test_legacy_directories_removed(self) -> None:
        legacy_dirs = [
            DATA_DIR / "data",
            DATA_DIR / "docs",
            DATA_DIR / "reference",
            ROOT / "notebook",
        ]
        for d in legacy_dirs:
            self.assertFalse(d.exists(), f"Legacy directory still exists: {d}")

    def test_docs_and_root_symlinks(self) -> None:
        doc_files = [
            "WORKSPACE_MANIFEST.md",
            "SCHEMA_CONTRACT.json",
            "DATA_DICTIONARY.md",
            "SASRIA_RISK_ANALYSIS.md",
        ]
        for name in doc_files:
            target = DOCS_DIR / name
            self.assertTrue(target.is_file(), f"Missing canonical doc: {target}")
            self.assertGreater(target.stat().st_size, 100, f"Doc appears empty: {target}")

        for name in ("WORKSPACE_MANIFEST.md", "SCHEMA_CONTRACT.json", "DATA_DICTIONARY.md"):
            link = ROOT / name
            expected = (DOCS_DIR / name).resolve()
            self.assertTrue(link.exists(), f"Missing root symlink: {link}")
            self.assertTrue(link.is_symlink(), f"Root file must be a symlink (not duplicate copy): {link}")
            self.assertEqual(link.resolve(), expected, f"Symlink {link} does not resolve to {expected}")

    def test_docs_contract_and_rebuild_path(self) -> None:
        contract_path = DOCS_DIR / "SCHEMA_CONTRACT.json"
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        self.assertIn("artifacts", contract)
        self.assertIn("cleaned_datasets", contract)
        self.assertIn("privacy_invariants", contract)
        for art_name in CANONICAL_ARTIFACTS:
            self.assertIn(f"artifacts/{art_name}", contract["artifacts"])

        manifest_text = (DOCS_DIR / "WORKSPACE_MANIFEST.md").read_text(encoding="utf-8")
        self.assertIn("HSRC", manifest_text)
        self.assertIn("SAMS2015_16.csv", manifest_text)

        dict_text = (DOCS_DIR / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
        self.assertIn("HSRC", dict_text)
        self.assertIn("synthetic_data", dict_text)
        self.assertIn("availability_and_leakage", dict_text)

        rebuild_text = (APP_DIR / "rebuild_artifacts.py").read_text(encoding="utf-8")
        self.assertIn('/ "notebooks" /', rebuild_text)
        self.assertNotIn('/ "notebook" /', rebuild_text)

    def test_zero_duplicate_joblib_and_artifact_files(self) -> None:
        skip_parts = {".venv", ".git", "dist", "__pycache__"}
        joblib_files: list[str] = []
        duplicate_artifacts: list[str] = []
        artifact_set = set(CANONICAL_ARTIFACTS)

        for p in ROOT.rglob("*"):
            if any(part in skip_parts for part in p.parts):
                continue
            if not p.is_file():
                continue
            rel = str(p.relative_to(ROOT))
            if p.suffix == ".joblib":
                joblib_files.append(rel)
            if p.name in artifact_set and p.parent != ARTIFACTS_DIR:
                duplicate_artifacts.append(rel)

        self.assertEqual(
            sorted(joblib_files),
            ["artifacts/explainer.joblib", "artifacts/model.joblib"],
            f"Unexpected or duplicate .joblib files found: {joblib_files}",
        )
        self.assertEqual(
            duplicate_artifacts,
            [],
            f"Duplicate runtime artifacts found outside artifacts/: {duplicate_artifacts}",
        )


# ===========================================================================
# 2. Zero-PII & Zero-@handle Hygiene
# ===========================================================================


class TestZeroPIIHygiene(unittest.TestCase):
    def test_cleaned_csvs_zero_pii_and_handles(self) -> None:
        csv_files = sorted(CLEANED_DIR.glob("*.csv"))
        self.assertGreaterEqual(len(csv_files), 12, "Expected cleaned CSVs in data/cleaned/")

        for csv_path in csv_files:
            with self.subTest(file=csv_path.name):
                bad_cols, handle_hits = _scan_csv_for_pii_and_handles(csv_path)
                self.assertEqual(bad_cols, [], f"{csv_path.name} contains forbidden PII columns: {bad_cols}")
                self.assertEqual(handle_hits, [], f"{csv_path.name} contains unredacted @handles: {handle_hits}")

    def test_artifacts_zero_pii_and_handles(self) -> None:
        # 1. artifacts/feed.csv
        feed_path = ARTIFACTS_DIR / "feed.csv"
        self.assertTrue(feed_path.is_file(), "Missing artifacts/feed.csv")
        bad_cols, handle_hits = _scan_csv_for_pii_and_handles(feed_path)
        self.assertEqual(bad_cols, [], f"feed.csv contains forbidden PII columns: {bad_cols}")
        self.assertEqual(handle_hits, [], f"feed.csv contains @handles or @user: {handle_hits}")

        # 2. artifacts/campus_day.csv
        cd_path = ARTIFACTS_DIR / "campus_day.csv"
        self.assertTrue(cd_path.is_file(), "Missing artifacts/campus_day.csv")
        cd_bad_cols, cd_hits = _scan_csv_for_pii_and_handles(cd_path)
        self.assertEqual(cd_bad_cols, [], f"campus_day.csv contains forbidden PII columns: {cd_bad_cols}")
        self.assertEqual(cd_hits, [], f"campus_day.csv contains @handles: {cd_hits}")

        # 3. artifacts/clean_tweets.pkl
        pkl_path = ARTIFACTS_DIR / "clean_tweets.pkl"
        self.assertTrue(pkl_path.is_file(), "Missing artifacts/clean_tweets.pkl")
        pkl_df = pd.read_pickle(pkl_path)
        self.assertIsInstance(pkl_df, pd.DataFrame)
        pkl_bad_cols = [c for c in pkl_df.columns if c.lower() in FORBIDDEN_PII_LOWER]
        self.assertEqual(pkl_bad_cols, [], f"clean_tweets.pkl contains forbidden PII columns: {pkl_bad_cols}")

        for col in ("Actual_tweet", "raw_text", "clean_text"):
            if col in pkl_df.columns:
                s = pkl_df[col].dropna().astype(str)
                n_handles = int(s.str.contains(HANDLE_RE, regex=True).sum())
                n_at_user = int(s.str.contains("@user", case=False, regex=False).sum())
                self.assertEqual(n_handles, 0, f"clean_tweets.pkl[{col}] has {n_handles} @handles")
                self.assertEqual(n_at_user, 0, f"clean_tweets.pkl[{col}] has {n_at_user} '@user' tokens")


# ===========================================================================
# 3. Data Pipeline Primary Key Uniqueness & Synthetic Fallback
# ===========================================================================


class TestDataPipelineAndPrimaryKeys(unittest.TestCase):
    def _assert_primary_keys(self, target_dir: Path) -> None:
        pk_single_checks = [
            ("scad_events_clean.csv", "eventid"),
            ("scad_ops_clean.csv", "eventid"),
            ("scad_education_candidates_clean.csv", "eventid"),
            ("protest_incidents_clean.csv", "event_id"),
            ("sasria_claims_by_event.csv", "event_id"),
            ("sasria_claims_lines_clean.csv", "claim_line_id"),
            ("student_grievances_clean.csv", "grievance_id"),
            ("student_awareness_survey_clean.csv", "response_id"),
            ("location_reference_clean.csv", "campus_id"),
        ]
        for fname, pk in pk_single_checks:
            with self.subTest(dataset=fname, pk=pk):
                df = pd.read_csv(target_dir / fname, usecols=[pk], low_memory=False)
                self.assertGreater(len(df), 0, f"{fname} is empty")
                self.assertEqual(int(df[pk].isna().sum()), 0, f"{fname}.{pk} has nulls")
                self.assertTrue(df[pk].is_unique, f"{fname}.{pk} is not unique")

        # sublocal == 1 invariant for SCAD
        for scad_name in ("scad_events_clean.csv", "scad_ops_clean.csv"):
            scad_df = pd.read_csv(target_dir / scad_name, usecols=["sublocal"], low_memory=False)
            self.assertTrue((scad_df["sublocal"] == 1).all(), f"{scad_name} contains sublocal != 1")

        # Composite PK: university_operations_clean.csv (campus_id, reporting_month)
        ops_df = pd.read_csv(target_dir / "university_operations_clean.csv", usecols=["campus_id", "reporting_month"], low_memory=False)
        self.assertGreater(len(ops_df), 0)
        self.assertEqual(int(ops_df.duplicated(subset=["campus_id", "reporting_month"]).sum()), 0)

        # Composite PK: scad_campus_events_2015_2016.csv (campus, date)
        bridge_df = pd.read_csv(target_dir / "scad_campus_events_2015_2016.csv", low_memory=False)
        self.assertGreater(len(bridge_df), 0)
        self.assertIn("source", bridge_df.columns)
        self.assertEqual(int(bridge_df.duplicated(subset=["campus", "date"]).sum()), 0)

        # Composite PK: sasm_monthly_campus_summary.csv (year_month, campus, campaign)
        monthly_df = pd.read_csv(target_dir / "sasm_monthly_campus_summary.csv", low_memory=False)
        self.assertGreater(len(monthly_df), 0)
        self.assertEqual(int(monthly_df.duplicated(subset=["year_month", "campus", "campaign"]).sum()), 0)

    def test_cleaned_datasets_primary_key_uniqueness(self) -> None:
        for fname in EXPECTED_CLEANED_FILES:
            self.assertTrue((CLEANED_DIR / fname).is_file(), f"Missing cleaned file: {CLEANED_DIR / fname}")

        self._assert_primary_keys(CLEANED_DIR)

        audit = json.loads((CLEANED_DIR / "sasm_audit_summary.json").read_text(encoding="utf-8"))
        for key in (
            "total_logical",
            "clean_loaded",
            "malformed_isolated",
            "unicode_anomalies",
            "exact_dups_removed",
            "id_dups_removed",
            "final_unique_rows",
        ):
            self.assertIn(key, audit, f"Missing key '{key}' in sasm_audit_summary.json")

        corpus = pd.read_csv(CLEANED_DIR / "sasm_modeling_corpus.csv", low_memory=False)
        self.assertGreaterEqual(len(corpus), 25000)
        self.assertLessEqual(len(corpus), 35000)
        self.assertTrue((corpus["gt_kind"] == "real").all(), "Real SASM corpus must set gt_kind='real'")

    def test_synthetic_fallback_cli_and_non_pollution(self) -> None:
        raw_before = _snapshot_tree(DATA_DIR / "raw")
        cleaned_before = _snapshot_tree(CLEANED_DIR)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "data_pipeline.py"),
                    "--synthetic-fallback",
                    "--output-dir",
                    str(tmp_path),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"data_pipeline.py --synthetic-fallback failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )

            for fname in EXPECTED_CLEANED_FILES:
                fpath = tmp_path / fname
                self.assertTrue(fpath.is_file(), f"Synthetic fallback missing {fname}")
                self.assertGreater(fpath.stat().st_size, 0, f"Synthetic fallback file empty: {fname}")

            manifest = json.loads((tmp_path / "cleaning_manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest.get("using_synthetic"), "cleaning_manifest.json must report using_synthetic=True")

            self._assert_primary_keys(tmp_path)

            for fname in ("sasm_modeling_corpus.csv", "sasm_monthly_campus_summary.csv"):
                bad_cols, hits = _scan_csv_for_pii_and_handles(tmp_path / fname)
                self.assertEqual(bad_cols, [])
                self.assertEqual(hits, [])

        self.assertEqual(_snapshot_tree(DATA_DIR / "raw"), raw_before, "data/raw/ was modified during synthetic fallback!")
        self.assertEqual(_snapshot_tree(CLEANED_DIR), cleaned_before, "data/cleaned/ was modified during synthetic fallback!")


# ===========================================================================
# 4. Sasria Risk Module & Scientific Honesty
# ===========================================================================


class TestSasriaRiskModule(unittest.TestCase):
    def test_sasria_synthetic_fallback_generates_4_figures(self) -> None:
        sasria_path = SRC_DIR / "sasria_risk.py"
        self.assertTrue(sasria_path.is_file(), f"Missing Sasria module: {sasria_path}")

        figures_before = _snapshot_tree(FIGURES_DIR)

        spec = importlib.util.spec_from_file_location("sasria_risk", sasria_path)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            help_proc = subprocess.run(
                [sys.executable, str(sasria_path), "--help"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            help_out = (help_proc.stdout or "") + (help_proc.stderr or "")

            ran = False
            if help_proc.returncode == 0 and ("--synthetic-fallback" in help_out or "--synthetic" in help_out):
                synth_flag = "--synthetic-fallback" if "--synthetic-fallback" in help_out else "--synthetic"
                cmd = [sys.executable, str(sasria_path), synth_flag]
                if "--figures-dir" in help_out:
                    cmd += ["--figures-dir", str(tmp_path)]
                elif "--output-dir" in help_out:
                    cmd += ["--output-dir", str(tmp_path)]
                if "--cleaned-dir" in help_out:
                    cmd += ["--cleaned-dir", str(tmp_path / "nonexistent_cleaned")]
                proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"sasria_risk.py CLI failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )
                ran = True

            # Also verify programmatic import execution if a run entrypoint is exported
            for fn_name in ("run_sasria_risk_suite", "run_sasria_analysis", "run_sasria_risk", "run_analysis", "run"):
                fn = getattr(mod, fn_name, None)
                if callable(fn):
                    sig = inspect.signature(fn)
                    kwargs: dict[str, Any] = {}
                    if "synthetic_fallback" in sig.parameters:
                        kwargs["synthetic_fallback"] = True
                    elif "use_synthetic" in sig.parameters:
                        kwargs["use_synthetic"] = True
                    if "figures_dir" in sig.parameters:
                        kwargs["figures_dir"] = tmp_path
                    elif "output_dir" in sig.parameters:
                        kwargs["output_dir"] = tmp_path
                    if "cleaned_dir" in sig.parameters:
                        kwargs["cleaned_dir"] = tmp_path / "nonexistent_cleaned"
                    if "data_dir" in sig.parameters:
                        kwargs["data_dir"] = tmp_path / "nonexistent_cleaned"
                    if "n_boot" in sig.parameters:
                        kwargs["n_boot"] = 200
                    res = fn(**kwargs)
                    self.assertIsNotNone(res)
                    ran = True
                    break

            self.assertTrue(
                ran,
                "src/sasria_risk.py must support --synthetic-fallback CLI (with --output-dir/--figures-dir) or a callable run_* entrypoint",
            )

            for fig_name in SASRIA_FIGURES:
                fig_path = tmp_path / fig_name
                if not fig_path.exists():
                    # Check nested figures/ subdir in case --output-dir writes to <output_dir>/figures/
                    nested = tmp_path / "figures" / fig_name
                    if nested.exists():
                        fig_path = nested
                self.assertTrue(fig_path.is_file(), f"Missing synthetic Sasria figure: {fig_name} in {tmp_path}")
                data = fig_path.read_bytes()
                self.assertGreater(len(data), 1024, f"Sasria figure too small / empty: {fig_path}")
                self.assertTrue(data.startswith(PNG_MAGIC), f"Invalid PNG header: {fig_path}")

        self.assertEqual(
            _snapshot_tree(FIGURES_DIR),
            figures_before,
            "outputs/figures/ was modified during synthetic tempdir Sasria run!",
        )

    def test_sasria_scientific_honesty_and_no_leakage(self) -> None:
        sasria_py = SRC_DIR / "sasria_risk.py"
        sasria_md = DOCS_DIR / "SASRIA_RISK_ANALYSIS.md"
        self.assertTrue(sasria_py.is_file(), f"Missing {sasria_py}")
        self.assertTrue(sasria_md.is_file(), f"Missing {sasria_md}")

        py_src = sasria_py.read_text(encoding="utf-8")
        md_src = sasria_md.read_text(encoding="utf-8")

        # 1. Verify no affirmative claims predicting exact Rand payout amounts
        forbidden_claim_patterns = (
            re.compile(r"(?<!never\s)(?<!not\s)(?<!no\s)\bpredict(?:s|ing)?\s+(?:exact\s+)?rand\s+(?:insurance\s+)?payout", re.I),
            re.compile(r"(?<!never\s)(?<!not\s)(?<!no\s)\bforecast(?:s|ing)?\s+(?:exact\s+)?(?:rand\s+)?claim\s+amount", re.I),
        )
        for label, text in (("src/sasria_risk.py", py_src), ("docs/SASRIA_RISK_ANALYSIS.md", md_src)):
            for pat in forbidden_claim_patterns:
                self.assertIsNone(pat.search(text), f"Forbidden Rand payout prediction claim in {label}: {pat.pattern}")

        self.assertRegex(
            md_src.lower(),
            r"(not|never|zero|disavow|do not|does not).*?(rand|payout|claim amount)",
            "docs/SASRIA_RISK_ANALYSIS.md must explicitly disavow Rand payout prediction",
        )

        # 2. Verify agreement_reached is NOT accessed as a DataFrame column/attribute in sasria_risk.py
        tree = ast.parse(py_src)
        parent_map: dict[ast.AST, ast.AST] = {}
        for p_node in ast.walk(tree):
            for child in ast.iter_child_nodes(p_node):
                parent_map[child] = p_node

        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "agreement_reached":
                self.fail(f"agreement_reached attribute accessed in src/sasria_risk.py line {node.lineno}")
            if isinstance(node, ast.Subscript):
                sl = node.slice
                if isinstance(sl, ast.Constant) and sl.value == "agreement_reached":
                    self.fail(f"agreement_reached subscripted in src/sasria_risk.py line {node.lineno}")
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "agreement_reached" in node.value:
                # Allowed only in module/function docstrings, quarantine list definitions, or explicit exclusion captions
                cur: ast.AST | None = node
                in_quarantine_assign = False
                is_docstring = isinstance(parent_map.get(node), ast.Expr)
                while cur is not None:
                    if isinstance(cur, ast.Assign):
                        for t in cur.targets:
                            if isinstance(t, ast.Name) and any(k in t.id.lower() for k in ("quarantine", "forbidden", "excluded")):
                                in_quarantine_assign = True
                    cur = parent_map.get(cur)
                text_low = node.value.lower()
                is_exclusion_note = any(k in text_low for k in ("excluded", "quarantine", "forbidden", "never", "leakage"))
                self.assertTrue(
                    is_docstring or in_quarantine_assign or is_exclusion_note,
                    f"agreement_reached used outside exclusion/quarantine context at line {node.lineno}: {node.value!r}",
                )


# ===========================================================================
# 5. Artifacts, build_netlify.py Structure Lock & Flask app.app Smoke Tests
# ===========================================================================


class TestArtifactsAndAppSmoke(unittest.TestCase):
    def test_canonical_8_artifacts_exist(self) -> None:
        for fname in CANONICAL_ARTIFACTS:
            fpath = ARTIFACTS_DIR / fname
            self.assertTrue(fpath.is_file(), f"Missing canonical artifact: {fpath}")
            self.assertGreater(fpath.stat().st_size, 0, f"Artifact is empty: {fpath}")

    def test_model_joblib_build_netlify_structure_lock(self) -> None:
        model = joblib.load(ARTIFACTS_DIR / "model.joblib")
        self.assertTrue(hasattr(model, "calibrated_classifiers_"))
        outer_cc = model.calibrated_classifiers_[0]
        outer_cal = outer_cc.calibrators[0]
        self.assertTrue(_is_finite_number(float(outer_cal.a_)))
        self.assertTrue(_is_finite_number(float(outer_cal.b_)))

        pipe = outer_cc.estimator.estimator
        self.assertIn("pre", pipe.named_steps)
        self.assertIn("clf", pipe.named_steps)

        pre = pipe.named_steps["pre"]
        for key in ("w", "c", "num"):
            self.assertIn(key, pre.named_transformers_, f"Missing transformer '{key}' in model pipeline")

        tf_w = pre.named_transformers_["w"]
        tf_c = pre.named_transformers_["c"]
        scaler = pre.named_transformers_["num"]
        self.assertTrue(hasattr(tf_w, "vocabulary_") and hasattr(tf_w, "idf_"))
        self.assertTrue(hasattr(tf_c, "vocabulary_") and hasattr(tf_c, "idf_"))
        self.assertTrue(hasattr(scaler, "mean_") and hasattr(scaler, "scale_"))

        inner_clf = pipe.named_steps["clf"]
        self.assertTrue(hasattr(inner_clf, "calibrated_classifiers_"))
        icc = inner_clf.calibrated_classifiers_[0]
        self.assertTrue(hasattr(icc.estimator, "coef_"))
        self.assertTrue(hasattr(icc.estimator, "intercept_"))
        self.assertTrue(hasattr(icc.calibrators[0], "a_"))
        self.assertTrue(hasattr(icc.calibrators[0], "b_"))

        X, clean = cl.single_text_frame("Fees must fall protest")
        self.assertIsInstance(clean, str)
        probs = model.predict_proba(X)
        self.assertEqual(probs.shape, (1, 2))
        self.assertTrue(np.all(np.isfinite(probs)))
        self.assertGreaterEqual(float(probs[0, 1]), 0.0)
        self.assertLessEqual(float(probs[0, 1]), 1.0)
        self.assertAlmostEqual(float(probs[0].sum()), 1.0, places=5)

    def test_explainer_and_vocab_artifacts(self) -> None:
        explainer = joblib.load(ARTIFACTS_DIR / "explainer.joblib")
        self.assertIn("tf", explainer.named_steps)
        self.assertIn("lr", explainer.named_steps)
        tf = explainer.named_steps["tf"]
        lr = explainer.named_steps["lr"]
        self.assertTrue(hasattr(tf, "vocabulary_") and hasattr(tf, "idf_"))
        self.assertTrue(hasattr(lr, "coef_"))

        vec = tf.transform(["fees must fall protest"])
        contrib = vec.multiply(lr.coef_[0])
        self.assertEqual(contrib.shape[1], len(tf.get_feature_names_out()))

        vocab = json.loads((ARTIFACTS_DIR / "vocab.json").read_text(encoding="utf-8"))
        self.assertIsInstance(vocab, list)
        self.assertGreater(len(vocab), 10)
        self.assertTrue(all(isinstance(w, str) and w == w.lower() for w in vocab))
        self.assertEqual(vocab, sorted(vocab))

    def test_config_json_contract(self) -> None:
        cfg = json.loads((ARTIFACTS_DIR / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg.get("model"), "Linear SVM (calibrated)")
        self.assertTrue(_is_finite_number(cfg.get("threshold")))

        risk_cal = cfg.get("risk_cal")
        self.assertIsInstance(risk_cal, dict, "config.json['risk_cal'] must be a non-null dict")
        self.assertTrue(_is_finite_number(risk_cal.get("coef")))
        self.assertTrue(_is_finite_number(risk_cal.get("intercept")))

        band_rates = cfg.get("band_rates")
        self.assertIsInstance(band_rates, dict)
        for band in ("Low", "Medium", "High", "Critical"):
            self.assertIn(band, band_rates, f"Missing band '{band}' in band_rates")
            entry = band_rates[band]
            self.assertIsInstance(entry, dict)
            self.assertIsInstance(entry.get("n"), int)
            self.assertTrue(entry.get("rate") is None or _is_finite_number(entry.get("rate")))

        test_metrics = cfg.get("test_metrics")
        self.assertIsInstance(test_metrics, dict)
        for mkey in ("Precision", "Recall", "F1", "F2", "MCC", "Balanced_Acc", "PR_AUC", "ROC_AUC", "Brier"):
            self.assertIn(mkey, test_metrics, f"Missing metric '{mkey}' in config.json['test_metrics']")
            self.assertTrue(_is_finite_number(test_metrics[mkey]), f"Non-numeric test_metrics['{mkey}']")

        # Validate CIs if exported in config.json (test_metrics_ci / ci / *_ci)
        ci_container = cfg.get("test_metrics_ci") or cfg.get("bootstrap_ci") or cfg.get("ci")
        if ci_container is not None:
            self.assertIsInstance(ci_container, dict)
            self.assertGreater(len(ci_container), 0)
            for k, bounds in ci_container.items():
                self.assertIsInstance(bounds, (list, tuple), f"CI '{k}' must be [low, high]")
                self.assertEqual(len(bounds), 2)
                self.assertTrue(_is_finite_number(bounds[0]) and _is_finite_number(bounds[1]))
                self.assertLessEqual(float(bounds[0]), float(bounds[1]))

        for k, v in test_metrics.items():
            if k.lower().endswith("_ci"):
                self.assertIsInstance(v, (list, tuple))
                self.assertEqual(len(v), 2)
                self.assertLessEqual(float(v[0]), float(v[1]))

        campuses = cfg.get("campuses", {})
        self.assertEqual(set(campuses.keys()), set(cl.CAMPUSES.keys()))

        events_df = pd.read_csv(ARTIFACTS_DIR / "events.csv")
        self.assertTrue({"campus", "date"}.issubset(events_df.columns))
        self.assertGreater(len(events_df), 0)

        cd_df = pd.read_csv(ARTIFACTS_DIR / "campus_day.csv")
        self.assertGreater(len(cd_df), 0)
        self.assertTrue(
            {"campus", "date", "n", "n_esc", "n3", "esc3", "vol_z", "esc_rate3", "neg_rate3", "hist30", "E", "V", "N", "H", "risk", "band"}.issubset(cd_df.columns)
        )

    def test_flask_app_smoke_endpoints(self) -> None:
        if str(APP_DIR) not in sys.path:
            sys.path.insert(0, str(APP_DIR))
        import app as flask_app_mod

        client = flask_app_mod.app.test_client()

        r_home = client.get("/")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn(b"CampusAccompany", r_home.data)

        for endpoint in (
            "/api/meta",
            "/api/overview",
            "/api/campus/Wits?date=2015-10-29",
            "/api/intelligence",
            "/api/scenarios",
            "/api/scenario/unisa_registration",
        ):
            with self.subTest(endpoint=endpoint):
                resp = client.get(endpoint)
                self.assertEqual(resp.status_code, 200, f"{endpoint} returned {resp.status_code}")
                payload = resp.get_json()
                self.assertIsInstance(payload, dict, f"{endpoint} did not return JSON dict")

        r_analyze = client.post(
            "/api/analyze",
            json={"text": "Students blocked the gate over NSFAS delays"},
        )
        self.assertEqual(r_analyze.status_code, 200)
        a_json = r_analyze.get_json()
        for key in ("p", "threshold", "flagged", "verdict", "campus", "topics", "emotions", "up", "down"):
            self.assertIn(key, a_json, f"/api/analyze missing '{key}'")
        self.assertGreaterEqual(float(a_json["p"]), 0.0)
        self.assertLessEqual(float(a_json["p"]), 1.0)


# ===========================================================================
# 6. Unified Notebook Execution & Outputs Figures Check
# ===========================================================================


class TestNotebookAndOutputs(unittest.TestCase):
    def test_notebooks_exist(self) -> None:
        nb1 = NOTEBOOKS_DIR / "CampusAccompany_AI.ipynb"
        nb2 = NOTEBOOKS_DIR / "CampusAccompany Notebook (1).ipynb"
        self.assertTrue(nb1.is_file(), f"Missing unified Notebook 1: {nb1}")
        self.assertTrue(nb2.is_file(), f"Missing preserved Notebook 2: {nb2}")

    def test_unified_notebook_zero_execution_errors_and_sections(self) -> None:
        nb1_path = NOTEBOOKS_DIR / "CampusAccompany_AI.ipynb"
        nb = json.loads(nb1_path.read_text(encoding="utf-8"))
        cells = nb.get("cells", [])
        self.assertGreater(len(cells), 20)

        code_cells = [c for c in cells if c.get("cell_type") == "code"]
        errors: list[tuple[int, str]] = []
        executed_count = 0
        all_text_parts: list[str] = []

        for idx, cell in enumerate(cells):
            src = "".join(cell.get("source", [])) if isinstance(cell.get("source"), list) else str(cell.get("source", ""))
            all_text_parts.append(src)
            if cell.get("cell_type") == "code":
                if cell.get("execution_count") is not None:
                    executed_count += 1
                for out in cell.get("outputs", []):
                    if out.get("output_type") == "error":
                        errors.append((idx, f"{out.get('ename')}: {out.get('evalue')}"))
                    elif out.get("output_type") == "stream":
                        txt = out.get("text", [])
                        all_text_parts.append("".join(txt) if isinstance(txt, list) else str(txt))
                    elif out.get("output_type") in ("execute_result", "display_data"):
                        data = out.get("data", {})
                        if "text/plain" in data:
                            tp = data["text/plain"]
                            all_text_parts.append("".join(tp) if isinstance(tp, list) else str(tp))

        self.assertEqual(errors, [], f"CampusAccompany_AI.ipynb contains execution errors: {errors}")
        self.assertGreater(executed_count, 0, "CampusAccompany_AI.ipynb has no executed code cells")

        full_text = "\n".join(all_text_parts).lower()
        for keyword_group in (
            ("sasria_risk",),
            ("scad_ops", "scad_events", "etype"),
            ("sasm", "sams2015_16"),
            ("protest_incidents", "sasria_claims"),
            ("mann-whitney", "mannwhitneyu"),
            ("kruskal",),
            ("spearman",),
            ("95% ci", "confidence interval", "bootstrap", "wilson"),
            ("circularity", "weak_label"),
        ):
            self.assertTrue(
                any(k in full_text for k in keyword_group),
                f"Unified notebook missing required content matching any of {keyword_group}",
            )

    def test_outputs_figures_count_and_sasria_pngs(self) -> None:
        pngs = sorted(FIGURES_DIR.glob("*.png"))
        self.assertGreaterEqual(
            len(pngs),
            10,
            f"Expected >= 10 PNG figures in outputs/figures/, found {len(pngs)}: {[p.name for p in pngs]}",
        )
        png_names = {p.name for p in pngs}
        for req in SASRIA_FIGURES:
            self.assertIn(req, png_names, f"Missing required Sasria figure in outputs/figures/: {req}")

        for p in pngs:
            data = p.read_bytes()
            self.assertGreater(len(data), 1024, f"Figure file too small / empty: {p}")
            self.assertTrue(data.startswith(PNG_MAGIC), f"Invalid PNG magic header: {p}")


if __name__ == "__main__":
    unittest.main()
