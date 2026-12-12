"""Deterministic citation verifier. Savant proposes; code disposes.

A finding is shown only if EVERY citation checks out against the source
files on disk: path exists inside the corpus root, line exists, quoted
text matches that line (whitespace-normalised substring, at least 4
characters, at least 3 alphanumeric characters, and not a bare generic
stopword/boilerplate token), citations span >=2 distinct resolved files,
entity binding holds, and any numeric_check checks out against its CSV
or Markdown table cell. Anything else is rejected with a reason -
rejected findings are reported, never silently dropped.

Entity rule: entity_id / tic_id must appear in a cited line in >=2
distinct resolved files. Documented exception: blanket-claim findings
("none of the 24 candidates carries X, but member TIC ... does") name
the entity on one side only, because the other side is a claim about
the whole set; the flagship register has four such verified findings
and the sample corpus one. A single-file entity is therefore accepted
only when the entity is also named verbatim in the claim and the
citations still span >=2 distinct files, and it is recorded under the
named warning class [entity_single_file] so it is never silent. An
entity in zero cited files, or in one file without being named in the
claim, rejects.

Typed numeric comparison: numeric_check supports both .csv ledgers and
pipe-delimited Markdown (.md) tables. Both compare parsed numbers with
numeric equality (stripping thousands commas and Markdown emphasis/code
markers) when both values parse as finite numbers, and normalised text
otherwise. For .csv ledgers, a missing file, missing row, missing field,
or mismatched value rejects. For .md ledgers, a matching pipe-table row
and column whose cell disagrees with expected rejects; when no row ID is
supplied or no matching Markdown table/row/column exists (e.g. a prose
Markdown file), the check is ignored with a [numeric_check_ignored]
warning rather than rejecting an otherwise citation-valid finding. Both
.csv and .md paths must resolve inside the corpus root.

Truncation awareness: when a packer manifest is supplied, any finding
citing a file marked truncated in the manifest receives
verification_scope="partial" and a [truncated_source] warning (plus
[cited_beyond_truncation] if a cited line lies past lines_included).
"""
from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path, PurePosixPath

from prompt import CONTRADICTION_TYPES

MIN_QUOTE_CHARS = 4
MIN_QUOTE_ALNUM = 3

GENERIC_SINGLE_TOKEN_QUOTES = frozenset({
    "this", "that", "these", "those", "with", "from", "have", "been",
    "were", "will", "into", "only", "also", "then", "than", "when",
    "where", "which", "about", "there", "their", "true", "false",
    "none", "null", "pass", "return", "import", "note", "notes",
    "file", "line", "data", "item", "list", "info", "todo", "value",
    "error", "status", "result", "table", "section", "default",
})

_MD_SEP_RE = re.compile(
    r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$"
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_rel(rel: str) -> str:
    raw = str(rel or "").replace("\\", "/")
    parts = [p for p in PurePosixPath(raw).parts if p not in ("", ".")]
    return "/".join(parts)


def _strip_md(s: str) -> str:
    cleaned = str(s or "").strip()
    cleaned = cleaned.replace("`", "").replace("**", "").replace("__", "")
    return cleaned.strip()


def _parse_number(s: str) -> float | None:
    cleaned = _strip_md(s)
    if not cleaned:
        return None
    # Strip commas used as thousands separators (e.g. "1,240" -> "1240").
    candidate = re.sub(r"(?<=\d),(?=\d{3}\b)", "", cleaned)
    try:
        val = float(candidate)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _values_equal(actual: str, expected: str) -> bool:
    num_a = _parse_number(actual)
    num_e = _parse_number(expected)
    if num_a is not None and num_e is not None:
        return math.isclose(num_a, num_e, rel_tol=1e-6, abs_tol=1e-9)
    return _norm(_strip_md(actual)) == _norm(_strip_md(expected))


def _split_md_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [cell.strip() for cell in s.split("|")]


def _parse_markdown_tables(text: str) -> list[list[dict[str, str]]]:
    """Parse pipe-delimited Markdown tables into lists of row dicts."""
    lines = text.splitlines()
    tables: list[list[dict[str, str]]] = []
    i = 0
    while i + 1 < len(lines):
        if "|" in lines[i] and _MD_SEP_RE.match(lines[i + 1]):
            headers = [_strip_md(h) for h in _split_md_row(lines[i])]
            i += 2
            rows: list[dict[str, str]] = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cells = _split_md_row(lines[i])
                row: dict[str, str] = {}
                for idx, h in enumerate(headers):
                    if h and idx < len(cells):
                        row[h] = cells[idx]
                if row:
                    rows.append(row)
                i += 1
            if headers and rows:
                tables.append(rows)
            continue
        i += 1
    return tables


def _resolved(root: Path | dict[str, Path], rel: str) -> Path | None:
    if isinstance(root, dict):
        normed = _norm_rel(rel)
        if not normed or "/" not in normed:
            return None
        label, sub = normed.split("/", 1)
        base = root.get(label)
        if base is None:
            return None
        return (Path(base) / sub).resolve()
    return (Path(root) / rel).resolve()


def _inside(root: Path | dict[str, Path], p: Path | None,
            rel: str | None = None) -> bool:
    if p is None:
        return False
    if isinstance(root, dict):
        if rel is None:
            return any(_inside(Path(b), p) for b in root.values())
        normed = _norm_rel(rel)
        if not normed or "/" not in normed:
            return False
        label = normed.split("/", 1)[0]
        base = root.get(label)
        if base is None:
            return False
        base_res = Path(base).resolve()
        return p == base_res or base_res in p.parents
    root_res = Path(root).resolve()
    return p == root_res or root_res in p.parents


def _read_lines(root: Path | dict[str, Path], rel: str,
                cache: dict) -> list[str] | None:
    if rel not in cache:
        p = _resolved(root, rel)
        # citations must stay inside the corpus root(s)
        if not _inside(root, p, rel):
            cache[rel] = None
        elif p is None or not p.is_file():
            cache[rel] = None
        else:
            cache[rel] = p.read_text(errors="replace").splitlines()
    return cache[rel]


def _entity_files(root: Path | dict[str, Path], citations: list, needle: str,
                  cache: dict) -> set[Path]:
    """Distinct resolved cited files whose cited line contains needle."""
    files: set[Path] = set()
    for c in citations:
        rel = c.get("path", "")
        lines = _read_lines(root, rel, cache)
        resolved = _resolved(root, rel)
        if lines and resolved is not None and isinstance(c.get("line"), int) \
                and 1 <= c["line"] <= len(lines) \
                and needle in lines[c["line"] - 1]:
            files.add(resolved)
    return files


def _check_quote_specificity(c: dict, reasons: list, warnings: list) -> None:
    norm_q = _norm(str(c.get("quote", "")))
    loc = f"{c.get('path')}:{c.get('line')}"
    if len(norm_q) < MIN_QUOTE_CHARS:
        reasons.append(f"{loc} quote is empty or shorter than "
                       f"{MIN_QUOTE_CHARS} characters")
        return
    alnum = re.findall(r"[a-z0-9]", norm_q)
    if len(alnum) < MIN_QUOTE_ALNUM:
        reasons.append(
            f"{loc} quote lacks alphanumeric specificity "
            f"(fewer than {MIN_QUOTE_ALNUM} alphanumeric characters)")
        return
    tokens = norm_q.split()
    if len(tokens) == 1 and norm_q in GENERIC_SINGLE_TOKEN_QUOTES:
        reasons.append(
            f"{loc} quote {norm_q!r} is too generic to bind a claim")
        return
    if len(tokens) == 1 and len(norm_q) < 8 and not re.search(
            r"[\d_\-./:=*]", norm_q):
        warnings.append(
            f"[low_specificity_quote] {loc} quote {norm_q!r} is a single "
            "short non-identifier word")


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
                    f"[entity_single_file] {key} {entity} appears in cited "
                    "lines of only 1 distinct file (documented single-file "
                    "exception: named in claim, citations span >=2 files)")
            else:
                reasons.append(
                    f"{key} {entity} appears in cited lines of only 1 "
                    "distinct file and is not named in the claim; "
                    "needs >=2 distinct cited files or the documented "
                    "single-file exception")


def _find_field_key(row: dict, field: str) -> str | None:
    if field in row:
        return field
    target = _norm(field)
    for k in row:
        if isinstance(k, str) and _norm(k) == target:
            return k
    return None


def _check_numeric(root: Path, nc: dict, reasons: list,
                   warnings: list) -> None:
    ledger_rel = str(nc.get("ledger_path", ""))
    suffix = Path(ledger_rel).suffix.lower()
    if suffix not in (".csv", ".md"):
        warnings.append(
            f"[numeric_check_ignored] numeric_check ignored: ledger_path "
            f"{ledger_rel!r} is neither .csv nor .md")
        return

    ledger = _resolved(root, ledger_rel)
    if not _inside(root, ledger, ledger_rel):
        reasons.append(
            f"numeric_check ledger path escapes corpus root: {ledger_rel}")
        return

    wanted = str(nc.get("tic_id") or "").strip()
    field = str(nc.get("field") or "")
    expected = str(nc.get("expected", ""))

    if suffix == ".csv":
        if not ledger.is_file():
            reasons.append(f"numeric_check ledger not found: {ledger_rel}")
            return
        with ledger.open(newline="", errors="replace") as fh:
            rows = list(csv.DictReader(fh))
        # DictReader yields a None key for rows wider than the header;
        # skip non-str keys.
        id_col = next((k for k in (rows[0] if rows else {})
                       if isinstance(k, str) and k.lower() in
                       ("tic", "tic_id", "tid", "id", "entity_id",
                        "name")), None)
        match = [r for r in rows
                 if wanted and ((id_col
                                 and str(r[id_col]).strip() == wanted)
                                or any(str(cell).strip() == wanted
                                       for cell in r.values()))] \
            if wanted else []
        if not match:
            reasons.append(f"numeric_check: TIC {nc.get('tic_id')} "
                           f"not in {ledger_rel}")
            return
        fkey = _find_field_key(match[0], field)
        if fkey is None:
            reasons.append(f"numeric_check: field {field!r} not in ledger")
            return
        actual = str(match[0][fkey])
        if not _values_equal(actual, expected):
            reasons.append(
                f"numeric_check: {field} for TIC {nc['tic_id']} is "
                f"{actual!r}, finding claimed {expected!r}")
        return

    # Markdown pipe-table typed numeric check (warn when unstructured/no ID,
    # reject when a matching table row+column explicitly disagrees).
    if not ledger.is_file():
        warnings.append(
            f"[numeric_check_ignored] numeric_check ignored: markdown "
            f"ledger not found: {ledger_rel}")
        return
    if not wanted or not field:
        warnings.append(
            f"[numeric_check_ignored] numeric_check ignored: markdown "
            f"ledger {ledger_rel!r} missing row id or field")
        return
    tables = _parse_markdown_tables(ledger.read_text(errors="replace"))
    wanted_norm = _norm(_strip_md(wanted))
    for rows in tables:
        fkey = _find_field_key(rows[0], field)
        if fkey is None:
            continue
        match = [
            r for r in rows
            if any(_norm(_strip_md(cell)) == wanted_norm
                   for cell in r.values())
        ]
        if not match:
            continue
        actual = str(match[0][fkey])
        if not _values_equal(actual, expected):
            reasons.append(
                f"numeric_check (markdown): {field} for {wanted} in "
                f"{ledger_rel} is {actual!r}, finding claimed {expected!r}")
        return
    warnings.append(
        f"[numeric_check_ignored] numeric_check ignored: no matching "
        f"markdown table row/field for {wanted!r} / {field!r} in "
        f"{ledger_rel!r}")


def _manifest_index(manifest: dict | None) -> dict[str, dict]:
    if not manifest:
        return {}
    return {
        _norm_rel(item.get("path", "")): item
        for item in (manifest.get("included") or [])
        if item.get("path")
    }


def _check_truncation(citations: list, m_index: dict[str, dict],
                      warnings: list) -> str:
    if not m_index:
        return "full"
    scope = "full"
    seen_trunc: set[str] = set()
    for c in citations:
        rel = _norm_rel(c.get("path", ""))
        inc = m_index.get(rel)
        if not inc or not inc.get("truncated"):
            continue
        scope = "partial"
        if rel not in seen_trunc:
            seen_trunc.add(rel)
            warnings.append(
                f"[truncated_source] cited file {rel} was truncated during "
                f"packing (shown 1-{inc.get('lines_included')} of "
                f"{inc.get('lines_total')} lines); verification is partial")
        line_no = c.get("line")
        lines_inc = inc.get("lines_included")
        if isinstance(line_no, int) and isinstance(lines_inc, int) \
                and line_no > lines_inc:
            warnings.append(
                f"[cited_beyond_truncation] {rel}:{line_no} lies past "
                f"packed line {lines_inc} of {inc.get('lines_total')}")
    return scope


def verify_finding(root: Path | dict[str, Path], finding: dict, cache: dict,
                   manifest: dict | None = None) -> dict:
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
    distinct_files = {p for c in citations
                      for p in (_resolved(root, c.get("path", "")),)
                      if p is not None}
    if len(distinct_files) < 2:
        reasons.append("citations do not span 2 different files")
    for c in citations:
        _check_quote_specificity(c, reasons, warnings)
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
        _check_numeric(root, nc, reasons, warnings)

    scope = _check_truncation(citations, _manifest_index(manifest), warnings)
    return {"finding": finding,
            "status": "verified" if not reasons else "rejected",
            "verification_scope": scope,
            "reasons": reasons,
            "warnings": warnings}


def verify_all(root: Path, payload: dict,
               manifest: dict | None = None) -> dict:
    cache: dict = {}
    results = [verify_finding(root, f, cache, manifest=manifest)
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
    ap.add_argument("--manifest", help="optional manifest.json for truncation awareness")
    ap.add_argument("--out", default="out/verified.json")
    a = ap.parse_args()
    payload = json.loads(Path(a.findings).read_text())
    manifest = json.loads(Path(a.manifest).read_text()) if a.manifest else None
    report = verify_all(Path(a.root), payload, manifest=manifest)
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
