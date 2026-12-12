# Fix 03: pre-registered SNR rule vs code

Status: draft, needs Gilang approval. Targets: `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/docs/REMEASUREMENT.md` line 18 and `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/code/remeasure_singles.py` lines 21-22 and 358-360. Public repo layout verified 2026-12-11: `docs/` and `code/` exist at https://github.com/bO-05/project-vultur-remeasurement.

## Evidence

- `docs/REMEASUREMENT.md:16-18`: "Verdict thresholds were fixed *before* the run: - **CONFIRMED** — fitted depth ≥ 0.5× claimed, red-noise SNR ≥ 5, fixed depth ≥ 0.5× claimed"
- `code/remeasure_singles.py:21-22` (docstring): "CONFIRMED  depth_fit >= 0.5x claimed AND snr_red >= 5"
- `code/remeasure_singles.py:337`: `snr_fixed = float(m["depth_fixed_ppm"] / max(m["sigma_box_ppm"], 1e-9))`
- `code/remeasure_singles.py:358-360`: `elif (m["depth_fixed_ppm"] >= 0.5 * claimed and snr_fixed >= 5 and m["depth_fit_ppm"] >= 0.5 * claimed):`
- `code/remeasure_singles.py:267`: `snr_red` is the grid best depth over the same `sigma_box_ppm`. So both SNRs use the red-noise sigma; they differ in the numerator. `snr_red` uses the deepest dip found on the centre/duration grid. `snr_fixed` uses the depth at the claimed epoch and duration. The code comment at lines 345-350 gives the reason: a grid-only dip off-centre must not confirm an event at the claimed epoch.

Effect on the published 18 verdicts, checked against `data/remeasure_singles_progress.csv` on 2026-12-11: every CONFIRMED row has `snr_red >= 5` as well as `snr_fixed >= 5` (lowest CONFIRMED `snr_red` is 5.04, TIC 451134562). The one row where the two SNRs disagree across the threshold is TIC 266851670 (`snr_red` 19.55, `snr_fixed` 3.49), which the code calls INCONCLUSIVE; under the written rule read literally (fitted depth, red-noise SNR, fixed depth) it would read CONFIRMED. TIC 360961597 has `snr_red` 183.6 and `snr_fixed` -56.8 and stays INCONCLUSIVE under both readings because its fixed depth is negative. So the 13/2/3 tally stands under the code rule; under a literal reading of the doc rule the tally would be 14/2/2, with TIC 266851670 moving. That is the size of the discrepancy and it belongs in the correction note.

## Before

`docs/REMEASUREMENT.md:18`:
```markdown
- **CONFIRMED** — fitted depth ≥ 0.5× claimed, red-noise SNR ≥ 5, fixed depth ≥ 0.5× claimed
```

`code/remeasure_singles.py:21-22`:
```python
  CONFIRMED  depth_fit >= 0.5x claimed AND snr_red >= 5
             AND depth_fixed >= 0.5x claimed
```

## After (draft)

Keep the pre-registered line as written. Add this correction note directly under the thresholds list in `docs/REMEASUREMENT.md`, dated when Gilang approves it:

```markdown
Correction (added [date]): the code that assigned the verdicts (`code/remeasure_singles.py`) tests `snr_fixed >= 5`, the fixed-epoch depth divided by the red-noise sigma, where the rule above says red-noise SNR. The grid-search `snr_red` (deepest dip on the centre/duration grid over the same sigma) was recorded for every target but not used in the verdict test, because a deep dip off the claimed epoch must not confirm an event at that epoch. Under the rule as written, one verdict changes: TIC 266851670 (`snr_red` 19.5, `snr_fixed` 3.5) would read CONFIRMED instead of INCONCLUSIVE, and the tally would be 14/2/2 instead of 13/2/3. The published tally follows the code. Both SNRs are in `data/remeasure_singles_progress.csv` so either rule can be re-applied row by row.
```

And fix the docstring in `code/remeasure_singles.py` to match the code it documents:

```python
  CONFIRMED  depth_fit >= 0.5x claimed AND snr_fixed >= 5
             AND depth_fixed >= 0.5x claimed
             (snr_fixed = fixed-epoch depth / red-noise sigma;
             snr_red, the grid-best depth over the same sigma, is
             recorded but not tested - see docs/REMEASUREMENT.md
             correction note)
```

Do not edit the thresholds list itself. Rewriting a pre-registered rule after the run would hide the discrepancy this fix exists to disclose.

## Impact

Before: a reviewer diffing the doc against the code finds the verdict test uses a different SNR than the pre-registration states, with no explanation, and cannot tell whether any verdict depended on it. After: the doc keeps the original rule, states what the code did and why, names the one row that flips under a literal reading, and points at the CSV columns needed to check.
