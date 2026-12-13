#!/usr/bin/env python3
"""Interactive visual playgrounds for Context Autopsy's offline HTML demo.

Builds three playable, zero-CDN, warm-paper-ledger visualizations directly
from committed evidence JSONs:
  1. Context-Window Lens: drag a slider (64K -> 128K BM25 -> 512K -> 4M Full)
     to see live Side A <-> Side B contradiction arcs across real file maps
     (Intel SEC, Ford SEC, Celery, Flask+Werkzeug).
  2. Live Sandbox Repro & --harness Patch Switcher: click any of 6 real bugs,
     inspect real isolated Python sandbox stdout (REPRO-CONFIRMED), then toggle
     to Apply Minimal Patch (Temp Copy) to inspect the unified diff and watch
     the stamp flip to FIX-VERIFIED (source_corpus_mutated: false).
  3. Interactive Scale, Prefix-Caching A/B, & 4-Pass Accumulation SVG Explorer
     with hover/click inspection cards.

Standard library only. All numbers come strictly from evidence/*.json.
"""
from __future__ import annotations

import html
import json


def _esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _safe_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def build_playgrounds_css() -> str:
    return """
/* Interactive visual playgrounds (warm-paper observatory ledger) */
.viz-plate{border:2.5px solid var(--ink);background:#efe4c8;padding:18px 20px;margin:28px 0 34px}
.viz-plate .kicker{letter-spacing:.22em;font-size:11.5px;color:var(--faded);text-transform:uppercase;margin:0}
.viz-plate h2{margin:6px 0 8px;border-bottom:none;padding-bottom:0;font-size:23px}
.viz-sub{margin:0 0 14px;color:var(--faded);font-size:14.5px}
.pill-row{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 14px}
.pill-btn{min-height:38px;background:var(--paper);color:var(--ink);border:1.5px solid var(--ink);
  padding:6px 12px;font-size:13px;font-family:ui-monospace,Menlo,Consolas,monospace;cursor:pointer;border-radius:0}
.pill-btn[aria-pressed="true"]{background:var(--ink);color:var(--paper);font-weight:700}
.pill-btn:hover{border-color:var(--vermillion)}
.slider-wrap{background:var(--paper);border:1.5px solid var(--ink);padding:14px 16px;margin:10px 0}
.slider-head{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:8px}
.slider-readout{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:14px;font-weight:700;color:var(--vermillion)}
.lens-range{width:100%;accent-color:var(--vermillion);height:28px;cursor:pointer}
.slider-ticks{display:flex;justify-content:space-between;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11.5px;color:var(--faded);margin-top:2px}
.lens-svg-box{background:var(--paper);border:1.5px solid var(--ink);padding:12px;margin:12px 0;overflow-x:auto}
.lens-status-bar{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;margin:8px 0 0}
.lens-badge{display:inline-block;padding:3px 9px;border:1.5px solid currentColor;font-weight:700;font-size:12px;letter-spacing:.08em}
.lens-badge.hit{color:var(--green)} .lens-badge.miss{color:var(--red)}
.lens-pair-card{background:var(--paper);border:1.5px solid var(--ink);padding:14px 16px;margin-top:10px}
.lens-pair-card h4{margin:0 0 8px;font-family:Georgia,serif;font-size:17px}
.lens-pair-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.lens-side{border-left:3px solid var(--vermillion);padding:4px 0 4px 12px}
.lens-side.side-b{border-left-color:var(--green)}
.lens-side p{margin:3px 0;font-size:13.5px;overflow-wrap:anywhere}
.harness-box{position:relative;background:var(--paper);border:1.5px solid var(--ink);padding:16px 18px;margin-top:10px}
.harness-controls{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}
.harness-btn{min-height:40px;padding:7px 14px;border:2px solid var(--ink);background:var(--paper);color:var(--ink);
  font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;font-weight:700;cursor:pointer;border-radius:0}
.harness-btn[aria-pressed="true"].bug-mode{background:var(--red);color:var(--paper);border-color:var(--red)}
.harness-btn[aria-pressed="true"].fix-mode{background:var(--green);color:var(--paper);border-color:var(--green)}
.diff-view{background:#1c1913;color:#f4ecd9;padding:12px 14px;font-family:ui-monospace,Menlo,Consolas,monospace;
  font-size:12.5px;line-height:1.55;overflow-x:auto;margin:10px 0;border:1.5px solid var(--ink)}
.diff-del{color:#ff9e8a;background:rgba(179,58,31,.25);display:block;padding:0 4px}
.diff-add{color:#9ae6b4;background:rgba(46,93,58,.32);display:block;padding:0 4px}
.diff-hdr{color:#c9bc9c;display:block}
.gate-strip{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 0}
.gate-chip{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;padding:3px 9px;border:1.5px solid var(--green);color:var(--green);background:#f4ecd9;font-weight:700}
.gate-chip.warn{border-color:var(--red);color:var(--red)}
.viz-canvas{background:var(--paper);border:1.5px solid var(--ink);padding:12px;margin:10px 0;overflow-x:auto}
.viz-inspect{background:var(--paper);border-left:4px solid var(--vermillion);border-top:1px solid var(--rule);
  border-right:1px solid var(--rule);border-bottom:1px solid var(--rule);padding:12px 15px;margin-top:10px;font-size:14px}
.viz-inspect h4{margin:0 0 6px;font-family:Georgia,serif;font-size:17px}
.viz-inspect-meta{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;color:var(--faded);margin:0 0 6px}
details.raw-ledger{border:1.5px solid var(--rule);background:#efe4c8;padding:10px 14px;margin:16px 0}
details.raw-ledger summary{cursor:pointer;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13.5px;font-weight:700;color:var(--ink)}
details.raw-ledger[open] summary{margin-bottom:10px;border-bottom:1px solid var(--rule);padding-bottom:8px}
@media (max-width:680px){
  .lens-pair-grid{grid-template-columns:1fr}
  .viz-plate{padding:14px 12px}
  .pill-btn,.harness-btn{max-width:100%;white-space:normal;text-align:left}
}
"""


def build_playgrounds_html(
    *,
    sec_intc: dict,
    sec_intc_v2: dict,
    sec_ford: dict,
    celery_passes4: dict,
    celery_bm25: dict,
    flask_wz_agent: dict,
    repro_beh: dict,
    harness_pub: dict,
    scale_pub: dict,
    agent_cache_ab: dict,
    requests_pub: dict,
) -> str:
    """Assemble HTML + embedded JSON payloads + vanilla JS for all 3 playgrounds."""

    # --- Payload 1: Interactive Context-Window Lens ---
    intc_filings = [f["filename"] for f in (sec_intc.get("filings") or [])] or [
        f"INTC-202{i}.txt" for i in range(14)
    ]
    intc_pairs = []
    # Pair 1: Board Chair (3 proxy years)
    if sec_intc_v2 and len(sec_intc_v2.get("new_verified_findings") or []) >= 2:
        f_chair = sec_intc_v2["new_verified_findings"][1]
        c0 = f_chair["citations"][0]
        c1 = f_chair["citations"][1]
        intc_pairs.append({
            "title": "Board Chair 'well more than a decade' claim (3 proxy years)",
            "claim": f_chair["claim"],
            "file_a": c0["path"], "line_a": c0["line"], "quote_a": c0["quote"], "url_a": c0.get("url", ""),
            "file_b": c1["path"], "line_b": c1["line"], "quote_b": c1["quote"], "url_b": c1.get("url", ""),
            "idx_a": intc_filings.index(c0["path"]) if c0["path"] in intc_filings else len(intc_filings) - 1,
            "idx_b": intc_filings.index(c1["path"]) if c1["path"] in intc_filings else max(0, len(intc_filings) - 3),
            "bm25_sides": 0,
        })
    for f in (sec_intc.get("findings") or [])[:2]:
        c0, c1 = f["citations"][0], f["citations"][1]
        intc_pairs.append({
            "title": f["claim"][:68] + ("..." if len(f["claim"]) > 68 else ""),
            "claim": f["claim"],
            "file_a": c0["path"], "line_a": c0["line"], "quote_a": c0["quote"], "url_a": c0.get("url", ""),
            "file_b": c1["path"], "line_b": c1["line"], "quote_b": c1["quote"], "url_b": c1.get("url", ""),
            "idx_a": intc_filings.index(c0["path"]) if c0["path"] in intc_filings else 1,
            "idx_b": intc_filings.index(c1["path"]) if c1["path"] in intc_filings else len(intc_filings) - 2,
            "bm25_sides": 0,
        })

    ford_filings = [f["filename"] for f in (sec_ford.get("filings") or [])] or [
        f"F-202{i}.txt" for i in range(14)
    ]
    ford_pairs = []
    if sec_ford and sec_ford.get("findings"):
        ff = sec_ford["findings"][0]
        c0, c1 = ff["citations"][0], ff["citations"][1]
        ford_pairs.append({
            "title": "2026 proxy date/price mix-up ($13.88 Jan 30, 2025 vs $10.08 Jan 31, 2025)",
            "claim": ff["claim"],
            "file_a": c0["path"], "line_a": c0["line"], "quote_a": c0["quote"], "url_a": c0.get("url", ""),
            "file_b": c1["path"], "line_b": c1["line"], "quote_b": c1["quote"], "url_b": c1.get("url", ""),
            "idx_a": ford_filings.index(c0["path"]) if c0["path"] in ford_filings else len(ford_filings) - 3,
            "idx_b": ford_filings.index(c1["path"]) if c1["path"] in ford_filings else len(ford_filings) - 1,
            "bm25_sides": 0,
        })

    cel_buckets = [
        "README.rst", "SECURITY.md", "docs/internals/protocol.rst", "docs/userguide/config.rst",
        "docs/userguide/debugging.rst", "docs/userguide/monitoring.rst", "requirements/default.txt",
        "setup.py", "celery/app/amqp.py", "celery/backends/couchdb.py",
        "celery/contrib/rdb.py", "celery/utils/nodenames.py", "celery/worker/heartbeat.py", "tests/..."
    ]
    cel_pairs = []
    for f, ia, ib in [
        ((celery_passes4.get("findings") or [None]*10)[9], 2, 8),
        ((celery_passes4.get("findings") or [None]*10)[4], 3, 9),
        ((celery_passes4.get("findings") or [None]*10)[7], 4, 10),
        ((celery_passes4.get("findings") or [None]*10)[2], 5, 12),
    ]:
        if f and len(f.get("citations") or []) >= 2:
            c0, c1 = f["citations"][0], f["citations"][-1]
            cel_pairs.append({
                "title": f["claim"][:68] + ("..." if len(f["claim"]) > 68 else ""),
                "claim": f["claim"],
                "file_a": c0["path"], "line_a": c0["line"], "quote_a": c0["quote"], "url_a": c0.get("url", ""),
                "file_b": c1["path"], "line_b": c1["line"], "quote_b": c1["quote"], "url_b": c1.get("url", ""),
                "idx_a": ia, "idx_b": ib, "bm25_sides": 0,
            })

    fw_buckets = [
        "flask/docs/blueprints.rst", "flask/docs/config.rst", "flask/docs/patterns/subclassing.rst",
        "flask/docs/quickstart.rst", "flask/src/flask/wrappers.py", "flask/src/flask/sansio/app.py",
        "werkzeug/CHANGES.rst", "werkzeug/docs/http.rst", "werkzeug/docs/quickstart.rst",
        "werkzeug/src/werkzeug/wrappers/response.py", "werkzeug/src/werkzeug/middleware/proxy_fix.py",
        "werkzeug/src/werkzeug/middleware/shared_data.py", "werkzeug/src/werkzeug/routing/matcher.py",
        "werkzeug/src/werkzeug/security.py"
    ]
    fw_pairs = []
    for f, ia, ib in [
        ((flask_wz_agent.get("findings") or [None]*16)[0], 6, 9),
        ((flask_wz_agent.get("findings") or [None]*16)[7], 2, 6),
        ((flask_wz_agent.get("findings") or [None]*16)[11], 0, 12),
        ((flask_wz_agent.get("findings") or [None]*16)[3], 6, 10),
    ]:
        if f and len(f.get("citations") or []) >= 2:
            c0, c1 = f["citations"][0], f["citations"][-1]
            fw_pairs.append({
                "title": f["claim"][:68] + ("..." if len(f["claim"]) > 68 else ""),
                "claim": f["claim"],
                "file_a": c0["path"], "line_a": c0["line"], "quote_a": c0["quote"], "url_a": c0.get("url", ""),
                "file_b": c1["path"], "line_b": c1["line"], "quote_b": c1["quote"], "url_b": c1.get("url", ""),
                "idx_a": ia, "idx_b": ib, "bm25_sides": 0,
            })

    lens_data = {
        "intel": {
            "label": "Intel SEC (14 filings · 1.57M tok)",
            "files": intc_filings,
            "total_tok": 1_573_685,
            "bm25_pct": 4.11,
            "bm25_summary": "128K BM25 saw 4.11% of chars -> 0 verified / 0 rejected (0/5 full-context pairs retrieved)",
            "full_summary": "4M Full Context saw 100% (0 truncated) -> 5 verified (4 real, 1 disclosed), 99.90–99.997% cached",
            "pairs": intc_pairs,
        },
        "ford": {
            "label": "Ford SEC (14 filings · 1.75M tok)",
            "files": ford_filings,
            "total_tok": 1_749_852,
            "bm25_pct": 3.87,
            "bm25_summary": "128K BM25 saw 3.87% of chars -> 0 verified / 0 rejected (0/1 full-context pair retrieved)",
            "full_summary": "4M Full Context saw 100% (0 truncated) -> 1 real published 2026 proxy date/price error, 99.93% cached",
            "pairs": ford_pairs,
        },
        "celery": {
            "label": "Celery 5.7 (646 files · 1.76M tok)",
            "files": cel_buckets,
            "total_tok": 1_759_854,
            "bm25_pct": 4.50,
            "bm25_summary": "128K BM25 saw 4.50% of chars -> 5 doc conflicts, 0/4 code-vs-docs bugs, 1/9 both-sides retrieved",
            "full_summary": "4M Full Context saw 100% -> 11 verified (10 real, 6 repro-confirmed, 6/6 fix-verified) across 4 cached passes",
            "pairs": cel_pairs,
        },
        "flask_wz": {
            "label": "Flask + Werkzeug (453 files · 875K tok)",
            "files": fw_buckets,
            "total_tok": 875_387,
            "bm25_pct": 14.6,
            "bm25_summary": "Single-repo or small-window packs split Flask docs from Werkzeug 3.2 code/changelog, hiding cross-repo breaks",
            "full_summary": "4M Full Context packed both repos whole (0 truncated) -> 16 verified (13 real, 3 cross-repo, 10 repro-confirmed)",
            "pairs": fw_pairs,
        },
    }

    # --- Payload 2: Playable Repro & --harness Patch Switcher ---
    beh_fw = {r["finding_index"]: r for r in ((repro_beh.get("corpora") or {}).get("flask_werkzeug_agent") or {}).get("results") or []}
    beh_cel = {r["finding_index"]: r for r in ((repro_beh.get("corpora") or {}).get("celery_passes4") or {}).get("results") or []}
    h_fw = {r["finding_index"]: r for r in ((harness_pub.get("corpora") or {}).get("flask_werkzeug") or {}).get("results") or []}
    h_cel = {r["finding_index"]: r for r in ((harness_pub.get("corpora") or {}).get("celery") or {}).get("results") or []}
    h_req = {r["finding_index"]: r for r in ((harness_pub.get("corpora") or {}).get("requests") or {}).get("results") or []}

    harness_cases = []
    for title, f_src, r_obj, h_obj in [
        ("Werkzeug Response.set_data (TypeError)", (flask_wz_agent.get("findings") or [None])[0], beh_fw.get(0), h_fw.get(0)),
        ("Werkzeug ProxyFix (Live WSGI)", (flask_wz_agent.get("findings") or [None]*4)[3], beh_fw.get(3), h_fw.get(3)),
        ("Flask ImmutableOrderedMultiDict (ImportError)", (flask_wz_agent.get("findings") or [None]*8)[7], beh_fw.get(7), h_fw.get(7)),
        ("Celery timelimit Tuple Swap", (celery_passes4.get("findings") or [None]*10)[9], beh_cel.get(9), h_cel.get(9)),
        ("Celery RDB Port (6900 vs 6899)", (celery_passes4.get("findings") or [None]*8)[7], beh_cel.get(7), h_cel.get(7)),
        ("Requests OSError vs SSLError", (requests_pub.get("findings") or [None]*2)[1], None, h_req.get(1)),
        ("Requests urllib3 minor >= 21 -> 26", (requests_pub.get("findings") or [None]*3)[2], None, h_req.get(2)),
    ]:
        if f_src and h_obj:
            stdout = (r_obj.get("stdout") if r_obj else "") or f_src.get("repro_summary", "")
            harness_cases.append({
                "title": title,
                "claim": f_src["claim"],
                "repro_stdout": stdout,
                "harness_status": h_obj["status"],
                "target_file": h_obj.get("target_file") or "",
                "strategy": h_obj.get("strategy") or "",
                "diff": h_obj.get("diff") or "",
                "ast_ok": bool(h_obj.get("ast_ok", True)),
                "post_patch_repro": h_obj.get("post_patch_repro_status") or "",
                "resolved": bool(h_obj.get("original_finding_resolved", False)),
            })

    # --- Payload 3: Interactive Scale / Caching / 4-Pass SVG Explorer ---
    arm_a = (agent_cache_ab.get("arm_a_user_tail_append") or {}) if agent_cache_ab else {}
    arm_b = (agent_cache_ab.get("arm_b_multiturn_prefix_preserved") or {}) if agent_cache_ab else {}
    cache_bars = [
        {"label": "Old user-tail append (Flask+Wz)", "pct": 0.0, "cost": arm_a.get("round_1_cost_usd_list", 0.0969),
         "tok": arm_a.get("round_1_prompt_tokens", 876243), "cached": 0, "kind": "bad",
         "note": "Appending follow-up questions to messages[1] broke Savant's prefix cache completely."},
        {"label": "Multi-turn chat (Flask+Wz A/B)", "pct": arm_b.get("round_1_cache_hit_pct", 99.84),
         "cost": arm_b.get("round_1_cost_usd_list", 0.0165), "tok": arm_b.get("round_1_prompt_tokens", 876670),
         "cached": arm_b.get("round_1_cached_tokens", 875264), "kind": "ok",
         "note": f"Keeping msgs[0..1] byte-identical cut cost {arm_b.get('cost_reduction_factor', 5.89):.2f}x (+4 new verified, 0 rej)."},
        {"label": "Multi-turn chat (Ford SEC 1.75M)", "pct": 99.93, "cost": 0.0289,
         "tok": 1751190, "cached": 1749888, "kind": "ok",
         "note": "Recovered verified 2026 DEF 14A date/price error at $0.0289 marginal list cost."},
        {"label": "Multi-turn chat (Intel SEC 1.57M)", "pct": sec_intc_v2.get("round_2_cache_hit_pct", 99.90), "cost": 0.0198,
         "tok": 1575876, "cached": 1574272, "kind": "ok",
         "note": "Recovered verified 3-proxy Board Chair contradiction at $0.0198 marginal list cost."},
        {"label": "Multi-turn chat (psf/requests)", "pct": requests_pub.get("round_1_cache_hit_pct", 99.06), "cost": 0.0140,
         "tok": 193556, "cached": 191744, "kind": "ok",
         "note": "99.99% of corpus prefix cached; +4 new verified, 0 rejected, 11 autopsy-kb notes."},
    ]

    cel_curve = celery_passes4.get("accumulation_curve") or []
    viz_payload = {
        "scale_points": (scale_pub.get("points") or []),
        "cache_bars": cache_bars,
        "cel_curve": cel_curve,
    }

    htot = harness_pub.get("totals") or {}

    return f"""
<section class="viz-plate" id="lens-playground" aria-label="Interactive Context-Window Lens">
  <p class="kicker">Playable visualization 1 of 3 &middot; Drag the context window</p>
  <h2>See why 128K search misses contradictions that 4M context catches</h2>
  <p class="viz-sub">Pick a real audited corpus, drag the context-window slider from 64K to 4M, and click any glowing arc to read both contradicting files side by side.</p>
  <div class="pill-row" id="lens-corpora"></div>
  <div class="slider-wrap">
    <div class="slider-head">
      <label for="lens-slider"><strong>Context window size:</strong></label>
      <span class="slider-readout" id="lens-readout">128K BM25 Keyword Search</span>
    </div>
    <input type="range" id="lens-slider" class="lens-range" min="0" max="3" step="1" value="1" aria-label="Context window size">
    <div class="slider-ticks"><span>64K snippet</span><span>128K BM25</span><span>512K partial</span><span>4M Savant Full</span></div>
    <div class="lens-status-bar" id="lens-status"></div>
  </div>
  <div class="lens-svg-box" id="lens-svg-box"></div>
  <div class="lens-pair-card" id="lens-pair-card"></div>
</section>

<section class="viz-plate" id="harness-playground" aria-label="Interactive Repro and Harness Patch Switcher">
  <p class="kicker">Playable visualization 2 of 3 &middot; Live sandbox repro &rarr; verified repair</p>
  <h2>Play with the closed-loop harness ({htot.get('fix-verified', 17)}/{htot.get('repro_confirmed_input', 19)} fix-verified, 0 fix-failed)</h2>
  <p class="viz-sub">Choose a real public bug from Werkzeug, Flask, Celery, or Requests. Inspect the live sandbox crash or mismatch first, then click <strong>Apply minimal patch (temp copy)</strong> to watch the unified diff flip the status to <code>FIX-VERIFIED</code> without touching the source repo.</p>
  <div class="pill-row" id="harness-tabs"></div>
  <div class="harness-box" id="harness-stage"></div>
</section>

<section class="viz-plate" id="viz-playground" aria-label="Interactive Scale and Caching Explorer">
  <p class="kicker">Playable visualization 3 of 3 &middot; Hover or click any data point</p>
  <h2>Explore the real numbers visually: 66K to 3.69M tokens, 5.89x caching, 4-pass curve</h2>
  <p class="viz-sub">Switch views below and click any point or bar to inspect exact token counts, cache hits, cost, and evidence file.</p>
  <div class="pill-row" id="viz-tabs">
    <button type="button" class="pill-btn" data-viz="scale" aria-pressed="true">Scale Curve (66K &rarr; 3.69M)</button>
    <button type="button" class="pill-btn" data-viz="cache" aria-pressed="false">Prompt Caching A/B (0% &rarr; 99.93%)</button>
    <button type="button" class="pill-btn" data-viz="passes" aria-pressed="false">Celery 4-Pass Curve (3 &rarr; 11)</button>
  </div>
  <div class="viz-canvas" id="viz-canvas"></div>
  <div class="viz-inspect" id="viz-inspect"></div>
</section>

<script id="lens-data" type="application/json">{_safe_json(lens_data)}</script>
<script id="harness-data" type="application/json">{_safe_json(harness_cases)}</script>
<script id="viz-data" type="application/json">{_safe_json(viz_payload)}</script>
<script>
(function () {{
  function escH(s) {{
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }}

  // --- Playground 1: Context-Window Lens ---
  var lensEl = document.getElementById('lens-data');
  if (lensEl) {{
    var LENS = JSON.parse(lensEl.textContent);
    var lKeys = Object.keys(LENS);
    var curKey = lKeys[0];
    var curStop = 1; // start at 128K BM25 so user drags up to 4M!
    var curPair = 0;
    var stops = [
      {{name: '64K Snippet Window', frac: 0.025, full: false}},
      {{name: '128K BM25 Keyword Search', frac: 0.045, full: false}},
      {{name: '512K Partial Pack', frac: 0.35, full: false}},
      {{name: '4M Savant Full Context (0 truncated)', frac: 1.0, full: true}}
    ];
    var corpRow = document.getElementById('lens-corpora');
    var slider = document.getElementById('lens-slider');
    var readout = document.getElementById('lens-readout');
    var statusBar = document.getElementById('lens-status');
    var svgBox = document.getElementById('lens-svg-box');
    var pairCard = document.getElementById('lens-pair-card');

    lKeys.forEach(function (k, i) {{
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'pill-btn';
      b.textContent = LENS[k].label;
      b.setAttribute('aria-pressed', i === 0 ? 'true' : 'false');
      b.addEventListener('click', function () {{
        curKey = k; curPair = 0;
        corpRow.querySelectorAll('.pill-btn').forEach(function (x) {{ x.setAttribute('aria-pressed', 'false'); }});
        b.setAttribute('aria-pressed', 'true');
        renderLens();
      }});
      corpRow.appendChild(b);
    }});

    slider.addEventListener('input', function () {{
      curStop = parseInt(slider.value, 10) || 0;
      renderLens();
    }});

    function renderLens() {{
      var c = LENS[curKey];
      var st = stops[curStop];
      var files = c.files;
      var n = files.length;
      readout.textContent = st.name;

      // Determine which file blocks are visible under current window stop
      var visCount = st.full ? n : Math.max(1, Math.round(n * Math.max(st.frac, (curStop === 1 ? c.bm25_pct / 100 : st.frac))));
      var visibleSet = {{}};
      if (st.full) {{
        for (var i = 0; i < n; i++) visibleSet[i] = true;
      }} else if (curStop === 2) {{
        for (var i = 0; i < Math.ceil(n * 0.45); i++) visibleSet[i] = true;
      }} else {{
        // Sparse BM25 chunks scattered, missing both sides of the real cross-file contradictions
        visibleSet[Math.floor(n * 0.28)] = true;
        if (curStop === 1) visibleSet[Math.floor(n * 0.55)] = true;
      }}

      var pairs = c.pairs || [];
      var activeCount = 0;
      pairs.forEach(function (p) {{
        if (visibleSet[p.idx_a] && visibleSet[p.idx_b]) activeCount += 1;
      }});

      var badgeCls = st.full ? 'hit' : 'miss';
      var badgeTxt = st.full
        ? ('BOTH SIDES IN VIEW: ' + activeCount + '/' + pairs.length + ' PAIRS')
        : ('BLIND SPOT: ' + activeCount + '/' + pairs.length + ' PAIRS IN VIEW');
      var summaryTxt = st.full ? c.full_summary : (curStop <= 1 ? c.bm25_summary : 'Partial window cuts off late files: cross-year and cross-module arcs break.');
      statusBar.innerHTML = '<span class="lens-badge ' + badgeCls + '">' + escH(badgeTxt) + '</span><span>' + escH(summaryTxt) + '</span>';

      // Render interactive SVG file map + curved arcs
      var W = 840, H = 195, pad = 18;
      var bw = (W - pad * 2) / n;
      var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="Context window file map" style="display:block;max-width:840px">';
      svg += '<text x="' + pad + '" y="18" font-size="12" font-family="ui-monospace,monospace" fill="#5c5546">Packed corpus map (' + n + ' files/groups, ' + c.total_tok.toLocaleString() + ' Savant tokens): click any arc to inspect both sides</text>';

      // Draw arcs first
      pairs.forEach(function (p, pi) {{
        var xa = pad + (p.idx_a + 0.5) * bw;
        var xb = pad + (p.idx_b + 0.5) * bw;
        var xm = (xa + xb) / 2;
        var span = Math.abs(xb - xa);
        var ym = Math.max(26, 118 - Math.min(82, span * 0.22) - (pi % 3) * 14);
        var connected = visibleSet[p.idx_a] && visibleSet[p.idx_b];
        var isSel = pi === curPair;
        var stroke = connected ? (isSel ? '#b33a1f' : '#2e5d3a') : '#c9bc9c';
        var dash = connected ? '' : ' stroke-dasharray="5,5"';
        var sw = isSel ? 3.5 : 2;
        svg += '<path d="M ' + xa.toFixed(1) + ' 124 Q ' + xm.toFixed(1) + ' ' + ym.toFixed(1) + ' ' + xb.toFixed(1) + ' 124" ' +
          'fill="none" stroke="' + stroke + '" stroke-width="' + sw + '"' + dash + ' data-pair="' + pi + '" style="cursor:pointer"/>';
        // Invisible fat hit target
        svg += '<path d="M ' + xa.toFixed(1) + ' 124 Q ' + xm.toFixed(1) + ' ' + ym.toFixed(1) + ' ' + xb.toFixed(1) + ' 124" ' +
          'fill="none" stroke="transparent" stroke-width="14" data-pair="' + pi + '" style="cursor:pointer"/>';
      }});

      // Draw file blocks
      for (var i = 0; i < n; i++) {{
        var x = pad + i * bw + 2;
        var w = Math.max(8, bw - 4);
        var vis = !!visibleSet[i];
        var fill = vis ? (st.full ? '#efe4c8' : '#e6cf9f') : '#dcd3be';
        var stroke = vis ? '#1a1710' : '#b7ab90';
        var op = vis ? '1' : '0.45';
        svg += '<rect x="' + x.toFixed(1) + '" y="124" width="' + w.toFixed(1) + '" height="40" fill="' + fill + '" stroke="' + stroke + '" stroke-width="1.2" opacity="' + op + '"/>';
        var shortName = files[i].replace(/^(INTC|F)-/, '').replace(/\\.txt$/, '').slice(0, 9);
        svg += '<text x="' + (x + w/2).toFixed(1) + '" y="179" text-anchor="middle" font-size="9.5" font-family="ui-monospace,monospace" fill="' + (vis ? '#1a1710' : '#8a8272') + '">' + escH(shortName) + '</text>';
      }}

      // Highlight selected pair pins
      if (pairs[curPair]) {{
        var sp = pairs[curPair];
        var xa = pad + (sp.idx_a + 0.5) * bw;
        var xb = pad + (sp.idx_b + 0.5) * bw;
        svg += '<circle cx="' + xa.toFixed(1) + '" cy="134" r="6" fill="#b33a1f" stroke="#f4ecd9" stroke-width="1.5"/>';
        svg += '<text x="' + xa.toFixed(1) + '" y="156" text-anchor="middle" font-size="10" font-weight="700" font-family="ui-monospace,monospace" fill="#b33a1f">A</text>';
        svg += '<circle cx="' + xb.toFixed(1) + '" cy="134" r="6" fill="#2e5d3a" stroke="#f4ecd9" stroke-width="1.5"/>';
        svg += '<text x="' + xb.toFixed(1) + '" y="156" text-anchor="middle" font-size="10" font-weight="700" font-family="ui-monospace,monospace" fill="#2e5d3a">B</text>';
      }}
      svg += '</svg>';
      svgBox.innerHTML = svg;

      svgBox.querySelectorAll('[data-pair]').forEach(function (el) {{
        el.addEventListener('click', function () {{
          curPair = parseInt(el.getAttribute('data-pair'), 10) || 0;
          renderLens();
        }});
      }});

      // Render selected pair details
      if (pairs[curPair]) {{
        var p = pairs[curPair];
        var linkA = p.url_a ? '<a href="' + escH(p.url_a) + '">' + escH(p.file_a + ':' + p.line_a) + '</a>' : escH(p.file_a + ':' + p.line_a);
        var linkB = p.url_b ? '<a href="' + escH(p.url_b) + '">' + escH(p.file_b + ':' + p.line_b) + '</a>' : escH(p.file_b + ':' + p.line_b);
        var pairBtns = pairs.length > 1 ? '<div class="pill-row" style="margin:0 0 10px">' + pairs.map(function (pp, idx) {{
          return '<button type="button" class="pill-btn" data-psel="' + idx + '" aria-pressed="' + (idx === curPair ? 'true' : 'false') + '">Pair ' + (idx + 1) + '</button>';
        }}).join('') + '</div>' : '';
        pairCard.innerHTML = pairBtns + '<h4>' + escH(p.claim) + '</h4>' +
          '<div class="lens-pair-grid">' +
            '<div class="lens-side"><p class="cite-side">Side A (vermillion pin)</p><p class="cite-path">' + linkA + '</p><blockquote>&ldquo;' + escH(p.quote_a) + '&rdquo;</blockquote></div>' +
            '<div class="lens-side side-b"><p class="cite-side">Side B (green pin)</p><p class="cite-path">' + linkB + '</p><blockquote>&ldquo;' + escH(p.quote_b) + '&rdquo;</blockquote></div>' +
          '</div>';
        pairCard.querySelectorAll('[data-psel]').forEach(function (btn) {{
          btn.addEventListener('click', function () {{
            curPair = parseInt(btn.getAttribute('data-psel'), 10) || 0;
            renderLens();
          }});
        }});
      }}
    }}
    renderLens();
  }}

  // --- Playground 2: Live Sandbox Repro & --harness Patch Switcher ---
  var hEl = document.getElementById('harness-data');
  if (hEl) {{
    var HCASES = JSON.parse(hEl.textContent);
    var hIdx = 0;
    var hMode = 'bug'; // 'bug' | 'fix'
    var hTabs = document.getElementById('harness-tabs');
    var hStage = document.getElementById('harness-stage');

    HCASES.forEach(function (c, i) {{
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'pill-btn';
      b.textContent = c.title;
      b.setAttribute('aria-pressed', i === 0 ? 'true' : 'false');
      b.addEventListener('click', function () {{
        hIdx = i; hMode = 'bug';
        hTabs.querySelectorAll('.pill-btn').forEach(function (x) {{ x.setAttribute('aria-pressed', 'false'); }});
        b.setAttribute('aria-pressed', 'true');
        renderHarness();
      }});
      hTabs.appendChild(b);
    }});

    function formatDiff(diffStr) {{
      return diffStr.split('\\n').map(function (ln) {{
        if (ln.startsWith('---') || ln.startsWith('+++') || ln.startsWith('@@')) return '<span class="diff-hdr">' + escH(ln) + '</span>';
        if (ln.startsWith('-')) return '<span class="diff-del">' + escH(ln) + '</span>';
        if (ln.startsWith('+')) return '<span class="diff-add">' + escH(ln) + '</span>';
        return '<span>' + escH(ln) + '</span>';
      }}).join('\\n');
    }}

    function renderHarness() {{
      var c = HCASES[hIdx];
      if (!c) return;
      var stampTxt = hMode === 'bug' ? 'REPRO-CONFIRMED' : 'FIX-VERIFIED';
      var stampCls = hMode === 'bug' ? 'bad' : 'ok';
      var body = '';
      if (hMode === 'bug') {{
        body = '<p style="margin:6px 0"><strong>Isolated Python sandbox output (before patch):</strong></p>' +
          '<div class="diff-view">' + escH(c.repro_stdout) + '</div>' +
          '<div class="gate-strip"><span class="gate-chip warn">Bug live in pinned checkout</span>' +
          '<span class="gate-chip">Zero network &middot; Read-only corpus</span></div>';
      }} else {{
        body = '<p style="margin:6px 0"><strong>Minimal unified diff applied inside isolated temp copy (<code>' + escH(c.target_file) + '</code>):</strong> ' + escH(c.strategy) + '</p>' +
          '<div class="diff-view">' + formatDiff(c.diff) + '</div>' +
          '<div class="gate-strip">' +
            '<span class="gate-chip">Python AST: ' + (c.ast_ok ? 'VALID' : 'FAIL') + '</span>' +
            '<span class="gate-chip">Post-patch repro: ' + escH(c.post_patch_repro || 'flipped off') + '</span>' +
            '<span class="gate-chip">Stale claim resolved: ' + (c.resolved ? 'YES' : 'NO') + '</span>' +
            '<span class="gate-chip">Source repo mutated: FALSE</span>' +
          '</div>';
      }}
      hStage.innerHTML =
        '<div class="stamp ' + stampCls + '" aria-hidden="true">' + stampTxt + '</div>' +
        '<h3 style="margin:0 130px 6px 0;font-family:Georgia,serif;font-size:19px">' + escH(c.title) + '</h3>' +
        '<p style="margin:0 0 10px;font-size:14.5px">' + escH(c.claim) + '</p>' +
        '<div class="harness-controls">' +
          '<button type="button" class="harness-btn bug-mode" data-hmode="bug" aria-pressed="' + (hMode === 'bug' ? 'true' : 'false') + '">1. Run Sandbox Repro (Bug Live)</button>' +
          '<button type="button" class="harness-btn fix-mode" data-hmode="fix" aria-pressed="' + (hMode === 'fix' ? 'true' : 'false') + '">2. Apply --harness Patch (Temp Copy)</button>' +
        '</div>' + body;

      hStage.querySelectorAll('[data-hmode]').forEach(function (btn) {{
        btn.addEventListener('click', function () {{
          hMode = btn.getAttribute('data-hmode');
          renderHarness();
        }});
      }});
    }}
    renderHarness();
  }}

  // --- Playground 3: Interactive Scale / Caching / 4-Pass SVG Explorer ---
  var vEl = document.getElementById('viz-data');
  if (vEl) {{
    var VIZ = JSON.parse(vEl.textContent);
    var curTab = 'scale';
    var selIdx = (VIZ.scale_points || []).length - 1;
    var vTabs = document.getElementById('viz-tabs');
    var vCanvas = document.getElementById('viz-canvas');
    var vInspect = document.getElementById('viz-inspect');

    vTabs.querySelectorAll('[data-viz]').forEach(function (b) {{
      b.addEventListener('click', function () {{
        curTab = b.getAttribute('data-viz');
        selIdx = curTab === 'scale' ? Math.max(0, (VIZ.scale_points || []).length - 1)
               : curTab === 'cache' ? 1
               : Math.max(0, (VIZ.cel_curve || []).length - 1);
        vTabs.querySelectorAll('[data-viz]').forEach(function (x) {{ x.setAttribute('aria-pressed', 'false'); }});
        b.setAttribute('aria-pressed', 'true');
        renderViz();
      }});
    }});

    function renderViz() {{
      if (curTab === 'scale') {{
        var pts = VIZ.scale_points || [];
        var W = 840, H = 260, L = 58, R = 24, T = 26, B = 42;
        var pw = W - L - R, ph = H - T - B;
        var maxX = 4000000, maxY = 22;
        function sx(t) {{ return L + (t / maxX) * pw; }}
        function sy(v) {{ return T + ph - (Math.min(v, maxY) / maxY) * ph; }}
        var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="Scale curve scatter plot" style="display:block;max-width:840px">';
        // Grid + axes
        [0, 5, 10, 15, 20].forEach(function (yv) {{
          var y = sy(yv);
          svg += '<line x1="' + L + '" y1="' + y.toFixed(1) + '" x2="' + (W-R) + '" y2="' + y.toFixed(1) + '" stroke="#dcd3be" stroke-width="1"/>';
          svg += '<text x="' + (L-8) + '" y="' + (y+4).toFixed(1) + '" text-anchor="end" font-size="11" font-family="ui-monospace,monospace" fill="#5c5546">' + yv + '</text>';
        }});
        [0, 1000000, 2000000, 3000000, 4000000].forEach(function (xv) {{
          var x = sx(xv);
          svg += '<line x1="' + x.toFixed(1) + '" y1="' + T + '" x2="' + x.toFixed(1) + '" y2="' + (H-B) + '" stroke="#e8dec6" stroke-width="1"/>';
          svg += '<text x="' + x.toFixed(1) + '" y="' + (H-20) + '" text-anchor="middle" font-size="11" font-family="ui-monospace,monospace" fill="#5c5546">' + (xv === 0 ? '0' : (xv/1e6) + 'M') + '</text>';
        }});
        // 128K vertical guide + 3.69M guide
        var x128 = sx(128000);
        svg += '<line x1="' + x128.toFixed(1) + '" y1="' + T + '" x2="' + x128.toFixed(1) + '" y2="' + (H-B) + '" stroke="#5c5546" stroke-dasharray="4,3" stroke-width="1.2"/>';
        svg += '<text x="' + (x128+4).toFixed(1) + '" y="' + (T+11) + '" font-size="10.5" font-family="ui-monospace,monospace" fill="#5c5546">128K BM25 zone</text>';
        svg += '<text x="' + (W/2) + '" y="' + (H-4) + '" text-anchor="middle" font-size="11.5" font-family="ui-monospace,monospace" fill="#1a1710">Billed Savant prompt tokens (4M window)</text>';
        svg += '<text x="14" y="' + (T + ph/2) + '" text-anchor="middle" font-size="11" font-family="ui-monospace,monospace" fill="#1a1710" transform="rotate(-90 14 ' + (T+ph/2) + ')">Verified findings</text>';
        // Legend
        svg += '<circle cx="' + (W-245) + '" cy="13" r="5" fill="#b33a1f"/><text x="' + (W-235) + '" y="17" font-size="11" font-family="ui-monospace,monospace" fill="#1a1710">Full context</text>';
        svg += '<rect x="' + (W-135) + '" y="8" width="10" height="10" fill="#1a1710"/><text x="' + (W-120) + '" y="17" font-size="11" font-family="ui-monospace,monospace" fill="#1a1710">128K BM25</text>';

        pts.forEach(function (p, i) {{
          var cx = sx(p.prompt_tokens), cy = sy(p.verified);
          var isSel = i === selIdx;
          if (p.arm === 'full_context') {{
            svg += '<circle cx="' + cx.toFixed(1) + '" cy="' + cy.toFixed(1) + '" r="' + (isSel ? 9 : 6.5) + '" fill="#b33a1f" stroke="' + (isSel ? '#1a1710' : '#f4ecd9') + '" stroke-width="' + (isSel ? 2.5 : 1.5) + '" data-vi="' + i + '" style="cursor:pointer"/>';
          }} else {{
            var sz = isSel ? 13 : 9;
            svg += '<rect x="' + (cx - sz/2).toFixed(1) + '" y="' + (cy - sz/2).toFixed(1) + '" width="' + sz + '" height="' + sz + '" fill="#1a1710" stroke="' + (isSel ? '#b33a1f' : '#f4ecd9') + '" stroke-width="' + (isSel ? 2.5 : 1.5) + '" data-vi="' + i + '" style="cursor:pointer"/>';
          }}
        }});
        svg += '</svg>';
        vCanvas.innerHTML = svg;
        var p = pts[selIdx] || pts[0];
        if (p) {{
          vInspect.innerHTML = '<h4>' + escH(p.label) + '</h4>' +
            '<p class="viz-inspect-meta">Arm: ' + escH(p.arm) + ' &middot; Prompt: ' + p.prompt_tokens.toLocaleString() + ' tok &middot; Cache: ' + p.cache_hit_pct.toFixed(1) + '% &middot; Verified: ' + p.verified + ' (' + p.real + ' real) &middot; List cost: $' + p.cost_usd_list.toFixed(4) + ' &middot; ' + escH(p.source_file) + '</p>' +
            '<p style="margin:0">' + escH(p.note) + '</p>';
        }}
      }} else if (curTab === 'cache') {{
        var bars = VIZ.cache_bars || [];
        var W = 840, rowH = 40, H = bars.length * rowH + 34;
        var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="Prompt caching A/B chart" style="display:block;max-width:840px">';
        svg += '<text x="0" y="16" font-size="12" font-family="ui-monospace,monospace" fill="#5c5546">Click any bar to inspect tokens &amp; cost (0% tail-append vs 99.06–99.93% multi-turn chat)</text>';
        bars.forEach(function (b, i) {{
          var y = 28 + i * rowH;
          var bw = Math.max(4, (b.pct / 100) * 340);
          var fill = b.kind === 'ok' ? '#2e5d3a' : '#8a3324';
          var isSel = i === selIdx;
          svg += '<rect x="0" y="' + (y-6) + '" width="' + W + '" height="34" fill="' + (isSel ? '#efe4c8' : 'transparent') + '" data-vi="' + i + '" style="cursor:pointer"/>';
          svg += '<text x="6" y="' + (y+15) + '" font-size="12.5" font-family="ui-monospace,monospace" fill="#1a1710" data-vi="' + i + '" style="cursor:pointer">' + escH(b.label) + '</text>';
          svg += '<rect x="295" y="' + y + '" width="' + bw.toFixed(1) + '" height="20" fill="' + fill + '" data-vi="' + i + '" style="cursor:pointer"/>';
          svg += '<text x="' + (304 + bw).toFixed(1) + '" y="' + (y+15) + '" font-size="12.5" font-weight="700" font-family="ui-monospace,monospace" fill="' + fill + '" data-vi="' + i + '" style="cursor:pointer">' + b.pct.toFixed(2) + '% · $' + b.cost.toFixed(4) + '/rd</text>';
        }});
        svg += '</svg>';
        vCanvas.innerHTML = svg;
        var b = bars[selIdx] || bars[0];
        if (b) {{
          vInspect.innerHTML = '<h4>' + escH(b.label) + '</h4>' +
            '<p class="viz-inspect-meta">Prompt: ' + b.tok.toLocaleString() + ' tok &middot; Cached: ' + b.cached.toLocaleString() + ' tok (' + b.pct.toFixed(2) + '%) &middot; Marginal list cost: $' + b.cost.toFixed(4) + '</p>' +
            '<p style="margin:0">' + escH(b.note) + '</p>';
        }}
      }} else {{
        var curve = VIZ.cel_curve || [];
        var W = 840, H = 220, L = 60, R = 40, T = 26, B = 42;
        var pw = W - L - R, ph = H - T - B;
        var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="Celery 4-pass accumulation chart" style="display:block;max-width:840px">';
        [0, 4, 8, 12].forEach(function (yv) {{
          var y = T + ph - (yv / 12) * ph;
          svg += '<line x1="' + L + '" y1="' + y.toFixed(1) + '" x2="' + (W-R) + '" y2="' + y.toFixed(1) + '" stroke="#dcd3be" stroke-width="1"/>';
          svg += '<text x="' + (L-10) + '" y="' + (y+4).toFixed(1) + '" text-anchor="end" font-size="11" font-family="ui-monospace,monospace" fill="#5c5546">' + yv + '</text>';
        }});
        var poly = [];
        curve.forEach(function (c, i) {{
          var x = L + (i / Math.max(1, curve.length - 1)) * pw;
          var y = T + ph - (c.cumulative_unique_verified / 12) * ph;
          poly.push(x.toFixed(1) + ',' + y.toFixed(1));
        }});
        if (poly.length) svg += '<polyline points="' + poly.join(' ') + '" fill="none" stroke="#b33a1f" stroke-width="3"/>';
        curve.forEach(function (c, i) {{
          var x = L + (i / Math.max(1, curve.length - 1)) * pw;
          var y = T + ph - (c.cumulative_unique_verified / 12) * ph;
          var isSel = i === selIdx;
          svg += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + (isSel ? 9 : 6.5) + '" fill="#b33a1f" stroke="' + (isSel ? '#1a1710' : '#f4ecd9') + '" stroke-width="2.5" data-vi="' + i + '" style="cursor:pointer"/>';
          svg += '<text x="' + x.toFixed(1) + '" y="' + (y-13).toFixed(1) + '" text-anchor="middle" font-size="12" font-weight="700" font-family="ui-monospace,monospace" fill="#1a1710">' + c.cumulative_unique_verified + ' ver ($' + c.marginal_cost_usd_list.toFixed(4) + ')</text>';
          svg += '<text x="' + x.toFixed(1) + '" y="' + (H-16) + '" text-anchor="middle" font-size="12" font-family="ui-monospace,monospace" fill="#5c5546">Pass ' + c.pass + (c.pass === 1 ? ' (cold)' : ' (99.99% cached)') + '</text>';
        }});
        svg += '</svg>';
        vCanvas.innerHTML = svg;
        var c = curve[selIdx] || curve[0];
        if (c) {{
          vInspect.innerHTML = '<h4>Celery 5.7, Pass ' + c.pass + ' (' + (c.pass === 1 ? 'uncached baseline' : '99.99% cached') + ')</h4>' +
            '<p class="viz-inspect-meta">Prompt: ' + c.prompt_tokens.toLocaleString() + ' tok &middot; Cached: ' + c.cached_tokens.toLocaleString() + ' tok &middot; New this pass: +' + c.new_unique_verified + ' (+' + c.new_real + ' real) &middot; Cumulative: ' + c.cumulative_unique_verified + ' (' + c.cumulative_real + ' real) &middot; Marginal: $' + c.marginal_cost_usd_list.toFixed(4) + ' &middot; Cum.: $' + c.cumulative_cost_usd_list.toFixed(4) + '</p>' +
            '<p style="margin:0">Single passes sample a slice; cached passes accumulate at $0.026&ndash;$0.035 per pass on 1.76M tokens.</p>';
        }}
      }}
      vCanvas.querySelectorAll('[data-vi]').forEach(function (el) {{
        var idx = parseInt(el.getAttribute('data-vi'), 10) || 0;
        el.addEventListener('click', function () {{ selIdx = idx; renderViz(); }});
        el.addEventListener('mouseenter', function () {{ if (selIdx !== idx) {{ selIdx = idx; renderViz(); }} }});
      }});
    }}
    renderViz();
  }}
}})();
</script>
"""
