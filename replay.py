#!/usr/bin/env python3
"""Offline replay of the flagship register. No API key, no network.

Re-runs the deterministic verifier over all 13 register findings
(9 verified, 4 rejected in evidence/final_verified.json) against the
bundled citation excerpts in evidence/replay-corpus/. Each excerpt
file reproduces only the cited lines, at their original line numbers;
every other line is a placeholder. The flagship corpus itself stays
local. What replay proves: every citation in the register matches
the quoted text at the cited path and line, spans two files, and
carries its identifier. What it cannot prove: that the excerpts match
the original corpus. That check happened on 2026-12-10 against the
files on disk and is recorded in the register's curation note.

One rejected finding was curated out by hand after passing citation
checks. Replay reports it as citation-valid and curated out, matching
the register. The other three rejections reproduce from the
numeric_check ledger path, which does not exist in the excerpt tree,
the same reason recorded in the register.

Exit code 0 when replay matches the register, 1 on any mismatch.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import verifier

HERE = Path(__file__).resolve().parent


def replay(register_path: Path | None = None,
           corpus_root: Path | None = None) -> int:
    register_path = register_path or HERE / "evidence" / "final_verified.json"
    corpus_root = corpus_root or HERE / "evidence" / "replay-corpus"
    register = json.loads(register_path.read_text())
    cache: dict = {}
    mismatches = 0
    counts = {"verified": 0, "rejected": 0}
    for section in ("verified", "rejected"):
        for entry in register[section]:
            finding = entry["finding"]
            result = verifier.verify_finding(corpus_root, finding, cache)
            curated = any(r.startswith("Curated out")
                          for r in entry.get("reasons", []))
            if curated:
                ok = result["status"] == "verified"
                label = "rejected (curated out; citations valid)"
            else:
                ok = result["status"] == section
                label = result["status"]
            counts[section] += 1
            if not ok:
                mismatches += 1
            mark = "ok " if ok else "MISMATCH"
            print(f"[{mark}] {label}: {finding.get('claim', '')[:100]}")
            for reason in result["reasons"]:
                print(f"         {reason}")
    print(f"replay: {counts['verified']} verified, "
          f"{counts['rejected']} rejected, {mismatches} mismatch(es) "
          f"against the register")
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(replay())
