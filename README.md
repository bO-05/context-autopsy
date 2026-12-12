# Context Autopsy

Context Autopsy packs one or more whole project folders or repositories
into one SubQ Savant request and asks the model to find contradictions
between files (or across repository boundaries). Every finding must cite
two different files by path, line number, and verbatim quote. A
deterministic verifier then re-checks each citation against the files on
disk. Findings that fail stay in the report, marked rejected, with the
reason.

The flagship run audited Project VULTUR, a solo scan of NASA's public
TESS archive: 1,879,371 stars, 751,095 raw transit-like flags, 200 of
200 shards, and 79 survivors cross-matched against the NASA Exoplanet
Archive, TOI, SPOC TCEs, SIMBAD, VSX, Kostov, ASAS-SN, Gaia DR4, and
ephemeris layers. The candidates are candidates. The audit checks
whether the project's records agree with each other.

**Live interactive demo:** https://bo-05.github.io/context-autopsy/ (GitHub
Pages, served from [`docs/index.html`](docs/index.html), identical to
`demo/index.html` and works offline) ·
offline flagship replay: `python3 context_autopsy.py --replay`

**Strongest verified evidence at a glance (judge 30-second summary):**

- **Public cross-repo stack (`pallets/flask` + `pallets/werkzeug`, zero
  truncation, SARIF 2.1.0):** packed both pinned repos whole in one request
  (**453 files, 0 truncated, 875,387 prompt tokens/pass**). Automated
  `--passes 2 --sarif` hit **99.99% pass-2 prompt caching** (875,264 cached,
  $0.0217 marginal, **$0.1193 total**), emitted 7 SARIF 2.1.0 results, and
  returned **7 verified / 0 rejected (7/7 real)** including a cross-repo
  breaking import (`ImmutableOrderedMultiDict` recommended in Flask docs,
  removed in Werkzeug 3.2; `evidence/flask_werkzeug_public.json`).
- **Public OSS repo + controlled retrieval ablation (`celery/celery` @
  `72e1579`):** 646 files, 1,759,854 prompt tokens/pass. Automated
  `--passes 2` hit **99.99% pass-2 caching** (1,759,744 cached, $0.0225
  marginal, **$0.2164 total**) and accumulated to **10 verified (9 real,
  1 false context-misread), 2 rejected** (`evidence/celery_passes2_public.json`).
  Against **128K BM25 retrieval** on the exact same commit (`--passes 2`,
  generic queries, 52/646 files, 4.50% chars, $0.0264): BM25 caught 5 real
  doc/policy conflicts but retrieved both sides of only **1/9** full-context
  real findings and missed **4/4 code-vs-docs implementation bugs**
  (`evidence/celery_bm25_ablation.json`).
- **Non-leaky planted benchmark v2 (1.38M full context vs 128K BM25):**
  369 files (40 planted host files, 329 natural distractors), alias pairs
  sharing no unique token on half. Full context recalled **8/20 and 12/20**
  across two runs (**13/20 union**; alias pairs 2/10 and 6/10) while 128K
  BM25 recalled **2/20 and 2/20** (**0/10 alias pairs** both runs;
  `evidence/benchmark_v2.json`).
- **Flagship VULTUR research corpus (92% of 4M window + 9/9 union):**
  final pack held 366 files and **3,686,068 prompt tokens** (5 verified,
  1 rejected; `evidence/big_usage.json`). Earlier passes union to **9/9**
  curated contradictions on the frozen Dec 10 snapshot
  (`evidence/frozen_rescore_public.json`), while the curated register
  (9 verified, 4 rejected) re-verifies offline via `--replay` with 0 mismatches.
- **Ordinary product folder (79 files, 258,473 prompt tokens):** returned
  4 verified findings; hand-checking found 2 real (including a privacy page
  naming retired regional payment services) and 2 disclosed/intentional
  (`evidence/second_corpus_public.json`).

## Quickstart: audit your folder

Python 3, standard library only. No install step.

```bash
export SUBQ_API_KEY=...   # your own key, in your shell only
python3 context_autopsy.py /path/to/your/folder --passes 2 --sarif
python3 context_autopsy.py /path/to/repoA /path/to/repoB --passes 2 --sarif
python3 context_autopsy.py /path/to/your/folder --baseline baseline/verified.json --sarif --max-cost 0.50
```

That one command packs one or more folders/repositories (interleaving tiers
fairly across roots with `<repo>/<path>` citation anchors in multi-root
mode), optionally checks `--max-cost` before calling the API, sends one or
more cached streaming requests to Savant, verifies every finding against
disk, and writes `context-autopsy-out/` with `manifest.json`,
`findings.json` (or `pass_N_findings.json` and `passes_summary.json` when
`--passes > 1`), `verified.json`, `api_usage.json`, `diff.json` (with
`--baseline`), `sarif.json` (with `--sarif`), and `report.md`.
The packed corpus text is written only when you pass `--keep-corpus`,
because it contains your files.

Useful flags:

- Multiple positional roots (`repoA repoB ...`) pack multiple repositories
  or folders into a single Savant prompt with `<label>/<path>:line` anchors
  and verify cross-repo citations against each root directory.
- `--sarif [FILE]` emits a SARIF 2.1.0 report (`<out>/sarif.json` by
  default) mapping each verified contradiction's primary citation to
  `locations[0]` and contradicting files to `relatedLocations` for GitHub
  Code Scanning. When combined with `--baseline`, emits only newly
  introduced findings.
- `--max-cost USD` enforces a fail-closed preflight ceiling on worst-case
  uncached input cost (`passes * est_tokens * $0.10 / 1M`), aborting with
  exit code `2` before any API call if exceeded.
- `--passes N` runs N Savant passes over the exact same packed prompt
  (so prompt caching applies at $0.01/M cached input), retries empty
  streams up to `--max-retries` times (default 2), and writes one
  deduplicated union report recording `found_in_passes` per finding plus
  per-pass and total token/cost totals. A single pass samples a slice of
  contradictions (3/9–4/9 on VULTUR, 5–7 verified on Celery); passes
  accumulate (9/9 across four VULTUR passes on the frozen snapshot; 7 to
  10 verified across two Celery passes).
- `--max-retries R` bounds automatic retries per pass on empty streams
  with no usage/finish reason (default 2, i.e. 3 attempts max). Failed
  attempts stay recorded in `passes_summary.json`; if some passes still
  fail, the union proceeds from completed passes and reports the count.
- `--feed-rejections` (with `--passes > 1`) appends prior passes' rejected
  findings after the corpus text on subsequent passes (preserving the
  system + corpus prefix), matching the recorded second-pass method.
- `--baseline FILE` runs CI diff-audit / regression mode against a saved
  `verified.json` register, writing `diff.json` with `new`, `resolved`,
  and `unchanged` verified contradictions.
- `--fail-on low|medium|high` sets the minimum severity of new
  contradictions that causes `--baseline` mode to exit non-zero (default
  `low`, i.e. fail on any new verified contradiction).
- `--pack-only` packs and writes the manifest. Nothing is sent. Read
  the manifest before you send a folder anywhere.
- `--budget N` sets the estimated-token budget. The default is
  3,400,000, which leaves headroom under Savant's 4M-token window for
  the system prompt and the reply.
- `--mock FILE` verifies a saved findings file offline. No key needed.
- `--replay` re-verifies the 13-finding flagship register offline
  from bundled citation excerpts in `evidence/replay-corpus/`.
  No key, no folder argument. Exit code 0 means replay matches
  the register: 9 verified, 4 rejected.
- `--reasoning low|high|max` sets reasoning effort. Low is the
  default, for reasons recorded under Failure modes below.
- `--preset vultur` replays the flagship tier selection and prompt.
  The default preset packs any folder: docs first, then code, then
  data, then logs.

### Exit codes and CI pull-request gate

Exit codes are distinct so CI can separate new contradictions from tool failures:

- `0`: audit completed cleanly (and in `--baseline` mode, 0 new verified
  contradictions at or above `--fail-on`).
- `1`: `--baseline` mode found one or more new verified contradictions
  at or above `--fail-on`.
- `2`: operational error (pack/secret-scan failure, missing `SUBQ_API_KEY`,
  missing/invalid baseline JSON, or all passes failed after retries).

Finding identity in `--baseline` mode (`same_finding_for_baseline` in
`context_autopsy.py`): matches primarily on >=2 shared normalized
`(path, line)` anchors or >=1 shared anchor with matching canonical
`entity_id`/`tic_id`, and falls back when lines shift to >=2 shared files
with >=2 matching normalized quotes or matching entity + contradiction type.
Failure mode: if a commit both shifts line numbers and rewrites the cited
line text on an entity-less finding whose claim wording also changes, the
old entry reports as `resolved` and the shifted entry as `new`.

Example GitHub Actions workflow for pull requests (example only, not enabled
in this repo; ~$0.19 single pass or ~$0.22 cached `--passes 2` at list price
on a ~1.76M-token repository like Celery):

```yaml
name: Context Autopsy PR Gate
on:
  pull_request:
    branches: [main]
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Run diff-audit against baseline register
        env:
          SUBQ_API_KEY: ${{ secrets.SUBQ_API_KEY }}
        run: |
          python3 context_autopsy.py . \
            --passes 2 \
            --baseline .context-autopsy/baseline_verified.json \
            --fail-on medium \
            --sarif \
            --max-cost 0.50 \
            --out context-autopsy-out
      - name: Upload SARIF to GitHub Code Scanning
        if: always() && hashFiles('context-autopsy-out/sarif.json') != ''
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: context-autopsy-out/sarif.json
```

The packer skips binary files, `.git`, virtualenvs, and dependency
folders. A filename denylist covers `.env` files, keys, and credential
files. A content scan for secret patterns aborts the pack before
anything is sent. The manifest lists every file included, truncated,
deduped, or excluded, with a reason for each exclusion.

## Try the sample corpus

`examples/sample-corpus/` holds a synthetic 14-file survey folder with
three planted contradictions. `examples/EXPECTED.md` lists them. The
answers sit outside the corpus folder, so the model never reads them.

Offline, no key. The mock file holds the three planted findings plus
one fabricated finding, so the rejection path shows:

```bash
python3 context_autopsy.py examples/sample-corpus \
    --mock examples/sample_mock_findings.json
# packed 14 files; findings: 3 verified, 1 rejected
```

Live, with a key:

```bash
python3 context_autopsy.py examples/sample-corpus
```

The live sample run on 2026-12-10 used 2,664 prompt tokens and 4,026
completion tokens. It returned 4 verified findings and 0 rejected. The
model split one planted contradiction into two findings, a threshold
conflict and a count conflict, and both held up.

## How Savant is used

- One request per run. No retrieval, no chunking, no index at
  query time. Selection happens before the request and is
  deterministic: `packer.py` applies tiered file selection,
  per-tier and total token caps, truncation, dedupe, and
  exclusions (denylist, secret scan, over-budget files), and the
  manifest records each decision. `packer.py` renders each file
  with a header carrying its path and a line-number prefix on
  every line, so the model can cite exact lines
  and the verifier can check them.
- `prompt.py` gives Savant (`subq-savant-1.4`, OpenAI-compatible
  `https://api.subq.ai/v1`) a contradiction taxonomy and a JSON
  findings schema. Each finding needs at least two citations from
  different files. A contradiction has two sides, and the two sides
  often sit megabytes apart in the packed corpus. Retrieval over
  chunks returns one side at a time.
- `verifier.py` guarantees that every verified finding cites at least two
  distinct resolved files inside the corpus root, matches each verbatim
  quote at its exact line (minimum 4 characters, at least 3 alphanumeric
  characters, non-stopword), binds any named `entity_id`/`tic_id` across
  two files (or emits a `[entity_single_file]` warning under the documented
  blanket-claim exception when named in the claim), checks typed numeric
  values against both CSV ledgers and pipe-delimited Markdown tables (with
  warn-on-unstructured discipline for prose Markdown), and marks
  `verification_scope="partial"` with a `[truncated_source]` warning when
  any cited file was truncated during packing; it does not guarantee that
  the two cited lines truly contradict each other in surrounding context
  (see the `docs/faq.rst:552` context misread in Celery `--passes 2` below).
- `savant_client.py` streams the response and defaults to reasoning
  effort low. The key comes from the `SUBQ_API_KEY` environment
  variable only. It is never written to a file or a log.

## Results: the VULTUR runs, 2026-12-10

| Run | Files | Prompt tokens | Completion | Verifier result |
| --- | ---: | ---: | ---: | --- |
| Probe | 84 | 798,192 | 82,460 | 9 verified, 0 rejected |
| Full corpus | 363 | 2,744,164 | 28,085 | 3 verified, 3 rejected |
| Second pass, rejections fed back | 363 | 2,744,651 | 78,540 | 4 verified, 0 rejected |
| Sample corpus, live | 14 | 2,664 | 4,026 | 4 verified, 0 rejected |
| Final corpus, larger pack | 366 | 3,686,068 | 19,842 | 5 verified, 1 rejected |

After a manual check of every citation, the final register holds 9
verified findings and 4 rejected. The pattern in the verified set:
public claims lagged the project's own catalogue layers. The README's
top uncatalogued survivor, TIC 357911163, is SIMBAD EB* with a Gaia
ECL classification and an NSS orbit. A Skydex batch described as
carrying no binary identity in Gaia DR4 contains ECL and NSS-orbit
members in its own ledger. The register also holds a pre-registered
confirmation rule the code does not test, an undocumented 20-day cap
in the period search, and a checkpoint log that denies another
checkpoint log exists.

The final larger pack held 366 files and 3,686,068 prompt tokens,
92 percent of the 4M window. It returned five verified findings,
each checked by hand against the cited lines, including a Skydex
claim of no vetting-layer flag against a batch member with a SPOC
TCE entry, and a pipeline SNR gate default of 9.0 against a scale-up
plan stating 6.0. One finding was rejected on numeric-check form.

Evidence sits in `evidence/`, including the sanitized usage records
behind the table above: `evidence/big_usage.json` (final run),
`evidence/probe_manifest_summary.json` (probe), and
`evidence/sample_live_usage.json` (sample). The findings register,
with filters and side-by-side citations, sits in `docs/index.html`
(identical copy at `demo/index.html`) and works offline.

## Does full context beat retrieval? The ablation

Same corpus, same audit prompt, same verifier, scored against the nine
curated contradictions. Arm A is the recorded full-context run. Arm B
retrieved the top BM25 chunks for eight domain-seeded contradiction queries (they contain catalogue vocabulary; BM25 was given its best chance, which makes its ceiling more informative, not less)
and audited only those. Arm C kept head lines plus keyword lines per file
(an extractive summary), then audited the extract. An LLM map-reduce
summary arm was attempted first. Parallel summary streams stalled,
one 520k-token chunk returned empty, and sequential chunk times
varied from 2 to over 10 minutes. The attempt is documented in the
results file and the extractive arm replaced it. Every request in an arm counts
toward its totals. Arms D64 and D128 answer the contest's own test,
whether this would work on a small-context model: the same corpus
and prompt cut to a 64K-class and a 128K-class prompt by BM25 chunk
ranking (best score across the same eight domain-seeded queries,
greedy fill to
budget, anchors preserved). Retrieval gives the small window its
best chance. D64 saw 61 of 1,420 chunks from 40 of 363 files, 2.7
percent of the corpus characters. D128 saw 144 chunks from 67
files, 5.5 percent. Code: `ablation.py`, `ablation_summary.py`.
Raw results: `evidence/ablation/ablation_results.json`,
`evidence/score_raising_public.json`.

| Arm | Prompt tokens | Recall of 9 | Verified / returned | List cost |
| --- | ---: | ---: | ---: | ---: |
| A. Full context, one request | 2,744,164 | 3/9 | 3/6 | $0.29 |
| A repeat, same prompt | 2,744,164 | 4/9 | 14/16 | $0.05 cached |
| A2. Second pass, rejections fed back | 2,744,651 | 3/9 | 4/4 | $0.31 |
| B. BM25 retrieval, 301 chunks | 719,399 | 2/9 | 6/6 | $0.08 |
| B repeat 1, same prompt | 719,399 | 1/9 | 3/5 | $0.08 |
| B repeat 2, same prompt | 719,399 | 0/9 | 4/7 | $0.01 cached |
| C. Extractive summary | 1,149,826 | 0/9 | 0/3 | $0.13 |
| D64. Small context, BM25 to ~64K | 65,814 | 3/9 | 4/5 | $0.01 |
| D128. Small context, BM25 to ~128K | 131,284 | 2/9 | 4/6 | $0.02 |
| A, current prompt | 2,744,197 | 0/9 | 0/7 | $0.28 |
| A, current prompt, entity rule fixed | 2,744,303 | 0/9 | 5/6 | $0.28 |
| Union of 4 passes (probe, full, second, repeat) | 9,031,171 total | 9/9 | 30/35 | see evidence |

Correction, 2026-12-12: earlier scoring verified citations against
live workspace files. A Dec 11 edit to the Skydex findings file then
disqualified 3 of the 9 ground-truth items in every arm, including a
real BM25 hit on TIC 456609929. The table above is re-scored against
the frozen packed corpus snapshot from Dec 10, reconstructed at
original line numbers (`evidence/frozen_rescore_public.json`). No new
Savant calls. Frozen numbers: full context 3/9, 4/9, 3/9 across
passes; BM25 2/9, 1/9, 0/9; extractive summary 0/9; D64 3/9 and
D128 2/9 from 3 to 6 percent of the corpus; full context on the
current prompt 0/9 twice (first all seven rejected over descriptive
`entity_id` phrases the prompt never forbade, then five verified
findings matching none of the nine). Ranges overlap across every
arm. On this register a small window with retrieval matches a single
full-context pass. What separates the workflow is accumulation: four
passes union to 9/9. One full-context attempt returned an empty
stream and stays recorded as a failure. Arm A's original prompt
predates two schema additions arm B's prompt includes; the
current-prompt rows remove that mismatch and score worse.

Read the table with care. One request recalls a slice of the register,
not all nine, and which slice moves between runs. Four passes (probe on an 84-file subset, then full, second pass,
and repeat on the whole corpus) recall 9/9 between them. That union is the workflow number: passes accumulate, single
requests sample. Retrieval also returned four verified
strongest-five binary flags outside the ground-truth set. Keyword-dense
catalogue flags retrieve well at every budget tested. The
contradictions retrieval and small windows lost share little
vocabulary between their two sides: stale shard counts, a code
threshold against a written rule, a promised README update, a
checkpoint log denying another log. Those pairs need both sides in
one context, and even then a single pass finds them only sometimes.

## Planted-contradiction benchmark

`benchmark.py` generates synthetic corpora with 20 planted cross-file
contradictions at known depths and scores recall with the same
verifier. Ground truth and scores sit in `benchmark/`.

| Corpus | Prompt tokens | Recall | Early | Middle | Late | Verified / returned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Planted, explicit statements | 797,107 | 20/20 | 7/7 | 6/6 | 7/7 | 20/20 |
| Planted, explicit, larger | 2,351,671 | 20/20 | 7/7 | 6/6 | 7/7 | 20/20 |
| Planted hard, indirect statements | 2,977,537 | 19/20 raw, 15/20 verified | not stratified | | | 15/19 |

The hard set states each side indirectly: a run roster against a
disposal certificate, monthly subtotals against a season total, an
action item against release notes. Correction, 2026-12-12: Savant
returned findings covering 19 of 20 planted items. The verifier
rejected four because `numeric_check` parsed Markdown files as CSV
ledgers. An earlier version of this section read the resulting
15/20 as a depth gradient from inference load. That reading was
wrong: four of the five verified misses were verifier-caused
and one planted item was not returned, and the generator seed
put no arithmetic items in the early third, so type and depth
were confounded. No depth claim is made. Explicit statements recall
20/20 at both sizes.

### Benchmark v2: non-leaky planted set, full context against 128K retrieval

The v1 generator leaked: planted statements sat on line 7 of short
`record_*.md` files with unique ID tokens absent from filler, so a
lexical filter could find both sides without a long window.
`benchmark_v2.py` removes the tells. Twenty planted pairs, five
types stratified across early/middle/late depths (7/7/6), planted
sides inserted at random line positions in host files drawn from
the same genre, length, and filename distribution as 329 natural
distractors (40 planted host files + 329 distractors = 369 files). Half the pairs are alias pairs: one side names and
describes the entity, the other refers to it by description only,
with every shared content token appearing in at least three
distractor files. No ID codes anywhere. Corpus: 369 files,
1,380,384 prompt tokens as billed. Same folder-preset prompt,
reasoning low, two runs per arm. Evidence:
`evidence/benchmark_v2.json`, ground truth in
`benchmark/v2-ground-truth.json`.

| Arm | Prompt tokens | Verified recall of 20 | Verified / returned |
| --- | ---: | ---: | ---: |
| Full context, run 1 | 1,380,384 | 8/20 | 8/13 |
| Full context, run 2 | 1,380,384 | 12/20 | 12/18 |
| 128K BM25 retrieval, run 1 | 80,847 | 2/20 | 2/2 |
| 128K BM25 retrieval, run 2 | 80,847 | 2/20 | 2/2 |

Full-context union across both runs: 13/20. BM25 recalled the
same two pairs both times, and retrieval explains the ceiling:
only 2 of 20 pairs had both sides inside the retrieved chunks
(9 one side, 9 neither) under generic per-type queries fixed
before coverage was measured. Alias pairs: full context 2/10
then 6/10, BM25 0/10 both runs. Every finding in every arm
touched a planted line; the full-context losses were citation
errors on the second side (wrong filename or line), not false
positives. Semantic detection ran ahead of citation-verified
recall, 13/20 and 18/20 against 8/20 and 12/20. Run-to-run
variance is real: read full context as 8-12/20, not a point
estimate. List cost for all four runs: $0.18; $0 paid inside
the free window.

## Second corpus: an ordinary product folder

The flagship audit runs on a research corpus. To check the tool on
the kind of folder most people actually have, the same one-request
audit ran on an unlaunched consumer product: 79 files covering
pricing and entitlement docs, a listing pack, a launch checklist,
promo scripts, prototype screens, and the app code behind them.
The pack estimated about 294k tokens. The API reported 258,473
prompt tokens and 18,385 completion tokens, about $0.04 at list
price and $0 paid inside the free window.

Savant returned 4 findings. The verifier kept 4 and rejected 0.
Hand-checking each survivor against its cited lines, twice: 2 were
real disagreements, 2 were disclosed or intentional, 0 were wrong.

- Real, high severity: product docs route checkout through a
  third-party storefront and membership platform, while the packed
  privacy page says payments are processed by two named regional
  payment services (`privacy-page.tsx:25` against
  `architecture.md:91`). The privacy page names those services
  twice. It reads as a leftover upstream page against current
  product docs.
- Real: a biography record conflicts across files. Birth year 1953
  against 1954, death age 58 against 59, cause of death stated two
  ways (`home-page.tsx:874`, `home-page.tsx:911`,
  `biography-data.ts:23`, `biography-data.ts:77`).
- Disclosed: a knowledge index advertises 14 x 13 topic pages while
  the shared content database is empty and detail pages generate 0
  static routes (`knowledge-page.tsx:46`, `db-analysis.ts:7`). The
  file header documents the empty database as an open-source
  placeholder. The index links still lead nowhere in that build.
- Disclosed: a type comment says a 12-item array is sorted by
  branch 0-11, while pattern modules document that it starts at
  branch 2 and must not be indexed positionally (`types.ts:114`,
  `patterns-module.ts:18`). The module header already warns about
  the wrong comment by name. The stale comment remains.

The corpus and prompt files stay unpublished because the product is
unlaunched. Paths above are generic, with no product name or prices.
The anonymized record, with hand-check labels and notes, sits in
`evidence/second_corpus_public.json`.

## Public corpus: celery/celery, citations anyone can open

The flagship and second corpora are private. This run uses a
public repository so every citation can be checked on GitHub:
[celery/celery](https://github.com/celery/celery) at commit
`72e1579`, packed with the folder preset, 646 files,
1,759,854 prompt tokens and 32,829 completion tokens in one
request, $0.19 at list price, $0 paid inside the free window.
Savant returned 7 findings. The verifier kept 6 and rejected 1.
Hand-checking the 6 survivors against their cited lines, twice:
5 real, 1 disclosed or intentional, 0 false. Full record:
`evidence/public_corpus.json`.

- Real, high: Python support for Celery 5.7 is stated three
  ways. [README](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/README.rst#L135) says 3.11+, with 3.10
  needing 5.6 or earlier;
  [whatsnew-5.7](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/history/whatsnew-5.7.rst#L40) says
  3.10-3.14 supported; [setup.py](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/setup.py#L151) declares
  `python_requires=">=3.10"`.
- Real, high: [SECURITY.md](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/SECURITY.md#L7) marks only
  5.4.x as supported, with no 5.5, 5.6, or 5.7 rows, while the
  [README](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/README.rst#L5) identifies the current release
  as 5.7.0.
- Real: the Riak backend was removed in 5.0
  ([whatsnew-5.0](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/history/whatsnew-5.0.rst#L253)) and
  its module no longer exists, yet the
  [README](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/README.rst#L400) still advertises
  `celery[riak]` and
  [celery/app/backends.py](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/celery/app/backends.py#L29)
  still aliases `'riak'` to the missing module.
- Real: the [configuration reference](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/userguide/configuration.rst#L1108)
  says `result_expires` works with the AMQP result backend,
  removed in 5.0 per the
  [changelog](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/history/changelog-5.0.rst#L121).
- Real: the [protocol reference](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/internals/protocol.rst#L48)
  documents the `timelimit` header as `(soft, hard)`. The
  [task guide](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/userguide/tasks.rst#L351) and
  [celery/app/amqp.py](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/celery/app/amqp.py#L425) send
  `(hard, soft)`. A third-party producer following the protocol
  page would swap the limits.
- Disclosed: priority 0-255 in the
  [calling guide](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/userguide/calling.rst#L931) against
  0-9 in the [Task docstring](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/celery/app/task.py#L642).
  The ranges are broker-specific and the routing guide discloses
  them; the calling-guide line is overbroad for default Redis,
  not a plain contradiction.

The one rejected finding (worker heartbeat interval, monitoring
guide against `Heart.interval` default) looked stale on hand-check
and stays rejected in the record, not counted. An upstream issue
covering the five real findings is drafted locally and not yet
posted.

### Automated `--passes 2` union run on `celery/celery`

Running the same commit (`72e1579`) with one command
(`python3 context_autopsy.py /path/to/celery --passes 2 --budget 2800000`)
reused the identical 646-file packed prompt across both passes:

| Pass | Status | Prompt tokens | Cached tokens | Completion | Verified / returned | List cost |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | completed | 1,759,854 | 0 | 35,735 | 7/9 | $0.1939 |
| 2 | completed | 1,759,854 | 1,759,744 | 9,863 | 5/6 | $0.0225 |
| **Union** | **2/2** | **3,519,708** | **1,759,744** | **45,598** | **10/12 (deduped)** | **$0.2164** |

Pass 2 hit a 99.99% prompt cache rate (1,759,744 cached tokens, $0.0225 list
cost; $0 paid inside the free window) and added 3 real contradictions missed
in pass 1: remote debugger default base port `6900` in
[debugging.rst](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/docs/userguide/debugging.rst#L39)
vs `DEFAULT_PORT = 6899` in
[celery/contrib/rdb.py](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/celery/contrib/rdb.py#L56);
stale `SECURITY.md` supported versions (`5.4.x` vs `5.7.0`); and conflicting
security-reporting contacts (two personal Gmail addresses in
[SECURITY.md](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/SECURITY.md#L15)
vs `security@celeryproject.org` in
[CONTRIBUTING.rst](https://github.com/celery/celery/blob/72e1579830b3a475ae17a9109dab4a6fbb095adb/CONTRIBUTING.rst#L126)).
Hand-checking all 10 verified union findings in surrounding file context:
**9 real, 0 disclosed, 1 false** — `docs/faq.rst:552` ("supported only by
Redis") sits under a non-AMQP virtual-transports heading, so contrasting it
with RabbitMQ misreads the section scope. Both rejected findings stay in the
record, including a real quote mismatch on `Changelog.rst:318`. Full record:
`evidence/celery_passes2_public.json`.

### Public controlled ablation on `celery/celery`: 1.76M full context vs 128K BM25

To test long context against retrieval on a real public repository (not only
synthetic Benchmark v2 or private VULTUR), `public_ablation.py` ran a
controlled 128K BM25 retrieval arm on the exact same `celery/celery@72e1579`
commit, with eight generic per-type queries (zero Celery-specific keywords),
identical prompt, model (`subq-savant-1.4`, reasoning low), `--passes 2`,
and verifier. Evidence: `evidence/celery_bm25_ablation.json`.

| Arm (`celery/celery@72e1579`, `--passes 2`) | Files | Total prompt tok | Cached tok | Real findings | Code-vs-docs bugs | List cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Full context** | 646 | 3,519,708 | 1,759,744 | **9** (10 ver, 1 false) | **4 / 4** | $0.2164 |
| 128K BM25 (generic queries) | 52 (4.50% chars) | 159,600 | 79,744 | 5 (5 ver, 0 false) | 0 / 4 | $0.0264 |

Honest reading: 128K BM25 at 1/8th the cost found 5 real doc/policy
contradictions (3 overlapping full context plus 2 doc-only items: GC PubSub
virtual-transport support and stale 4.5/3.1 branches in `CONTRIBUTING.rst`).
However, BM25 retrieved both sides of only **1 of 9** real full-context
contradictions (4 one side, 4 neither) and missed **4 of 4** code-vs-docs
implementation bugs (`timelimit` tuple swap in `celery/app/amqp.py`,
2s vs 1-min heartbeat in `celery/worker/heartbeat.py`, Django 1.11/2.2/3.2.1
in `celery/fixups/django.py`, and RDB port 6899 vs 6900 in
`celery/contrib/rdb.py`).

## Cross-repo public audit: `pallets/flask` + `pallets/werkzeug`

To verify multi-root cross-repository auditing with zero truncation, one
command packed both pinned repositories whole into a single Savant prompt
(`python3 context_autopsy.py flask werkzeug --passes 2 --budget 2800000 --max-cost 1.0 --sarif`):
[pallets/flask](https://github.com/pallets/flask) (`49943b5`, 213 files) +
[pallets/werkzeug](https://github.com/pallets/werkzeug) (`0f43c6e`, 240
files) = **453 files, 0 truncated, 875,387 prompt tokens/pass**. Pass 2 hit
99.99% prompt caching (875,264 cached tokens, $0.0217 marginal, **$0.1193
total list cost**, $0 paid in free window), raising verified findings from
4 to **7 verified / 0 rejected** and emitting 7 SARIF 2.1.0 results with
cross-file `relatedLocations`. Hand-checking all 7 survivors in full source
context: **7 real, 0 disclosed, 0 false**. Full record:
`evidence/flask_werkzeug_public.json`.

- **Real, cross-repo (`flask` vs `werkzeug`, passes 1 & 2):**
  [flask/docs/patterns/subclassing.rst](https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/docs/patterns/subclassing.rst#L9)
  instructs users to import `ImmutableOrderedMultiDict`, which was removed in
  [werkzeug/CHANGES.rst](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/CHANGES.rst#L9) (Werkzeug 3.2).
- **Real (passes 1 & 2):**
  [werkzeug/src/werkzeug/security.py](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/src/werkzeug/security.py#L90)
  docstring says PBKDF2 defaults to `600000` iterations, while line 9 and
  [werkzeug/CHANGES.rst](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/CHANGES.rst#L483)
  set `1,000,000`.
- **Real (passes 1 & 2):**
  [werkzeug/docs/http.rst](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/docs/http.rst#L121)
  says `HTTP_STATUS_CODES` will be removed in Werkzeug 3.3, while
  [werkzeug/src/werkzeug/http.py](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/src/werkzeug/http.py#L1577)
  warns removal in Werkzeug 4.0.
- **Real (pass 1):**
  [flask/docs/cli.rst](https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/docs/cli.rst#L42)
  says `--app src/hello` sets the current working directory to `src`, while
  [flask/src/flask/cli.py](https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/src/flask/cli.py#L224)
  only inserts `path` into `sys.path` and never calls `os.chdir`.
- **Real (pass 2):**
  [werkzeug/src/werkzeug/middleware/proxy_fix.py](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/src/werkzeug/middleware/proxy_fix.py#L45)
  docstring says `X-Forwarded-Host` sets `SERVER_NAME` and `SERVER_PORT`,
  while [werkzeug/CHANGES.rst](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/CHANGES.rst#L268)
  states `ProxyFix` no longer modifies them.
- **Real (pass 2):**
  [flask/docs/quickstart.rst](https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/docs/quickstart.rst#L441)
  (stale `versionchanged:: 0.5` note) says string templates disable
  autoescaping, while templating docs and
  [flask/tests/test_templating.py](https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/tests/test_templating.py#L114)
  confirm `render_template_string` autoescapes.
- **Real (pass 2):**
  [werkzeug/CHANGES.rst](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/CHANGES.rst#L226)
  says `Response.apply_conditions` sets `Accept-Ranges`, while
  [werkzeug/src/werkzeug/wrappers/response.py](https://github.com/pallets/werkzeug/blob/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f/src/werkzeug/wrappers/response.py#L969)
  sets it inside `Response.apply_range`.

## Architecture

```
folder(s) / multi-repo ──> packer.py (secret scan, dedupe, line anchors, --max-cost)
                                │
                                v
                       prompt.py taxonomy + JSON schema
                                │
                                v
       Savant --passes N (cached streaming requests, bounded retries, reasoning low)
                                │
                                v
                 verifier.py (resolved paths, quotes, CSV+MD tables,
                              entity binding, truncation scope)
                                │
                                v
      union dedupe + optional --baseline diff (exit 0 / 1 / 2) + --sarif 2.1.0
                                │
          verified register + rejected list + diff.json + sarif.json + report.md
```

Applied fixes drafted from the verified register sit in
`evidence/applied-fixes/`, one diff per public claim, each with the
exact before text and line references. They are drafts. Publishing
them is the project owner's call.


## Cost

List prices in December 2026: input $0.10 per million tokens, cached
input $0.01, output $0.50.

- Full VULTUR run: 2,744,164 prompt tokens and 28,085 completion
  tokens cost about $0.29.
- The same input served from cache costs about $0.04 to $0.05
  once completion tokens are included. The $0.03 figure would be
  cached input alone. The cached repeat run cost $0.05 at list
  price.
- Probe plus full run plus second pass together cost under $0.75 at
  list price. The runs happened inside the free window, so the amount
  paid was $0.

The report prints the cost for each run from the API usage field.

## Failure modes, recorded from the real runs

- Non-streaming requests die. The first probe sent 798,192 prompt
  tokens without streaming. The server disconnected after about 4.5
  minutes and returned nothing. The streamed retry completed. The
  client streams by default.
- High reasoning effort ended empty twice. Two streams over the full
  2.74M-token corpus ran 14 and 30 minutes and closed with no content,
  no finish reason, and no usage. Reasoning effort low completed the
  same corpus in about 12 minutes. Low is the default. The client
  raises a clear error on an empty stream instead of writing an empty
  report.
- Token estimates need calibration. The first packer estimated
  499,979 tokens for the probe corpus. The API counted 798,192 prompt
  tokens. The estimator under-counted by a factor of 1.597, because
  numeric CSV ledgers and per-line citation anchors tokenise at about
  2.25 characters per token. The packer now estimates with
  `ceil(chars / 2.25)`, and the default budget keeps headroom under
  the 4M window. A pack sized by the old estimator would have
  overflowed the window.
- Identifier fields need exact values. In the first live sample run,
  the model wrote descriptive phrases into `entity_id`, and the
  verifier rejected three sound findings because the phrases appeared
  in no cited line. The prompt now requires an exact identifier copied
  from a cited line, or null. The rerun returned 4 verified, 0
  rejected.

## Honest scope

- The flagship corpus is packed evidence: ledgers, catalogue layers,
  code, reports, and a dated decision log. It holds no raw light
  curves. Savant cross-references records. Code checks the citations.
  Neither step measures a transit.
- Final-shard flags from the completed scan are unvetted. A clean
  audit would mean the packed records agree with each other. It would
  not prove any candidate is a planet.
- The merged flag ledger was truncated to budget, and most per-shard
  candidate files stayed out. The manifest summary in `evidence/`
  records the tiers and counts. The full manifest and corpus text stay
  local, because the decision-log tier holds the project's own
  checkpoints.
- A finding can pass the verifier and still be wrong in substance.
  The verifier checks citations. A person still has to read the claim.
  The final register was checked by hand, claim by claim.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

57 tests cover the packer anchors, multi-root cross-repo packing and
verification, directory-tree `--out` exclusion, truncation marking, secret
scan, sample corpus pipeline, verifier semantic binding (CSV and Markdown
pipe-table typed numeric checks, quote specificity, entity binding,
truncation partial-scope warnings), `--passes N` deduplication/retries/caching,
`--baseline` CI diffing and exit codes, `--sarif` 2.1.0 output, `--max-cost`
preflight guard, `public_ablation.py`, demo HTML sync and SVG bounds, and
cost math. An offline GitHub Actions workflow template sits at
`examples/github-actions-offline-ci.yml` (ready to copy to
`.github/workflows/test.yml`; runs with zero API key or network access).

Built by Gilang Adam for the SubQ Contextmaxxing Competition.
