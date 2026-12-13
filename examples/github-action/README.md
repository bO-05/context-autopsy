# Context Autopsy GitHub Action

Copy [`context-autopsy.yml`](context-autopsy.yml) into your repository to audit
code, docs, changelogs, configs, or text archives on pull requests and releases.

## Setup (3 steps)

1. Copy the workflow file into your repo:
   ```bash
   mkdir -p .github/workflows
   cp examples/github-action/context-autopsy.yml .github/workflows/context-autopsy.yml
   ```
2. Add your SubQ API key as a repository secret named `SUBQ_API_KEY`
   (**Settings -> Secrets and variables -> Actions -> New repository secret**).
3. Optional: commit an initial baseline register so CI only fails on **new**
   contradictions rather than older known ones:
   ```bash
   python3 context_autopsy.py . --passes 2 --out autopsy-out
   cp autopsy-out/verified.json autopsy-baseline.json
   git add autopsy-baseline.json && git commit -m "Add Context Autopsy baseline"
   ```

## What the workflow does

- Runs `context_autopsy.py` with Python 3 standard library only (no `pip install`).
- Executes `--passes 2` (prefix-cached second pass), `--repro` (isolated Python
  sandbox check on code-vs-docs findings), `--sarif autopsy-out/sarif.json`, and
  a preflight cost cap (`--max-cost 0.50`, which aborts with exit code `2`
  before calling the API if a corpus exceeds the cap).
- If `autopsy-baseline.json` exists in the repo root, adds
  `--baseline autopsy-baseline.json --fail-on medium`.
- Uploads `autopsy-out/sarif.json` to GitHub Code Scanning (PR inline alerts)
  and attaches `report.md`, `verified.json`, `repro_results.json`, and
  `sarif.json` as the `context-autopsy-report` workflow artifact.
- Exit codes:
  - `0`: clean run (or no new verified contradictions at or above `--fail-on`).
  - `1`: new verified contradictions found compared to `autopsy-baseline.json`.
  - `2`: operational error (missing `SUBQ_API_KEY`, `--max-cost` exceeded, or
    failed API passes).

## Honest limits

- Audits any UTF-8 text repository or document folder (code, docs, filings,
  contracts, protocols).
- Automated `--repro` sandbox execution and `--harness` patch verification
  support Python projects today; non-Python repositories still get full
  quote-verified reports and SARIF alerts.
- No hosted SaaS service is included: the workflow runs inside your own GitHub
  Actions runner using your own `SUBQ_API_KEY`.
