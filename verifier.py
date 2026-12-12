"""Deterministic citation verifier. Savant proposes; code disposes.

A finding is shown only if EVERY citation checks out against the source
files on disk: path exists, line exists, quoted text matches that line
(whitespace-normalised substring, at least 4 characters), citations span
>=2 distinct resolved files, and any numeric_check re-reads the ledger
value. Anything else is rejected with a reason - rejected findings are
reported, never silently dropped.

Entity rule: entity_id / tic_id must appear in a cited line in >=2
distinct resolved files. Documented exception: blanket-claim findings
("none of the 24 candidates carries X, but member TIC ... does") name
the entity on one side only, because the other side is a claim about
the whole set; the flagship register has four such verified findings
and the sample corpus one. A single-file entity is therefore accepted
only when the entity is also named verbatim in the claim and the
citations still span >=2 distinct files, and it is recorded in the
result's "warnings" list so it is never silent. An entity in zero
cited files, or in one file without being named in the claim, rejects.

numeric_check is CSV-only: a ledger_path that is not a .csv file is
ignored with a warning (the model sometimes points it at a markdown
table; that is a malformed check, not evidence against the finding).
A .csv ledger must resolve inside the corpus root and exist, or the
finding rejects.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from prompt import CONTRADICTION_TYPES

MIN_QUOTE_CHARS = 4


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _resolved(root: Path, rel: str) -> Path:
    return (root / rel).resolve()


def _inside(root: Path, p: Path) -> bool:
    root = root.resolve()
    return p == root or root in p.parents


def _read_lines(root: Path, rel: str, cache: dict) -> list[str] | None:
    if rel not in cache:
        p = _resolved(root, rel)
        # citations must stay inside the corpus root
        if not _inside(root, p):
            cache[rel] = None
        elif not p.is_file():
            cache[rel] = None
        else:
            cache[rel] = p.read_text(errors="replace").splitlines()
    return cache[rel]


def _entity_files(root: Path, citations: list, needle: str,
                  cache: dict) -> set[Path]:
    """Distinct resolved cited files whose cited line contains needle."""
    files: set[Path] = set()
    for c in citations:
        lines = _read_lines(root, c.get("path", ""), cache)
        if lines and isinstance(c.get("line"), int) \
                and 1 <= c["line"] <= len(lines) \
                and needle in lines[c["line"] - 1]:
            files.add(_resolved(root, c.get("path", "")))
    return files


def _check_entity(root: Path, finding: dict, citations: list,
                  distinct_files: set, cache: dict,
                  reasons: list, warnings: list) -> None:
    for key in ("entity_id", "tic_id"):
        entity = finding.get(key)
        if not entity or not citations:
            continue
        needle = re.sub(r"\D", "", str(entity)) if key == "tic_id" \
            else str(entity)
        if not needle:
            continue
        files = _entity_files(root, citations, needle, cache)
        if not files:
            reasons.append(f"{key} {entity} does not appear in any "
                           "cited line")
        elif len(files) == 1:
            named_in_claim = needle in str(finding.get("claim", ""))
            if named_in_claim and len(distinct_files) >= 2:
                warnings.append(
                    f"{key} {entity} appears in cited lines of only 1 "
                    "distinct file (documented single-file exception: "
                    "named in claim, citations span >=2 files)")
            else:
                reasons.append(
                    f"{key} {entity} appears in cited lines of only 1 "
                    "distinct file and is not named in the claim; "
                    "needs >=2 distinct cited files or the documented "
                    "single-file exception")


def verify_finding(root: Path, finding: dict, cache: dict) -> dict:
    reasons: list[str] = []
    warnings: list[str] = []
    if finding.get("contradiction_type") not in CONTRADICTION_TYPES:
        reasons.append(f"unknown contradiction_type "
                       f"{finding.get('contradiction_type')!r}")
    if finding.get("severity") not in ("high", "medium", "low"):
        reasons.append(f"unknown severity {finding.get('severity')!r}")
    citations = finding.get("citations") or []
    if len(citations) < 2:
        reasons.append("fewer than 2 citations")
    # Dedupe on resolved paths: a.md and ./a.md are one file.
    distinct_files = {_resolved(root, c.get("path", ""))
                      for c in citations}
    if len(distinct_files) < 2:
        reasons.append("citations do not span 2 different files")
    for c in citations:
        if len(_norm(str(c.get("quote", "")))) < MIN_QUOTE_CHARS:
            reasons.append(f"{c.get('path')}:{c.get('line')} quote is "
                           f"empty or shorter than {MIN_QUOTE_CHARS} "
                           "characters")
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
    _check_entity(root, finding, citations, distinct_files, cache,
                  reasons, warnings)

    nc = finding.get("numeric_check")
    if nc:
        ledger_rel = str(nc.get("ledger_path", ""))
        if Path(ledger_rel).suffix.lower() != ".csv":
            # CSV-only: never read a non-CSV ledger (markdown tables
            # parsed as CSV crash/mislead); warn and ignore the check.
            warnings.append(
                f"numeric_check ignored: ledger_path {ledger_rel!r} "
                "is not a .csv file (numeric_check is CSV-only)")
        else:
            ledger = _resolved(root, ledger_rel)
            if not _inside(root, ledger):
                reasons.append(
                    f"numeric_check ledger path escapes corpus root: "
                    f"{ledger_rel}")
            elif not ledger.is_file():
                reasons.append(f"numeric_check ledger not found: "
                               f"{ledger_rel}")
            else:
                with ledger.open(newline="", errors="replace") as fh:
                    rows = list(csv.DictReader(fh))
                # DictReader yields a None key for rows wider than the
                # header; skip non-str keys.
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
                    reasons.append(f"numeric_check: TIC {nc.get('tic_id')} "
                                   f"not in {ledger_rel}")
                elif nc.get("field") not in match[0]:
                    reasons.append(f"numeric_check: field "
                                   f"{nc.get('field')!r} not in ledger")
                elif _norm(str(match[0][nc["field"]])) != \
                        _norm(str(nc.get("expected", ""))):
                    reasons.append(
                        f"numeric_check: {nc['field']} for TIC "
                        f"{nc['tic_id']} is {match[0][nc['field']]!r}, "
                        f"finding claimed {nc.get('expected')!r}")
    return {"finding": finding,
            "status": "verified" if not reasons else "rejected",
            "reasons": reasons,
            "warnings": warnings}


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
    ap.add_argument("--root", default=".")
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
    for r in report["verified"] + report["rejected"]:
        for w in r.get("warnings", []):
            print(" WARNING:", r["finding"].get("claim", "")[:80], "|", w)
