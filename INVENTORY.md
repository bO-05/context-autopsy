# Corpus inventory (measured 2026-12-10, this machine)

All numbers below were read from the files, not recalled. Paths are
relative to `~/workspace`.

## What exists

| Corpus | Measured |
|---|---|
| `vultur/` (excl. venv/cache) | 501 CSV (~992 MB), 144 logs, 48 Python files, 10 Markdown reports |
| `goals/project-vultur-exoplanet-hunt/` | 679 Markdown, 475 txt, 842 Python (mostly checkpoint machinery), 14 CSV |
| `skydex-work/` | catalog.csv, core24.json, folded light-curve JSONs, cutout images |
| Evidence pack (`goals/.../files/evidence-pack/`) | 490,545 bytes total incl. images |

## Key evidence files

- **79-survivor ledger**: `skydex/findings/code/vultur-tess-candidates/catalog.csv`
  — 79 rows, 15,546 bytes (periodic + single-transit survivors with
  catalogue status, layer flags, SPOC TCE, ephemeris disposition, Gaia DR4).
- **Catalogue layers** (evidence pack `data/`, each 79 rows):
  `catalog_layers_crossmatch.csv` (20,209 B), `tce_crossmatch.csv` (41,151 B),
  `ephemeris_match.csv` (23,352 B), `gaia_dr4_crossmatch.csv` (16,168 B),
  `catalog_layer_{simbad,vsx,exofop,kostov_unvetted,asassn}.csv` (2.3–4.6 KB each).
- **Centroid-clean periodic ledger**: `centroid_clean_candidates.csv`, 57 rows.
- **Public claims**: evidence-pack `README.md` (4,472 B; states 1,879,371
  processed, 751,095 raw flags, 200/200 shards complete as of 10 Dec 2026),
  Skydex entry `skydex/findings/vultur-tess-candidates.md` (16,497 B; still
  states 197/200 shards as of 2026-12-09 — a real stale-record example),
  `skydex-work/core24.json` (15,112 B, the 24 unflagged subset).
- **Reference catalogues**: `vultur/data/toi_catalog.csv` (8,175 rows,
  889,866 B), `vultur/data/confirmed_planets.csv` (39,564 rows, 3,614,913 B),
  `vultur/data/tce_corpus/tce_hits.json` (92,956 B).
- **Decision log**: 348 Markdown files in the goal `hidden_files/`
  (4,331,734 B) — dated checkpoints/briefings; 295 packed after dedupe.
- **Flag ledger**: `vultur/results/bright/merged_candidates_completed.csv`
  (3,424,305 B, packed truncated to budget);
  `merged_candidates_all.csv` is 17,555,666 B / 104,009 rows (excluded,
  reason in manifest).
- **Shards**: 200 shard directories under `vultur/results/bright/`, each
  with `shard_candidates.csv` (~0.4–0.7 MB) and `shard_progress.csv`
  (~1 MB). Only shard_000 candidates fit after higher tiers; the rest are
  excluded in the manifest with token reasons.
- **Excluded by design**: `vultur/data/tce_corpus/spoc_tce_s1-96.csv`
  (37,303,567 B bulk TCE table — survivor subset already in
  `tce_crossmatch.csv`), caches, venv, images.

## Packed result (default budget 3.5M est. tokens)

365 files, ~3,484,149 estimated tokens (estimator: ceil(chars/3.6)),
12.6 MB corpus text. Per tier: evidence-core 25 files / ~67k,
pipeline-code 24 / ~79k, reports 9 / ~18k, catalogues 3 / ~1,351k,
decision-log 295 / ~1,158k, flag-ledger 9 / ~811k (merged ledger
truncated), shard-candidates fill. 7 exact-duplicate files deduped by
SHA-256. Full detail in `out/manifest.json`.

Caveat: the token figure is an estimate. Calibrate against the API
`usage` field on a small probe run before the full 3.5M request
(see PLAN.md).
