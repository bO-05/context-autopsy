"""Offline mocked tests for --agent follow-up loop, stopping rules, prefix preservation, and autopsy-kb/ notes."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import agent_loop
import context_autopsy
import packer
import prompt as prompt_mod
import verifier


def _make_mini_corpus(base: Path) -> Path:
    root = base / "repo"
    root.mkdir()
    (root / "README.md").write_text(
        "Timeout default is 30 seconds.\n"
        "Retries default is 5 attempts.\n",
        encoding="utf-8",
    )
    (root / "config.py").write_text(
        "DEFAULT_TIMEOUT = 10\n"
        "DEFAULT_RETRIES = 2\n",
        encoding="utf-8",
    )
    (root / "CHANGELOG.md").write_text(
        "v2.0: lowered retries from 5 to 2.\n",
        encoding="utf-8",
    )
    return root


class AgentLoopTests(unittest.TestCase):
    def test_prefix_preservation_round_control_and_kb_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = _make_mini_corpus(base)
            packed = packer.pack_folder(root, budget_tokens=100_000)
            base_msgs = prompt_mod.build_messages(packed.corpus_text, preset="folder")

            initial_payload = {
                "findings": [{
                    "claim": "README says timeout is 30 seconds while config.py sets 10.",
                    "severity": "high",
                    "contradiction_type": "code_vs_docs",
                    "tic_id": None,
                    "entity_id": None,
                    "citations": [
                        {"path": "README.md", "line": 1, "quote": "Timeout default is 30 seconds."},
                        {"path": "config.py", "line": 1, "quote": "DEFAULT_TIMEOUT = 10"},
                    ],
                }],
                "audit_summary": "initial pass",
            }
            initial_report = verifier.verify_all(root, initial_payload, manifest=packed.manifest)
            self.assertEqual(initial_report["counts"]["verified"], 1)

            seen_messages = []

            def fake_call(msgs, *, model, reasoning):
                seen_messages.append(msgs)
                if len(seen_messages) == 1:
                    # Round 1 returns 1 duplicate + 1 genuinely new verified finding.
                    payload = {
                        "findings": [
                            initial_payload["findings"][0],
                            {
                                "claim": "README says retries default is 5 while config.py sets 2.",
                                "severity": "medium",
                                "contradiction_type": "code_vs_docs",
                                "tic_id": None,
                                "entity_id": None,
                                "citations": [
                                    {"path": "README.md", "line": 2, "quote": "Retries default is 5 attempts."},
                                    {"path": "config.py", "line": 2, "quote": "DEFAULT_RETRIES = 2"},
                                ],
                            },
                        ],
                        "audit_summary": "round 1",
                    }
                    return {
                        "model": model,
                        "usage": {
                            "prompt_tokens": 1000,
                            "completion_tokens": 200,
                            "total_tokens": 1200,
                            "prompt_tokens_details": {"cached_tokens": 950},
                            "completion_tokens_details": {"reasoning_tokens": 100},
                        },
                        "choices": [{"message": {"content": json.dumps(payload)}}],
                    }
                # Round 2 returns 0 new findings -> must trigger early stop.
                return {
                    "model": model,
                    "usage": {
                        "prompt_tokens": 1050,
                        "completion_tokens": 80,
                        "total_tokens": 1130,
                        "prompt_tokens_details": {"cached_tokens": 950},
                        "completion_tokens_details": {"reasoning_tokens": 40},
                    },
                    "choices": [{"message": {"content": json.dumps({"findings": [], "audit_summary": "round 2 clean"})}}],
                }

            out = agent_loop.run_agent_loop(
                root,
                packed.corpus_text,
                initial_report,
                manifest=packed.manifest,
                initial_usage={
                    "prompt_tokens": 950,
                    "completion_tokens": 150,
                    "total_tokens": 1100,
                    "prompt_tokens_details": {"cached_tokens": 0},
                },
                max_rounds=3,
                est_tokens_used=packed.manifest["est_tokens_used"],
                call_fn=fake_call,
            )
            summary = out["agent_summary"]
            self.assertEqual(summary["rounds_completed"], 2)
            self.assertEqual(summary["stop_reason"], "no_new_findings")
            self.assertEqual(summary["initial_verified"], 1)
            self.assertEqual(summary["final_verified"], 2)
            self.assertEqual(summary["agent_new_verified"], 1)

            # Verify exact multi-turn prefix preservation (msgs[0..1] byte-identical to Pass 1).
            for msgs in seen_messages:
                self.assertEqual(len(msgs), 4)
                self.assertEqual(msgs[0], base_msgs[0])
                self.assertEqual(msgs[1], base_msgs[1])
                self.assertEqual(msgs[2]["role"], "assistant")
                self.assertEqual(msgs[3]["role"], "user")
                self.assertIn("AGENT FOLLOW-UP AUDIT ROUND", msgs[3]["content"])

            # Verify dated cited knowledge notes + cross-links + INDEX + LEDGER.
            kb_dir = base / "autopsy-kb"
            kb_info = agent_loop.write_knowledge_base(
                kb_dir, "mini-repo", out["combined_report"], summary, run_date="2026-12-12"
            )
            self.assertEqual(kb_info["notes_count"], 2)
            self.assertTrue((kb_dir / "INDEX.md").is_file())
            self.assertTrue((kb_dir / "LEDGER.md").is_file())
            note_files = sorted(p for p in kb_dir.glob("2026-12-12-*.md"))
            self.assertEqual(len(note_files), 2)
            # Both notes share README.md + config.py, so each cross-links the other.
            note1_text = note_files[0].read_text()
            note2_text = note_files[1].read_text()
            self.assertIn("## Related notes (shared files)", note1_text)
            self.assertIn(note_files[1].name, note1_text)
            self.assertIn("## Follow-up questions that surfaced this note", note2_text)

    def test_max_cost_stops_agent_before_exceeding_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = _make_mini_corpus(base)
            packed = packer.pack_folder(root, budget_tokens=100_000)
            initial_report = verifier.verify_all(
                root,
                {
                    "findings": [{
                        "claim": "Timeout 30 vs 10",
                        "severity": "high",
                        "contradiction_type": "code_vs_docs",
                        "tic_id": None,
                        "entity_id": None,
                        "citations": [
                            {"path": "README.md", "line": 1, "quote": "Timeout default is 30 seconds."},
                            {"path": "config.py", "line": 1, "quote": "DEFAULT_TIMEOUT = 10"},
                        ],
                    }],
                    "audit_summary": "init",
                },
                manifest=packed.manifest,
            )
            called = []

            def should_not_call(*_a, **_kw):
                called.append(True)
                raise AssertionError("API should not be called when max_cost is reached")

            out = agent_loop.run_agent_loop(
                root,
                packed.corpus_text,
                initial_report,
                manifest=packed.manifest,
                initial_usage={"prompt_tokens": 1_000_000, "completion_tokens": 100_000},
                max_rounds=2,
                max_cost_usd=0.10,  # initial cost is already $0.15
                est_tokens_used=1_000_000,
                call_fn=should_not_call,
            )
            self.assertEqual(called, [])
            self.assertEqual(out["agent_summary"]["stop_reason"], "max_cost_reached")
            self.assertEqual(out["agent_summary"]["rounds_completed"], 0)
            self.assertEqual(out["agent_summary"]["rounds"][0]["status"], "skipped_budget")

    def test_cli_agent_mock_writes_ledger_and_kb(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = _make_mini_corpus(base)
            mock_file = base / "mock.json"
            mock_file.write_text(json.dumps({
                "findings": [{
                    "claim": "Timeout 30 vs 10",
                    "severity": "high",
                    "contradiction_type": "code_vs_docs",
                    "tic_id": None,
                    "entity_id": None,
                    "citations": [
                        {"path": "README.md", "line": 1, "quote": "Timeout default is 30 seconds."},
                        {"path": "config.py", "line": 1, "quote": "DEFAULT_TIMEOUT = 10"},
                    ],
                }],
                "audit_summary": "mock",
            }))
            out = base / "out"
            rc = context_autopsy.main([
                str(root), "--mock", str(mock_file), "--agent", "--repro", "--out", str(out)
            ])
            self.assertEqual(rc, 0)
            self.assertTrue((out / "agent_ledger.json").is_file())
            self.assertTrue((out / "autopsy-kb" / "INDEX.md").is_file())
            self.assertTrue((out / "autopsy-kb" / "LEDGER.md").is_file())

    def test_agent_seeds_recovery_from_rejected_when_initial_verified_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = _make_mini_corpus(base)
            packed = packer.pack_folder(root, budget_tokens=100_000)
            # Initial pass has 0 verified and 1 rejected (wrong line number).
            init_rep = verifier.verify_all(
                root,
                {
                    "findings": [{
                        "claim": "Timeout 30 vs 10",
                        "severity": "high",
                        "contradiction_type": "code_vs_docs",
                        "tic_id": None,
                        "entity_id": None,
                        "citations": [
                            {"path": "README.md", "line": 2, "quote": "Timeout default is 30 seconds."},
                            {"path": "config.py", "line": 1, "quote": "DEFAULT_TIMEOUT = 10"},
                        ],
                    }],
                    "audit_summary": "init",
                },
                manifest=packed.manifest,
            )
            self.assertEqual(init_rep["counts"]["verified"], 0)
            self.assertEqual(init_rep["counts"]["rejected"], 1)

            def recover_call(msgs, *, model, reasoning):
                # Confirm read-only verifier hint identifies exact line 1 on off-by-1 slip.
                self.assertIn("exact text appears on line 1", msgs[3]["content"])
                return {
                    "model": model,
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 900}},
                    "choices": [{
                        "message": {
                            "content": json.dumps({
                                "findings": [{
                                    "claim": "Timeout 30 vs 10",
                                    "severity": "high",
                                    "contradiction_type": "code_vs_docs",
                                    "tic_id": None,
                                    "entity_id": None,
                                    "citations": [
                                        {"path": "README.md", "line": 1, "quote": "Timeout default is 30 seconds."},
                                        {"path": "config.py", "line": 1, "quote": "DEFAULT_TIMEOUT = 10"},
                                    ],
                                }],
                                "audit_summary": "recovered",
                            })
                        }
                    }],
                }

            out = agent_loop.run_agent_loop(
                root, packed.corpus_text, init_rep, manifest=packed.manifest,
                max_rounds=1, call_fn=recover_call,
            )
            self.assertEqual(out["agent_summary"]["rounds_completed"], 1)
            self.assertEqual(out["agent_summary"]["final_verified"], 1)


if __name__ == "__main__":
    unittest.main()
