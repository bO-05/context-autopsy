# Fix 02: Skydex Gaia DR4 sentence vs its own ledger (findings V2 + V4)

Status: draft, needs Gilang approval. Target file (local copy): `~/workspace/skydex/findings/vultur-tess-candidates.md`. The register cited line 105 for the sentence; the entry was edited on 2026-12-11 and the sentence now sits at line 107 with slightly different words and the same false content. Before-text below is the current line 107, re-read 2026-12-11.

## Evidence

- `vultur-tess-candidates.md:107` (current): "none carries an EB/SB/variable identity in VSX, SIMBAD, ASAS-SN, the Kostov lists, or Gaia DR4."
- TIC 456609929 is batch member at line 56. `~/workspace/goals/project-vultur-exoplanet-hunt/files/evidence-pack/data/gaia_dr4_crossmatch.csv:76`: RUWE 8.180924, `vari_best_class=ECL`, score 0.9522398. The entry itself discloses RUWE 8.18 at line 150 and the IJspeert flag in Corrections, but not the Gaia ECL class.
- Attached ledger `~/workspace/skydex/findings/code/vultur-tess-candidates/catalog.csv` (header line 1: `gaia_dr4_ruwe,gaia_dr4_vari_class,gaia_dr4_nss_orbit`): `gaia_dr4_nss_orbit = YES` for 7 batch members: 142148228 (line 7), 282090844, 291436895, 307717272, 329538966, 341731802, 447447071.
- Same ledger: `gaia_dr4_vari_class = LPV` for TIC 438342844, which line 150 lists inside the 12-object cleanest core.
- `docs/GAIA_DR4.md:72-76` in the evidence pack: "An NSS orbit does not by itself kill a transit candidate — the NSS period must be compared against the TESS period... but any survivor on this list needs that comparison in vetting round 3." So the fix discloses NSS orbits as flags needing a period comparison. It does not call them confirmed spectroscopic binaries.

Counts that follow from the ledger, if NSS and variability class count as flags (the entry's own known_check lists Gaia DR4 NSS/variability as a checked source at line 103):

- 14 remain after the 2026-12-11 IJspeert kills/flags (line 169). Of those 14, five have an NSS orbit (282090844, 291436895, 329538966, 341731802, 447447071) and one is LPV (438342844). That leaves 8 with no Gaia NSS or variability flag: 89408968, 208411530, 230981701, 235013992, 262708210, 314001570, 327669298, 359278618. TIC 235013992 still carries RUWE 3.98 and TIC 314001570 the neighbour-contamination note.
- The 12-object cleanest core at line 150 contains four NSS members (282090844, 291436895, 341731802, 447447071) and the LPV member (438342844). Removing those five leaves 7: 208411530, 230981701, 235013992, 262708210, 314001570, 327669298, 359278618.

## Before (line 107, exact, result field)

```yaml
  result: "None of the 24 appears in the NASA Exoplanet Archive or the TOI/CTOI lists, and none carries an EB/SB/variable identity in VSX, SIMBAD, ASAS-SN, the Kostov lists, or Gaia DR4. The IJspeert et al. EB-candidate catalog (a layer we had not applied) does list 8 of the 24, and independent follow-up killed 3 members outright; see Corrections 2026-12-11. Per-object exceptions are disclosed in Measured: 8 of the 24 have a SPOC TCE entry, 1 is an ephemeris-match suspect, and 3 have Gaia DR4 RUWE > 1.4."
```

## After (draft)

```yaml
  result: "None of the 24 appears in the NASA Exoplanet Archive or the TOI/CTOI lists, and none carries an EB/SB/variable identity in VSX, SIMBAD, ASAS-SN, or the Kostov lists. Gaia DR4 does flag batch members, and the attached ledger records it per object: TIC 456609929 has variability class ECL (0.952) and RUWE 8.18; seven members have an NSS two-body orbit (TIC 142148228, 282090844, 291436895, 307717272, 329538966, 341731802, 447447071); TIC 438342844 has variability class LPV. An NSS orbit alone does not kill a candidate; each NSS period still has to be compared with the TESS period. The IJspeert et al. EB-candidate catalog (a layer we had not applied) lists 8 of the 24, and independent follow-up killed 3 members outright; see Corrections 2026-12-11. Per-object exceptions are disclosed in Measured: 8 of the 24 have a SPOC TCE entry, 1 is an ephemeris-match suspect, and 3 have Gaia DR4 RUWE > 1.4."
```

## Matching edits the same correction forces

These lines repeat the counts the sentence supports. Changing line 107 alone would leave the entry contradicting itself.

1. Line 4-5, `short_description` and `claim`: "14 still unflagged" / "14 remain unflagged by every layer including the IJspeert et al. EB-candidate catalog."
   Draft replacement for the claim tail: "Independent follow-up (Sneiderman, 2026-12-09) then flagged or killed 10 of the 24. Of the remaining 14, five have a Gaia DR4 NSS two-body orbit and one a Gaia DR4 LPV variability class in the attached ledger, leaving 8 with no flag in any layer applied so far. They are planet candidates, not confirmed planets."
2. Line 65: "24 survivors unflagged through 2026-12-08; independent follow-up flagged/killed 10, leaving 14 unflagged (see Corrections)"
   Draft: "24 survivors unflagged through 2026-12-08 on the layers then applied; follow-up flagged/killed 10, and the Gaia DR4 ledger flags 6 of the remaining 14 (5 NSS orbits, 1 LPV), leaving 8 unflagged (see Corrections)"
3. Line 66: "12 of the 24: no catalogue flag incl. IJspeert, no SPOC TCE, clean ephemeris (was 15 before follow-up)"
   Draft: "7 of the 24: no catalogue flag incl. IJspeert and Gaia DR4 NSS/variability, no SPOC TCE, clean ephemeris (was 12 before the Gaia ledger flags were counted)"
4. Line 116: "The 24 in this batch are the survivors no catalogue layer flagged through 2026-12-08."
   Draft: "The 24 in this batch are the survivors no catalogue layer flagged through 2026-12-08, with the Gaia DR4 NSS and variability entries in the attached ledger disclosed in Measured; those entries were recorded in the ledger but not counted as flags in the original batch selection."
5. Line 150 cleanest-core sentence: replace the 12-object list with the 7-object list above and add: "Five members of the earlier 12-object core carry Gaia DR4 ledger flags that were not counted when the core was named: NSS two-body orbits for TIC 282090844, 291436895, 341731802, and 447447071, and variability class LPV for TIC 438342844."
6. Line 169 Corrections net line: "Net: 14 of the 24 remain unflagged by every layer now applied, and the cleanest core is 12."
   Draft: "Net: 14 of the 24 remain after the IJspeert layer; counting the Gaia DR4 NSS and variability flags already in the attached ledger, 8 remain unflagged by every layer now applied, and the cleanest core is 7."
7. Add a dated Corrections entry recording this fix itself, with the date Gilang approves it. Do not backdate it into the 2026-12-11 entry.

## Impact

Before: a reviewer reads "none carries an EB/SB/variable identity in ... Gaia DR4", opens the attached ledger, and finds an ECL class, seven NSS orbits, and an LPV class. The entry looks careless at best. After: the entry states those flags itself, the unflagged count goes 14 to 8, and the cleanest core goes 12 to 7, with the NSS caveat stated in the same breath so nobody over-reads an NSS orbit as a kill.
