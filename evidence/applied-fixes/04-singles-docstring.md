# Fix 04: singles vetting docstring count

Status: draft, internal code only. Target: `~/workspace/vultur/vetting_bright_r2_singles.py` line 6. This file is not in the public evidence pack code listing checked on 2026-12-11, so no public claim changes.

## Evidence

- `vetting_bright_r2_singles.py:6`: "Vets the 732 periodic flags in results/bright/vetting_shortlist_r2_singles_clean.csv"
- `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/docs/PROGRESS_AND_BUDGET.md:60`: "Singles vetting complete: 3,048 → 39 survivors (20 planet-plausible)"
- The 732 figure belongs to round-1 periodic vetting (evidence README line 17: Round 1 vetted 732). The script name, input filename, and progress ledger all say this script consumed the singles shortlist.

## Before (lines 5-7, exact)

```python
Adapted from vetting.py (prototype) for the bright-sample triage shortlist.
Vets the 732 periodic flags in results/bright/vetting_shortlist_r2_singles_clean.csv
from results/bright/merged_candidates_all.csv. Writes ONLY to
```

## After (draft)

```python
Adapted from vetting.py (prototype) for the bright-sample triage shortlist.
Vets the 3,048 single-transit flags in results/bright/vetting_shortlist_r2_singles_clean.csv
from results/bright/merged_candidates_all.csv (39 survivors; see
docs/PROGRESS_AND_BUDGET.md, 27 Nov entry). Writes ONLY to
```

Check the input CSV row count before applying. If the file on disk no longer has 3,048 rows, use its actual count and say which file version the count came from.

## Impact

Before: anyone reading the script to reproduce the singles funnel starts from a shortlist 4.2x too small and labelled periodic. After: the docstring matches the progress ledger and the 39-survivor outcome.
