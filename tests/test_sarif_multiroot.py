"""Offline tests for multi-root packing/verification, SARIF 2.1.0 output,
--max-cost preflight guard, and demo HTML/SVG integrity."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import context_autopsy
import packer
import verifier


class MultiRootAndSarifTests(unittest.TestCase):
    def _make_two_repos(self, base: Path):
        repo_a = base / "lib_alpha"
        repo_b = base / "lib_beta"
        repo_a.mkdir()
        repo_b.mkdir()
        (repo_a / "README.md").write_text(
            "# Alpha\nDefault timeout is 30 seconds.\n"
        )
        (repo_b / "client.py").write_text(
            "DEFAULT_TIMEOUT = 10  # seconds\n"
        )
        return repo_a, repo_b

    def test_pack_folders_and_verify_cross_repo_finding(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo_a, repo_b = self._make_two_repos(base)
            res = packer.pack_folders([repo_a, repo_b], budget_tokens=50_000)
            self.assertEqual(res.manifest["mode"], "multi-folder")
            self.assertEqual(
                set(res.manifest["roots"].keys()), {"lib_alpha", "lib_beta"}
            )
            paths = {i["path"] for i in res.manifest["included"]}
            self.assertIn("lib_alpha/README.md", paths)
            self.assertIn("lib_beta/client.py", paths)

            verify_roots = {k: Path(v) for k, v in res.manifest["roots"].items()}
            payload = {
                "audit_summary": "Cross-repo timeout conflict.",
                "findings": [
                    {
                        "contradiction_type": "code_vs_docs",
                        "severity": "high",
                        "claim": "Alpha README says 30s timeout while Beta sets DEFAULT_TIMEOUT = 10.",
                        "citations": [
                            {"path": "lib_alpha/README.md", "line": 2,
                             "quote": "Default timeout is 30 seconds."},
                            {"path": "lib_beta/client.py", "line": 1,
                             "quote": "DEFAULT_TIMEOUT = 10"},
                        ],
                    }
                ],
            }
            rep = verifier.verify_all(verify_roots, payload, manifest=res.manifest)
            self.assertEqual(rep["counts"], {"verified": 1, "rejected": 0})

    def test_multi_root_rejects_traversal_and_unknown_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo_a, repo_b = self._make_two_repos(base)
            secret = base / "outside.txt"
            secret.write_text("SECRET_LINE = 99\n")
            verify_roots = {"lib_alpha": repo_a, "lib_beta": repo_b}
            payload = {
                "findings": [
                    {
                        "contradiction_type": "other",
                        "severity": "medium",
                        "claim": "Traversal attempt across root boundary.",
                        "citations": [
                            {"path": "lib_alpha/../outside.txt", "line": 1,
                             "quote": "SECRET_LINE = 99"},
                            {"path": "unknown_repo/client.py", "line": 1,
                             "quote": "DEFAULT_TIMEOUT = 10"},
                        ],
                    }
                ],
            }
            rep = verifier.verify_all(verify_roots, payload)
            self.assertEqual(rep["counts"], {"verified": 0, "rejected": 1})

    def test_cli_multi_root_sarif_and_baseline_new_only(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo_a, repo_b = self._make_two_repos(base)
            mock_f = base / "mock.json"
            mock_f.write_text(json.dumps({
                "audit_summary": "Two repos audited.",
                "findings": [
                    {
                        "contradiction_type": "code_vs_docs",
                        "severity": "high",
                        "claim": "Alpha README says 30s timeout while Beta sets DEFAULT_TIMEOUT = 10.",
                        "citations": [
                            {"path": "lib_alpha/README.md", "line": 2,
                             "quote": "Default timeout is 30 seconds."},
                            {"path": "lib_beta/client.py", "line": 1,
                             "quote": "DEFAULT_TIMEOUT = 10"},
                        ],
                    }
                ],
            }))
            out1 = base / "out1"
            rc = context_autopsy.main([
                str(repo_a), str(repo_b),
                "--mock", str(mock_f),
                "--sarif",
                "--out", str(out1),
            ])
            self.assertEqual(rc, context_autopsy.EXIT_OK)
            sarif = json.loads((out1 / "sarif.json").read_text())
            self.assertEqual(sarif["version"], "2.1.0")
            results = sarif["runs"][0]["results"]
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["level"], "error")
            self.assertEqual(
                results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                "lib_alpha/README.md",
            )
            self.assertEqual(
                results[0]["relatedLocations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                "lib_beta/client.py",
            )

            # With --baseline equal to out1/verified.json, SARIF has 0 new results.
            out2 = base / "out2"
            rc2 = context_autopsy.main([
                str(repo_a), str(repo_b),
                "--mock", str(mock_f),
                "--baseline", str(out1 / "verified.json"),
                "--sarif",
                "--out", str(out2),
            ])
            self.assertEqual(rc2, context_autopsy.EXIT_OK)
            sarif2 = json.loads((out2 / "sarif.json").read_text())
            self.assertEqual(len(sarif2["runs"][0]["results"]), 0)

    def test_max_cost_guard_aborts_before_api_call(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo_a, repo_b = self._make_two_repos(base)
            # Make file big enough that worst-case cost > $0.0001
            (repo_a / "big.txt").write_text("line of text data\n" * 500)
            out = base / "out"
            with mock.patch("context_autopsy.run_passes") as mocked:
                rc = context_autopsy.main([
                    str(repo_a), "--passes", "2",
                    "--max-cost", "0.0001",
                    "--out", str(out),
                ])
                self.assertEqual(rc, context_autopsy.EXIT_OPERATIONAL_ERROR)
                mocked.assert_not_called()

    def test_demo_docs_identical_and_no_svg_text_overflow(self):
        docs_html = (ROOT / "docs" / "index.html").read_text()
        demo_html = (ROOT / "demo" / "index.html").read_text()
        self.assertEqual(docs_html, demo_html)
        for m in re.finditer(
            r'<svg viewBox="0 0 (\d+) (\d+)"[^>]*>(.*?)</svg>',
            docs_html, re.S
        ):
            vb_w = int(m.group(1))
            for tm in re.finditer(r'<text x="(\d+)"[^>]*>(.*?)</text>', m.group(3)):
                x = int(tm.group(1))
                text = re.sub(r"<[^>]+>", "", tm.group(2))
                est_end = x + len(text) * 8.2
                self.assertLessEqual(
                    est_end, vb_w + 15,
                    f"SVG text {text!r} at x={x} overflows viewBox width {vb_w}",
                )

    def test_interactive_simulator_payload_and_offline_contract(self):
        docs_html = (ROOT / "docs" / "index.html").read_text()
        m = re.search(
            r'<script id="sim-data" type="application/json">(.*?)</script>',
            docs_html, re.S,
        )
        self.assertIsNotNone(m, "missing embedded sim-data JSON in docs/index.html")
        sim = json.loads(m.group(1).replace("<\\/", "</"))
        for key in ("flask_werkzeug", "celery_passes4", "requests", "sec_intc", "sec_ford", "vultur"):
            self.assertIn(key, sim)
            steps = sim[key]["steps"]
            self.assertEqual(len(steps), 5)
            for st in steps:
                self.assertTrue(st["title"])
                self.assertTrue(st["metrics"])
                self.assertTrue(st["detail"])
        # Confirm zero external script/stylesheet CDN dependencies for offline use.
        self.assertNotRegex(docs_html, r'<script[^>]+src=["\']https?://')
        self.assertNotRegex(docs_html, r'<link[^>]+href=["\']https?://')

    def test_human_story_layer_above_ledger_and_clean_prose(self):
        docs_html = (ROOT / "docs" / "index.html").read_text()
        story_pos = docs_html.find('class="story-section"')
        ledger_pos = docs_html.find("<h2>The ledger</h2>")
        self.assertGreater(story_pos, 0, "missing story-section")
        self.assertGreater(ledger_pos, story_pos, "story-section must precede The ledger")
        # Visible GitHub repo link in header (before story) and footer
        repo_link = '<a href="https://github.com/bO-05/context-autopsy">'
        self.assertIn(repo_link, docs_html)
        self.assertLess(docs_html.find(repo_link), story_pos,
                        "repo link must appear in header before story")
        self.assertGreater(docs_html.rfind(repo_link), ledger_pos,
                           "repo link must also appear in footer")
        story_block = docs_html[story_pos:ledger_pos]
        # All three public proof stories + Copy proof buttons + plain BM25 + caching + 1-min verify present
        for needle in (
            "Response.set_data",
            "TypeError",
            "well more than a decade",
            "$13.88",
            "BM25",
            "0 verified findings on Intel and 0 on Ford",
            "99.84%",
            "5.89x cheaper",
            "99.06%",
            "Verify in one minute",
            'class="copy-proof"',
            "https://github.com/pallets/werkzeug/blob/",
            "https://www.sec.gov/Archives/edgar/data/50863/",
            "https://www.sec.gov/Archives/edgar/data/37996/",
        ):
            self.assertIn(needle, story_block)
        # No em dashes inside the human story layer
        self.assertNotIn("&mdash;", story_block)
        self.assertNotIn("\u2014", story_block)
        # Confirm 19 repro-confirmed across 3 Python ecosystems, closed-loop harness (17/19), playgrounds, and scale curve
        self.assertIn("19 repro-confirmed", docs_html)
        self.assertIn("17/19 fix-verified", docs_html)
        self.assertIn('value="repro_confirmed"', docs_html)
        self.assertIn("Inspect sandbox stdout", docs_html)
        self.assertIn("Task-grounded scale curve: 66K to 3.69M prompt tokens", docs_html)
        for pid in ("lens-playground", "harness-playground", "viz-playground", "lens-data", "harness-data", "viz-data"):
            self.assertIn(f'id="{pid}"', docs_html)
        m_lens = re.search(r'<script id="lens-data" type="application/json">(.*?)</script>', docs_html, re.S)
        m_har = re.search(r'<script id="harness-data" type="application/json">(.*?)</script>', docs_html, re.S)
        m_viz = re.search(r'<script id="viz-data" type="application/json">(.*?)</script>', docs_html, re.S)
        self.assertTrue(m_lens and m_har and m_viz)
        lens_obj = json.loads(m_lens.group(1))
        har_obj = json.loads(m_har.group(1))
        viz_obj = json.loads(m_viz.group(1))
        self.assertEqual(set(lens_obj.keys()), {"intel", "ford", "celery", "flask_wz"})
        self.assertGreaterEqual(len(har_obj), 7)
        self.assertTrue(all(h["harness_status"] == "fix-verified" and h["diff"] for h in har_obj))
        self.assertGreaterEqual(len(viz_obj["scale_points"]), 15)
        self.assertEqual(len(viz_obj["cache_bars"]), 5)


if __name__ == "__main__":
    unittest.main()
