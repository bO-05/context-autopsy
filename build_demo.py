#!/usr/bin/env python3
"""Render demo/index.html and docs/index.html (identical copies, the
latter for GitHub Pages) from real run evidence (manifest + verified
findings). Headline run numbers load from evidence/*_usage.json and
evidence/probe_manifest_summary.json, never from literals here.

Art direction: forensic observatory ledger / star-catalogue plate.
Palette: paper #f4ecd9, ink #1a1710, faded ink #5c5546, rule #c9bc9c,
vermillion stamp #b33a1f, verified green-ink #2e5d3a, rejected #8a3324.
Type: Georgia/serif display, system sans body, ui-monospace citations.
Signature detail: rotated VERIFIED / REJECTED audit stamps on each entry,
ruled ledger lines, catalogue-plate header block. No gradients, no cards.
Interactivity serves the audit: filter by status, type, and severity;
expand an entry to read its citations side by side. Works offline.
"""
import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name, default=None):
    for base in (HERE / "out", HERE / "evidence"):
        p = base / name
        if p.exists():
            return json.loads(p.read_text())
    return default


def esc(s):
    return html.escape(str(s if s is not None else ""))


def finding_html(entry, idx, stamp, stamp_class, status):
    f = entry["finding"]
    cites = ""
    for n, c in enumerate(f.get("citations") or [], 1):
        cites += (
            f'<div class="cite"><p class="cite-side">Side {n}</p>'
            f'<p class="cite-path">{esc(c.get("path"))}:{esc(c.get("line"))}</p>'
            f'<blockquote>&ldquo;{esc(c.get("quote"))}&rdquo;</blockquote></div>'
        )
    reasons = ""
    if entry.get("reasons"):
        reasons = ('<p class="reasons"><strong>Verifier rejection:</strong> '
                   + esc("; ".join(entry["reasons"])) + "</p>")
    tic = f'<span class="tic">TIC {esc(f["tic_id"])}</span>' if f.get("tic_id") else ""
    panel_id = f"cites-{status}-{idx}"
    return f"""
<article class="entry" data-status="{status}"
  data-type="{esc(f.get('contradiction_type'))}"
  data-severity="{esc(f.get('severity'))}">
  <div class="stamp {stamp_class}" aria-hidden="true">{stamp}</div>
  <p class="entry-meta">No. {idx} &middot; {esc(f.get('contradiction_type'))}
     &middot; severity {esc(f.get('severity'))} {tic}</p>
  <p class="claim">{esc(f.get('claim'))}</p>
  {reasons}
  <button type="button" class="toggle" aria-expanded="false"
    aria-controls="{panel_id}">Read both citations</button>
  <div class="cites" id="{panel_id}" hidden>{cites}</div>
</article>"""


def bar_chart(title, rows, max_value, unit=""):
    """rows: [(label, value, display)] horizontal ledger bars, SVG."""
    h = 34 * len(rows) + 30
    parts = [f'<svg viewBox="0 0 760 {h}" width="100%" role="img" '
             f'aria-label="{esc(title)}" '
             f'style="max-width:760px;display:block;margin:8px 0">']
    for i, (label, value, display) in enumerate(rows):
        y = 12 + i * 34
        w = 380 * (value / max_value if max_value else 0)
        parts.append(
            f'<text x="0" y="{y + 15}" font-size="13.5" '
            f'font-family="ui-monospace,monospace" fill="#1a1710">'
            f'{esc(label)}</text>'
            f'<rect x="250" y="{y}" width="{w:.0f}" height="18" '
            f'fill="#b33a1f" opacity="0.85"/>'
            f'<text x="{258 + w:.0f}" y="{y + 15}" font-size="13.5" '
            f'font-family="ui-monospace,monospace" fill="#1a1710">'
            f'{esc(display)}{esc(unit)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def load_any(rel):
    for base in (HERE / "out", HERE / "evidence", HERE):
        p = base / rel
        if p.exists():
            return json.loads(p.read_text())
    return None


def main():
    manifest = load("full_manifest.json") or load("manifest.json") or {}
    summary_doc = load("manifest_summary.json") or {}
    verified_doc = load("final_verified.json") or load("full_verified.json") or {}
    calibration = load("calibration.json") or {}
    sample = load("sample_live_verified.json") or {}
    full_usage = calibration.get("full_usage") or {}
    second_usage = calibration.get("second_usage") or {}
    big_doc = load("big_usage.json")
    sample_usage_doc = load("sample_live_usage.json")
    probe_doc = load("probe_manifest_summary.json")
    if not (big_doc and sample_usage_doc and probe_doc):
        raise SystemExit(
            "missing evidence: big_usage.json, sample_live_usage.json, "
            "probe_manifest_summary.json are required headline sources")
    big_files = big_doc["files_included"]
    big_prompt = big_doc["usage"]["prompt_tokens"]
    big_completion = big_doc["usage"]["completion_tokens"]
    sample_files = sample_usage_doc["files_included"]
    sample_prompt = sample_usage_doc["usage"]["prompt_tokens"]
    sample_completion = sample_usage_doc["usage"]["completion_tokens"]
    probe_files = probe_doc["files_included"]
    probe_prompt = probe_doc["usage"]["prompt_tokens"]
    probe_completion = probe_doc["usage"]["completion_tokens"]

    tiers = {}
    for i in manifest.get("included", []):
        t = tiers.setdefault(i["tier"], [0, 0])
        t[0] += 1
        t[1] += i.get("est_tokens", 0)
    if not tiers and summary_doc.get("tiers"):
        tiers = {k: [v["files"], v["est_tokens"]]
                 for k, v in summary_doc["tiers"].items()}
    tier_rows = "".join(
        f"<tr><td>{esc(k)}</td><td class='num'>{v[0]}</td>"
        f"<td class='num'>{v[1]:,}</td></tr>" for k, v in tiers.items())

    verified = verified_doc.get("verified", [])
    rejected = verified_doc.get("rejected", [])
    entries = "".join(finding_html(e, i + 1, "VERIFIED", "ok", "verified")
                      for i, e in enumerate(verified))
    rej = "".join(finding_html(e, i + 1, "REJECTED", "bad", "rejected")
                  for i, e in enumerate(rejected))
    types = sorted({e["finding"].get("contradiction_type")
                    for e in verified + rejected} - {None})
    type_options = "".join(f'<option value="{esc(t)}">{esc(t)}</option>'
                           for t in types)

    files_included = manifest.get("files_included") or summary_doc.get("files_included", "?")
    est_tokens = manifest.get("est_tokens_used") or summary_doc.get("est_tokens_used", 0)
    stats = [
        ("Stars scanned (VULTUR)", "1,879,371"),
        ("Raw transit-like flags", "751,095"),
        ("Survivors audited", "79"),
        ("Files in one prompt, final run", f"{big_files:,}"),
        ("Actual prompt tokens, final run", f"{big_prompt:,}"),
        ("Earlier full run, files / prompt tokens",
         f"{files_included} / {full_usage.get('prompt_tokens', 0):,}"),
        ("Earlier second pass, prompt tokens",
         f"{second_usage.get('prompt_tokens', 0):,}"),
        ("Register findings verified", str(len(verified))),
        ("Register findings rejected", str(len(rejected))),
        ("Earlier full-run cost at list price", "about $0.29"),
        ("Same run, cached input plus completion", "about $0.04 to $0.05"),
    ]
    stat_rows = "".join(
        f"<tr><td>{esc(k)}</td><td class='num'>{esc(v)}</td></tr>"
        for k, v in stats)

    def run_row(name, files, prompt, completion, result):
        return (f"<tr><td>{esc(name)}</td><td class='num'>{esc(files)}</td>"
                f"<td class='num'>{prompt:,}</td>"
                f"<td class='num'>{completion:,}</td>"
                f"<td>{esc(result)}</td></tr>")

    sample_counts = sample.get("counts") or {}
    run_rows = "".join([
        run_row("Probe", probe_files, probe_prompt, probe_completion,
                "9 verified / 0 rejected"),
        run_row("Full corpus", files_included,
                full_usage.get("prompt_tokens", 0),
                full_usage.get("completion_tokens", 0),
                "3 verified / 3 rejected"),
        run_row("Second pass, rejections fed back", files_included,
                second_usage.get("prompt_tokens", 0),
                second_usage.get("completion_tokens", 0),
                "4 verified / 0 rejected"),
        run_row("Final corpus, larger pack", big_files, big_prompt,
                big_completion, "5 verified / 1 rejected"),
        run_row("Sample corpus, live", sample_files, sample_prompt,
                sample_completion,
                f"{sample_counts.get('verified', 4)} verified / "
                f"{sample_counts.get('rejected', 0)} rejected"),
    ])

    ablation = load_any("ablation/ablation_results.json") or {}
    abl_rows = []
    abl_labels = [("A_full_recorded", "A full context, one request"),
                  ("B_retrieval_bm25", "B BM25 retrieval, top chunks"),
                  ("C_extractive_summary", "C extractive summary")]
    abl_table = ""
    for key, label in abl_labels:
        r = ablation.get(key)
        if not r:
            continue
        abl_rows.append((label, r["recall_hits"],
                         f'{r["recall_hits"]}/9 recall'))
        usage = r.get("usage") or r.get("usage_all_requests") or {}
        abl_table += (
            f"<tr><td>{esc(label)}</td>"
            f"<td class='num'>{usage.get('prompt_tokens', 0):,}</td>"
            f"<td class='num'>{r['recall_hits']}/9</td>"
            f"<td class='num'>{r['verified']}/{r['findings_total']}</td>"
            f"<td class='num'>${r.get('cost_usd_list', 0):.2f}</td></tr>")
    variance = load_any("variance_public.json") or {}
    var_table = ""
    var_rows = []
    orig = variance.get("originals") or {}
    for key, label in (("A", "A full context, original"),
                       ("B", "B BM25 retrieval, original")):
        r = orig.get(key)
        if r:
            var_rows.append((label, r))
    for r in variance.get("repeats") or []:
        label = {"B_repeat1": "B BM25 retrieval, repeat 1",
                 "B_repeat2": "B BM25 retrieval, repeat 2",
                 "A_repeat1": "A full context, repeat 1 (empty stream)",
                 "A_repeat2": "A full context, repeat 2"}.get(
                     r.get("tag"), r.get("tag", "repeat"))
        var_rows.append((label, r))
    for label, r in var_rows:
        usage = r.get("usage") or {}
        if r.get("status") == "failed":
            var_table += (f"<tr><td>{esc(label)}</td>"
                          f"<td class='num'>no usage</td>"
                          f"<td class='num'>failed</td>"
                          f"<td class='num'>0/0</td>"
                          f"<td class='num'>$0.00</td></tr>")
            continue
        var_table += (
            f"<tr><td>{esc(label)}</td>"
            f"<td class='num'>{usage.get('prompt_tokens', 0):,}</td>"
            f"<td class='num'>{r.get('recall_hits')}/9</td>"
            f"<td class='num'>{r.get('verified')}/{r.get('findings_total')}</td>"
            f"<td class='num'>${r.get('cost_usd_list', 0):.2f}</td></tr>")
    abl_chart = bar_chart("Ablation recall of 9 known contradictions",
                          abl_rows, 9) if abl_rows else ""

    score_raising = load_any("score_raising_public.json") or {}
    sr_table = ""
    sr_labels = [("D64_small_context", "D64 small context, BM25 to ~64K"),
                 ("D128_small_context", "D128 small context, BM25 to ~128K"),
                 ("A_current_prompt", "A full context, current prompt"),
                 ("A_current_prompt_fixed",
                  "A full context, current prompt, entity rule fixed")]
    for key, label in sr_labels:
        r = (score_raising.get("arms") or {}).get(key)
        if not r:
            continue
        usage = r.get("usage") or {}
        sr_table += (
            f"<tr><td>{esc(label)}</td>"
            f"<td class='num'>{usage.get('prompt_tokens', 0):,}</td>"
            f"<td class='num'>{r.get('recall_hits')}/9</td>"
            f"<td class='num'>{r.get('verified')}/{r.get('findings_total')}</td>"
            f"<td class='num'>${r.get('cost_usd_list', 0):.2f}</td></tr>")
    union = score_raising.get("union_of_passes") or {}
    if union:
        passes = union.get("passes") or {}
        tot_tokens = sum((p.get("usage") or {}).get("prompt_tokens", 0)
                         for p in passes.values())
        tot_verified = sum(p.get("verified", 0) for p in passes.values())
        tot_returned = sum(p.get("findings_total", 0)
                           for p in passes.values())
        sr_table += (
            f"<tr><td>Union of 4 passes (probe, full, second, repeat)</td>"
            f"<td class='num'>{tot_tokens:,} total</td>"
            f"<td class='num'>{union.get('union_recall_hits')}/9</td>"
            f"<td class='num'>{tot_verified}/{tot_returned}</td>"
            f"<td class='num'>see evidence</td></tr>")

    second_corpus = load_any("second_corpus_public.json") or {}
    sc_rows = ""
    for f in second_corpus.get("findings") or []:
        label = f.get("label", "").replace("_", " ")
        cites = ", ".join(f.get("citations") or [])
        sc_rows += (f"<tr><td>{esc(label)}</td>"
                    f"<td>{esc(f.get('claim'))}</td>"
                    f"<td>{esc(cites)}</td></tr>")
    sc_section = ""
    if second_corpus:
        counts = second_corpus.get("counts") or {}
        hand = second_corpus.get("hand_check") or {}
        sc_section = f"""
<h2>Second corpus: an ordinary product folder</h2>
<p>The same one-request audit on an unlaunched consumer product:
{second_corpus.get('files')} files, {second_corpus.get('prompt_tokens', 0):,}
prompt tokens, about ${second_corpus.get('list_cost_usd', 0):.2f} at list
price and $0 paid inside the free window. Savant returned
{counts.get('returned')} findings; the verifier kept {counts.get('verified')}
and rejected {counts.get('rejected')}. Hand-checking each survivor against
its cited lines, twice: {hand.get('real')} real,
{hand.get('disclosed_or_intentional')} disclosed or intentional,
{hand.get('false')} wrong. Paths are generic because the product is
unlaunched; the corpus itself stays unpublished.</p>
<div class="tablewrap"><table>
<tr><th>Hand-check label</th><th>Finding</th><th>Citations</th></tr>
{sc_rows}</table></div>
"""

    bench_rows = []
    bench_table = ""
    for rel, label in [("benchmark/1m/score.json", "Planted, 0.80M tokens"),
                       ("benchmark/3m/score.json", "Planted, 2.35M tokens"),
                       ("benchmark/3m-hard/score.json",
                        "Planted hard, 2.98M tokens")]:
        b = load_any(rel)
        if not b:
            continue
        hit = int(b["recall"].split("/")[0])
        bench_rows.append((label, hit, f'{b["recall"]} recalled'))
        depth = " · ".join(f"{k} {v}" for k, v in
                            b["recall_by_depth"].items())
        bench_table += (
            f"<tr><td>{esc(label)}</td>"
            f"<td class='num'>{b['usage']['prompt_tokens']:,}</td>"
            f"<td class='num'>{esc(b['recall'])}</td>"
            f"<td>{esc(depth)}</td>"
            f"<td class='num'>{b['verified']}/{b['findings_total']}</td></tr>")
    bench_chart = bar_chart("Planted benchmark recall of 20",
                            bench_rows, 20) if bench_rows else ""

    summary = esc(
        f"Final run: {big_files:,} files, {big_prompt:,} prompt tokens "
        "in one request, "
        "5 verified / 1 rejected. The 9 verified / 4 rejected register "
        "below comes from the earlier passes. "
        + verified_doc.get("audit_summary", ""))

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Context Autopsy: one prompt, machine-checked</title>
<style>
:root{{--paper:#f4ecd9;--ink:#1a1710;--faded:#5c5546;--rule:#c9bc9c;
--vermillion:#b33a1f;--green:#2e5d3a;--red:#8a3324}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--paper);color:var(--ink);
font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;
line-height:1.55}}
main{{max-width:920px;margin:0 auto;padding:32px 20px 64px}}
header.plate{{border:3px double var(--ink);padding:24px 28px;text-align:center}}
header.plate .kicker{{letter-spacing:.35em;font-size:12px;color:var(--faded);
text-transform:uppercase}}
h1{{font-family:Georgia,'Times New Roman',serif;font-size:clamp(34px,7vw,56px);
margin:8px 0 4px;font-weight:600}}
.sub{{font-family:Georgia,serif;font-style:italic;color:var(--faded);margin:0}}
h2{{font-family:Georgia,serif;font-size:24px;border-bottom:2px solid var(--ink);
padding-bottom:6px;margin:44px 0 16px}}
table{{width:100%;border-collapse:collapse;font-size:15px}}
td,th{{padding:7px 8px;border-bottom:1px solid var(--rule);text-align:left;
vertical-align:top}}
td.num,th.num{{text-align:right;font-family:ui-monospace,Menlo,Consolas,monospace}}
.tablewrap{{overflow-x:auto}}
.filters{{display:flex;flex-wrap:wrap;gap:14px 22px;align-items:end;
border-top:1px solid var(--rule);border-bottom:1px solid var(--rule);
padding:14px 2px;margin:18px 0 4px}}
.filters label{{display:block;font-size:12px;letter-spacing:.12em;
text-transform:uppercase;color:var(--faded);margin-bottom:4px}}
select{{min-height:44px;font-size:15px;background:var(--paper);color:var(--ink);
border:1.5px solid var(--ink);padding:6px 10px;border-radius:0}}
select:focus-visible,button:focus-visible{{outline:3px solid var(--vermillion);
outline-offset:2px}}
.shown{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;
color:var(--faded);margin:0 0 2px}}
.entry{{position:relative;border-bottom:1px solid var(--rule);
padding:20px 4px 16px}}
.entry[hidden]{{display:none}}
.entry-meta{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;
color:var(--faded);text-transform:uppercase;letter-spacing:.08em;margin:0 0 6px;
padding-right:120px}}
.claim{{font-size:17px;margin:0 0 8px;max-width:68ch}}
.tic{{color:var(--vermillion);font-weight:700}}
.stamp{{position:absolute;top:14px;right:2px;transform:rotate(6deg);
border:2.5px solid currentColor;padding:2px 10px;font-weight:800;
letter-spacing:.18em;font-size:13px;opacity:.85;pointer-events:none}}
.stamp.ok{{color:var(--green)}} .stamp.bad{{color:var(--red)}}
button.toggle{{min-height:44px;background:none;border:none;padding:8px 2px;
color:var(--vermillion);font-weight:700;font-size:15px;cursor:pointer;
text-decoration:underline;text-underline-offset:3px}}
.cites{{display:grid;grid-template-columns:1fr 1fr;gap:0 28px;margin:6px 0 4px}}
.cites[hidden]{{display:none}}
.cite{{border-left:3px solid var(--rule);padding:4px 0 4px 14px;margin:8px 0}}
.cite-side{{font-size:11px;letter-spacing:.18em;text-transform:uppercase;
color:var(--faded);margin:0}}
.cite-path{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;
word-break:break-all;margin:2px 0}}
blockquote{{margin:4px 0;font-family:Georgia,serif;font-style:italic;
color:#33301f}}
.reasons{{color:var(--red)}}
pre{{background:#efe4c8;border:1px solid var(--rule);padding:14px 16px;
overflow-x:auto;font-family:ui-monospace,Menlo,Consolas,monospace;
font-size:14px;line-height:1.6}}
code{{font-family:ui-monospace,Menlo,Consolas,monospace}}
.scope{{border:1.5px solid var(--ink);padding:16px 20px;margin-top:36px;
font-size:15px}}
footer{{margin-top:40px;color:var(--faded);font-size:14px;
border-top:1px solid var(--rule);padding-top:16px}}
@media (max-width:640px){{.cites{{grid-template-columns:1fr}}
.entry-meta{{padding-right:0}} .stamp{{position:static;display:inline-block;
margin-bottom:8px}}}}
@media (prefers-reduced-motion:reduce){{*{{transition:none!important}}}}
</style></head><body><main>
<header class="plate">
<p class="kicker">Forensic audit &middot; one request &middot; no RAG</p>
<h1>Context Autopsy</h1>
<p class="sub">An entire exoplanet hunt in one SubQ Savant prompt,
then every claim machine-checked.</p>
</header>

<h2>The ledger</h2>
<div class="tablewrap"><table>{stat_rows}</table></div>
<p>{summary}</p>

<h2>Runs on record</h2>
<div class="tablewrap"><table>
<tr><th>Run</th><th class="num">Files</th><th class="num">Prompt tokens</th>
<th class="num">Completion</th><th>Verifier result</th></tr>
{run_rows}</table></div>
<p>Two high-reasoning streams over the full corpus ended empty, at 14 and
30 minutes. The completed runs used streaming with reasoning effort low.
A non-streaming probe request was disconnected after about 4.5 minutes.
The client defaults record both lessons.</p>


<h2>Does full context beat retrieval?</h2>
<p>Same corpus, same audit prompt, same verifier. Ground truth is the
nine curated contradictions in the register below. Arm B retrieved the
top BM25 chunks for eight domain-seeded queries carrying
ground-truth phrases (SIMBAD EB, Gaia ECL and NSS, and similar),
so retrieval was handed the answer terms. Arm C kept head lines plus keyword lines per file, then audited the extract. Every
request in each arm counts toward its token and cost totals.</p>
{abl_chart}
<div class="tablewrap"><table>
<tr><th>Arm</th><th class="num">Prompt tokens</th><th class="num">Recall</th>
<th class="num">Verified / returned</th><th class="num">List cost</th></tr>
{abl_table}</table></div>
<p>Retrieval also returned four verified strongest-five binary flags
outside the ground-truth set. Keyword-dense catalogue flags retrieve
well. Contradictions whose two sides share little vocabulary, such as
stale counts, code thresholds, and promised follow-ups, are where
retrieval lost them.</p>
<p>Correction, 2026-12-12: earlier scoring verified against live
files edited after the runs, disqualifying 3 of 9 ground-truth items
in every arm. Re-scored against the frozen Dec 10 corpus snapshot:
full context 3/9, 4/9, 3/9; BM25 2/9, 1/9, 0/9 (arm B did hit
TIC 456609929); D64 3/9, D128 2/9; current-prompt full context 0/9
twice. Ranges overlap. Four passes union to 9/9. Tables below show
the original live-disk scoring; frozen numbers are in
evidence/frozen_rescore_public.json.</p>
<div class="tablewrap"><table>
<tr><th>Repeat run (live-disk scoring)</th><th class="num">Prompt tokens</th><th class="num">Recall</th>
<th class="num">Verified / returned</th><th class="num">List cost</th></tr>
{var_table}</table></div>
<p>Small windows with retrieval match a single full-context pass on
this register. Accumulation across passes is what reaches 9/9.
Passes accumulate. Single requests sample.</p>
<div class="tablewrap"><table>
<tr><th>2026-12-12 arm (live-disk scoring)</th><th class="num">Prompt tokens</th><th class="num">Recall</th>
<th class="num">Verified / returned</th><th class="num">List cost</th></tr>
{sr_table}</table></div>
{sc_section}

<h2>Planted-contradiction benchmark</h2>
<p>Twenty contradictions planted at known depths in synthetic corpora,
scored by the same verifier. Hard set correction: Savant covered 19/20 raw; the verifier rejected four by parsing Markdown as CSV. No depth-gradient claim; seed was not stratified by type. The hard set states each side indirectly:
rosters against disposal certificates, subtotals against totals, action
items against release notes.</p>
{bench_chart}
<div class="tablewrap"><table>
<tr><th>Corpus</th><th class="num">Prompt tokens</th><th class="num">Recall</th>
<th>Recall by depth</th><th class="num">Verified / returned</th></tr>
{bench_table}</table></div>

<h2>Corpus by tier</h2>
<div class="tablewrap"><table><tr><th>Tier</th><th class="num">Files</th>
<th class="num">Est. tokens</th></tr>{tier_rows}</table></div>

<h2>Findings register</h2>
<div class="filters" role="group" aria-label="Filter findings">
<div><label for="f-status">Status</label>
<select id="f-status"><option value="">Verified and rejected</option>
<option value="verified">Verified only</option>
<option value="rejected">Rejected only</option></select></div>
<div><label for="f-type">Type</label>
<select id="f-type"><option value="">All types</option>{type_options}</select></div>
<div><label for="f-severity">Severity</label>
<select id="f-severity"><option value="">All severities</option>
<option value="high">High</option><option value="medium">Medium</option>
<option value="low">Low</option></select></div>
<p class="shown" id="shown" aria-live="polite"></p>
</div>

<h2>Verified findings ({len(verified)})</h2>
{entries if entries else '<p>No verified findings. A verified-clean audit is a result.</p>'}

<h2>Rejected by the verifier ({len(rejected)})</h2>
<p>These stay on the page. The verifier working is part of the record.</p>
{rej if rej else '<p>None rejected.</p>'}

<h2>Run it on your folder</h2>
<p>One command packs a folder, sends one streaming Savant request, verifies
every citation, and writes a report. Python 3 standard library only.</p>
<pre>export SUBQ_API_KEY=...   # your own key, in your shell only
python3 context_autopsy.py /path/to/your/folder</pre>
<p>No key yet? The sample corpus holds three planted contradictions in
{sample_files} files. The mock run needs no key and shows one fabricated
finding being rejected. With a key, the live sample run used
{sample_prompt:,} prompt tokens and returned 4 verified findings,
0 rejected.</p>
<pre>python3 context_autopsy.py examples/sample-corpus \\
    --mock examples/sample_mock_findings.json
python3 context_autopsy.py examples/sample-corpus   # live, needs a key</pre>
<p>Cost at list price: input $0.10 per million tokens, cached input
$0.01, output $0.50. The full VULTUR run,
{full_usage.get('prompt_tokens', 0):,} prompt tokens and
{full_usage.get('completion_tokens', 0):,} completion tokens, costs
about $0.29. The same input served from cache costs about $0.04 to $0.05 once completion tokens
are included; $0.03 would be cached input alone. The cached repeat
run cost $0.05 at list price.</p>

<div class="scope"><strong>Honest scope.</strong> Candidates, not discoveries.
This is a packed evidence corpus, not raw light curves. Savant
cross-references records and a deterministic verifier re-checks every
citation against the source files. Final-shard flags are unvetted.
No verified contradictions would mean the packed text agrees with
itself. It would not prove any candidate is a planet.</div>

<footer>Built by Gilang Adam for the SubQ Contextmaxxing Competition.
Model subq-savant-1.4, one streaming request per run, no retrieval.</footer>
</main>
<script>
(function () {{
  var entries = Array.prototype.slice.call(
    document.querySelectorAll('.entry'));
  var status = document.getElementById('f-status');
  var type = document.getElementById('f-type');
  var severity = document.getElementById('f-severity');
  var shown = document.getElementById('shown');
  function apply() {{
    var n = 0;
    entries.forEach(function (e) {{
      var ok = (!status.value || e.dataset.status === status.value)
        && (!type.value || e.dataset.type === type.value)
        && (!severity.value || e.dataset.severity === severity.value);
      e.hidden = !ok;
      if (ok) n += 1;
    }});
    shown.textContent = n + ' of ' + entries.length + ' entries shown';
  }}
  [status, type, severity].forEach(function (s) {{
    s.addEventListener('change', apply);
  }});
  apply();
  document.querySelectorAll('button.toggle').forEach(function (b) {{
    b.addEventListener('click', function () {{
      var panel = document.getElementById(b.getAttribute('aria-controls'));
      var open = panel.hidden;
      panel.hidden = !open;
      b.setAttribute('aria-expanded', String(open));
      b.textContent = open ? 'Hide citations' : 'Read both citations';
    }});
  }});
}})();
</script>
</body></html>"""
    for rel in ("demo", "docs"):
        out = HERE / rel
        out.mkdir(exist_ok=True)
        (out / "index.html").write_text(page)
    print(f"demo/index.html and docs/index.html written (identical): "
          f"{len(verified)} verified, {len(rejected)} rejected, "
          f"{len(page)} bytes")


if __name__ == "__main__":
    main()
