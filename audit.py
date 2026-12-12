"""Context Autopsy CLI: pack -> one Savant request -> verify -> report.

  python3 context_autopsy.py /path/to/folder     # one command, any folder
  python3 audit.py pack [--budget 3400000]
  python3 audit.py run --mock examples/mock_findings.json   # offline
  python3 audit.py run --root /path/to/folder --preset folder
  python3 audit.py verify --findings out/findings.json

audit.py keeps the flagship VULTUR workflow (preset vultur, root
~/workspace). context_autopsy.py is the general entry point.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import packer
import prompt as prompt_mod
import savant_client
import verifier

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"


def cmd_pack(a) -> dict:
    result = (packer.pack(Path(a.root), a.budget)
              if a.preset == "vultur"
              else packer.pack_folder(Path(a.root), a.budget))
    OUT.mkdir(exist_ok=True)
    (OUT / "corpus.txt").write_text(result.corpus_text)
    (OUT / "manifest.json").write_text(json.dumps(result.manifest, indent=2))
    m = result.manifest
    print(f"packed {m['files_included']} files, ~{m['est_tokens_used']:,} "
          f"est. tokens of {m['budget_tokens']:,} budget")
    trunc = [p["path"] for p in m["included"] if p["truncated"]]
    if trunc:
        print("truncated to budget:", ", ".join(trunc))
    return m


def cmd_run(a) -> dict:
    if not (OUT / "corpus.txt").exists() or a.repack:
        cmd_pack(a)
    corpus = (OUT / "corpus.txt").read_text()
    if a.mock:
        payload = savant_client.mock_findings(a.mock)
        print(f"mock mode: findings from {a.mock} (no API call, no key)")
    else:
        messages = prompt_mod.build_messages(corpus, preset=a.preset)
        print(f"sending ONE request: ~{packer.estimate_tokens(corpus):,} "
              f"est. corpus tokens to {a.model} ...")
        response = savant_client.call_savant(
            messages, model=a.model, reasoning=a.reasoning)
        usage = response.get("usage", {})
        print("API usage (ground truth for token calibration):", usage)
        (OUT / "api_usage.json").write_text(json.dumps(usage, indent=2))
        payload = savant_client.parse_findings(response)
    (OUT / "findings.json").write_text(json.dumps(payload, indent=2))
    report = verifier.verify_all(Path(a.root), payload)
    (OUT / "verified.json").write_text(json.dumps(report, indent=2))
    print(f"findings: {report['counts']['verified']} verified, "
          f"{report['counts']['rejected']} rejected by citation verifier")
    for r in report["verified"]:
        f = r["finding"]
        print(f"  [{f['severity']}] {f['contradiction_type']} "
              f"TIC {f.get('tic_id')}: {f['claim'][:120]}")
    for r in report["rejected"]:
        print(f"  REJECTED: {r['finding'].get('claim','')[:80]} | "
              + "; ".join(r["reasons"]))
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(Path.home() / "workspace"),
                    help="corpus root; citation paths are relative to it")
    ap.add_argument("--preset", choices=["folder", "vultur"],
                    default="vultur",
                    help="vultur replays the flagship tiers; folder packs "
                         "any directory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack"); p.add_argument("--budget", type=int, default=packer.DEFAULT_BUDGET_TOKENS)
    r = sub.add_parser("run")
    r.add_argument("--budget", type=int, default=packer.DEFAULT_BUDGET_TOKENS)
    r.add_argument("--mock", help="findings JSON to use instead of calling Savant")
    r.add_argument("--model", default=savant_client.DEFAULT_MODEL)
    r.add_argument("--reasoning", choices=["low", "high", "max"],
                   default="low")
    r.add_argument("--repack", action="store_true")
    v = sub.add_parser("verify"); v.add_argument("--findings", required=True)
    a = ap.parse_args()
    if a.cmd == "pack":
        cmd_pack(a)
    elif a.cmd == "run":
        cmd_run(a)
    else:
        payload = json.loads(Path(a.findings).read_text())
        report = verifier.verify_all(Path(a.root), payload)
        print(json.dumps(report["counts"]))
        for r in report["rejected"]:
            print(" REJECTED:", "; ".join(r["reasons"]))


if __name__ == "__main__":
    main()
