# Demo video script, 75 seconds

Record the demo page and a terminal. No generated footage. Every number
on screen comes from the evidence files in this repo. The video attaches
to the X post; it is not committed to the repository.

| Time | Shot | Words |
| --- | --- | --- |
| 0-8s | Terminal: `python3 context_autopsy.py /path/to/folder --passes 2` typed, manifest printing | "This packs a whole project folder into one SubQ Savant prompt, reuses it across passes with prompt caching, and checks every citation against disk." |
| 8-22s | Demo header, ledger table, and `celery/celery` public corpus table | "On public celery/celery, 646 files and 1.76 million tokens in one request caught 5 real contradictions you can open on GitHub: three-way Python 3.10 drift, a stale SECURITY.md, removed Riak and AMQP backends, and a swapped timelimit tuple." |
| 22-38s | Benchmark v2 chart (8/20 & 12/20 full context vs 2/20 & 2/20 128K BM25) | "On a non-leaky 1.38 million token benchmark with alias pairs and 329 natural distractors, full context recalled 8 and 12 of 20 across two runs, union 13 of 20. 128K BM25 recalled 2 of 20 both times and 0 of 10 on alias pairs." |
| 38-54s | Flagship VULTUR findings register, expand verified finding + rejected entries | "On my exoplanet hunt, 366 files hit 3.69 million tokens, 92 percent of the window. Four earlier passes union to 9 of 9 verified contradictions; rejected findings stay in the report with their verifier reasons." |
| 54-66s | Terminal: `--replay` and `--baseline` CI diff output | "Run `--replay` offline with no key to verify the register, or wire `--baseline` into pull-request CI with distinct exit codes for new contradictions." |
| 66-75s | Demo URL and repo link | "Python standard library only, about 19 cents for Celery at list price. Live demo and code in the repo." |

Shot list: screen recording at 1080p, terminal font 16pt or larger,
demo page at 100 percent zoom, cursor visible, no cuts inside a shot.
Captions burned in from the words column. Export MP4, H.264.
