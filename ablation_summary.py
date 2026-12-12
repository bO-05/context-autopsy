#!/usr/bin/env python3
"""Arm C: map-reduce summary baseline.

Corpus split into file-group chunks of ~700k chars. Savant summarises
each chunk, instructed to preserve file paths, line numbers, entity
IDs and numbers. Summaries concatenated and audited with the same
prompt/verifier/scoring as the other arms. All requests counted.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "ablation"
sys.path.insert(0, str(HERE))
import ablation  # noqa: E402
import prompt as prompt_mod  # noqa: E402

SUMMARY_SYSTEM = (
    "You summarise one slice of a research corpus for a later "
    "contradiction audit. Preserve every file path, line number, "
    "entity or TIC ID, date, count, threshold and status claim you "
    "see, in compact lines of the form: path:line | entity | claim. "
    "Keep claims that could contradict claims elsewhere: clean or "
    "uncatalogued labels, binary or variable flags, counts, shard "
    "totals, promised actions, code thresholds, stale records. "
    "Drop routine log detail. Output only the compact lines.")


def chunk_by_files(corpus: str, max_chars=1_400_000):
    files = ablation.parse_corpus(corpus)
    chunks, current, size = [], [], 0
    for path, lines in files:
        text = (f'<<<FILE path="{path}">>>\n' + "\n".join(
            f"{n}|{c}" for n, c in lines) + "\n<<<END FILE>>>")
        if size + len(text) > max_chars and current:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(text)
        size += len(text)
    if current:
        chunks.append("\n".join(current))
    return chunks


def summarise(args):
    i, chunk = args
    resp = ablation.run_savant(SUMMARY_SYSTEM, chunk, f"C_summary_{i:02d}")
    content = ""
    if "error" not in resp:
        content = resp["choices"][0]["message"]["content"]
    if not content.strip():
        print(f"chunk {i} empty, retrying once")
        resp = ablation.run_savant(SUMMARY_SYSTEM, chunk,
                                   f"C_summary_{i:02d}_retry")
    if "error" in resp:
        return i, "", resp
    return i, resp["choices"][0]["message"]["content"], resp


def main():
    corpus = (HERE / "out/full_corpus.txt").read_text()
    chunks = chunk_by_files(corpus)
    print(f"summary chunks: {len(chunks)}")
    start = time.time()
    done = [summarise(item) for item in enumerate(chunks)]
    done.sort()
    summaries = "\n".join(text for _, text, _ in done)
    (OUT / "C_summaries.txt").write_text(summaries)
    total_usage = {"prompt_tokens": 0, "completion_tokens": 0,
                   "cached_tokens": 0}
    total_cost = 0.0
    for _, _, resp in done:
        u = resp.get("usage") or {}
        total_usage["prompt_tokens"] += u.get("prompt_tokens", 0)
        total_usage["completion_tokens"] += u.get("completion_tokens", 0)
        total_usage["cached_tokens"] += (
            u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        total_cost += ablation.cost(u)
    print("summaries chars", len(summaries), "usage", total_usage)

    msgs = prompt_mod.build_messages(summaries)
    resp = ablation.run_savant(msgs[0]["content"], msgs[1]["content"],
                               "C_summary_audit")
    wall = time.time() - start
    gt = [r["finding"] for r in json.loads(
        (HERE / "out/final_verified.json").read_text())["verified"]]
    payload = ablation.parse_findings(resp)
    (OUT / "C_findings.json").write_text(json.dumps(payload, indent=2))
    s = ablation.score(payload, gt)
    report = s.pop("report")
    (OUT / "C_verified.json").write_text(json.dumps(report, indent=2))
    u = resp.get("usage") or {}
    total_usage["prompt_tokens"] += u.get("prompt_tokens", 0)
    total_usage["completion_tokens"] += u.get("completion_tokens", 0)
    total_usage["cached_tokens"] += (
        u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    total_cost += ablation.cost(u)
    s.update({"usage_all_requests": total_usage,
              "audit_request_usage": u,
              "cost_usd_list": round(total_cost, 4),
              "wall_s": round(wall, 1),
              "summary_chunks": len(chunks),
              "summaries_chars": len(summaries)})
    results_path = OUT / "ablation_results.json"
    results = json.loads(results_path.read_text())
    results["C_summary_mapreduce"] = s
    results_path.write_text(json.dumps(results, indent=2))
    print("C", s["recall_hits"], "/9 verified", s["verified"], "of",
          s["findings_total"], total_usage, "wall", wall)


if __name__ == "__main__":
    main()
