#!/usr/bin/env python3
"""Planted-contradiction benchmark for long-context audit recall.

Generates a synthetic research corpus at a target token size with
N=20 planted cross-file contradictions. Each contradiction is a pair
of statements about one entity in two different files, placed at
known depths (early / middle / late thirds of the packed corpus).
Filler is generated station-log text with no contradictions.

Ground truth (entity, type, both citation path+lines, depth of each
side) is written beside the corpus. Scoring reuses the deterministic
citation verifier: a planted contradiction counts as recalled when a
verified finding cites both planted lines, or one planted line plus
the exact entity ID.

Usage:
  python3 benchmark.py generate --tokens 1000000 --out out/benchmark/1m
  python3 benchmark.py run --dir out/benchmark/1m
  python3 benchmark.py score --dir out/benchmark/1m
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HELPER = Path.home() / "workspace/custom-connectors/custom.subq/bin/subq_chat.py"
sys.path.insert(0, str(HERE))
import prompt as prompt_mod  # noqa: E402
import verifier  # noqa: E402

# Synthetic log text tokenises near 2.5 chars/token (measured on the
# VULTUR corpus at 2.25; plain English nearer 4). Report actual usage
# from the API as ground truth, target is approximate by design.
CHARS_PER_TOKEN = 2.6

TYPES = ["status_conflict", "number_drift", "clean_vs_flagged",
         "promised_followup_missing", "duplicate_or_stale_record"]

WORDS = ("station sensor reading calibration drift thermal vacuum "
         "pressure voltage current signal noise baseline offset gain "
         "sample window cadence telemetry packet checksum buffer "
         "antenna mount bearing elevation azimuth tracking lock "
         "power battery solar regulator heater cooler fan pump").split()


def filler_lines(rng, n, start_idx):
    lines = []
    for i in range(n):
        idx = start_idx + i
        words = " ".join(rng.choice(WORDS) for _ in range(9))
        lines.append(
            f"2026-11-{(idx % 28) + 1:02d}T{idx % 24:02d}:"
            f"{idx % 60:02d}:00Z unit={idx % 97:02d} {words} "
            f"value={rng.uniform(0, 100):.3f} ok")
    return lines


def planted_pair(i, rng):
    """Return (type, entity, statement_a, statement_b)."""
    entity = f"UNIT-{1000 + i}"
    kind = TYPES[i % len(TYPES)]
    if kind == "status_conflict":
        a = f"{entity} status is OPERATIONAL and cleared for the December run."
        b = f"{entity} status is DECOMMISSIONED and removed from the December run roster."
    elif kind == "number_drift":
        n = rng.randint(40, 90)
        a = f"The survey ledger records {entity} with {n} confirmed detections this season."
        b = f"The season summary reports {entity} with {n + 17} confirmed detections."
    elif kind == "clean_vs_flagged":
        a = f"{entity} passed every quality layer and is listed as clean in the candidate table."
        b = f"The external catalogue flags {entity} as a known artefact source, class ART-2."
    elif kind == "promised_followup_missing":
        a = f"Action item: recalibrate {entity} and publish the new coefficients before 1 December."
        b = f"December coefficient table still lists {entity} with the October coefficients, unchanged."
    else:
        a = f"Registry entry: {entity} firmware version 4.2, installed 2026-10-03."
        b = f"Maintenance log: {entity} firmware version 3.9, installed 2026-10-03, no upgrade recorded."
    return kind, entity, a, b


def planted_pair_hard(i, rng):
    """Indirect contradictions: inference, arithmetic, codes, dates."""
    entity = f"UNIT-{2000 + i}"
    kind = TYPES[i % len(TYPES)]
    if kind == "status_conflict":
        a = f"December run roster, final: {entity} assigned to slot 4, crew notified."
        b = f"Disposal certificate DC-{700+i}: {entity} scrapped on 2026-11-18, remains removed from site."
    elif kind == "number_drift":
        n = rng.randint(30, 60)
        a = f"{entity} season detections by month: October {n}, November {n+5}, total reported in ledger."
        b = f"Season summary table: {entity} total detections = {2*n+22}."
    elif kind == "clean_vs_flagged":
        a = f"Candidate table row: {entity}, quality grade A, no flags, promoted to shortlist."
        b = f"External catalogue extract: {entity} class ART-2 (artefact source, exclude from shortlists)."
    elif kind == "promised_followup_missing":
        a = f"2026-10-02 action: publish revised {entity} coefficients within 14 days of the October review."
        b = f"2026-12-01 coefficient release notes: {entity} coefficients carried over from September, revision pending."
    else:
        a = f"Registry: {entity} running build 4.2 since 2026-10-03, verified by checksum."
        b = f"Field inspection 2026-11-20: {entity} boot banner reads build 3.9; no upgrade in service history."
    return kind, entity, a, b


def generate(tokens: int, out_dir: Path, seed: int = 20261211,
             n_planted: int = 20, hard: bool = False):
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus_dir = out_dir / "corpus"
    corpus_dir.mkdir(exist_ok=True)
    target_chars = int(tokens * CHARS_PER_TOKEN)

    # Depth plan: pair sides placed so the pair spans the corpus.
    # 7 early pairs (both sides first third), 6 middle, 7 late,
    # with side B offset later than side A inside its third.
    depths = (["early"] * 7 + ["middle"] * 6 + ["late"] * 7)
    rng.shuffle(depths)
    planted = []
    for i in range(n_planted):
        kind, entity, a, b = (planted_pair_hard(i, rng) if hard else planted_pair(i, rng))
        planted.append({"id": i, "type": kind, "entity": entity,
                        "depth": depths[i], "a": a, "b": b})

    # Build file sequence: filler files of ~60k chars, planted files
    # inserted at fractional positions matching their depth third.
    filler_file_chars = 60_000
    n_filler = max(10, target_chars // filler_file_chars)
    sequence = []  # (kind, payload) kind: filler|planted_a|planted_b
    inserts = []
    third = {"early": (0.02, 0.30), "middle": (0.36, 0.63),
             "late": (0.70, 0.97)}
    for p in planted:
        lo, hi = third[p["depth"]]
        pos_a = rng.uniform(lo, lo + (hi - lo) * 0.45)
        pos_b = rng.uniform(lo + (hi - lo) * 0.55, hi)
        inserts.append((pos_a, "a", p))
        inserts.append((pos_b, "b", p))
    inserts.sort(key=lambda x: x[0])

    files_meta = []
    total_chars = 0
    filler_idx = 0
    line_counter = 0
    insert_ptr = 0

    def write_file(name, lines):
        path = corpus_dir / name
        path.write_text("\n".join(lines) + "\n")
        return path

    packed_parts = []
    file_no = 0
    while total_chars < target_chars or insert_ptr < len(inserts):
        frac = total_chars / max(target_chars, 1)
        while (insert_ptr < len(inserts)
               and inserts[insert_ptr][0] <= frac):
            _, side, p = inserts[insert_ptr]
            insert_ptr += 1
            name = f"record_{file_no:04d}.md"
            file_no += 1
            head = filler_lines(rng, 6, line_counter)
            line_counter += 6
            stmt = p[side]
            tail = filler_lines(rng, 6, line_counter)
            line_counter += 6
            lines = head + [stmt] + tail
            write_file(name, lines)
            rel = f"corpus/{name}"
            p[f"{side}_path"] = rel
            p[f"{side}_line"] = len(head) + 1
            p[f"{side}_depth_frac"] = round(frac, 4)
            text = "\n".join(f"{n}|{c}" for n, c in
                             enumerate(lines, 1))
            packed_parts.append(
                f'<<<FILE path="{rel}" tier="benchmark" '
                f'lines="1-{len(lines)}">>>\n{text}\n<<<END FILE>>>')
            total_chars += len(text)
            files_meta.append(name)
        if total_chars >= target_chars and insert_ptr >= len(inserts):
            break
        name = f"log_{file_no:04d}.log"
        file_no += 1
        n_lines = filler_file_chars // 110
        lines = filler_lines(rng, n_lines, line_counter)
        line_counter += n_lines
        write_file(name, lines)
        rel = f"corpus/{name}"
        text = "\n".join(f"{n}|{c}" for n, c in enumerate(lines, 1))
        packed_parts.append(
            f'<<<FILE path="{rel}" tier="benchmark" '
            f'lines="1-{len(lines)}">>>\n{text}\n<<<END FILE>>>')
        total_chars += len(text)
        files_meta.append(name)

    packed = "\n".join(packed_parts)
    (out_dir / "packed_corpus.txt").write_text(packed)
    truth = [{k: p[k] for k in
              ("id", "type", "entity", "depth", "a_path", "a_line",
               "b_path", "b_line", "a_depth_frac", "b_depth_frac")}
             for p in planted]
    (out_dir / "ground_truth.json").write_text(
        json.dumps(truth, indent=2))
    meta = {"target_tokens": tokens, "packed_chars": len(packed),
            "files": len(files_meta), "planted": n_planted,
            "seed": seed}
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta))
    return meta


def run(out_dir: Path):
    corpus = (out_dir / "packed_corpus.txt").read_text()
    msgs = prompt_mod.build_messages(corpus)
    (out_dir / "system.txt").write_text(msgs[0]["content"])
    (out_dir / "user.txt").write_text(msgs[1]["content"])
    start = time.time()
    proc = subprocess.run(
        [sys.executable, str(HELPER), "--stream", "--reasoning", "low",
         "--system-file", str(out_dir / "system.txt"),
         "--prompt-file", str(out_dir / "user.txt"),
         "--out", str(out_dir / "response.json"), "--timeout", "1800"],
        capture_output=True, text=True)
    wall = time.time() - start
    print(proc.stdout.strip()[:400], proc.stderr.strip()[:400])
    if proc.returncode != 0:
        print("RUN FAILED rc", proc.returncode)
        return None
    resp = json.loads((out_dir / "response.json").read_text())
    resp["_wall_s"] = round(wall, 1)
    (out_dir / "response.json").write_text(json.dumps(resp))
    print("usage", resp.get("usage"), "wall_s", wall)
    return resp


def score(out_dir: Path):
    resp = json.loads((out_dir / "response.json").read_text())
    content = resp["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", content, re.S)
    payload = json.loads(m.group(0)) if m else {"findings": []}
    (out_dir / "findings.json").write_text(json.dumps(payload, indent=2))
    report = verifier.verify_all(out_dir, payload)
    (out_dir / "verified.json").write_text(json.dumps(report, indent=2))
    truth = json.loads((out_dir / "ground_truth.json").read_text())
    verified = [r["finding"] for r in report["verified"]]
    per_depth = {}
    rows = []
    for t in truth:
        sides = {(t["a_path"], t["a_line"]), (t["b_path"], t["b_line"])}
        hit = False
        for f in verified:
            cites = {(c["path"], c["line"])
                     for c in f.get("citations", [])}
            entity = str(f.get("entity_id") or f.get("tic_id") or "")
            if len(cites & sides) >= 2 or (
                    len(cites & sides) >= 1
                    and entity == t["entity"]):
                hit = True
                break
        rows.append({**t, "recalled": hit})
        d = per_depth.setdefault(t["depth"], [0, 0])
        d[1] += 1
        d[0] += int(hit)
    total = len(payload.get("findings", []))
    result = {
        "usage": resp.get("usage"), "wall_s": resp.get("_wall_s"),
        "findings_total": total, "verified": len(verified),
        "precision_verified_over_total": (len(verified) / total
                                          if total else None),
        "recall": f"{sum(r['recalled'] for r in rows)}/{len(rows)}",
        "recall_by_depth": {k: f"{v[0]}/{v[1]}"
                            for k, v in sorted(per_depth.items())},
        "rows": rows,
    }
    (out_dir / "score.json").write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k != "rows"},
                     indent=2))
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--tokens", type=int, required=True)
    g.add_argument("--out", required=True)
    g.add_argument("--hard", action="store_true")
    for name in ("run", "score"):
        p = sub.add_parser(name)
        p.add_argument("--dir", required=True)
    a = ap.parse_args()
    if a.cmd == "generate":
        generate(a.tokens, Path(a.out), hard=a.hard)
    elif a.cmd == "run":
        run(Path(a.dir))
    else:
        score(Path(a.dir))
