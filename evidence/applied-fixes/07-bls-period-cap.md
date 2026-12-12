# Fix 07: BLS 20-day period cap documentation (finding V8)

Status: draft, needs Gilang approval. Targets: `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/docs/PROGRESS_AND_BUDGET.md` line 8 and `~/workspace/vultur/PROTOTYPE_REPORT.md` line 18.

## Evidence

- `code/vultur_pipeline.py:143`: `max_period = min(baseline / 2.0, 20.0)`, passed as `maximum_period` at line 147 with `minimum_period=0.6`.
- `docs/PROGRESS_AND_BUDGET.md:8`: "astropy Box Least Squares (periods 0.6 d to baseline/2, durations 0.04–0.33 d)"
- `vultur/PROTOTYPE_REPORT.md:18`: "astropy **Box Least Squares** (periods 0.6 d to baseline/2, durations 0.04–0.33 d)"

For a single TESS sector (baseline about 27 d) baseline/2 is about 13.5 d, so the 20 d cap does not bind. It binds only when the baseline passed to `bls_search` exceeds 40 d, for example multi-sector light curves. The methods text as written claims a wider search than the code runs in that case. This also matters for the project aim stated in the README (long periods): the periodic arm never searched past 20 d, and long-period signals could only enter through the single-transit arm.

## Before

`docs/PROGRESS_AND_BUDGET.md:8` (relevant clause):
```markdown
astropy Box Least Squares (periods 0.6 d to baseline/2, durations 0.04–0.33 d)
```

`vultur/PROTOTYPE_REPORT.md:18` (relevant clause):
```markdown
astropy **Box Least Squares** (periods 0.6 d to baseline/2, durations 0.04–0.33 d)
```

## After (draft)

`docs/PROGRESS_AND_BUDGET.md:8`:
```markdown
astropy Box Least Squares (periods 0.6 d to min(baseline/2, 20 d), durations 0.04–0.33 d; the 20 d cap in `code/vultur_pipeline.py` binds only on baselines longer than 40 d, so periodic signals past 20 d were not searched and could only enter through the single-transit arm)
```

`vultur/PROTOTYPE_REPORT.md:18`:
```markdown
astropy **Box Least Squares** (periods 0.6 d to min(baseline/2, 20 d), durations 0.04–0.33 d)
```

If the prototype report is a dated historical record, leave it unchanged and apply only the PROGRESS_AND_BUDGET edit plus a one-line note in the prototype report pointing at the cap. Gilang decides which treatment that file gets.

## Impact

Before: a reviewer reproducing the pipeline from the methods text searches to baseline/2 on long baselines, gets flags the original run never produced, and cannot match the published counts. A reader also overstates the long-period coverage. After: the methods text matches the code, and the 20 d ceiling on the periodic arm is on the record.
