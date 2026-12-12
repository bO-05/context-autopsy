# Fix 06: stale shard counts (finding V7)

Status: draft, needs Gilang approval for the remaining line. Most of this finding was already fixed after the audit.

## Evidence, re-read 2026-12-11

- Evidence README line 9: "As of 10 Dec 2026: **1,879,371 processed, 751,095 raw flags, 200 of 200 shards complete — the scan is done**"
- Skydex entry line 61 now reads: "1,879,371 bright TESS stars (Tmag <= 13.0), scan complete 2026-12-10 (200 of 200 shards, 751,095 raw flags)". Line 112 and line 159 also carry the final totals and state that final-3-shard flags (10,912) are being vetted and are not yet in the ledger. The register's 98.58% / 740,775-flag Skydex text is gone.
- Still stale: `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/docs/PIPELINE_GAPS.md:74`: "1. **Scan-completion update (owed by the entry's own \"Left out\" section):** when shards 197–199 finish, vet their flags through the full funnel + every catalogue layer, then update the entry via PR from the bO-05/skydex fork: dated Corrections line with final scan totals, refreshed catalog.csv ledger, any new survivors added to the batch, any batch member killed by new data marked in place (never delete the finding; status → withdrawn only if the whole batch dies)."

The scan finished on 2026-12-10 and the entry already carries the final totals. The open obligation is vetting the 10,912 final-shard flags, not waiting for shards to finish.

## Before (PIPELINE_GAPS.md line 74, exact)

```markdown
1. **Scan-completion update (owed by the entry's own "Left out" section):** when shards 197–199 finish, vet their flags through the full funnel + every catalogue layer, then update the entry via PR from the bO-05/skydex fork: dated Corrections line with final scan totals, refreshed catalog.csv ledger, any new survivors added to the batch, any batch member killed by new data marked in place (never delete the finding; status → withdrawn only if the whole batch dies).
```

## After (draft)

```markdown
1. **Final-shard vetting (owed by the entry's own "Left out" section):** the scan finished on 2026-12-10 (200 of 200 shards, 1,879,371 stars, 751,095 raw flags) and the Skydex entry already carries those totals. Still owed: vet the 10,912 flags from the final 3 shards through the full funnel + every catalogue layer, then update the entry via PR from the bO-05/skydex fork: dated Corrections line, refreshed catalog.csv ledger, any new survivors added to the batch, any batch member killed by new data marked in place (never delete the finding; status → withdrawn only if the whole batch dies).
```

## Impact

Before: a reader of the gap register thinks three shards are still running and the Skydex totals are provisional, while the README and the entry say the scan is done. After: all three documents agree on the scan state, and the register names the actual open work with its flag count.
