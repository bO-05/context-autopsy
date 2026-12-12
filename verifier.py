"""Deterministic citation verifier. Savant proposes; code disposes.

A finding is shown only if EVERY citation checks out against the source
files on disk: path exists, line exists, quoted text matches that line
(whitespace-normalised substring), citations span >=2 files, and any
numeric_check re-reads the ledger value. Anything else is rejected with a
reason - rejected findings are reported, never silently dropped.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from prompt import CONTRADICTION_TYPES


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _read_lines(root: Path, rel: str, cache: dict) -> list[str] | None:
    if rel not in cache:
        p = (root / rel).resolve()
        # citations must stay inside the corpus root
        if root.resolve() not in p.parents and p != root.resolve():
            cache[rel] = None
        elif not p.is_file():
            cache[rel] = None
        else:
            cache[rel] = p.read_text(errors="replace").splitlines()
    return cache[rel]


def verify_finding(root: Path, finding: dict, cache: dict) -> dict:
    reasons: list[str] = []
    if finding.get("contradiction_type") not in CONTRADICTION_TYPES:
        reasons.append(f"unknown contradiction_type "
                       f"{finding.get('contradiction_type')!r}")
    if finding.get("severity") not in ("high", "medium", "low"):
        reasons.append(f"unknown severity {finding.get('severity')!r}")
    citations = finding.get("citations") or []
    if len(citations) < 2:
        reasons.append("fewer than 2 citations")
    if len({c.get("path") for c in citations}) < 2:
        reasons.append("citations do not span 2 different files")
    for c in citations:
        lines = _read_lines(root, c.get("path", ""), cache)
        if lines is None:
            reasons.append(f"cited path not found in corpus: {c.get('path')}")
            continue
        line_no = c.get("line")
        if not isinstance(line_no, int) or not (1 <= line_no <= len(lines)):
            reasons.append(f"{c['path']}: line {line_no} out of range "
                           f"(file has {len(lines)} lines)")
            continue
        if _norm(c.get("quote", "")) not in _norm(lines[line_no - 1]):
            reasons.append(f"{c['path']}:{line_no} quote does not match "
                           "the cited line")
    entity = finding.get("entity_id")
    if entity and citations:
        cited_text = ""
        for c in citations:
            lines = _read_lines(root, c.get("path", ""), cache)
            if lines and isinstance(c.get("line"), int) and 1 <= c["line"] <= len(lines):
                cited_text += lines[c["line"] - 1] + "\n"
        if str(entity) not in cited_text:
            reasons.append(f"entity_id {entity} does not appear in any cited line")
    tic = finding.get("tic_id")
    if tic and citations:
        tic_digits = re.sub(r"\D", "", str(tic))
        cited_text = ""
        for c in citations:
            lines = _read_lines(root, c.get("path", ""), cache)
            if lines and isinstance(c.get("line"), int) \
                    and 1 <= c["line"] <= len(lines):
                cited_text += lines[c["line"] - 1]
        if tic_digits and tic_digits not in cited_text:
            reasons.append(f"tic_id {tic} does not appear in any cited line")

    nc = finding.get("numeric_check")
    if nc:
        ledger = root / nc.get("ledger_path", "")
        if not ledger.is_file():
            reasons.append(f"numeric_check ledger not found: "
                           f"{nc.get('ledger_path')}")
        else:
            with ledger.open(newline="", errors="replace") as fh:
                rows = list(csv.DictReader(fh))
            # DictReader yields a None key for rows wider than the
            # header (markdown tables parsed as CSV); skip non-str keys.
            id_col = next((k for k in (rows[0] if rows else {})
                           if isinstance(k, str) and k.lower() in
                           ("tic", "tic_id", "tid", "id", "entity_id",
                            "name")), None)
            wanted = str(nc.get("tic_id") or "").strip()
            match = [r for r in rows
                     if wanted and ((id_col
                                     and str(r[id_col]).strip() == wanted)
                                    or any(str(cell).strip() == wanted
                                           for cell in r.values()))] \
                if wanted else []
            if not match:
                reasons.append(f"numeric_check: TIC {nc.get('tic_id')} not "
                               f"in {nc.get('ledger_path')}")
            elif nc.get("field") not in match[0]:
                reasons.append(f"numeric_check: field {nc.get('field')!r} "
                               "not in ledger")
            elif _norm(str(match[0][nc["field"]])) != _norm(str(nc.get("expected", ""))):
                reasons.append(
                    f"numeric_check: {nc['field']} for TIC {nc['tic_id']} is "
                    f"{match[0][nc['field']]!r}, finding claimed "
                    f"{nc.get('expected')!r}")
    return {"finding": finding,
            "status": "verified" if not reasons else "rejected",
            "reasons": reasons}


def verify_all(root: Path, payload: dict) -> dict:
    cache: dict = {}
    results = [verify_finding(root, f, cache)
               for f in payload.get("findings", [])]
    return {
        "audit_summary": payload.get("audit_summary", ""),
        "verified": [r for r in results if r["status"] == "verified"],
        "rejected": [r for r in results if r["status"] == "rejected"],
        "counts": {"verified": sum(r["status"] == "verified" for r in results),
                   "rejected": sum(r["status"] == "rejected" for r in results)},
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(Path.home() / "workspace"))
    ap.add_argument("--findings", required=True)
    ap.add_argument("--out", default="out/verified.json")
    a = ap.parse_args()
    payload = json.loads(Path(a.findings).read_text())
    report = verify_all(Path(a.root), payload)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=2))
    print(f"verified {report['counts']['verified']}, "
          f"rejected {report['counts']['rejected']} -> {a.out}")
    for r in report["rejected"]:
        print(" REJECTED:", r["finding"].get("claim", "")[:80], "|",
              "; ".join(r["reasons"]))
