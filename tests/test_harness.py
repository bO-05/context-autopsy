import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import context_autopsy
import harness
import repro


class ClosedLoopHarnessTests(unittest.TestCase):
    def test_harness_fixes_numeric_drift_and_never_mutates_source_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "proj"
            repo.mkdir()
            (repo / "README.md").write_text("Default port is 6900.\n", encoding="utf-8")
            (repo / "server.py").write_text("DEFAULT_PORT = 6899\n", encoding="utf-8")
            orig_readme = (repo / "README.md").read_text(encoding="utf-8")

            report = {
                "verified": [{
                    "finding": {
                        "claim": "README says port 6900 while server.py sets 6899.",
                        "severity": "medium",
                        "contradiction_type": "code_vs_docs",
                        "citations": [
                            {"path": "README.md", "line": 1, "quote": "Default port is 6900."},
                            {"path": "server.py", "line": 1, "quote": "DEFAULT_PORT = 6899"},
                        ],
                    }
                }]
            }
            rr = repro.run_repros_for_report(report, repo)
            self.assertEqual(rr["counts"]["repro-confirmed"], 1)

            out = base / "out"
            kb = out / "autopsy-kb"
            hs = harness.run_closed_loop_harness(report, rr, repo, out_dir=out, kb_dir=kb)
            self.assertEqual(hs["counts"]["fix-verified"], 1)
            self.assertFalse(hs["source_corpus_mutated"])
            # Source repo on disk MUST remain completely untouched.
            self.assertEqual((repo / "README.md").read_text(encoding="utf-8"), orig_readme)
            self.assertTrue((out / "harness_results.json").is_file())
            self.assertTrue((out / "applied_fixes" / "fix_00.diff").is_file())
            self.assertTrue((kb / "FIX_LEDGER.md").is_file())
            self.assertIn("6899", (out / "applied_fixes" / "fix_00.diff").read_text(encoding="utf-8"))

    def test_harness_minor_version_assert_fixes_python_not_pep440_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "pkg"
            repo.mkdir()
            (repo / "pyproject.toml").write_text('dependencies = ["urllib3>=1.26,<3"]\n', encoding="utf-8")
            (repo / "check.py").write_text("def f(minor):\n    assert minor >= 21\n", encoding="utf-8")
            report = {
                "verified": [{
                    "finding": {
                        "claim": "Runtime asserts minor >= 21 while pyproject declares urllib3>=1.26,<3.",
                        "severity": "medium",
                        "contradiction_type": "number_drift",
                        "citations": [
                            {"path": "check.py", "line": 2, "quote": "assert minor >= 21"},
                            {"path": "pyproject.toml", "line": 1, "quote": '"urllib3>=1.26,<3"'},
                        ],
                    }
                }]
            }
            rr = repro.run_repros_for_report(report, repo)
            self.assertEqual(rr["counts"]["repro-confirmed"], 1)
            hs = harness.run_closed_loop_harness(report, rr, repo)
            self.assertEqual(hs["counts"]["fix-verified"], 1)
            res = hs["results"][0]
            self.assertEqual(res["target_file"], "check.py")
            self.assertIn("assert minor >= 26", res["diff"])
            self.assertTrue(res["ast_ok"])

    def test_cli_harness_end_to_end_mock_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "app"
            repo.mkdir()
            (repo / "docs.md").write_text("If you specify a wrong path you get a SSLError.\n", encoding="utf-8")
            (repo / "adapter.py").write_text("def check():\n    raise OSError('missing')\n", encoding="utf-8")
            mock_path = base / "mock.json"
            mock_path.write_text(json.dumps({
                "findings": [{
                    "claim": "Docs promise SSLError while adapter raises OSError.",
                    "severity": "medium",
                    "contradiction_type": "code_vs_docs",
                    "tic_id": None,
                    "entity_id": None,
                    "citations": [
                        {"path": "docs.md", "line": 1, "quote": "If you specify a wrong path you get a SSLError."},
                        {"path": "adapter.py", "line": 2, "quote": "raise OSError('missing')"},
                    ],
                }],
                "audit_summary": "mock harness test",
            }), encoding="utf-8")
            out = base / "out"
            rc = context_autopsy.main([
                str(repo), "--mock", str(mock_path), "--harness", "--out", str(out)
            ])
            self.assertEqual(rc, 0)
            hs = json.loads((out / "harness_results.json").read_text(encoding="utf-8"))
            self.assertEqual(hs["counts"]["fix-verified"], 1)
            self.assertTrue((out / "autopsy-kb" / "FIX_LEDGER.md").is_file())

    def test_scale_curve_builds_from_committed_evidence_only(self):
        import scale_curve
        doc = scale_curve.build_scale_curve()
        self.assertGreaterEqual(len(doc["points"]), 12)
        self.assertEqual(doc["max_prompt_tokens_verified"], 3686068)
        # Sorted ascending by prompt tokens
        toks = [p["prompt_tokens"] for p in doc["points"]]
        self.assertEqual(toks, sorted(toks))


if __name__ == "__main__":
    unittest.main()
