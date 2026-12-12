#!/usr/bin/env python3
"""Build clean public-repo copy in repo/ — code, tests, demo, evidence JSONs.
No corpus text, no decision-log content, no keys, no prompt dumps."""
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE / "repo"
CODE = ["context_autopsy.py", "packer.py", "prompt.py", "verifier.py",
        "savant_client.py", "audit.py", "build_demo.py", "replay.py",
        "package_repo.py", "ablation.py", "ablation_summary.py",
        "ablation_extractive.py", "public_ablation.py", "make_video.py",
        "benchmark.py", "benchmark_v2.py", "README.md", "INVENTORY.md",
        "COMPETITION.md", "DEMO_SCRIPT.md",
        "LICENSE", ".gitignore"]
EVIDENCE = ["calibration.json", "full_findings.json", "full_verified.json",
            "final_verified.json", "probe_verified.json",
            "second_verified.json", "second_findings.json",
            "sample_live_findings.json", "sample_live_verified.json",
            "variance_public.json", "second_corpus_public.json",
            "score_raising_public.json", "big_usage.json",
            "sample_live_usage.json", "probe_manifest_summary.json",
            "frozen_rescore_public.json", "benchmark_v2.json",
            "public_corpus.json", "step0_sample_live_usage.json",
            "sample_passes2_usage.json", "celery_passes2_public.json",
            "celery_bm25_ablation.json", "flask_werkzeug_public.json"]


def main():
    if REPO.exists():
        shutil.rmtree(REPO)
    (REPO / "tests").mkdir(parents=True)
    (REPO / "examples").mkdir()
    (REPO / "demo").mkdir()
    (REPO / "evidence").mkdir()
    for name in CODE:
        src = HERE / name
        if src.exists():
            shutil.copy2(src, REPO / name)
    for src in (HERE / "tests").glob("test_*.py"):
        shutil.copy2(src, REPO / "tests" / src.name)
    for src in (HERE / "examples").rglob("*"):
        if src.is_file():
            dest = REPO / "examples" / src.relative_to(HERE / "examples")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    demo = HERE / "demo" / "index.html"
    if demo.exists():
        shutil.copy2(demo, REPO / "demo" / "index.html")
        # docs/index.html is the GitHub Pages copy; build_demo.py keeps
        # the two identical, so package the same file to both places.
        (REPO / "docs").mkdir(parents=True, exist_ok=True)
        shutil.copy2(demo, REPO / "docs" / "index.html")
    video = HERE / "demo" / "context-autopsy-demo.mp4"
    if video.exists():
        shutil.copy2(video, REPO / "demo" / "context-autopsy-demo.mp4")
    for name in EVIDENCE:
        # Sanitized usage extracts live in evidence/; the rest in out/.
        for base in (HERE / "out", HERE / "evidence"):
            src = base / name
            if src.exists():
                shutil.copy2(src, REPO / "evidence" / name)
                break
    # Ablation + benchmark evidence: results and ground truth only,
    # never corpus text or prompt dumps.
    abl = HERE / "out" / "ablation"
    if abl.exists():
        dest = REPO / "evidence" / "ablation"
        dest.mkdir(parents=True, exist_ok=True)
        for name in ("ablation_results.json", "B_findings.json",
                     "B_verified.json", "C_findings.json",
                     "C_verified.json"):
            src = abl / name
            if src.exists():
                shutil.copy2(src, dest / name)
    bench = HERE / "out" / "benchmark"
    if bench.exists():
        for run_dir in sorted(bench.iterdir()):
            if not run_dir.is_dir():
                continue
            dest = REPO / "benchmark" / run_dir.name
            dest.mkdir(parents=True, exist_ok=True)
            for name in ("meta.json", "ground_truth.json", "score.json",
                         "findings.json", "verified.json"):
                src = run_dir / name
                if src.exists():
                    shutil.copy2(src, dest / name)
    fixes = HERE / "applied-fixes-src"
    if fixes.exists():
        dest = REPO / "evidence" / "applied-fixes"
        shutil.copytree(fixes, dest)
    big = HERE / "out" / "big_verified.json"
    if big.exists():
        shutil.copy2(big, REPO / "evidence" / "big_verified.json")
    big_f = HERE / "out" / "big_findings.json"
    if big_f.exists():
        shutil.copy2(big_f, REPO / "evidence" / "big_findings.json")
    # Manifest summary only: tiers/counts, no file-by-file decision-log listing
    manifest = None
    for cand in ("full_manifest.json", "manifest.json"):
        p = HERE / "out" / cand
        if p.exists():
            manifest = json.loads(p.read_text())
            break
    if manifest:
        tiers = {}
        for i in manifest.get("included", []):
            t = tiers.setdefault(i["tier"], {"files": 0, "est_tokens": 0})
            t["files"] += 1
            t["est_tokens"] += i.get("est_tokens", 0)
        summary = {
            "budget_tokens": manifest.get("budget_tokens"),
            "est_tokens_used": manifest.get("est_tokens_used"),
            "files_included": manifest.get("files_included"),
            "files_excluded": len(manifest.get("excluded", [])),
            "tiers": tiers,
            "note": "Summary only. Full manifest and corpus text stay local: "
                    "the decision-log tier is the project's own checkpoints.",
        }
        (REPO / "evidence" / "manifest_summary.json").write_text(
            json.dumps(summary, indent=2))
    files = sorted(str(p.relative_to(REPO)) for p in REPO.rglob("*")
                   if p.is_file())
    print("\n".join(files))
    print(f"{len(files)} files in repo/")


if __name__ == "__main__":
    main()
