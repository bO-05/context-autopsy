# Sample corpus: expected findings

`examples/sample-corpus/` is a synthetic 14-file survey folder with
three planted cross-file contradictions. It sits outside the corpus
folder on purpose, so the model never reads the answers.

1. Status conflict, station K-7. `README.md` says K-7 was
   decommissioned in February 2026 and excluded from every result.
   `data/stations.csv` lists K-7 as active and included, and
   `logs/2026-03-18-analysis.md` says its picks are in the catalogue.
2. Threshold and count drift. `docs/methods.md` sets the acceptance
   threshold at SNR 8.0. `code/detect.py` sets `SNR_THRESHOLD = 5.0`.
   The README and release notes claim 1,240 March events.
   `data/events_summary.csv` totals 1,024.
3. Promised follow-up missing. `logs/2026-03-02-field-log.md` promises
   sensor B recalibration before the April release.
   `docs/release-notes.md` says calibration constants are unchanged
   since January 2026, and `data/calibration.csv` still shows
   2026-01-12 for sensor B.

Run it live with a key:

    export SUBQ_API_KEY=...   # your own key, in your shell only
    python3 context_autopsy.py examples/sample-corpus

Run it offline with no key. The mock file holds the three planted
findings plus one fabricated finding, so the verifier rejection shows:

    python3 context_autopsy.py examples/sample-corpus \
        --mock examples/sample_mock_findings.json

Expected offline result: 3 verified, 1 rejected.
