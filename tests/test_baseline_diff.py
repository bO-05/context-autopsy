"""Offline tests for --baseline diff-audit / CI regression mode and exit codes."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import context_autopsy
import savant_client


def make_root(files: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp())
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


def _entry(claim, entity, p1, l1, q1, p2, l2, q2, severity="high",
           ctype="status_conflict"):
    return {
        "finding": {
            "claim": claim,
            "severity": severity,
            "contradiction_type": ctype,
            "tic_id": None,
            "entity_id": entity,
            "citations": [
                {"path": p1, "line": l1, "quote": q1},
                {"path": p2, "line": l2, "quote": q2},
            ],
            "numeric_check": None,
        },
        "status": "verified",
        "reasons": [],
        "warnings": [],
    }


def _api_resp(findings):
    return {
        "model": "subq-savant-1.4",
        "usage": {
            "prompt_tokens": 500,
            "completion_tokens": 100,
            "total_tokens": 600,
            "prompt_tokens_details": {"cached_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 50},
        },
        "finish_reasons": ["stop"],
        "choices": [{
            "message": {
                "content": json.dumps({
                    "findings": findings,
                    "audit_summary": "ok",
                })
            }
        }],
    }


class BaselineDiffTests(unittest.TestCase):
    def setUp(self):
        self.root = make_root({
            "a.md": "Station K-7 is excluded.\nThreshold is 8.0.\nCount is 1240.\n",
            "b.md": "Station K-7 is active.\nSNR_THRESHOLD = 5.0\nCount is 1024.\n",
        })
        self.e_k7 = _entry(
            "K-7 excluded vs active", "K-7",
            "a.md", 1, "Station K-7 is excluded",
            "b.md", 1, "Station K-7 is active",
            severity="high", ctype="status_conflict",
        )
        self.e_snr = _entry(
            "Threshold 8.0 vs 5.0", None,
            "a.md", 2, "Threshold is 8.0",
            "b.md", 2, "SNR_THRESHOLD = 5.0",
            severity="medium", ctype="code_vs_docs",
        )
        self.e_cnt = _entry(
            "Count 1240 vs 1024", None,
            "a.md", 3, "Count is 1240",
            "b.md", 3, "Count is 1024",
            severity="low", ctype="number_drift",
        )

    def test_diff_new_resolved_unchanged(self):
        baseline = {"verified": [self.e_k7, self.e_snr], "rejected": []}
        current = {"verified": [self.e_k7, self.e_cnt], "rejected": []}
        d = context_autopsy.diff_against_baseline(current, baseline)
        self.assertEqual(d["counts"], {
            "new": 1,
            "resolved": 1,
            "unchanged": 1,
            "new_at_or_above_fail_on": 1,
        })
        self.assertEqual(d["new"][0]["finding"]["contradiction_type"],
                         "number_drift")
        self.assertEqual(d["resolved"][0]["finding"]["contradiction_type"],
                         "code_vs_docs")
        self.assertEqual(d["unchanged"][0]["finding"]["contradiction_type"],
                         "status_conflict")

    def test_line_move_with_same_quotes_stays_unchanged(self):
        # Simulate +12 lines inserted above both cited lines; quotes unchanged.
        shifted = _entry(
            "Threshold 8.0 vs 5.0 (reworded)", None,
            "a.md", 14, "Threshold is 8.0",
            "b.md", 14, "SNR_THRESHOLD = 5.0",
            severity="medium", ctype="code_vs_docs",
        )
        baseline = {"verified": [self.e_snr], "rejected": []}
        current = {"verified": [shifted], "rejected": []}
        d = context_autopsy.diff_against_baseline(current, baseline)
        self.assertEqual(d["counts"]["new"], 0)
        self.assertEqual(d["counts"]["resolved"], 0)
        self.assertEqual(d["counts"]["unchanged"], 1)

    def test_line_move_plus_quote_rewrite_and_no_entity_reports_new_and_resolved(self):
        # Documented failure mode: lines shift AND both quotes change AND no
        # shared entity AND claim text differs -> cannot prove identity.
        rewritten = _entry(
            "Detector threshold disagrees with docs", None,
            "a.md", 20, "Acceptance cutoff is 8.0",
            "b.md", 20, "DEFAULT_SNR = 5.0",
            severity="medium", ctype="code_vs_docs",
        )
        baseline = {"verified": [self.e_snr], "rejected": []}
        current = {"verified": [rewritten], "rejected": []}
        d = context_autopsy.diff_against_baseline(current, baseline)
        self.assertEqual(d["counts"]["new"], 1)
        self.assertEqual(d["counts"]["resolved"], 1)
        self.assertEqual(d["counts"]["unchanged"], 0)

    def test_cli_exit_codes_and_fail_on_severity(self):
        td = Path(tempfile.mkdtemp())
        baseline_path = td / "baseline.json"
        baseline_path.write_text(json.dumps({
            "verified": [self.e_k7], "rejected": []}))

        # Case 1: unchanged -> exit 0
        out0 = td / "out0"
        with mock.patch.object(savant_client, "call_savant",
                               return_value=_api_resp([self.e_k7["finding"]])):
            rc0 = context_autopsy.main([
                str(self.root), "--baseline", str(baseline_path),
                "--out", str(out0),
            ])
        self.assertEqual(rc0, context_autopsy.EXIT_OK)
        self.assertEqual(
            json.loads((out0 / "diff.json").read_text())["counts"]["new"], 0)

        # Case 2: new low-severity contradiction with default --fail-on low -> exit 1
        out1 = td / "out1"
        with mock.patch.object(
                savant_client, "call_savant",
                return_value=_api_resp(
                    [self.e_k7["finding"], self.e_cnt["finding"]])):
            rc1 = context_autopsy.main([
                str(self.root), "--baseline", str(baseline_path),
                "--out", str(out1),
            ])
        self.assertEqual(rc1, context_autopsy.EXIT_NEW_FINDINGS)
        self.assertIn("## Baseline diff", (out1 / "report.md").read_text())

        # Case 3: new low-severity contradiction with --fail-on high -> exit 0
        out2 = td / "out2"
        with mock.patch.object(
                savant_client, "call_savant",
                return_value=_api_resp(
                    [self.e_k7["finding"], self.e_cnt["finding"]])):
            rc2 = context_autopsy.main([
                str(self.root), "--baseline", str(baseline_path),
                "--fail-on", "high", "--out", str(out2),
            ])
        self.assertEqual(rc2, context_autopsy.EXIT_OK)
        diff2 = json.loads((out2 / "diff.json").read_text())
        self.assertEqual(diff2["counts"]["new"], 1)
        self.assertEqual(diff2["counts"]["new_at_or_above_fail_on"], 0)

    def test_cli_operational_error_exit_code_2(self):
        td = Path(tempfile.mkdtemp())
        # Missing baseline file -> exit 2
        rc_missing = context_autopsy.main([
            str(self.root), "--baseline", str(td / "does-not-exist.json"),
            "--out", str(td / "out_missing"),
        ])
        self.assertEqual(rc_missing, context_autopsy.EXIT_OPERATIONAL_ERROR)

        # Missing API key -> exit 2 (never hits network)
        baseline_path = td / "baseline.json"
        baseline_path.write_text(json.dumps({"verified": [], "rejected": []}))
        env_backup = os.environ.pop("SUBQ_API_KEY", None)
        try:
            rc_nokey = context_autopsy.main([
                str(self.root), "--baseline", str(baseline_path),
                "--out", str(td / "out_nokey"),
            ])
        finally:
            if env_backup is not None:
                os.environ["SUBQ_API_KEY"] = env_backup
        self.assertEqual(rc_nokey, context_autopsy.EXIT_OPERATIONAL_ERROR)


if __name__ == "__main__":
    unittest.main()
