# Fix 01: strongest-five table in the evidence README

Status: draft, needs Gilang approval. Target file (local copy): `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/README.md`, lines 26-34. Public copy verified live 2026-12-11 at https://github.com/bO-05/project-vultur-remeasurement/blob/main/README.md with the same table.

## Evidence

- `README.md:26` "Strongest five *uncatalogued*:" and rows at lines 30-34.
- TIC 357911163: `data/catalog_layers_crossmatch.csv:48` ends "SIMBAD target EB*"; `data/gaia_dr4_crossmatch.csv:48` has `nss_two_body_orbit=YES`, `vari_best_class=ECL`, score 0.9755071.
- TIC 320913313: `data/catalog_layers_crossmatch.csv:35` "VSX target EA P=2.7342562; SIMBAD target SB*"; `docs/GAIA_DR4.md:81` calls it "(already killed)".
- TIC 394340319: `data/catalog_layers_crossmatch.csv` line 58 ends "CTOI 394340319.01; SIMBAD target SB*"; `data/gaia_dr4_crossmatch.csv` line 58 has `nss_two_body_orbit=YES`; `docs/GAIA_DR4.md:78` "TIC 394340319 (reserve): flagged. NSS two-body orbit, P = 461.5 d".
- TIC 256162644: `data/catalog_layers_crossmatch.csv:16` "VSX target ED P=2.706122; SIMBAD target SB*"; `data/gaia_dr4_crossmatch.csv:16` `YES,ECL,0.99704117`.
- TIC 305839017: `data/catalog_layers_crossmatch.csv:29` "VSX target EA P=3.0088; VSX neighbour x1; SIMBAD target EB*"; Gaia row has ECL 0.92634857 and NSS YES.
- Measured periods for comparison: `data/centroid_clean_candidates.csv` rows give 2.39054, 2.73495, 3.03678, 2.70601, 3.00956 d. The VSX periods for 320913313, 256162644, and 305839017 match the measured periods to within 0.03%.

All five rows carry a binary flag in the project's own layers. The register verified the 357911163 row; the 305839017, 256162644, and 320913313 rows sit in its `rejected` list only because the verifier looked for the numeric check at a wrong path, and the 394340319 row was found while re-reading the table for this fix.

## Before (README.md lines 26-34, exact)

```markdown
The full table — TIC, coordinates, period, depth, SNR, implied radius, centroid offset, and catalog status — is in `data/centroid_clean_candidates.csv`. Strongest five *uncatalogued*:

| TIC | Period (d) | Depth (ppm) | SNR | Implied Rp (Rjup) |
|---|---:|---:|---:|---:|
| 357911163 | 2.39 | 12,448 | 118.3 | 1.32 |
| 320913313 | 2.73 | 3,498 | 112.8 | 1.58 |
| 394340319 | 3.04 | 6,746 | 111.8 | 1.53 |
| 256162644 | 2.71 | 14,947 | 106.7 | 1.49 |
| 305839017 | 3.01 | 13,504 | 90.2 | 1.39 |
```

## After (draft)

```markdown
The full table — TIC, coordinates, period, depth, SNR, implied radius, centroid offset, and catalog status — is in `data/centroid_clean_candidates.csv`. The five highest-SNR signals with no NASA Exoplanet Archive or TOI entry on 1 Dec 2026 were these. Later catalogue layers flag every one of them as a probable binary, so none of the five is a current planet candidate:

| TIC | Period (d) | Depth (ppm) | SNR | Implied Rp (Rjup) | Later flag |
|---|---:|---:|---:|---:|---|
| 357911163 | 2.39 | 12,448 | 118.3 | 1.32 | SIMBAD EB*; Gaia DR4 ECL (0.976) + NSS orbit |
| 320913313 | 2.73 | 3,498 | 112.8 | 1.58 | VSX EA at 2.7342562 d; SIMBAD SB* |
| 394340319 | 3.04 | 6,746 | 111.8 | 1.53 | CTOI 394340319.01; SIMBAD SB*; Gaia DR4 NSS orbit (461.5 d) |
| 256162644 | 2.71 | 14,947 | 106.7 | 1.49 | VSX ED at 2.706122 d; SIMBAD SB*; Gaia DR4 ECL (0.997) + NSS orbit |
| 305839017 | 3.01 | 13,504 | 90.2 | 1.39 | VSX EA at 3.0088 d; SIMBAD EB*; Gaia DR4 ECL (0.926) + NSS orbit |

Flag sources: `data/catalog_layers_crossmatch.csv`, `data/gaia_dr4_crossmatch.csv`, `docs/GAIA_DR4.md`. The survivors with no flag in any layer applied so far are listed in the Skydex entry and its attached ledger, with their own exceptions disclosed there.
```

## Impact

Before: a reader takes the five rows as the project's best uncatalogued planet candidates and may cite or follow up TIC 357911163 as the top survivor. After: the same numbers stay on the page as a record of the 1 Dec 2026 archive check, each row carries its binary flag, and the reader is pointed to the flagged/unflagged ledger instead. No measurement changes; the claim about what the rows are changes.
