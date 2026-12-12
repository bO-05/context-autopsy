"""Offline tests for --passes N union mode, retries, prompt caching, and cost."""
import json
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


def _finding(claim, entity, p1, l1, q1, p2, l2, q2, severity="high",
             ctype="status_conflict"):
    return {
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
    }


def _api_resp(findings, prompt_tokens=1000, cached_tokens=0,
              completion_tokens=200, summary="ok"):
    return {
        "model": "subq-savant-1.4",
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "prompt_tokens_details": {"cached_tokens": cached_tokens},
            "completion_tokens_details": {"reasoning_tokens": 100},
        },
        "finish_reasons": ["stop"],
        "choices": [{
            "message": {
                "content": json.dumps({
                    "findings": findings,
                    "audit_summary": summary,
                })
            }
        }],
    }


class PassesUnionTests(unittest.TestCase):
    def setUp(self):
        self.root = make_root({
            "a.md": "Station K-7 is excluded from all results.\nThreshold is 8.0.\n",
            "b.md": "Station K-7 is active in the network.\nSNR_THRESHOLD = 5.0\n",
            "c.md": "Sensor B must be recalibrated before April.\n",
            "d.md": "Sensor B calibration unchanged since January.\n",
        })
        self.f_k7_a = _finding(
            "K-7 excluded vs active", "K-7",
            "a.md", 1, "Station K-7 is excluded",
            "b.md", 1, "Station K-7 is active",
        )
        # Same contradiction as f_k7_a, reversed citation order + ./ prefix
        self.f_k7_b = _finding(
            "K-7 status disagreement", "K-7",
            "./b.md", 1, "Station K-7 is active",
            "a.md", 1, "Station K-7 is excluded",
        )
        self.f_snr = _finding(
            "Threshold 8.0 vs 5.0", None,
            "a.md", 2, "Threshold is 8.0",
            "b.md", 2, "SNR_THRESHOLD = 5.0",
            ctype="code_vs_docs",
        )
        self.f_sensor = _finding(
            "Sensor B recalibration missing", "Sensor B",
            "c.md", 1, "Sensor B must be recalibrated",
            "d.md", 1, "Sensor B calibration unchanged",
            ctype="promised_followup_missing",
        )

    def test_dedupe_union_counts_and_cost_summation(self):
        seen_prompts = []

        def fake_call(messages, model, reasoning):
            seen_prompts.append(messages[1]["content"])
            if len(seen_prompts) == 1:
                return _api_resp([self.f_k7_a, self.f_snr],
                                 prompt_tokens=1_000_000, cached_tokens=0,
                                 completion_tokens=10_000)
            return _api_resp([self.f_k7_b, self.f_sensor],
                             prompt_tokens=1_000_000, cached_tokens=990_000,
                             completion_tokens=20_000)

        res = context_autopsy.run_passes(
            self.root, "CORPUS", passes=2, call_fn=fake_call)
        union = res["union_report"]
        summary = res["passes_summary"]

        # Exact prompt reuse across passes for prompt caching
        self.assertEqual(len(seen_prompts), 2)
        self.assertEqual(seen_prompts[0], seen_prompts[1])

        # Union deduplicates K-7 (found in passes 1 and 2)
        self.assertEqual(union["counts"], {"verified": 3, "rejected": 0})
        self.assertEqual(summary["passes_completed"], 2)
        self.assertEqual(summary["passes_failed"], 0)
        self.assertEqual(summary["per_pass"][0]["counts"]["verified"], 2)
        self.assertEqual(summary["per_pass"][1]["counts"]["verified"], 2)

        by_type = {e["finding"]["contradiction_type"]: e["found_in_passes"]
                   for e in union["verified"]}
        self.assertEqual(by_type["status_conflict"], [1, 2])
        self.assertEqual(by_type["code_vs_docs"], [1])
        self.assertEqual(by_type["promised_followup_missing"], [2])

        # Usage and cost summation (pass 1: $0.105, pass 2: $0.001 + $0.0099 + $0.01 = $0.0209)
        self.assertEqual(summary["total_usage"]["prompt_tokens"], 2_000_000)
        self.assertEqual(
            summary["total_usage"]["prompt_tokens_details"]["cached_tokens"],
            990_000,
        )
        self.assertEqual(summary["total_usage"]["completion_tokens"], 30_000)
        self.assertAlmostEqual(summary["total_cost_usd_list"], 0.1259, places=4)

    def test_empty_stream_retry_bound_recovers(self):
        calls = {"n": 0}

        def flaky_call(messages, model, reasoning):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise savant_client.EmptyStreamError("empty stream")
            return _api_resp([self.f_k7_a])

        res = context_autopsy.run_passes(
            self.root, "CORPUS", passes=1, max_retries=2, call_fn=flaky_call)
        summary = res["passes_summary"]
        self.assertEqual(calls["n"], 3)
        self.assertEqual(summary["passes_completed"], 1)
        self.assertEqual(len(summary["per_pass"][0]["attempts"]), 3)
        self.assertEqual(summary["per_pass"][0]["attempts"][0]["status"],
                         "empty_stream")
        self.assertEqual(summary["per_pass"][0]["attempts"][2]["status"], "ok")

    def test_failed_pass_accounting_union_proceeds(self):
        calls = {"n": 0}

        def partial_fail(messages, model, reasoning):
            calls["n"] += 1
            # Pass 1 exhausts 1 + 1 = 2 attempts; pass 2 succeeds on attempt 1
            if calls["n"] <= 2:
                raise savant_client.EmptyStreamError("empty stream")
            return _api_resp([self.f_snr])

        res = context_autopsy.run_passes(
            self.root, "CORPUS", passes=2, max_retries=1, call_fn=partial_fail)
        summary = res["passes_summary"]
        self.assertEqual(summary["passes_completed"], 1)
        self.assertEqual(summary["passes_failed"], 1)
        self.assertEqual(summary["per_pass"][0]["status"], "failed")
        self.assertEqual(len(summary["per_pass"][0]["attempts"]), 2)
        self.assertEqual(summary["per_pass"][1]["status"], "completed")
        self.assertEqual(res["union_report"]["counts"]["verified"], 1)

    def test_all_passes_failed_returns_operational_exit_code(self):
        def always_empty(messages, model, reasoning):
            raise savant_client.EmptyStreamError("empty stream")

        out = Path(tempfile.mkdtemp()) / "out"
        with mock.patch.object(savant_client, "call_savant",
                               side_effect=always_empty):
            rc = context_autopsy.main([
                str(self.root), "--passes", "2", "--max-retries", "1",
                "--out", str(out),
            ])
        self.assertEqual(rc, context_autopsy.EXIT_OPERATIONAL_ERROR)
        ps = json.loads((out / "passes_summary.json").read_text())
        self.assertEqual(ps["passes_completed"], 0)
        self.assertEqual(ps["passes_failed"], 2)

    def test_feed_rejections_appends_feedback_preserving_prefix(self):
        prompts = []
        bad_finding = _finding(
            "Fabricated claim", None,
            "a.md", 1, "does not exist in file",
            "b.md", 1, "Station K-7 is active",
        )

        def fake_call(messages, model, reasoning):
            prompts.append(messages[1]["content"])
            if len(prompts) == 1:
                return _api_resp([bad_finding])
            return _api_resp([self.f_k7_a])

        res = context_autopsy.run_passes(
            self.root, "CORPUS_BODY", passes=2,
            feed_rejections=True, call_fn=fake_call)
        self.assertEqual(len(prompts), 2)
        self.assertTrue(prompts[1].startswith(prompts[0]))
        self.assertIn("Prior pass rejections", prompts[1])
        self.assertIn("quote does not match", prompts[1])
        self.assertEqual(res["union_report"]["counts"]["verified"], 1)
        self.assertEqual(res["union_report"]["counts"]["rejected"], 1)


if __name__ == "__main__":
    unittest.main()
