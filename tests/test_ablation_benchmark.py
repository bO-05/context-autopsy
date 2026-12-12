import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ablation
import benchmark


class TestAblationScoring(unittest.TestCase):
    def test_bm25_finds_relevant_chunk(self):
        chunks = [
            {"path": "a.md", "lines": [(1, "clean survivor SIMBAD EB flag")],
             "text": "clean survivor SIMBAD EB flag"},
            {"path": "b.md", "lines": [(1, "routine log entry ok")],
             "text": "routine log entry ok"},
        ]
        top = ablation.bm25_topk(chunks, "SIMBAD EB clean", k=1)
        self.assertEqual(top[0]["path"], "a.md")

    def test_parse_corpus_anchors(self):
        text = ('<<<FILE path="x.md" tier="t" lines="1-2">>>\n'
                '1|first\n2|second\n<<<END FILE>>>')
        files = ablation.parse_corpus(text)
        self.assertEqual(files[0][0], "x.md")
        self.assertEqual(files[0][1], [(1, "first"), (2, "second")])

    def test_cost_math(self):
        usage = {"prompt_tokens": 1_000_000, "completion_tokens": 0,
                 "prompt_tokens_details": {"cached_tokens": 0}}
        self.assertAlmostEqual(ablation.cost(usage), 0.10)


class TestBenchmarkGenerator(unittest.TestCase):
    def test_generate_small(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bench"
            meta = benchmark.generate(20_000, out, n_planted=20)
            self.assertEqual(meta["planted"], 20)
            truth = json.loads((out / "ground_truth.json").read_text())
            self.assertEqual(len(truth), 20)
            for row in truth:
                for side in ("a", "b"):
                    path = out / row[f"{side}_path"]
                    lines = path.read_text().splitlines()
                    self.assertIn(row["entity"],
                                  lines[row[f"{side}_line"] - 1])

    def test_hard_pairs_are_indirect(self):
        import random
        rng = random.Random(1)
        for i in range(5):
            kind, entity, a, b = benchmark.planted_pair_hard(i, rng)
            self.assertIn(entity, a)
            self.assertIn(entity, b)
            self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
