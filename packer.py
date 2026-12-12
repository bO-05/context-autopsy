"""Context Autopsy corpus packer (stdlib only).

Packs a research corpus into ONE long-context prompt with stable citation
anchors (workspace-relative path + original line numbers), under a token
budget, with a manifest of everything included / excluded / truncated.

Safety: explicit denylist + content secret scan. Fails closed: if any
candidate file matches a secret pattern, packing aborts and names the file
(never the matched value).
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- denylist
DENY_NAME_PATTERNS = [
    ".env", ".env.*", "*.env", "*credential*", "*secret*", "*.pem", "*.key",
    "id_rsa*", "id_ed25519*", ".netrc", "*.p12", "*.pfx", "*token*.json",
    "cookies*", "*.sqlite", "*.db",
]
DENY_DIR_PARTS = {
    "venv", "__pycache__", "cache", ".git", "node_modules", ".ssh", ".aws",
    ".gnupg", "custom-connectors",
}
TEXT_SUFFIXES = {
    ".md", ".txt", ".csv", ".py", ".json", ".log", ".yaml", ".yml",
    ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".h", ".cpp", ".hpp",
    ".rs", ".go", ".rb", ".php", ".sh", ".toml", ".ini", ".cfg", ".rst",
    ".tex", ".sql", ".r", ".jl", ".html", ".css", ".xml",
}
DOC_SUFFIXES = {".md", ".txt", ".rst", ".tex"}
CODE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".h", ".cpp",
    ".hpp", ".rs", ".go", ".rb", ".php", ".sh", ".sql", ".r", ".jl",
    ".html", ".css",
}
DATA_SUFFIXES = {".csv", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml"}
DEFAULT_BUDGET_TOKENS = 3_400_000

# Content patterns that abort the pack (fail closed). Deliberately specific
# to avoid false positives on prose that merely mentions the word "token".
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]{24,}\b"),
    re.compile(r"(?i)\b(?:api[_-]?key|access[_-]?token|password)\s*[:=]\s*['\"][^'\"]{12,}['\"]"),
]


class SecretScanError(RuntimeError):
    pass


def estimate_tokens(text: str) -> int:
    """Calibrated estimate. The first real probe (2026-12-10) measured
    499,979 estimated vs 798,192 actual prompt tokens: this corpus
    tokenises at ~2.25 chars/token, far denser than prose, because of
    numeric CSV ledgers and per-line citation anchors."""
    return math.ceil(len(text) / 2.25)


def is_denied(path: Path) -> str | None:
    if any(part in DENY_DIR_PARTS for part in path.parts):
        return "denied directory"
    name = path.name.lower()
    for pat in DENY_NAME_PATTERNS:
        if fnmatch.fnmatch(name, pat):
            return f"denied filename ({pat})"
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return f"non-text suffix ({path.suffix or 'none'})"
    return None


def scan_for_secrets(rel_path: str, text: str) -> None:
    for pat in SECRET_PATTERNS:
        if pat.search(text):
            raise SecretScanError(
                f"secret-pattern match in {rel_path}; pack aborted (fail closed). "
                "Remove/redact that file or exclude it explicitly."
            )


# ------------------------------------------------------------------- tiers
@dataclass
class Tier:
    name: str
    globs: list[str]          # relative to corpus root (~/workspace)
    why: str
    cap_tokens: int | None = None   # optional per-tier ceiling


# Priority order = inclusion order. Tier 0 is the evidence core that must
# always fit; later tiers fill the remaining budget.
DEFAULT_TIERS: list[Tier] = [
    Tier("evidence-core", [
        "goals/project-vultur-exoplanet-hunt/files/evidence-pack/README.md",
        "goals/project-vultur-exoplanet-hunt/files/evidence-pack/docs/*.md",
        "goals/project-vultur-exoplanet-hunt/files/evidence-pack/data/*.csv",
        "goals/project-vultur-exoplanet-hunt/files/evidence-pack/data/*.md",
        "skydex/findings/vultur-tess-candidates.md",
        "skydex/findings/code/vultur-tess-candidates/catalog.csv",
        "skydex-work/core24.json",
        "skydex-work/catalog.csv",
    ], "79-survivor ledger, every catalogue layer, public claims (README/Skydex)"),
    Tier("pipeline-code", [
        "goals/project-vultur-exoplanet-hunt/files/evidence-pack/code/*.py",
        "vultur/check_*.py", "vultur/combine_catalog_layers.py",
        "vultur/gaia_dr4_xmatch.py", "vultur/vultur_pipeline.py",
        "vultur/vetting*.py", "vultur/centroid_*.py",
    ], "how each layer was actually computed; code vs docs contradictions"),
    Tier("reports", [
        "vultur/*.md", "vultur/public-evidence/README.md",
        "vultur/public-evidence/*.md",
        "goals/project-vultur-exoplanet-hunt/GOAL.md",
    ], "stage reports and public-evidence claims"),
    Tier("decision-log", [
        "goals/project-vultur-exoplanet-hunt/hidden_files/checkpoint-*.md",
        "goals/project-vultur-exoplanet-hunt/hidden_files/ckpt*.md",
        "goals/project-vultur-exoplanet-hunt/hidden_files/*summary*.md",
        "goals/project-vultur-exoplanet-hunt/hidden_files/morning-briefing-*.md",
    ], "dated decision/checkpoint log: promised follow-ups vs what happened"),
    Tier("flag-ledger", [
        "vultur/results/bright/centroid_*.csv",
        "vultur/results/bright/TRIAGE_completed_shards.md",
        "vultur/results/bright/merged_candidates_completed.csv",
    ], "centroid ledgers first, then merged flag ledger (truncated to budget)",
       cap_tokens=850_000),
    Tier("catalogues", [
        "vultur/data/toi_catalog.csv",
        "vultur/data/tce_corpus/tce_hits.json",
        "vultur/data/confirmed_planets.csv",
    ], "reference catalogues survivors were cross-matched against"),
    Tier("shard-candidates", [
        "vultur/results/bright/shard_*/shard_candidates.csv",
    ], "per-shard candidate rows, fills remaining budget"),
]

# Explicitly never packed, recorded in the manifest with the reason.
KNOWN_EXCLUSIONS = [
    ("vultur/data/tce_corpus/spoc_tce_s1-96.csv",
     "37 MB bulk TCE table; the 79-row tce_crossmatch + tce_hits.json carry the survivor-relevant subset"),
    ("vultur/results/bright/merged_candidates_all.csv",
     "17.6 MB / 104,009 rows; merged_candidates_completed is packed instead, truncated to budget"),
    ("vultur/cache/**, vultur/venv/**", "binary caches and virtualenv"),
    ("**/*.png, **/*.jpg", "images are not text evidence for this audit"),
]


@dataclass
class PackedFile:
    path: str
    tier: str
    bytes: int
    lines_total: int
    lines_included: int
    est_tokens: int
    truncated: bool = False


@dataclass
class PackResult:
    corpus_text: str
    manifest: dict = field(default_factory=dict)


def _render(rel: str, tier: str, lines: list[str], total_lines: int) -> str:
    head = (f'\n<<<FILE path="{rel}" tier="{tier}" '
            f'lines="1-{len(lines)}" of="{total_lines}">>>\n')
    body = "".join(f"{i}|{line}\n" for i, line in enumerate(lines, 1))
    tail = f'<<<END FILE path="{rel}">>>\n'
    if len(lines) < total_lines:
        tail = (f'<<<TRUNCATED path="{rel}" shown="1-{len(lines)}" '
                f'of="{total_lines}">>>\n') + tail
    return head + body + tail


def _is_excluded(path: Path, excluded: set[Path]) -> bool:
    """True if path is an excluded file/dir or lives inside an
    excluded directory tree (the --out directory on a repeat run)."""
    resolved = path.resolve()
    return any(resolved == e or e in resolved.parents for e in excluded)


def pack(root: Path, budget_tokens: int = DEFAULT_BUDGET_TOKENS,
         tiers: list[Tier] | None = None,
         exclude: list[Path] | None = None) -> PackResult:
    tiers = tiers or DEFAULT_TIERS
    excluded_paths = {p.resolve() for p in (exclude or [])}
    included: list[PackedFile] = []
    excluded: list[dict] = [
        {"path": p, "reason": r} for p, r in KNOWN_EXCLUSIONS]
    seen: set[str] = set()
    seen_hashes: dict[str, str] = {}
    chunks: list[str] = []
    used = 0

    for tier in tiers:
        tier_used = 0
        paths: list[Path] = []
        for pattern in tier.globs:
            paths.extend(sorted(root.glob(pattern)))
        for path in paths:
            if not path.is_file() or _is_excluded(path, excluded_paths):
                continue
            rel = str(path.relative_to(root))
            if rel in seen:
                continue
            seen.add(rel)
            denied = is_denied(path)
            if denied:
                excluded.append({"path": rel, "reason": denied})
                continue
            # cheap size pre-check: don't read/scan huge files that cannot
            # meaningfully fit in the remaining budget
            approx = path.stat().st_size / 2.25
            if approx > (budget_tokens - used) and approx > (budget_tokens - used) * 5:
                excluded.append({"path": rel, "reason":
                                 f"over budget (~{int(approx):,} est. tokens, "
                                 f"{budget_tokens - used:,} left; not read)"})
                continue
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen_hashes:
                excluded.append({"path": rel, "reason":
                                 f"exact duplicate of {seen_hashes[digest]}"})
                continue
            seen_hashes[digest] = rel
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                excluded.append({"path": rel, "reason": "not valid UTF-8"})
                continue
            scan_for_secrets(rel, text)  # raises -> fail closed
            lines = text.splitlines()
            rendered = _render(rel, tier.name, lines, len(lines))
            cost = estimate_tokens(rendered)
            if used + cost <= budget_tokens and (
                    tier.cap_tokens is None
                    or tier_used + cost <= tier.cap_tokens):
                chunks.append(rendered)
                used += cost
                tier_used += cost
                included.append(PackedFile(rel, tier.name, len(raw),
                                           len(lines), len(lines), cost))
                continue
            # Try a line-truncated include if a meaningful slice fits.
            remaining = budget_tokens - used
            if tier.cap_tokens is not None:
                remaining = min(remaining, tier.cap_tokens - tier_used)
            if remaining > 2_000 and lines:
                avg = max(1.0, len(text) / max(1, len(lines)) + 8)
                lo = max(1, min(len(lines), int(remaining * 2.25 / avg)))
                while lo > 1 and estimate_tokens(
                        _render(rel, tier.name, lines[:lo],
                                len(lines))) > remaining:
                    lo = int(lo * 0.95)
                rendered = _render(rel, tier.name, lines[:lo], len(lines))
                cost = estimate_tokens(rendered)
                chunks.append(rendered)
                used += cost
                tier_used += cost
                included.append(PackedFile(rel, tier.name, len(raw),
                                           len(lines), lo, cost, truncated=True))
            else:
                excluded.append({
                    "path": rel,
                    "reason": f"over budget (needs ~{cost:,} est. tokens, "
                              f"{remaining:,} left)"})

    manifest = {
        "budget_tokens": budget_tokens,
        "est_tokens_used": used,
        "estimator": "ceil(chars/2.25), calibrated 2026-12-10: probe est 499,979 vs actual 798,192 prompt tokens",
        "files_included": len(included),
        "files_excluded_or_truncated_note": "see excluded[] and included[].truncated",
        "tiers": [{"name": t.name, "why": t.why} for t in tiers],
        "included": [vars(p) for p in included],
        "excluded": excluded,
    }
    return PackResult("".join(chunks), manifest)


def _folder_tier(path: Path) -> str:
    suffix = path.suffix.lower()
    if path.name.lower().startswith("readme") or suffix in DOC_SUFFIXES:
        return "docs"
    if suffix in CODE_SUFFIXES:
        return "code"
    if suffix in DATA_SUFFIXES:
        return "data"
    return "logs-and-other"


def pack_folder(root: Path, budget_tokens: int = DEFAULT_BUDGET_TOKENS,
                exclude: list[Path] | None = None) -> PackResult:
    """Pack any folder. Files are ordered docs, code, data, then the rest;
    inside each group, shallower paths come first. The same citation
    anchors, budget, manifest, dedupe, and fail-closed secret scan apply
    as in the VULTUR preset."""
    root = root.resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"corpus root is not a folder: {root}")
    excluded_paths = {p.resolve() for p in (exclude or [])}
    order = {"docs": 0, "code": 1, "data": 2, "logs-and-other": 3}
    candidates: list[tuple[int, int, str, Path]] = []
    skipped: list[dict] = []
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        if _is_excluded(path, excluded_paths):
            continue
        rel = str(path.relative_to(root))
        tier = _folder_tier(path)
        candidates.append((order[tier], len(path.relative_to(root).parts),
                           rel, path))
    candidates.sort()
    tiers = [
        Tier("docs", [], "README files and prose documents"),
        Tier("code", [], "source code"),
        Tier("data", [], "CSV, JSON, and config data"),
        Tier("logs-and-other", [], "logs and remaining text files"),
    ]
    # Reuse pack() by materialising one glob tier per group. Paths are
    # escaped so brackets in real filenames stay literal.
    import glob as _glob
    grouped: dict[str, list[str]] = {t.name: [] for t in tiers}
    for _, _, rel, path in candidates:
        grouped[_folder_tier(path)].append(_glob.escape(rel))
    for tier in tiers:
        tier.globs = grouped[tier.name]
    result = pack(root, budget_tokens, tiers=tiers,
                  exclude=list(excluded_paths))
    # pack() seeds the manifest with VULTUR known exclusions; replace them
    # with folder-mode notes so a general manifest stays truthful.
    result.manifest["excluded"] = [
        e for e in result.manifest["excluded"]
        if e["path"] not in {p for p, _ in KNOWN_EXCLUSIONS}
    ]
    result.manifest["mode"] = "folder"
    result.manifest["root"] = str(root)
    return result


def _unique_root_labels(roots: list[Path]) -> list[tuple[str, Path]]:
    """Assign deterministic unique labels to multiple root folders."""
    seen: dict[str, int] = {}
    labeled: list[tuple[str, Path]] = []
    for raw_root in roots:
        resolved = Path(raw_root).resolve()
        if not resolved.is_dir():
            raise NotADirectoryError(f"corpus root is not a folder: {resolved}")
        base = resolved.name or "root"
        count = seen.get(base, 0) + 1
        seen[base] = count
        label = base if count == 1 else f"{base}_{count}"
        labeled.append((label, resolved))
    return labeled


def pack_folders(roots: list[Path], budget_tokens: int = DEFAULT_BUDGET_TOKENS,
                 exclude: list[Path] | None = None) -> PackResult:
    """Pack one or more folders/repositories into a single corpus.

    With a single folder, behaves identically to pack_folder(). With
    multiple folders (e.g. paired libraries such as flask + werkzeug),
    each file is anchored as '<label>/<relative_path>', ordered across
    roots by (tier, depth, label, rel_path) so no single large repo
    starves sibling repos, and manifest['roots'] maps labels to resolved
    directories for deterministic cross-repo verification.
    """
    if not roots:
        raise ValueError("at least one root folder is required")
    if len(roots) == 1:
        return pack_folder(roots[0], budget_tokens=budget_tokens,
                           exclude=exclude)

    labeled = _unique_root_labels(roots)
    excluded_paths = {p.resolve() for p in (exclude or [])}
    order = {"docs": 0, "code": 1, "data": 2, "logs-and-other": 3}

    candidates: list[tuple[int, int, str, str, Path]] = []
    for label, root in labeled:
        for path in root.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            if _is_excluded(path, excluded_paths):
                continue
            rel_inner = path.relative_to(root).as_posix()
            rel_anchored = f"{label}/{rel_inner}"
            tier = _folder_tier(path)
            candidates.append((order[tier], len(path.relative_to(root).parts),
                               label, rel_anchored, path))
    candidates.sort()

    tier_defs = [
        ("docs", "README files and prose documents"),
        ("code", "source code"),
        ("data", "CSV, JSON, and config data"),
        ("logs-and-other", "logs and remaining text files"),
    ]
    seen_hashes: dict[str, str] = {}
    included: list[PackedFile] = []
    excluded: list[dict] = []
    chunks: list[str] = []
    used = 0

    for _, _, _, rel, path in candidates:
        tier_name = _folder_tier(path)
        denied = is_denied(path)
        if denied:
            excluded.append({"path": rel, "reason": denied})
            continue
        approx = path.stat().st_size / 2.25
        if approx > (budget_tokens - used) and approx > (budget_tokens - used) * 5:
            excluded.append({
                "path": rel,
                "reason": f"over budget (~{int(approx):,} est. tokens, "
                          f"{budget_tokens - used:,} left; not read)",
            })
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen_hashes:
            excluded.append({
                "path": rel,
                "reason": f"exact duplicate of {seen_hashes[digest]}",
            })
            continue
        seen_hashes[digest] = rel
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            excluded.append({"path": rel, "reason": "not valid UTF-8"})
            continue
        scan_for_secrets(rel, text)  # raises -> fail closed

        lines = text.splitlines()
        rendered = _render(rel, tier_name, lines, len(lines))
        cost = estimate_tokens(rendered)
        remaining = budget_tokens - used
        if cost <= remaining:
            chunks.append(rendered)
            used += cost
            included.append(PackedFile(rel, tier_name, len(raw), len(lines),
                                       len(lines), cost, truncated=False))
        elif remaining > 500 and lines:
            avg = max(1, len(rendered) / max(1, len(lines)))
            lo = max(1, min(len(lines), int(remaining * 2.25 / avg)))
            while lo > 1 and estimate_tokens(
                    _render(rel, tier_name, lines[:lo],
                            len(lines))) > remaining:
                lo = int(lo * 0.95)
            rendered = _render(rel, tier_name, lines[:lo], len(lines))
            cost = estimate_tokens(rendered)
            chunks.append(rendered)
            used += cost
            included.append(PackedFile(rel, tier_name, len(raw), len(lines),
                                       lo, cost, truncated=True))
        else:
            excluded.append({
                "path": rel,
                "reason": f"over budget (needs ~{cost:,} est. tokens, "
                          f"{remaining:,} left)",
            })

    manifest = {
        "mode": "multi-folder",
        "roots": {label: str(root) for label, root in labeled},
        "budget_tokens": budget_tokens,
        "est_tokens_used": used,
        "estimator": "ceil(chars/2.25), calibrated 2026-12-10: probe est 499,979 vs actual 798,192 prompt tokens",
        "files_included": len(included),
        "files_excluded_or_truncated_note": "see excluded[] and included[].truncated",
        "tiers": [{"name": n, "why": w} for n, w in tier_defs],
        "included": [vars(p) for p in included],
        "excluded": excluded,
    }
    return PackResult("".join(chunks), manifest)



if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    ap.add_argument("--budget", type=int, default=DEFAULT_BUDGET_TOKENS)
    ap.add_argument("--preset", choices=["folder", "vultur"], default="folder",
                    help="folder packs any directory; vultur uses the flagship tiers")
    ap.add_argument("--out", default="out/corpus.txt")
    ap.add_argument("--manifest", default="out/manifest.json")
    a = ap.parse_args()
    result = (pack(Path(a.root), a.budget) if a.preset == "vultur"
              else pack_folder(Path(a.root), a.budget))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(result.corpus_text)
    Path(a.manifest).write_text(json.dumps(result.manifest, indent=2))
    m = result.manifest
    print(f"packed {m['files_included']} files, ~{m['est_tokens_used']:,} "
          f"est. tokens of {m['budget_tokens']:,} budget -> {a.out}")
