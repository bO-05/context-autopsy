#!/usr/bin/env python3
"""Context Autopsy: audit any folder in one or more Savant requests.

  python3 context_autopsy.py /path/to/folder
  python3 context_autopsy.py /path/to/folder --passes 3
  python3 context_autopsy.py /path/to/folder --mock examples/mock_findings.json
  python3 context_autopsy.py examples/sample-corpus --pack-only

The folder is packed once with citation anchors under a calibrated token
budget, sent to SubQ Savant in streaming request(s) (reasoning=low by
default; see savant_client.py for the failure record behind that), and
every returned finding is re-checked by a deterministic verifier before
it reaches the report. The key comes from SUBQ_API_KEY only.

With --passes N, the identical packed prompt is reused across N passes
so prompt caching applies, empty streams retry up to --max-retries times,
and verified findings are deduplicated into one union report.

Outputs land in --out (default ./context-autopsy-out): manifest.json,
findings.json, verified.json, report.md (plus per-pass files and
passes_summary.json when --passes > 1). The packed corpus text is
written only with --keep-corpus, because it contains your files.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

import packer
import prompt as prompt_mod
import repro as repro_mod
import savant_client
import verifier

# List prices, USD per million tokens (SubQ, Dec 2026).
PRICE_INPUT = 0.10
PRICE_CACHED = 0.01
PRICE_OUTPUT = 0.50

# Process exit codes (stable contract for CLI / CI).
EXIT_OK = 0
EXIT_NEW_FINDINGS = 1
EXIT_OPERATIONAL_ERROR = 2

DEFAULT_MAX_RETRIES = 2
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}

BASELINE_IDENTITY_RULE = (
    "Primary: >=2 shared normalized (path, line) anchors, or >=1 shared "
    "anchor with matching canonical entity_id/tic_id. Secondary (line-move "
    "resilient): >=2 shared cited files with >=2 matching (path, normalized "
    "quote) pairs, OR >=2 shared cited files with matching non-empty "
    "entity_id/tic_id and contradiction_type, OR identical cited file set "
    "and identical normalized claim."
)
BASELINE_LINE_MOVE_CAVEAT = (
    "When unrelated edits only shift line numbers, unchanged quotes in the "
    "same files still match as unchanged. If a commit both shifts line "
    "numbers AND rewrites the cited line text on an entity-less finding "
    "whose claim phrasing also changes, the old entry reports as resolved "
    "and the shifted entry as new."
)


def cost_usd(usage: dict | None) -> float | None:
    if not usage:
        return None
    prompt_tokens = usage.get("prompt_tokens") or 0
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    completion = usage.get("completion_tokens") or 0
    return ((prompt_tokens - cached) * PRICE_INPUT
            + cached * PRICE_CACHED
            + completion * PRICE_OUTPUT) / 1_000_000


def _norm_path(path: str) -> str:
    raw = str(path or "").replace("\\", "/")
    parts = [p for p in PurePosixPath(raw).parts if p not in ("", ".")]
    return "/".join(parts)


def finding_anchors(finding: dict) -> set[tuple[str, int]]:
    """Normalized (path, line) citation anchors for a finding."""
    anchors: set[tuple[str, int]] = set()
    for c in finding.get("citations") or []:
        p = _norm_path(c.get("path", ""))
        line = c.get("line")
        if p and isinstance(line, int):
            anchors.add((p, line))
    return anchors


def finding_canonical_entity(finding: dict) -> str:
    """Canonical entity token: TIC digits when tic_id is set, else
    lowercased entity_id."""
    tic = finding.get("tic_id")
    if tic:
        digits = re.sub(r"\D", "", str(tic))
        if digits:
            return digits
    entity = finding.get("entity_id")
    if entity:
        return re.sub(r"\s+", " ", str(entity)).strip().lower()
    return ""


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def same_contradiction(a: dict, b: dict) -> bool:
    """True when two findings refer to the same contradiction across passes.

    Dedupe rule (matching ablation/benchmark citation overlap):
    - >=2 identical normalized (path, line) citation anchors, OR
    - >=1 identical normalized (path, line) anchor AND the same non-empty
      canonical entity (tic_id digits or lowercased entity_id), OR
    - identical normalized claim text with identical cited file set
      (fallback for rejected entries missing valid line numbers).
    """
    anchors_a = finding_anchors(a)
    anchors_b = finding_anchors(b)
    overlap = len(anchors_a & anchors_b)
    if overlap >= 2:
        return True
    ent_a = finding_canonical_entity(a)
    ent_b = finding_canonical_entity(b)
    if overlap >= 1 and ent_a and ent_a == ent_b:
        return True
    claim_a = _norm_text(a.get("claim", ""))
    claim_b = _norm_text(b.get("claim", ""))
    paths_a = {_norm_path(c.get("path", "")) for c in (a.get("citations") or [])}
    paths_b = {_norm_path(c.get("path", "")) for c in (b.get("citations") or [])}
    return bool(claim_a and claim_a == claim_b and paths_a == paths_b)


def _quote_anchors(finding: dict) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for c in finding.get("citations") or []:
        p = _norm_path(c.get("path", ""))
        q = _norm_text(c.get("quote", ""))
        if p and q:
            out.add((p, q))
    return out


def same_finding_for_baseline(current: dict, baseline: dict) -> bool:
    """Match a verified finding against a saved baseline across commits.

    See BASELINE_IDENTITY_RULE and BASELINE_LINE_MOVE_CAVEAT for exact
    matching semantics and failure mode when both lines and quotes move.
    """
    if same_contradiction(current, baseline):
        return True
    paths_a = {_norm_path(c.get("path", ""))
               for c in (current.get("citations") or []) if c.get("path")}
    paths_b = {_norm_path(c.get("path", ""))
               for c in (baseline.get("citations") or []) if c.get("path")}
    if len(paths_a & paths_b) >= 2:
        if len(_quote_anchors(current) & _quote_anchors(baseline)) >= 2:
            return True
        ent_a = finding_canonical_entity(current)
        ent_b = finding_canonical_entity(baseline)
        if ent_a and ent_a == ent_b and (
                current.get("contradiction_type")
                == baseline.get("contradiction_type")):
            return True
    return False


def diff_against_baseline(
    current_report: dict,
    baseline_report: dict,
    *,
    fail_on: str = "low",
    baseline_path: str = "",
) -> dict:
    """Compare verified findings in current_report against baseline_report."""
    current_verified = current_report.get("verified") or []
    baseline_verified = baseline_report.get("verified") or []
    matched_baseline: set[int] = set()
    new_entries: list[dict] = []
    unchanged_entries: list[dict] = []

    for cur in current_verified:
        cur_f = cur.get("finding") or {}
        found_idx = None
        for idx, base in enumerate(baseline_verified):
            if idx in matched_baseline:
                continue
            if same_finding_for_baseline(cur_f, base.get("finding") or {}):
                found_idx = idx
                break
        if found_idx is None:
            new_entries.append(cur)
        else:
            matched_baseline.add(found_idx)
            unchanged_entries.append(cur)

    resolved_entries = [
        base for idx, base in enumerate(baseline_verified)
        if idx not in matched_baseline
    ]
    threshold = SEVERITY_RANK[fail_on]
    new_failing = [
        e for e in new_entries
        if SEVERITY_RANK.get((e.get("finding") or {}).get("severity", "low"), 1)
        >= threshold
    ]
    return {
        "baseline_path": baseline_path,
        "fail_on": fail_on,
        "identity_rule": BASELINE_IDENTITY_RULE,
        "line_move_caveat": BASELINE_LINE_MOVE_CAVEAT,
        "counts": {
            "new": len(new_entries),
            "resolved": len(resolved_entries),
            "unchanged": len(unchanged_entries),
            "new_at_or_above_fail_on": len(new_failing),
        },
        "new": new_entries,
        "resolved": resolved_entries,
        "unchanged": unchanged_entries,
    }


def dedupe_entries(tagged_entries: list[tuple[int, dict]]) -> list[dict]:
    """Merge duplicate verifier entries across passes, preserving first
    occurrence and recording every pass index in `found_in_passes`."""
    merged: list[dict] = []
    for pass_idx, entry in tagged_entries:
        finding = entry.get("finding") or {}
        matched = None
        for existing in merged:
            if same_contradiction(existing["finding"], finding):
                matched = existing
                break
        if matched is None:
            copy = dict(entry)
            copy["found_in_passes"] = [pass_idx]
            merged.append(copy)
        elif pass_idx not in matched["found_in_passes"]:
            matched["found_in_passes"].append(pass_idx)
    return merged


def sum_usages(usages: list[dict | None]) -> dict:
    prompt_tokens = 0
    cached_tokens = 0
    completion_tokens = 0
    reasoning_tokens = 0
    for u in usages:
        if not u:
            continue
        prompt_tokens += u.get("prompt_tokens") or 0
        cached_tokens += (u.get("prompt_tokens_details") or {}).get(
            "cached_tokens") or 0
        completion_tokens += u.get("completion_tokens") or 0
        reasoning_tokens += (u.get("completion_tokens_details") or {}).get(
            "reasoning_tokens") or 0
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "prompt_tokens_details": {"cached_tokens": cached_tokens},
        "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
    }


def run_pass_with_retries(
    messages: list[dict],
    *,
    model: str,
    reasoning: str,
    max_retries: int = DEFAULT_MAX_RETRIES,
    call_fn=None,
) -> dict:
    """Execute one Savant pass with bounded retries on EmptyStreamError."""
    call_fn = call_fn or savant_client.call_savant
    attempts: list[dict] = []
    for attempt in range(1, max_retries + 2):
        try:
            response = call_fn(messages, model=model, reasoning=reasoning)
        except savant_client.EmptyStreamError as exc:
            attempts.append({
                "attempt": attempt,
                "status": "empty_stream",
                "error": str(exc),
            })
            if attempt <= max_retries:
                continue
            return {
                "status": "failed",
                "attempts": attempts,
                "usage": None,
                "payload": None,
                "error": str(exc),
            }
        usage = response.get("usage")
        try:
            payload = savant_client.parse_findings(response)
        except RuntimeError as exc:
            attempts.append({
                "attempt": attempt,
                "status": "parse_error",
                "error": str(exc),
                "usage": usage,
            })
            return {
                "status": "failed",
                "attempts": attempts,
                "usage": usage,
                "payload": None,
                "error": str(exc),
            }
        attempts.append({
            "attempt": attempt,
            "status": "ok",
            "usage": usage,
        })
        return {
            "status": "completed",
            "attempts": attempts,
            "usage": usage,
            "payload": payload,
            "error": None,
        }
    return {
        "status": "failed",
        "attempts": attempts,
        "usage": None,
        "payload": None,
        "error": "exhausted retries",
    }


def run_passes(
    root: Path,
    corpus_text: str,
    *,
    passes: int = 1,
    preset: str = "folder",
    model: str = savant_client.DEFAULT_MODEL,
    reasoning: str = "low",
    max_retries: int = DEFAULT_MAX_RETRIES,
    feed_rejections: bool = False,
    call_fn=None,
    verify_fn=None,
    manifest: dict | None = None,
) -> dict:
    """Run N passes over the same packed corpus and build a deduplicated union.

    Without --feed-rejections, the exact same messages list is reused across
    every pass so Savant prompt caching applies. With --feed-rejections,
    subsequent passes append prior rejected findings after the corpus text
    (preserving the system + corpus prefix).
    """
    verify_fn = verify_fn or verifier.verify_all
    base_messages = prompt_mod.build_messages(corpus_text, preset=preset)

    per_pass: list[dict] = []
    pass_artifacts: list[dict] = []
    all_verified: list[tuple[int, dict]] = []
    all_rejected: list[tuple[int, dict]] = []
    prior_rejected: list[dict] = []
    summaries: list[str] = []
    usages: list[dict | None] = []

    for pass_idx in range(1, passes + 1):
        if feed_rejections and prior_rejected:
            messages = prompt_mod.build_feedback_messages(
                corpus_text, prior_rejected, preset=preset)
        else:
            messages = base_messages

        res = run_pass_with_retries(
            messages, model=model, reasoning=reasoning,
            max_retries=max_retries, call_fn=call_fn)
        usage = res["usage"]
        usages.append(usage)
        pass_cost = cost_usd(usage)
        cached = ((usage or {}).get("prompt_tokens_details") or {}).get(
            "cached_tokens") or 0

        if res["status"] != "completed":
            per_pass.append({
                "pass": pass_idx,
                "status": "failed",
                "attempts": res["attempts"],
                "usage": usage,
                "cached_tokens": cached,
                "cost_usd_list": round(pass_cost, 6) if pass_cost is not None else 0.0,
                "counts": {"verified": 0, "rejected": 0},
                "error": res["error"],
            })
            pass_artifacts.append({
                "pass": pass_idx,
                "status": "failed",
                "payload": None,
                "report": None,
            })
            continue

        payload = res["payload"]
        report = (verify_fn(root, payload) if verify_fn is not verifier.verify_all
                  else verifier.verify_all(root, payload, manifest=manifest))
        if report.get("audit_summary"):
            summaries.append(report["audit_summary"])
        for entry in report["verified"]:
            all_verified.append((pass_idx, entry))
        for entry in report["rejected"]:
            all_rejected.append((pass_idx, entry))
            prior_rejected.append(entry)

        per_pass.append({
            "pass": pass_idx,
            "status": "completed",
            "attempts": res["attempts"],
            "usage": usage,
            "cached_tokens": cached,
            "cost_usd_list": round(pass_cost, 6) if pass_cost is not None else 0.0,
            "counts": dict(report["counts"]),
            "error": None,
        })
        pass_artifacts.append({
            "pass": pass_idx,
            "status": "completed",
            "payload": payload,
            "report": report,
        })

    union_verified = dedupe_entries(all_verified)
    union_rejected = dedupe_entries(all_rejected)
    completed = sum(1 for p in per_pass if p["status"] == "completed")
    failed = passes - completed
    total_usage = sum_usages(usages)
    total_cost = cost_usd(total_usage) or 0.0

    passes_summary = {
        "passes_requested": passes,
        "passes_completed": completed,
        "passes_failed": failed,
        "max_retries_per_pass": max_retries,
        "feed_rejections": feed_rejections,
        "dedupe_rule": (
            ">=2 shared normalized (path, line) anchors, OR >=1 shared anchor "
            "with matching canonical entity_id/tic_id"
        ),
        "total_usage": total_usage,
        "total_cost_usd_list": round(total_cost, 6),
        "union_counts": {
            "verified": len(union_verified),
            "rejected": len(union_rejected),
        },
        "per_pass": per_pass,
    }
    union_report = {
        "audit_summary": summaries[0] if len(summaries) == 1 else (
            f"Union across {completed} of {passes} completed Savant passes. "
            + (summaries[0] if summaries else "")
        ).strip(),
        "verified": union_verified,
        "rejected": union_rejected,
        "counts": {
            "verified": len(union_verified),
            "rejected": len(union_rejected),
        },
        "passes_summary": passes_summary,
    }
    return {
        "union_report": union_report,
        "passes_summary": passes_summary,
        "pass_artifacts": pass_artifacts,
    }


def write_report(out: Path, root: Path, manifest: dict, report: dict,
                 usage: dict | None, model: str,
                 passes_summary: dict | None = None,
                 diff_summary: dict | None = None,
                 repro_summary: dict | None = None) -> Path:
    req_label = (
        f"{passes_summary['passes_completed']}/"
        f"{passes_summary['passes_requested']} streaming passes (union), "
        "no retrieval"
        if passes_summary and passes_summary.get("passes_requested", 1) > 1
        else "one streaming request, no retrieval"
    )
    lines = [
        "# Context Autopsy report",
        "",
        f"- Folder: `{root}`",
        f"- Files packed: {manifest['files_included']} "
        f"(~{manifest['est_tokens_used']:,} estimated tokens, "
        f"budget {manifest['budget_tokens']:,})",
        f"- Model: {model}, {req_label}",
    ]
    if usage:
        cached = (usage.get("prompt_tokens_details") or {}).get(
            "cached_tokens") or 0
        lines.append(
            f"- Actual usage: {usage.get('prompt_tokens', 0):,} prompt "
            f"({cached:,} cached) + "
            f"{usage.get('completion_tokens', 0):,} completion tokens")
        cost = cost_usd(usage)
        if cost is not None:
            lines.append(f"- Cost at list price: about ${cost:.4f}")
    lines += [
        f"- Verified findings: {report['counts']['verified']}",
        f"- Rejected by verifier: {report['counts']['rejected']}",
        "",
    ]
    if passes_summary and passes_summary.get("passes_requested", 1) > 1:
        lines += [
            "## Pass breakdown",
            "",
            f"Completed {passes_summary['passes_completed']} of "
            f"{passes_summary['passes_requested']} passes "
            f"(max retries on empty stream: "
            f"{passes_summary['max_retries_per_pass']}; "
            f"feed rejections: {passes_summary['feed_rejections']}).",
            "",
            "| Pass | Status | Attempts | Prompt tokens | Cached tokens | "
            "Completion | Verified | Rejected | List cost |",
            "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for p in passes_summary["per_pass"]:
            u = p.get("usage") or {}
            lines.append(
                f"| {p['pass']} | {p['status']} | {len(p['attempts'])} | "
                f"{u.get('prompt_tokens', 0):,} | "
                f"{p.get('cached_tokens', 0):,} | "
                f"{u.get('completion_tokens', 0):,} | "
                f"{p['counts']['verified']} | {p['counts']['rejected']} | "
                f"${p.get('cost_usd_list', 0.0):.4f} |"
            )
        lines.append("")
    if diff_summary is not None:
        dc = diff_summary["counts"]
        lines += [
            "## Baseline diff",
            "",
            f"- Baseline: `{diff_summary.get('baseline_path', '')}`",
            f"- Fail-on severity: `{diff_summary.get('fail_on', 'low')}`",
            f"- New verified contradictions: {dc['new']} "
            f"({dc['new_at_or_above_fail_on']} at or above fail-on)",
            f"- Resolved contradictions: {dc['resolved']}",
            f"- Unchanged contradictions: {dc['unchanged']}",
            "",
        ]
        for label, key in (("New contradictions", "new"),
                           ("Resolved contradictions", "resolved")):
            if diff_summary[key]:
                lines += [f"### {label}", ""]
                for entry in diff_summary[key]:
                    f = entry["finding"]
                    lines.append(
                        f"- [{f.get('severity')}] {f.get('contradiction_type')}: "
                        f"{f.get('claim', '')}"
                    )
                lines.append("")
    if report.get("audit_summary"):
        lines += ["## Audit summary", "", report["audit_summary"], ""]
    if repro_summary is not None:
        rc = repro_summary.get("counts") or {}
        lines += [
            "## Sandboxed repro results",
            "",
            f"- `repro-confirmed`: {rc.get('repro-confirmed', 0)}",
            f"- `repro-failed`: {rc.get('repro-failed', 0)}",
            f"- `not-runnable`: {rc.get('not-runnable', 0)}",
            f"- Bubblewrap available: {repro_summary.get('bwrap_available', False)}",
            "",
        ]
    for title, key in (("Verified findings", "verified"),
                       ("Rejected by the verifier", "rejected")):
        lines += [f"## {title}", ""]
        if not report[key]:
            lines += ["None.", ""]
        for i, entry in enumerate(report[key], 1):
            f = entry["finding"]
            pass_tag = ""
            if entry.get("found_in_passes") and (
                    passes_summary
                    and passes_summary.get("passes_requested", 1) > 1):
                plist = ", ".join(str(x) for x in entry["found_in_passes"])
                pass_tag = f" (passes: {plist})"
            lines.append(f"### {i}. [{f.get('severity')}] "
                         f"{f.get('contradiction_type')}{pass_tag}")
            lines += ["", f.get("claim", ""), ""]
            for c in f.get("citations") or []:
                lines.append(f"- `{c.get('path')}:{c.get('line')}` "
                             f"\"{c.get('quote')}\"")
            if entry.get("verification_scope") == "partial":
                lines.append(
                    "- Verification scope: partial (cites a truncated file)")
            if entry.get("repro"):
                rinfo = entry["repro"]
                lines.append(
                    f"- Repro: `{rinfo.get('status')}` "
                    f"({rinfo.get('isolation_mode')}: {rinfo.get('reason')})"
                )
            if entry.get("reasons"):
                lines.append(f"- Rejection: {'; '.join(entry['reasons'])}")
            for w in entry.get("warnings") or []:
                lines.append(f"- Warning: {w}")
            lines.append("")
    lines += [
        "## Scope",
        "",
        "Findings cover the packed text only. The manifest lists every "
        "file included, truncated, deduped, or excluded, with reasons. "
        "No verified findings means the packed text agrees with itself. "
        "It does not prove the project is correct.",
        "",
    ]
    path = out / "report.md"
    path.write_text("\n".join(lines))
    return path


def estimate_worst_case_input_cost_usd(est_tokens: int,
                                       passes: int = 1) -> float:
    """Conservative uncached preflight input cost estimate (list price)."""
    return round(max(0, est_tokens) * max(1, passes) * PRICE_INPUT / 1_000_000, 6)


_SARIF_LEVEL = {"high": "error", "medium": "warning", "low": "note"}


def build_sarif(report: dict, diff_summary: dict | None = None) -> dict:
    """Build a SARIF 2.1.0 document from verified findings.

    When --baseline diff_summary is present, emits only newly introduced
    verified findings so PR Code Scanning annotates regressions without
    repeating baseline entries. Each finding carries its primary citation
    in locations[0] and all remaining contradicting citations in
    relatedLocations so reviewers can jump across both files.
    """
    entries = (diff_summary.get("new") if diff_summary is not None
               else report.get("verified")) or []
    rules = []
    for ctype in verifier.CONTRADICTION_TYPES:
        rules.append({
            "id": f"context-autopsy/{ctype}",
            "name": ctype,
            "shortDescription": {"text": f"Cross-file contradiction: {ctype}"},
            "defaultConfiguration": {"level": "warning"},
        })

    results = []
    for entry in entries:
        f = entry.get("finding") or {}
        ctype = f.get("contradiction_type") or "other"
        sev = f.get("severity") or "medium"
        cites = f.get("citations") or []
        locations = []
        related = []
        for idx, c in enumerate(cites):
            loc_obj = {
                "physicalLocation": {
                    "artifactLocation": {"uri": str(c.get("path") or "")},
                    "region": {
                        "startLine": max(1, int(c.get("line") or 1)),
                        "snippet": {"text": str(c.get("quote") or "")},
                    },
                }
            }
            if idx == 0:
                locations.append(loc_obj)
            else:
                related.append({
                    "id": idx,
                    "physicalLocation": loc_obj["physicalLocation"],
                    "message": {
                        "text": (
                            f"Contradicting citation ({c.get('path')}:"
                            f"{c.get('line')}): \"{c.get('quote', '')}\""
                        ),
                    },
                })
        result_item = {
            "ruleId": f"context-autopsy/{ctype}",
            "level": _SARIF_LEVEL.get(sev, "warning"),
            "message": {"text": str(f.get("claim") or "")},
            "locations": locations,
            "properties": {
                "severity": sev,
                "contradiction_type": ctype,
                "verification_scope": entry.get("verification_scope", "full"),
                "found_in_passes": entry.get("found_in_passes") or [1],
                "warnings": entry.get("warnings") or [],
                "repro_status": (entry.get("repro") or {}).get("status"),
            },
        }
        if related:
            result_item["relatedLocations"] = related
        results.append(result_item)

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Context Autopsy",
                        "informationUri": "https://github.com/bO-05/context-autopsy",
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Exit codes: 0 = completed cleanly (no new findings in --baseline "
            "mode), 1 = new verified findings detected in --baseline mode, "
            "2 = operational error (pack error, missing key, max-cost "
            "exceeded, all passes failed)."
        ),
    )
    ap.add_argument("roots", nargs="*",
                    help="one or more folders/repositories to audit together")
    ap.add_argument("--replay", action="store_true",
                    help="re-verify the flagship register offline from "
                         "bundled citation excerpts; no key, no folder")
    ap.add_argument("--out", default="context-autopsy-out",
                    help="output directory (default ./context-autopsy-out)")
    ap.add_argument("--budget", type=int,
                    default=packer.DEFAULT_BUDGET_TOKENS,
                    help="estimated-token budget (default 3,400,000, "
                         "leaving headroom under the 4M window)")
    ap.add_argument("--preset", choices=["folder", "vultur"],
                    default="folder",
                    help="folder audits any directory (or multiple); vultur "
                         "replays the flagship tier selection and prompt")
    ap.add_argument("--mock", help="findings JSON to verify offline, no key")
    ap.add_argument("--pack-only", action="store_true",
                    help="pack and write the manifest, send nothing")
    ap.add_argument("--keep-corpus", action="store_true",
                    help="also write the packed corpus text to --out")
    ap.add_argument("--model", default=savant_client.DEFAULT_MODEL)
    ap.add_argument("--reasoning", choices=["low", "high", "max"],
                    default="low",
                    help="reasoning effort (default low; high ended empty "
                         "twice on the 2.74M-token flagship corpus)")
    ap.add_argument("--passes", type=int, default=1,
                    help="number of Savant passes to run over the same packed "
                         "corpus and union-deduplicate (default 1)")
    ap.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES,
                    help=f"bounded retries per pass on empty Savant streams "
                         f"(default {DEFAULT_MAX_RETRIES})")
    ap.add_argument("--feed-rejections", action="store_true",
                    help="in --passes > 1 mode, append prior passes' rejected "
                         "findings to the next pass prompt")
    ap.add_argument("--baseline",
                    help="path to a saved verified.json register for CI "
                         "diff-audit mode; reports new, resolved, and "
                         "unchanged verified contradictions")
    ap.add_argument("--fail-on", choices=["low", "medium", "high"],
                    default="low",
                    help="minimum severity of new contradictions that triggers "
                         "exit code 1 in --baseline mode (default: low)")
    ap.add_argument("--sarif", nargs="?", const="sarif.json", default=None,
                    help="also emit a SARIF 2.1.0 report (default "
                         "<out>/sarif.json, or pass an explicit file path)")
    ap.add_argument("--max-cost", type=float, default=None,
                    help="preflight cap in USD on worst-case uncached list "
                         "input cost; aborts with exit code 2 before any API "
                         "call if exceeded")
    ap.add_argument("--repro", action="store_true",
                    help="run isolated Python stdlib-only repros on verified "
                         "code findings and write repro_results.json")
    ap.add_argument("--harness", action="store_true",
                    help="closed-loop verification harness: implies --repro, "
                         "synthesizes minimal unified diffs in an isolated temp "
                         "copy, re-runs --repro and verifier to confirm fixes "
                         "without mutating the source repo, and writes "
                         "harness_results.json, applied_fixes/, and FIX_LEDGER.md")
    ap.add_argument("--agent", action="store_true",
                    help="after --passes N, generate follow-up audit questions "
                         "from verified findings, run bounded cached follow-up "
                         "passes, and write dated cited notes to autopsy-kb/")
    ap.add_argument("--agent-rounds", type=int, default=2,
                    help="maximum follow-up agent rounds when --agent is set "
                         "(default 2)")
    ap.add_argument("--kb-dir", default=None,
                    help="directory for dated cited knowledge notes in --agent "
                         "mode (default <out>/autopsy-kb)")
    a = ap.parse_args(argv)

    if a.passes < 1:
        ap.error("--passes must be >= 1")
    if a.max_retries < 0:
        ap.error("--max-retries must be >= 0")
    if a.max_cost is not None and a.max_cost < 0:
        ap.error("--max-cost must be >= 0")
    if a.agent_rounds < 0:
        ap.error("--agent-rounds must be >= 0")

    if a.replay:
        import replay
        return replay.replay()
    if not a.roots:
        ap.error("at least one root folder is required unless --replay is given")
    if a.preset == "vultur" and len(a.roots) > 1:
        ap.error("--preset vultur accepts a single root folder")
    baseline_report = None
    if a.baseline:
        baseline_file = Path(a.baseline)
        try:
            baseline_report = json.loads(baseline_file.read_text())
            if not isinstance(baseline_report, dict) or not isinstance(
                    baseline_report.get("verified"), list):
                raise ValueError("baseline JSON missing 'verified' list")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"baseline load failed: {exc}", file=sys.stderr)
            return EXIT_OPERATIONAL_ERROR

    root_paths = [Path(r).resolve() for r in a.roots]
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    try:
        if a.preset == "vultur":
            result = packer.pack(root_paths[0], a.budget, exclude=[out])
        else:
            result = packer.pack_folders(root_paths, a.budget, exclude=[out])
    except (packer.SecretScanError, NotADirectoryError, OSError,
            ValueError) as exc:
        print(f"pack failed: {exc}", file=sys.stderr)
        return EXIT_OPERATIONAL_ERROR

    manifest = result.manifest
    verify_root: Path | dict[str, Path] = (
        {k: Path(v) for k, v in manifest["roots"].items()}
        if manifest.get("mode") == "multi-folder"
        else root_paths[0]
    )
    report_root = (
        ", ".join(f"{k}={v}" for k, v in manifest["roots"].items())
        if manifest.get("mode") == "multi-folder"
        else root_paths[0]
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    if a.keep_corpus:
        (out / "corpus.txt").write_text(result.corpus_text)
    print(f"packed {manifest['files_included']} files, "
          f"~{manifest['est_tokens_used']:,} est. tokens "
          f"of {a.budget:,} budget")
    if manifest["files_included"] == 0:
        print("no text files packed; nothing to audit", file=sys.stderr)
        return EXIT_OPERATIONAL_ERROR
    if a.pack_only:
        print(f"manifest written to {out / 'manifest.json'} (nothing sent)")
        return EXIT_OK

    if not a.mock and a.max_cost is not None:
        est_worst = estimate_worst_case_input_cost_usd(
            manifest["est_tokens_used"], a.passes)
        if est_worst > a.max_cost:
            print(
                f"preflight cost guard: estimated worst-case uncached input "
                f"cost ${est_worst:.4f} ({a.passes} pass(es) x "
                f"~{manifest['est_tokens_used']:,} est. tokens) exceeds "
                f"--max-cost ${a.max_cost:.4f}; aborting before API call",
                file=sys.stderr,
            )
            return EXIT_OPERATIONAL_ERROR

    usage = None
    passes_summary = None
    if a.mock:
        payload = savant_client.mock_findings(a.mock)
        print(f"mock mode: findings from {a.mock} (no API call, no key)")
        (out / "findings.json").write_text(json.dumps(payload, indent=2))
        report = verifier.verify_all(verify_root, payload, manifest=manifest)
    else:
        print(f"sending {a.passes} streaming pass(es) to {a.model} "
              f"(reasoning={a.reasoning}, max_retries={a.max_retries}) ...")
        try:
            multi = run_passes(
                verify_root, result.corpus_text,
                passes=a.passes, preset=a.preset, model=a.model,
                reasoning=a.reasoning, max_retries=a.max_retries,
                feed_rejections=a.feed_rejections, manifest=manifest)
        except RuntimeError as exc:
            print(f"Savant error: {exc}", file=sys.stderr)
            return EXIT_OPERATIONAL_ERROR
        passes_summary = multi["passes_summary"]
        report = multi["union_report"]
        usage = passes_summary["total_usage"]
        (out / "api_usage.json").write_text(json.dumps(usage, indent=2))
        if a.passes > 1:
            (out / "passes_summary.json").write_text(
                json.dumps(passes_summary, indent=2))
            for art in multi["pass_artifacts"]:
                if art["payload"] is not None:
                    (out / f"pass_{art['pass']}_findings.json").write_text(
                        json.dumps(art["payload"], indent=2))
                if art["report"] is not None:
                    (out / f"pass_{art['pass']}_verified.json").write_text(
                        json.dumps(art["report"], indent=2))
        else:
            first = multi["pass_artifacts"][0]
            if first["payload"] is not None:
                (out / "findings.json").write_text(
                    json.dumps(first["payload"], indent=2))

        print(f"passes completed: {passes_summary['passes_completed']}/"
              f"{passes_summary['passes_requested']}")
        print(f"API usage (total): {usage}")
        cost = cost_usd(usage)
        if cost is not None:
            print(f"cost at list price: about ${cost:.4f}")
        if passes_summary["passes_completed"] == 0:
            (out / "verified.json").write_text(json.dumps(report, indent=2))
            write_report(out, report_root, manifest, report, usage, a.model,
                         passes_summary=passes_summary)
            print("all passes failed; no completed audit output",
                  file=sys.stderr)
            return EXIT_OPERATIONAL_ERROR

    diff_summary = None
    exit_code = EXIT_OK
    if baseline_report is not None:
        diff_summary = diff_against_baseline(
            report, baseline_report,
            fail_on=a.fail_on, baseline_path=str(a.baseline))
        (out / "diff.json").write_text(json.dumps(diff_summary, indent=2))
        dc = diff_summary["counts"]
        print(f"baseline diff: {dc['new']} new "
              f"({dc['new_at_or_above_fail_on']} >= {a.fail_on}), "
              f"{dc['resolved']} resolved, {dc['unchanged']} unchanged")
        if dc["new_at_or_above_fail_on"] > 0:
            exit_code = EXIT_NEW_FINDINGS

    agent_summary = None
    kb_summary = None
    if a.agent:
        import agent_loop
        if a.mock:
            agent_summary = {
                "max_rounds": a.agent_rounds,
                "rounds_completed": 0,
                "stop_reason": "mock_mode_no_api",
                "initial_verified": len(report.get("verified") or []),
                "final_verified": len(report.get("verified") or []),
                "agent_new_verified": 0,
                "agent_usage": sum_usages([]),
                "agent_cost_usd_list": 0.0,
                "combined_usage": sum_usages([]),
                "combined_cost_usd_list": 0.0,
                "rounds": [],
            }
        else:
            agent_out = agent_loop.run_agent_loop(
                verify_root,
                result.corpus_text,
                report,
                manifest=manifest,
                initial_usage=usage,
                preset=a.preset,
                model=a.model,
                reasoning=a.reasoning,
                max_rounds=a.agent_rounds,
                max_retries=a.max_retries,
                max_cost_usd=a.max_cost,
                est_tokens_used=manifest["est_tokens_used"],
            )
            report = agent_out["combined_report"]
            agent_summary = agent_out["agent_summary"]
            usage = agent_summary["combined_usage"]
            (out / "api_usage.json").write_text(json.dumps(usage, indent=2))
        (out / "agent_ledger.json").write_text(
            json.dumps(agent_summary, indent=2) + "\n")
        print(
            f"agent loop: {agent_summary['rounds_completed']}/"
            f"{agent_summary['max_rounds']} round(s), "
            f"+{agent_summary['agent_new_verified']} new verified "
            f"(stop: {agent_summary['stop_reason']})"
        )

    repro_summary = None
    if a.repro or a.harness:
        repro_summary = repro_mod.run_repros_for_report(report, verify_root)
        (out / "repro_results.json").write_text(
            json.dumps(repro_summary, indent=2) + "\n")
        for ritem in repro_summary["results"]:
            idx = ritem["finding_index"]
            if 0 <= idx < len(report["verified"]):
                report["verified"][idx]["repro"] = {
                    "status": ritem["status"],
                    "isolation_mode": ritem["isolation_mode"],
                    "reason": ritem["reason"],
                    "elapsed_s": ritem["elapsed_s"],
                }
        rc = repro_summary["counts"]
        print(
            f"repro: {rc['repro-confirmed']} repro-confirmed, "
            f"{rc['repro-failed']} repro-failed, "
            f"{rc['not-runnable']} not-runnable"
        )

    kb_target = Path(a.kb_dir).resolve() if a.kb_dir else (out / "autopsy-kb")
    if a.agent:
        import agent_loop
        corpus_label = (
            "+".join(manifest["roots"].keys())
            if manifest.get("mode") == "multi-folder"
            else root_paths[0].name
        )
        kb_summary = agent_loop.write_knowledge_base(
            kb_target, corpus_label, report, agent_summary
        )
        print(
            f"autopsy-kb: wrote {kb_summary['notes_count']} dated note(s) "
            f"+ INDEX.md + LEDGER.md to {kb_summary['kb_dir']}"
        )

    if a.harness and repro_summary is not None:
        import harness as harness_mod
        harness_summary = harness_mod.run_closed_loop_harness(
            report, repro_summary, verify_root,
            out_dir=out, kb_dir=kb_target,
        )
        hc = harness_summary["counts"]
        print(
            f"harness: {hc['fix-verified']} fix-verified, "
            f"{hc['fix-failed']} fix-failed, "
            f"{hc['not-patched']} not-patched (source mutated: False)"
        )

    (out / "verified.json").write_text(json.dumps(report, indent=2))
    if a.sarif is not None:
        sarif_path = (out / a.sarif) if not Path(a.sarif).is_absolute() \
            and "/" not in a.sarif else Path(a.sarif)
        sarif_path.parent.mkdir(parents=True, exist_ok=True)
        sarif_doc = build_sarif(report, diff_summary=diff_summary)
        sarif_path.write_text(json.dumps(sarif_doc, indent=2))
        print(f"sarif: {sarif_path}")
    report_path = write_report(out, report_root, manifest, report, usage,
                               a.model, passes_summary=passes_summary,
                               diff_summary=diff_summary,
                               repro_summary=repro_summary)
    print(f"findings: {report['counts']['verified']} verified, "
          f"{report['counts']['rejected']} rejected")
    for entry in report["verified"]:
        f = entry["finding"]
        print(f"  [{f.get('severity')}] {f.get('contradiction_type')}: "
              f"{f.get('claim', '')[:120]}")
    for entry in report["rejected"]:
        print(f"  REJECTED: {entry['finding'].get('claim', '')[:80]} | "
              + "; ".join(entry["reasons"]))
    print(f"report: {report_path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
