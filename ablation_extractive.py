#!/usr/bin/env python3
"""Arm C': extractive-summary baseline.

The LLM map-reduce arm was attempted twice on 2026-12-11: parallel
summary streams stalled, one chunk returned empty, sequential reruns
varied from 2 to over 10 minutes per 520k-token chunk. That attempt
is documented in the results note. This arm is the deterministic
fallback a practitioner would ship instead: per file, keep the first
lines plus every line matching contradiction-relevant keywords, with
citation anchors preserved, then audit the extract with the same
prompt, verifier, and scoring as the other arms.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "ablation"
sys.path.insert(0, str(HERE))
import ablation  # noqa: E402
import prompt as prompt_mod  # noqa: E402

KEYWORDS = re.compile(
    r"clean|uncatalogued|flag|EB\*|SB\*|ECL|NSS|binary|complete|shard|"
    r"survivor|candidate|threshold|SNR|cap|period|promis|follow|draft|"
    r"stale|checkpoint|tally|centroid|Gaia|SIMBAD|VSX|TOI|TCE",
    re.IGNORECASE)


def extract(corpus: str, head_lines=3, max_per_file=60) -> str:
    files = ablation.parse_corpus(corpus)
    parts = []
    for path, lines in files:
        kept = []
        for n, c in lines:
            if n <= head_lines or KEYWORDS.search(c):
                kept.append((n, c))
            if len(kept) >= max_per_file:
                break
        if not kept:
            continue
        parts.append(f'<<<FILE path="{path}" tier="extract" '
                     f'lines="{kept[0][0]}-{kept[-1][0]}">>>')
        parts.extend(f"{n}|{c}" for n, c in kept)
        parts.append("<<<END FILE>>>")
    return "\n".join(parts)


def main():
    corpus = (HERE / "out/full_corpus.txt").read_text()
    extract_text = extract(corpus)
    (OUT / "C_extractive_corpus.txt").write_text(extract_text)
    print("extract chars", len(extract_text))
    msgs = prompt_mod.build_messages(extract_text)
    resp = ablation.run_savant(msgs[0]["content"], msgs[1]["content"],
                               "C_extractive")
    gt = [r["finding"] for r in json.loads(
        (HERE / "out/final_verified.json").read_text())["verified"]]
    payload = ablation.parse_findings(resp)
    (OUT / "C_findings.json").write_text(json.dumps(payload, indent=2))
    s = ablation.score(payload, gt)
    report = s.pop("report")
    (OUT / "C_verified.json").write_text(json.dumps(report, indent=2))
    s.update({
        "usage": resp.get("usage"),
        "cost_usd_list": round(ablation.cost(resp.get("usage") or {}), 4),
        "wall_s": round(resp.get("_wall_s", 0), 1),
        "extract_chars": len(extract_text),
        "note": ("Deterministic extractive summary. LLM map-reduce "
                 "attempted 2026-12-11: parallel summary streams "
                 "stalled, one 520k-token chunk returned empty, "
                 "sequential chunk times varied 2 to 10+ minutes. "
                 "Arm replaced with the extractive baseline and the "
                 "attempt documented, not hidden."),
    })
    results_path = OUT / "ablation_results.json"
    results = json.loads(results_path.read_text())
    results["C_extractive_summary"] = s
    results_path.write_text(json.dumps(results, indent=2))
    print("C'", s["recall_hits"], "/9 verified", s["verified"], "of",
          s["findings_total"], resp.get("usage"))


if __name__ == "__main__":
    main()
