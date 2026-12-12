#!/usr/bin/env python3
"""Context Autopsy: audit any folder in one Savant request.

  python3 context_autopsy.py /path/to/folder
  python3 context_autopsy.py /path/to/folder --mock examples/mock_findings.json
  python3 context_autopsy.py examples/sample-corpus --pack-only

The folder is packed with citation anchors under a calibrated token
budget, sent to SubQ Savant in ONE streaming request (reasoning=low by
default; see savant_client.py for the failure record behind that), and
every returned finding is re-checked by a deterministic verifier before
it reaches the report. The key comes from SUBQ_API_KEY only.

Outputs land in --out (default ./context-autopsy-out): manifest.json,
findings.json, verified.json, report.md. The packed corpus text is
written only with --keep-corpus, because it contains your files.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import packer
import prompt as prompt_mod
import savant_client
import verifier

# List prices, USD per million tokens (SubQ, Dec 2026).
PRICE_INPUT = 0.10
PRICE_CACHED = 0.01
PRICE_OUTPUT = 0.50


def cost_usd(usage: dict | None) -> float | None:
    if not usage:
        return None
    prompt_tokens = usage.get("prompt_tokens") or 0
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    completion = usage.get("completion_tokens") or 0
    return ((prompt_tokens - cached) * PRICE_INPUT
            + cached * PRICE_CACHED
            + completion * PRICE_OUTPUT) / 1_000_000


def write_report(out: Path, root: Path, manifest: dict, report: dict,
                 usage: dict | None, model: str) -> Path:
    lines = [
        "# Context Autopsy report",
        "",
        f"- Folder: `{root}`",
        f"- Files packed: {manifest['files_included']} "
        f"(~{manifest['est_tokens_used']:,} estimated tokens, "
        f"budget {manifest['budget_tokens']:,})",
        f"- Model: {model}, one streaming request, no retrieval",
    ]
    if usage:
        lines.append(
            f"- Actual usage: {usage.get('prompt_tokens', 0):,} prompt + "
            f"{usage.get('completion_tokens', 0):,} completion tokens")
        cost = cost_usd(usage)
        if cost is not None:
            lines.append(f"- Cost at list price: about ${cost:.2f}")
    lines += [
        f"- Verified findings: {report['counts']['verified']}",
        f"- Rejected by verifier: {report['counts']['rejected']}",
        "",
    ]
    if report.get("audit_summary"):
        lines += ["## Audit summary", "", report["audit_summary"], ""]
    for title, key in (("Verified findings", "verified"),
                       ("Rejected by the verifier", "rejected")):
        lines += [f"## {title}", ""]
        if not report[key]:
            lines += ["None.", ""]
        for i, entry in enumerate(report[key], 1):
            f = entry["finding"]
            lines.append(f"### {i}. [{f.get('severity')}] "
                         f"{f.get('contradiction_type')}")
            lines += ["", f.get("claim", ""), ""]
            for c in f.get("citations") or []:
                lines.append(f"- `{c.get('path')}:{c.get('line')}` "
                             f"\"{c.get('quote')}\"")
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", help="folder to audit")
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
                    help="folder audits any directory; vultur replays the "
                         "flagship tier selection and prompt")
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
    a = ap.parse_args(argv)

    if a.replay:
        import replay
        return replay.replay()
    if not a.root:
        ap.error("root folder is required unless --replay is given")
    root = Path(a.root).resolve()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    if a.preset == "vultur":
        result = packer.pack(root, a.budget, exclude=[out])
    else:
        result = packer.pack_folder(root, a.budget, exclude=[out])
    manifest = result.manifest
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    if a.keep_corpus:
        (out / "corpus.txt").write_text(result.corpus_text)
    print(f"packed {manifest['files_included']} files, "
          f"~{manifest['est_tokens_used']:,} est. tokens "
          f"of {a.budget:,} budget")
    if manifest["files_included"] == 0:
        print("no text files packed; nothing to audit", file=sys.stderr)
        return 2
    if a.pack_only:
        print(f"manifest written to {out / 'manifest.json'} (nothing sent)")
        return 0

    usage = None
    if a.mock:
        payload = savant_client.mock_findings(a.mock)
        print(f"mock mode: findings from {a.mock} (no API call, no key)")
    else:
        messages = prompt_mod.build_messages(result.corpus_text,
                                             preset=a.preset)
        print(f"sending ONE streaming request to {a.model} "
              f"(reasoning={a.reasoning}) ...")
        response = savant_client.call_savant(
            messages, model=a.model, reasoning=a.reasoning)
        usage = response.get("usage")
        print(f"API usage: {usage}")
        cost = cost_usd(usage)
        if cost is not None:
            print(f"cost at list price: about ${cost:.2f}")
        (out / "api_usage.json").write_text(json.dumps(usage, indent=2))
        payload = savant_client.parse_findings(response)

    (out / "findings.json").write_text(json.dumps(payload, indent=2))
    report = verifier.verify_all(root, payload)
    (out / "verified.json").write_text(json.dumps(report, indent=2))
    report_path = write_report(out, root, manifest, report, usage, a.model)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
