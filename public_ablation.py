#!/usr/bin/env python3
"""Controlled public-corpus BM25 retrieval ablation for Context Autopsy.

Compares 128K-budget BM25 chunk retrieval against the recorded full-context
--passes 2 run on the exact same public repository commit (celery/celery at
72e1579830b3a475ae17a9109dab4a6fbb095adb), using:
- the exact same packer output (646 files, budget 2,800,000),
- generic per-contradiction-type queries fixed before inspecting retrieval
  coverage (zero Celery-specific keywords),
- the exact same folder-preset audit prompt (prompt.py),
- the exact same model (subq-savant-1.4, reasoning=low),
- the exact same multi-pass deduplication and deterministic verifier.

Stdlib only. Live calls require SUBQ_API_KEY in the environment.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import ablation
import context_autopsy
import packer
import savant_client

# Generic queries derived solely from prompt.py contradiction categories.
# Deliberately contain zero repo-specific tokens (no Celery module names,
# broker names, version numbers, or filenames).
GENERIC_QUERIES = [
    "supported version requires minimum python dependency compatibility",
    "deprecated removed legacy backend transport no longer supported",
    "default value port timeout interval limit threshold configuration",
    "security policy supported versions report vulnerability contact email",
    "experimental stable beta production status support matrix",
    "protocol specification header format argument order tuple list",
    "promised follow-up changelog release notes migration upgrade guide",
    "duplicate stale record conflicting statement documentation override",
]


def build_bm25_subset(corpus_text: str, budget_tokens: int = 128_000,
                      chunk_lines: int = 80) -> tuple[str, dict]:
    """Select top-scoring BM25 chunks across GENERIC_QUERIES up to budget."""
    import math
    from collections import Counter

    files = ablation.parse_corpus(corpus_text)
    chunks = ablation.chunk_corpus(files, chunk_lines=chunk_lines)
    docs = [ablation.TOKEN_RE.findall(c["text"].lower()) for c in chunks]
    df = Counter()
    for d in docs:
        df.update(set(d))
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / max(n, 1)

    best_score: dict[int, float] = {}
    for q in GENERIC_QUERIES:
        qterms = ablation.TOKEN_RE.findall(q.lower())
        scored = []
        for idx, d in enumerate(docs):
            tf = Counter(d)
            score = 0.0
            for t in qterms:
                if t not in tf:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                denom = tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl)
                score += idf * tf[t] * 2.5 / denom
            if score > 0:
                scored.append((score, idx))
        scored.sort(reverse=True)
        for sc, idx in scored[:80]:
            if sc > best_score.get(idx, 0.0):
                best_score[idx] = sc

    ranked_indices = sorted(
        best_score.keys(), key=lambda i: best_score[i], reverse=True
    )
    selected_idx: list[int] = []
    used_tokens = 0
    for idx in ranked_indices:
        ch = chunks[idx]
        rendered_one = ablation.render_chunks([ch])
        est = packer.estimate_tokens(rendered_one)
        if used_tokens + est > budget_tokens and selected_idx:
            continue
        selected_idx.append(idx)
        used_tokens += est
        if used_tokens >= budget_tokens:
            break

    selected_idx.sort()
    selected_chunks = [chunks[i] for i in selected_idx]
    packed_subset = ablation.render_chunks(selected_chunks)
    files_covered = sorted({c["path"] for c in selected_chunks})
    stats = {
        "budget_tokens": budget_tokens,
        "est_tokens_used": packer.estimate_tokens(packed_subset),
        "chunks_total": len(chunks),
        "chunks_selected": len(selected_chunks),
        "files_covered": len(files_covered),
        "char_fraction": round(
            len(packed_subset) / max(1, len(corpus_text)), 4
        ),
        "queries": GENERIC_QUERIES,
        "selected_ranges": [
            {
                "path": c["path"],
                "start": c["lines"][0][0],
                "end": c["lines"][-1][0],
            }
            for c in selected_chunks if c.get("lines")
        ],
    }
    return packed_subset, stats


def measure_coverage(selected_ranges: list[dict],
                     reference_findings: list[dict]) -> dict:
    """Measure how many real reference findings had both sides retrieved."""
    both = 0
    one = 0
    neither = 0
    details = []
    for f in reference_findings:
        if f.get("label") != "real":
            continue
        cites = f.get("citations") or []
        hit_files: set[str] = set()
        cited_files: set[str] = set()
        for c in cites:
            p = c["path"]
            ln = c["line"]
            cited_files.add(p)
            for r in selected_ranges:
                if r["path"] == p and r["start"] <= ln <= r["end"]:
                    hit_files.add(p)
                    break
        if len(hit_files) >= 2:
            both += 1
            status = "both_sides"
        elif len(hit_files) == 1:
            one += 1
            status = "one_side"
        else:
            neither += 1
            status = "neither"
        details.append({
            "claim": f["claim"][:120],
            "status": status,
            "hit_files": sorted(hit_files),
            "cited_files": sorted(cited_files),
        })
    return {
        "real_reference_total": both + one + neither,
        "both_sides_retrieved": both,
        "one_side_retrieved": one,
        "neither_side_retrieved": neither,
        "details": details,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", help="path to pinned celery/celery checkout")
    ap.add_argument("--reference",
                    default="evidence/celery_passes2_public.json",
                    help="full-context reference evidence JSON")
    ap.add_argument("--full-budget", type=int, default=2_800_000)
    ap.add_argument("--bm25-budget", type=int, default=128_000)
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--model", default=savant_client.DEFAULT_MODEL)
    ap.add_argument("--reasoning", default="low")
    ap.add_argument("--out", default="/tmp/ca_celery_bm25")
    ap.add_argument("--dry-run", action="store_true",
                    help="build subset and measure coverage only; no API call")
    a = ap.parse_args(argv)

    root = Path(a.root).resolve()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    packed = packer.pack_folder(root, budget_tokens=a.full_budget,
                                exclude=[out])
    subset_text, subset_stats = build_bm25_subset(
        packed.corpus_text, budget_tokens=a.bm25_budget
    )
    ref_doc = json.loads(Path(a.reference).read_text())
    coverage = measure_coverage(
        subset_stats["selected_ranges"], ref_doc.get("findings") or []
    )
    print(
        f"full pack: {packed.manifest['files_included']} files, "
        f"~{packed.manifest['est_tokens_used']:,} est. tokens"
    )
    print(
        f"bm25 subset: {subset_stats['chunks_selected']}/"
        f"{subset_stats['chunks_total']} chunks "
        f"({subset_stats['files_covered']} files, "
        f"{subset_stats['char_fraction']*100:.2f}% chars, "
        f"~{subset_stats['est_tokens_used']:,} est. tokens)"
    )
    print(
        f"coverage of 9 real full-context findings: "
        f"both={coverage['both_sides_retrieved']}, "
        f"one={coverage['one_side_retrieved']}, "
        f"neither={coverage['neither_side_retrieved']}"
    )
    if a.dry_run:
        return 0

    multi = context_autopsy.run_passes(
        root, subset_text, passes=a.passes, preset="folder",
        model=a.model, reasoning=a.reasoning, max_retries=2,
        manifest=packed.manifest,
    )
    ps = multi["passes_summary"]
    union_report = multi["union_report"]
    result = {
        "experiment": "Controlled public-corpus BM25 128K vs full-context ablation on celery/celery",
        "repo": ref_doc["repo"],
        "commit_sha": ref_doc["commit_sha"],
        "model": a.model,
        "reasoning": a.reasoning,
        "full_context_reference": {
            "source": str(a.reference),
            "files_included": ref_doc["files_included"],
            "passes_completed": ref_doc["passes_summary"]["passes_completed"],
            "total_prompt_tokens": ref_doc["passes_summary"]["total_usage"]["prompt_tokens"],
            "cached_tokens": (ref_doc["passes_summary"]["total_usage"].get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            "total_cost_usd_list": ref_doc["passes_summary"]["total_cost_usd_list"],
            "union_verified": ref_doc["union_counts"]["verified"],
            "union_rejected": ref_doc["union_counts"]["rejected"],
            "hand_check": ref_doc["hand_check"],
        },
        "bm25_128k": {
            "subset_stats": {
                k: v for k, v in subset_stats.items() if k != "selected_ranges"
            },
            "reference_coverage": coverage,
            "passes_summary": ps,
            "union_counts": union_report["counts"],
            "verified": union_report["verified"],
            "rejected": union_report["rejected"],
        },
    }
    (out / "celery_bm25_ablation_raw.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(
        f"BM25 128K --passes {a.passes}: "
        f"completed={ps['passes_completed']}/{ps['passes_requested']}, "
        f"prompt_tokens={ps['total_usage']['prompt_tokens']:,}, "
        f"cost=${ps['total_cost_usd_list']:.4f}, "
        f"union={union_report['counts']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
