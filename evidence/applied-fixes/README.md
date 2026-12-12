# Applied fixes: draft index

Source register: `~/workspace/context-autopsy/out/final_verified.json` (9 verified findings; 363 files, 2,744,164-token Savant request). Every quoted before-text below was re-read at the cited source line on 2026-12-11. Two register entries had already moved since the audit; those fixes say so and draft only what is still wrong.

Nothing here is applied. Each fix is a draft for Gilang to approve. No other repo was edited and nothing was published.

Public repo checked live on 2026-12-11: https://github.com/bO-05/project-vultur-remeasurement (root listing shows `README.md`, `code/`, `data/`, `docs/`, `centroid_singles_tally.md`; the README still carries the strongest-five table unchanged). Local evidence-pack paths below mirror that repo layout. Skydex paths are the local entry copy at `~/workspace/skydex/findings/vultur-tess-candidates.md`; no Skydex URL is asserted beyond the `skydex.org/vultur-tess-candidates` string already written in the local files.

| # | Finding | Fix draft | Status |
|---|---|---|---|
| V1 | TIC 357911163 heads the strongest-five table; SIMBAD EB*, Gaia DR4 ECL 0.976 + NSS orbit | `01-strongest-five-table.md` (covers all five rows; see note) | Draft, needs Gilang approval |
| V2 | Skydex: no batch member has an EB identity in Gaia DR4; TIC 456609929 is ECL 0.952, RUWE 8.18 | `02-skydex-gaia-sentence.md` | Draft, needs Gilang approval |
| V3 | Pre-registered CONFIRMED rule says red-noise SNR >= 5; code tests `snr_fixed >= 5` | `03-snr-rule-vs-code.md` | Draft, needs Gilang approval |
| V4 | Skydex: no batch member has an SB identity in Gaia DR4; 7 members have `gaia_dr4_nss_orbit = YES` in the attached ledger | `02-skydex-gaia-sentence.md` (same sentence as V2) | Draft, needs Gilang approval |
| V5 | Singles vetting docstring says 732 periodic flags; the singles shortlist was 3,048 | `04-singles-docstring.md` | Draft, internal code only |
| V6 | Checkpoint 309 says no checkpoint-308 log exists; the file is in the same directory | No public fix. Internal log only; optional one-line erratum in `05-checkpoint-308-note.md` | No public action |
| V7 | README scan-complete totals vs Skydex 98.58% and the gap register's shards 197-199 | `06-stale-shard-counts.md`. Skydex half already fixed on 2026-12-11; gap-register line remains | Draft, needs Gilang approval |
| V8 | BLS code caps period at `min(baseline/2, 20 d)`; methods docs say 0.6 d to baseline/2 | `07-bls-period-cap.md` | Draft, needs Gilang approval |
| V9 | Centroid results were to be pushed to the public README; TIC 469212332 second dip is OFFSET | `08-centroid-readme.md`. Already applied in the evidence pack; stale copy is `vultur/public-evidence/README.md` | Draft, check before applying |

Note on V1 scope: the register lists three more strongest-five rows (TIC 305839017, 256162644, 320913313) under `rejected`, rejected only because the verifier's numeric-check path was wrong (`data/catalog_layer_vsx.csv`); the curation note says their citations are valid. Re-reading the source lines on 2026-12-11 confirms all three, and the fifth row (TIC 394340319) also carries SIMBAD SB*, a CTOI, and an NSS orbit. Fix 01 therefore covers the whole table. Leaving four flagged rows in place while fixing one would keep the same false impression.

Impact, in one line each:

- 01: a reader now sees five high-SNR signals presented as the best uncatalogued survivors. After the fix the same table shows each row's binary flag, so nobody cites them as clean candidates.
- 02: a reviewer now reads that none of the 24 has a Gaia DR4 binary identity, then finds ECL and NSS entries in the attached ledger. After the fix the entry discloses those entries itself and the clean counts drop to match the ledger.
- 03: a reviewer checking the pre-registration against the code finds a different SNR in the verdict test. After the fix the doc states which SNR the code used and that one verdict flips under the written rule read literally: TIC 266851670 is INCONCLUSIVE under the code and would be CONFIRMED under the doc rule, moving the tally from 13/2/3 to 14/2/2.
- 04: a reader of the script overstates or understates the singles funnel by 4x. After the fix the docstring matches the 3,048-row shortlist.
- 05: no reader outside the project sees checkpoint logs. No public claim changes either way.
- 06: a reader comparing the README, the Skydex entry, and the gap register gets three scan states. After the fix all three say the scan finished on 2026-12-10 and final-shard vetting is the open item.
- 07: a reviewer reproducing the search would scan periods past 20 d on long baselines and get different flags. After the fix the methods text matches the code cap.
- 08: a reader of the stale README copy still sees centroid vetting as a future step and TIC 469212332 as a two-dip example. After the fix that copy carries the 0 clean / 10 inconclusive / 3 offset result. The current public README already says this, so check which copy is live before applying anything.
