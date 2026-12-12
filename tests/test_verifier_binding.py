"""Regression and adversarial tests for verifier semantic binding."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import packer
import verifier


def make_root(files: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp())
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


class VerifierSemanticBindingTests(unittest.TestCase):
    def setUp(self):
        self.root = make_root({
            "table.md": (
                "# Summary\n"
                "| station | status | events |\n"
                "| --- | --- | ---: |\n"
                "| K-7 | active | **1,024** |\n"
            ),
            "readme.md": "Station K-7 is excluded; March total is 1,240.\n"
                         "Note: true value is | --- | here.\n",
            "ledger.csv": "id,events\nK-7,1024.0\n",
        })

    def _base_finding(self, **kw):
        f = {
            "claim": "K-7 events 1,240 vs 1,024",
            "severity": "high",
            "contradiction_type": "number_drift",
            "tic_id": None,
            "entity_id": "K-7",
            "citations": [
                {"path": "readme.md", "line": 1,
                 "quote": "Station K-7 is excluded"},
                {"path": "table.md", "line": 4,
                 "quote": "| K-7 | active | **1,024** |"},
            ],
            "numeric_check": None,
        }
        f.update(kw)
        return f

    def test_markdown_table_numeric_check_passes_typed_number(self):
        # 1024 matches **1,024** numerically (comma + markdown bold stripped)
        f = self._base_finding(numeric_check={
            "ledger_path": "table.md", "tic_id": "K-7",
            "field": "events", "expected": "1024",
        })
        r = verifier.verify_all(self.root, {"findings": [f]})
        self.assertEqual(r["counts"], {"verified": 1, "rejected": 0})
        self.assertEqual(r["verified"][0]["warnings"], [])

    def test_adversarial_markdown_table_mismatch_rejected(self):
        # Previously passed with a warning because .md was ignored; now rejects.
        f = self._base_finding(numeric_check={
            "ledger_path": "table.md", "tic_id": "K-7",
            "field": "events", "expected": "9999",
        })
        r = verifier.verify_all(self.root, {"findings": [f]})
        self.assertEqual(r["counts"], {"verified": 0, "rejected": 1})
        self.assertIn("numeric_check (markdown)",
                      " ".join(r["rejected"][0]["reasons"]))

    def test_markdown_numeric_traversal_rejected(self):
        outside = self.root.parent / "secret-table.md"
        outside.write_text("| id | v |\n| --- | --- |\n| K-7 | 1 |\n")
        f = self._base_finding(numeric_check={
            "ledger_path": "../secret-table.md", "tic_id": "K-7",
            "field": "v", "expected": "1",
        })
        r = verifier.verify_all(self.root, {"findings": [f]})
        self.assertEqual(r["counts"]["rejected"], 1)
        self.assertIn("escapes corpus root",
                      " ".join(r["rejected"][0]["reasons"]))

    def test_csv_typed_numeric_equality(self):
        # 1024 == 1024.0 numerically
        f = self._base_finding(numeric_check={
            "ledger_path": "ledger.csv", "tic_id": "K-7",
            "field": "events", "expected": "1,024",
        })
        r = verifier.verify_all(self.root, {"findings": [f]})
        self.assertEqual(r["counts"], {"verified": 1, "rejected": 0})

    def test_adversarial_punctuation_and_stopword_quotes_rejected(self):
        # Previously passed MIN_QUOTE_CHARS=4; now rejected on quote specificity.
        for bad_quote in ("| --- |", "true", "note"):
            f = self._base_finding(citations=[
                {"path": "readme.md", "line": 2, "quote": bad_quote},
                {"path": "table.md", "line": 4,
                 "quote": "| K-7 | active | **1,024** |"},
            ], entity_id=None)
            r = verifier.verify_all(self.root, {"findings": [f]})
            self.assertEqual(r["counts"]["rejected"], 1, bad_quote)

    def test_truncation_awareness_marks_verification_partial(self):
        big_root = make_root({
            "a.md": "K-7 is excluded.\n",
            "big.csv": "id,status\n" + "K-7,active\n" * 4000,
        })
        pack_res = packer.pack_folder(big_root, budget_tokens=4_000)
        f = {
            "claim": "K-7 excluded vs active",
            "severity": "high",
            "contradiction_type": "status_conflict",
            "tic_id": None,
            "entity_id": "K-7",
            "citations": [
                {"path": "a.md", "line": 1, "quote": "K-7 is excluded"},
                {"path": "big.csv", "line": 2, "quote": "K-7,active"},
            ],
            "numeric_check": None,
        }
        r = verifier.verify_all(big_root, {"findings": [f]},
                                manifest=pack_res.manifest)
        self.assertEqual(r["counts"], {"verified": 1, "rejected": 0})
        entry = r["verified"][0]
        self.assertEqual(entry["verification_scope"], "partial")
        self.assertIn("[truncated_source]", " ".join(entry["warnings"]))

    def test_untruncated_files_report_full_scope(self):
        pack_res = packer.pack_folder(self.root, budget_tokens=100_000)
        r = verifier.verify_all(self.root, {"findings": [self._base_finding()]},
                                manifest=pack_res.manifest)
        self.assertEqual(r["counts"], {"verified": 1, "rejected": 0})
        self.assertEqual(r["verified"][0]["verification_scope"], "full")

    def test_entity_single_file_warning_has_named_class(self):
        root = make_root({
            "a.md": "K-7 is active in ledger.\n",
            "b.md": "No station in the batch is active.\n",
        })
        f = {
            "claim": "Batch claims no active station, but K-7 is active",
            "severity": "high",
            "contradiction_type": "clean_vs_flagged",
            "tic_id": None,
            "entity_id": "K-7",
            "citations": [
                {"path": "a.md", "line": 1, "quote": "K-7 is active"},
                {"path": "b.md", "line": 1,
                 "quote": "No station in the batch is active"},
            ],
            "numeric_check": None,
        }
        r = verifier.verify_all(root, {"findings": [f]})
        self.assertEqual(r["counts"], {"verified": 1, "rejected": 0})
        self.assertIn("[entity_single_file]",
                      " ".join(r["verified"][0]["warnings"]))


if __name__ == "__main__":
    unittest.main()
