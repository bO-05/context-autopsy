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


class TestNoPrivatePaths(unittest.TestCase):
    def test_no_hardcoded_helper_or_home_paths(self):
        here = Path(__file__).resolve().parent.parent
        for name in ("ablation.py", "benchmark.py", "benchmark_v2.py"):
            src = (here / name).read_text()
            self.assertNotIn("HELPER", src, name)
            self.assertNotIn("Path.home", src, name)
            self.assertIn("savant_client", src, name)

    def test_ablation_run_savant_uses_savant_client(self):
        from unittest import mock
        fake = {"usage": {"prompt_tokens": 1},
                "choices": [{"message": {"content": "{}"}}]}
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(ablation, "OUT", Path(td)), \
                mock.patch.object(ablation.savant_client, "call_savant",
                                  return_value=dict(fake)) as call:
            resp = ablation.run_savant("sys", "user", "T")
        call.assert_called_once()
        self.assertEqual(resp["usage"], {"prompt_tokens": 1})
        self.assertIn("_wall_s", resp)

    def test_benchmark_run_uses_savant_client(self):
        from unittest import mock
        fake = {"usage": {"prompt_tokens": 2},
                "choices": [{"message": {"content": "{}"}}]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out / "packed_corpus.txt").write_text("corpus text")
            with mock.patch.object(benchmark.savant_client, "call_savant",
                                   return_value=dict(fake)) as call:
                resp = benchmark.run(out)
            self.assertTrue((out / "response.json").exists())
        call.assert_called_once()
        self.assertEqual(resp["usage"], {"prompt_tokens": 2})

    def test_ablation_score_root_is_a_parameter(self):
        import inspect
        self.assertIn("root", inspect.signature(ablation.score).parameters)


class TestPublicAblation(unittest.TestCase):
    def test_bm25_subset_and_coverage_offline(self):
        import public_ablation
        corpus = (
            '<<<FILE path="docs/a.md" tier="docs" lines="1-3" of="3">>>\n'
            '1|Supported Python version is 3.11+.\n'
            '2|Default timeout is 30 seconds.\n'
            '3|See changelog for details.\n'
            '<<<END FILE path="docs/a.md">>>\n'
            '<<<FILE path="src/b.py" tier="code" lines="1-3" of="3">>>\n'
            '1|python_requires = ">=3.10"\n'
            '2|DEFAULT_TIMEOUT = 10\n'
            '3|pass\n'
            '<<<END FILE path="src/b.py">>>\n'
        )
        subset, stats = public_ablation.build_bm25_subset(
            corpus, budget_tokens=5000, chunk_lines=10
        )
        self.assertGreater(stats["chunks_selected"], 0)
        self.assertIn("docs/a.md", subset)
        ref = [
            {
                "label": "real",
                "claim": "Python version conflict",
                "citations": [
                    {"path": "docs/a.md", "line": 1},
                    {"path": "src/b.py", "line": 1},
                ],
            }
        ]
        cov = public_ablation.measure_coverage(stats["selected_ranges"], ref)
        self.assertEqual(cov["real_reference_total"], 1)
        self.assertEqual(cov["both_sides_retrieved"], 1)
