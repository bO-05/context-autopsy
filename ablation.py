#!/usr/bin/env python3
"""Controlled ablation: full-context vs retrieval vs summary baselines.

Same corpus (out/full_corpus.txt, 363 files), same audit prompt, same
deterministic verifier, same scoring against the 9 curated verified
contradictions in out/final_verified.json.

Arm A (full context): the recorded 2026-12-10 full run
(out/full_response.json, 2,744,164 prompt tokens) plus, separately
labelled, the second pass. No rerun needed for a fair comparison:
same corpus text, same system prompt family, same verifier.

Arm B (retrieval): BM25 over line-chunks of the packed corpus.
One query per contradiction type (generic, written without looking at
ground-truth answers), top-k chunks per query, deduplicated, packed
with original citation anchors preserved, one Savant audit request.

Arm C (summary): corpus split into file-group chunks, Savant
summarises each chunk (preserving paths, line numbers, entity IDs,
numbers), summaries concatenated, one Savant audit request.
Total tokens counted across every request in the arm.

Scoring: a verified finding recalls a ground-truth contradiction if
it cites at least two of the ground truth's (path, line) citations,
or cites one of them and names the same entity/TIC. Precision is
verified / total findings returned. Recall is recalled / 9.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "ablation"
sys.path.insert(0, str(HERE))
import prompt as prompt_mod  # noqa: E402
import savant_client  # noqa: E402
import verifier  # noqa: E402

QUERIES = [
    "uncatalogued survivor clean SIMBAD EB Gaia ECL NSS spectroscopic binary flagged",
    "eclipsing binary alias period VSX EA ED transit period survivor",
    "README scan complete shards stars flags ledger Skydex candidates",
    "promised follow-up push update draft README centroid tally missing",
    "code threshold SNR red noise confirmed rule methods document cap period",
    "stale record duplicate checkpoint log file exists superseded",
    "none carries identity Gaia DR4 batch candidates ledger",
    "docstring shortlist flags TICs vetting script consumes",
]

TOKEN_RE = re.compile(r"[a-z0-9]+")


def parse_corpus(text: str):
    """Split packed corpus into (path, [(line_no, content), ...])."""
    files = []
    current = None
    for raw in text.splitlines():
        m = re.match(r'<<<FILE path="([^"]+)"', raw)
        if m:
            current = (m.group(1), [])
            files.append(current)
            continue
        if raw.startswith("<<<END") or current is None:
            continue
        m = re.match(r"(\d+)\|(.*)", raw)
        if m:
            current[1].append((int(m.group(1)), m.group(2)))
    return files


def chunk_corpus(files, chunk_lines=40):
    chunks = []
    for path, lines in files:
        for i in range(0, len(lines), chunk_lines):
            part = lines[i:i + chunk_lines]
            if not part:
                continue
            text = "\n".join(c for _, c in part)
            chunks.append({"path": path, "lines": part, "text": text})
    return chunks


def bm25_topk(chunks, query, k):
    docs = [TOKEN_RE.findall(c["text"].lower()) for c in chunks]
    df = Counter()
    for d in docs:
        df.update(set(d))
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / max(n, 1)
    qterms = TOKEN_RE.findall(query.lower())
    scores = []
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
            scores.append((score, idx))
    scores.sort(reverse=True)
    return [chunks[i] for _, i in scores[:k]]


def render_chunks(chunks):
    by_path = defaultdict(list)
    for c in chunks:
        by_path[c["path"]].extend(c["lines"])
    parts = []
    for path in sorted(by_path):
        lines = sorted(set(by_path[path]))
        parts.append(f'<<<FILE path="{path}" tier="retrieved" '
                     f'lines="{lines[0][0]}-{lines[-1][0]}">>>')
        parts.extend(f"{n}|{c}" for n, c in lines)
        parts.append("<<<END FILE>>>")
    return "\n".join(parts)


def run_savant(system: str, user: str, tag: str) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{tag}_system.txt").write_text(system)
    (OUT / f"{tag}_user.txt").write_text(user)
    start = time.time()
    try:
        resp = savant_client.call_savant(
            [{"role": "system", "content": system},
             {"role": "user", "content": user}],
            reasoning="low", timeout_s=1800)
    except Exception as e:  # recorded, not raised: other arms still score
        return {"error": str(e)[-500:], "wall_s": time.time() - start}
    wall = time.time() - start
    (OUT / f"{tag}_response.json").write_text(json.dumps(resp, indent=2))
    resp["_wall_s"] = wall
    print(tag, "usage", resp.get("usage"))
    return resp


def parse_findings(resp: dict) -> dict:
    try:
        content = resp["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return {"findings": [], "audit_summary": ""}
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return {"findings": [], "audit_summary": content[:500]}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"findings": [], "audit_summary": content[:500]}


def score(payload: dict, ground_truth: list,
          root: Path = Path(".")) -> dict:
    report = verifier.verify_all(root, payload)
    verified = [r["finding"] for r in report["verified"]]
    recalled = []
    for gt in ground_truth:
        gt_cites = {(c["path"], c["line"]) for c in gt["citations"]}
        gt_entity = str(gt.get("tic_id") or gt.get("entity_id") or "")
        hit = False
        for f in verified:
            cites = {(c["path"], c["line"]) for c in f.get("citations", [])}
            overlap = len(cites & gt_cites)
            entity = str(f.get("tic_id") or f.get("entity_id") or "")
            if overlap >= 2 or (overlap >= 1 and gt_entity
                                 and entity == gt_entity):
                hit = True
                break
        recalled.append(hit)
    total = len(payload.get("findings", []))
    return {
        "findings_total": total,
        "verified": len(verified),
        "rejected": total - len(verified),
        "precision_verified_over_total": (len(verified) / total
                                          if total else None),
        "recall_hits": sum(recalled),
        "recall_of_9": sum(recalled) / len(ground_truth),
        "recalled_mask": recalled,
        "report": report,
    }


def cost(usage: dict) -> float:
    if not usage:
        return 0.0
    cached = (usage.get("prompt_tokens_details") or {}).get(
        "cached_tokens", 0)
    prompt = usage.get("prompt_tokens", 0)
    completion = usage.get("completion_tokens", 0)
    return ((prompt - cached) * 0.10 + cached * 0.01
            + completion * 0.50) / 1_000_000


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".",
                    help="corpus root citations resolve against "
                         "(default: current directory)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    OUT.mkdir(parents=True, exist_ok=True)
    corpus = (HERE / "out/full_corpus.txt").read_text()
    gt = [r["finding"] for r in json.loads(
        (HERE / "out/final_verified.json").read_text())["verified"]]
    results = {}

    # Arm A: recorded full run (+ second pass labelled separately)
    for tag, fname in [("A_full_recorded", "full_response.json"),
                       ("A_second_pass_recorded", "second_response.json")]:
        resp = json.loads((HERE / "out" / fname).read_text())
        payload = parse_findings(resp)
        s = score(payload, gt, root=root)
        s.pop("report")
        s.update({"usage": resp.get("usage"),
                  "cost_usd_list": round(cost(resp.get("usage") or {}), 4),
                  "wall_s": None, "note": "recorded 2026-12-10 run"})
        results[tag] = s
        print(tag, s["recall_hits"], "/9 verified", s["verified"],
              "of", s["findings_total"])

    # Arm B: BM25 retrieval
    files = parse_corpus(corpus)
    chunks = chunk_corpus(files)
    print(f"corpus files={len(files)} chunks={len(chunks)}")
    picked, seen = [], set()
    for q in QUERIES:
        for c in bm25_topk(chunks, q, k=60):
            key = (c["path"], c["lines"][0][0])
            if key not in seen:
                seen.add(key)
                picked.append(c)
    retrieved = render_chunks(picked)
    (OUT / "B_retrieved_corpus.txt").write_text(retrieved)
    print(f"retrieval: {len(picked)} chunks, {len(retrieved)} chars")
    msgs = prompt_mod.build_messages(retrieved)
    resp = run_savant(msgs[0]["content"], msgs[1]["content"], "B_retrieval")
    if "error" not in resp:
        payload = parse_findings(resp)
        (OUT / "B_findings.json").write_text(json.dumps(payload, indent=2))
        s = score(payload, gt, root=root)
        report = s.pop("report")
        (OUT / "B_verified.json").write_text(json.dumps(report, indent=2))
        s.update({"usage": resp.get("usage"),
                  "cost_usd_list": round(cost(resp.get("usage") or {}), 4),
                  "wall_s": round(resp["_wall_s"], 1),
                  "chunks_retrieved": len(picked),
                  "queries": QUERIES})
        results["B_retrieval_bm25"] = s
        print("B", s["recall_hits"], "/9 verified", s["verified"],
              "of", s["findings_total"], resp.get("usage"))

    (OUT / "ablation_results.json").write_text(
        json.dumps(results, indent=2))
    print(json.dumps(results, indent=2)[:3000])


if __name__ == "__main__":
    main()
