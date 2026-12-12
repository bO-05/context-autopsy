"""Run: python3 -m unittest discover -s tests -v   (from context-autopsy/)"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import packer
import verifier
from packer import Tier


def make_root(files: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp())
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


class PackerTests(unittest.TestCase):
    def test_anchors_and_budget(self):
        root = make_root({"a/ledger.csv": "tic,flag\n111,clean\n222,SB*\n",
                          "b/notes.md": "TIC 222 is clean.\n"})
        tiers = [Tier("t", ["a/*.csv", "b/*.md"], "test")]
        r = packer.pack(root, budget_tokens=10_000, tiers=tiers)
        self.assertIn('<<<FILE path="a/ledger.csv"', r.corpus_text)
        self.assertIn("3|222,SB*", r.corpus_text)  # original line numbers
        self.assertEqual(r.manifest["files_included"], 2)

    def test_truncation_is_marked_and_manifested(self):
        root = make_root({"big.csv": "tic,x\n" + "1,2\n" * 5000})
        tiers = [Tier("t", ["big.csv"], "test")]
        r = packer.pack(root, budget_tokens=5_000, tiers=tiers)
        self.assertIn("<<<TRUNCATED", r.corpus_text)
        self.assertTrue(r.manifest["included"][0]["truncated"])
        self.assertLessEqual(r.manifest["est_tokens_used"], 5_000)

    def test_denylist_and_secret_scan_fail_closed(self):
        root = make_root({".env": "X=1\n", "ok.md": "hello\n"})
        tiers = [Tier("t", [".env", "ok.md"], "test")]
        r = packer.pack(root, 10_000, tiers=tiers)
        self.assertEqual([p["path"] for p in r.manifest["included"]], ["ok.md"])
        root2 = make_root({"leak.md": "key is sk-" + "a" * 30 + "\n"})
        with self.assertRaises(packer.SecretScanError):
            packer.pack(root2, 10_000, tiers=[Tier("t", ["leak.md"], "t")])

    def test_token_estimator_monotonic(self):
        self.assertGreater(packer.estimate_tokens("x" * 3600), 900)


class VerifierTests(unittest.TestCase):
    def setUp(self):
        self.root = make_root({
            "ledger.csv": "tic,flag\n222,SIMBAD target SB*\n",
            "claim.md": "TIC 222 has no flag in any layer.\n"})

    def finding(self, quote="SIMBAD target SB*"):
        return {"claim": "clean vs flagged", "severity": "high",
                "contradiction_type": "clean_vs_flagged", "tic_id": "222",
                "citations": [
                    {"path": "ledger.csv", "line": 2, "quote": quote},
                    {"path": "claim.md", "line": 1, "quote": "no flag"}],
                "numeric_check": {"ledger_path": "ledger.csv",
                                  "tic_id": "222", "field": "flag",
                                  "expected": "SIMBAD target SB*"}}

    def test_verified(self):
        r = verifier.verify_all(self.root, {"findings": [self.finding()]})
        self.assertEqual(r["counts"], {"verified": 1, "rejected": 0})

    def test_fabricated_quote_rejected(self):
        r = verifier.verify_all(
            self.root, {"findings": [self.finding("confirmed planet")]})
        self.assertEqual(r["counts"]["rejected"], 1)
        self.assertIn("quote does not match", r["rejected"][0]["reasons"][0]
                      + str(r["rejected"][0]["reasons"]))

    def test_single_file_and_bad_line_rejected(self):
        f = self.finding()
        f["citations"] = [f["citations"][0],
                          {"path": "ledger.csv", "line": 99, "quote": "x"}]
        r = verifier.verify_all(self.root, {"findings": [f]})
        reasons = " ".join(r["rejected"][0]["reasons"])
        self.assertIn("2 different files", reasons)
        self.assertIn("out of range", reasons)

    def test_numeric_mismatch_rejected(self):
        f = self.finding()
        f["numeric_check"]["expected"] = "clean"
        r = verifier.verify_all(self.root, {"findings": [f]})
        self.assertEqual(r["counts"]["rejected"], 1)

    def test_numeric_check_markdown_ledger_rejected_not_crash(self):
        # Regression, 2026-12-12: a finding pointed numeric_check at a
        # markdown file with an empty tic_id. DictReader gave a None
        # key and the verifier crashed instead of rejecting.
        root = make_root({
            "brief.md": "| rows | stars |\n| --- | --- |\n"
                        "| 1851209 | 1879371 | extra |\n",
            "claim.md": "TIC 222 has no flag in any layer.\n",
            "ledger.csv": "tic,flag\n222,SIMBAD target SB*\n"})
        f = self.finding()
        f["numeric_check"] = {"ledger_path": "brief.md", "tic_id": "",
                              "field": "rows", "expected": "1851209"}
        r = verifier.verify_all(root, {"findings": [f]})
        self.assertEqual(r["counts"]["rejected"], 1)
        self.assertIn("numeric_check", " ".join(r["rejected"][0]["reasons"]))


if __name__ == "__main__":
    unittest.main()


class GeneralFolderTests(unittest.TestCase):
    def test_pack_folder_any_directory(self):
        root = make_root({
            "README.md": "Station K-7 is excluded.\n",
            "data/stations.csv": "station,status\nK-7,active\n",
            "code/detect.py": "THRESHOLD = 5.0\n",
            "notes.log": "run finished\n",
            "image.png": "not text",
            ".env": "SECRET=1\n",
        })
        r = packer.pack_folder(root, budget_tokens=100_000)
        paths = [p["path"] for p in r.manifest["included"]]
        self.assertEqual(r.manifest["mode"], "folder")
        self.assertIn("README.md", paths)
        self.assertIn("code/detect.py", paths)
        self.assertNotIn(".env", paths)
        self.assertNotIn("image.png", paths)
        self.assertIn('path="data/stations.csv"', r.corpus_text)

    def test_pack_folder_secret_fails_closed(self):
        root = make_root({"leak.md": "key is sk-" + "b" * 30 + "\n"})
        with self.assertRaises(packer.SecretScanError):
            packer.pack_folder(root, budget_tokens=100_000)

    def test_sample_corpus_mock_pipeline(self):
        import json
        here = Path(__file__).resolve().parent.parent
        corpus = here / "examples" / "sample-corpus"
        if not corpus.exists():
            self.skipTest("sample corpus not in this checkout")
        r = packer.pack_folder(corpus)
        self.assertEqual(r.manifest["files_included"], 14)
        payload = json.loads(
            (here / "examples" / "sample_mock_findings.json").read_text())
        report = verifier.verify_all(corpus, payload)
        self.assertEqual(report["counts"], {"verified": 3, "rejected": 1})

    def test_entity_id_must_appear_in_cited_line(self):
        root = make_root({"a.md": "K-7 active\n", "b.md": "K-7 excluded\n"})
        finding = {"claim": "x", "severity": "high",
                   "contradiction_type": "status_conflict",
                   "tic_id": None, "entity_id": "descriptive phrase",
                   "citations": [
                       {"path": "a.md", "line": 1, "quote": "K-7 active"},
                       {"path": "b.md", "line": 1, "quote": "K-7 excluded"}]}
        report = verifier.verify_all(root, {"findings": [finding]})
        self.assertEqual(report["counts"]["rejected"], 1)
        finding["entity_id"] = "K-7"
        report = verifier.verify_all(root, {"findings": [finding]})
        self.assertEqual(report["counts"]["verified"], 1)

    def test_cost_math(self):
        import context_autopsy
        usage = {"prompt_tokens": 2_744_164, "completion_tokens": 28_085,
                 "prompt_tokens_details": {"cached_tokens": 0}}
        self.assertAlmostEqual(context_autopsy.cost_usd(usage), 0.2885,
                               places=3)
        cached = {"prompt_tokens": 2_744_164, "completion_tokens": 0,
                  "prompt_tokens_details": {"cached_tokens": 2_744_164}}
        self.assertAlmostEqual(context_autopsy.cost_usd(cached), 0.0274,
                               places=3)

    def test_flagship_replay_matches_register(self):
        import contextlib
        import io
        import replay
        here = Path(__file__).resolve().parent.parent
        if not (here / "evidence" / "final_verified.json").exists():
            self.skipTest("register evidence ships in repo/ only")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(replay.replay(), 0)
