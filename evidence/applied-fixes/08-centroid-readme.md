# Fix 08: centroid README update (finding V9)

Status: draft, check before applying. The public README already carries this result. The stale text survives in one local copy.

## Evidence, re-read 2026-12-11

- `~/workspace/vultur/public-evidence/README-centroid-update-DRAFT.md:3-6` (29 Nov 2026): proposed addition "to be pushed together with `centroid_singles_tally.md`, so the repo supports the v17 contest entry's new numbers instead of contradicting them", naming https://github.com/bO-05/project-vultur-remeasurement.
- `~/workspace/vultur/public-evidence/README.md:59`: "Next step for all 13: centroid vetting (is each dip on-target, or is a neighbouring star faking it?)." The same copy shows the TIC 469212332 two-dips plot as an example with no offset warning.
- `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/data/centroid_singles_tally.md:22`: "| 469212332 | OFFSET | 0.71 px (15 arcsec) | 7.5σ | Second dip is on a neighbouring source |" and line 18: "Result: 0 CLEAN · 10 INCONCLUSIVE · 3 OFFSET".
- Already applied in the evidence pack: `docs/REMEASUREMENT.md` lines 47-56 carry the centroid section with the same 0/10/3 result and name TIC 469212332's second dip as belonging to the star next door. The evidence README lines 44-48 say "none of the 13 second events cleanly on-target — 10 inconclusive, 3 on neighbouring stars, including the favourite candidate below, whose \"second transit\" belongs to the star next door", with the plot captioned "TIC 469212332 — two dips, the second one not on this star". Live check 2026-12-11: the public repo root lists `centroid_singles_tally.md` and its README shows the same centroid wording. So the push the draft asked for has happened in the current public repo.

## What is left to fix

Only the stale local copy at `~/workspace/vultur/public-evidence/README.md`, if anything still publishes or copies from it. If nothing does, archive it or delete it so it stops reading as the public README. Do not push anything to GitHub for this finding without checking the live README first; on 2026-12-11 it was already correct.

## Before (vultur/public-evidence/README.md, lines 57-62, exact)

```markdown
Next step for all 13: centroid vetting (is each dip on-target, or is a
neighbouring star faking it?). After that, survivors would be reported via
ExoFOP. Zero of the 13 are claimed as planets.
```

## After (draft, for the stale copy only)

```markdown
Centroid vetting of the 13 (28 November 2026, full tally in
`centroid_singles_tally.md`): 0 CLEAN, 10 INCONCLUSIVE, 3 OFFSET. The
three offsets are dead as two-transit candidates; their second dip is on
a neighbouring star, not the target: TIC 469212332 (0.71 px, 7.5 sigma),
TIC 464300749 (0.61 px, 4.1 sigma), TIC 120281155 (0.50 px, 69.4 sigma).
There is no on-target two-transit survivor in this set. The two-dips plot
above is kept as the re-measurement record; TIC 469212332's second dip
belongs to the star next door. Zero of the 13 are claimed as planets.
```

## Impact

Before: a reader of the stale copy sees centroid vetting as future work and TIC 469212332 as a live two-dip example. After: that copy matches the tally and the current public README. Readers of the live repo see no change, because the correction is already there.
