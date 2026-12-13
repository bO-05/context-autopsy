#!/usr/bin/env python3
"""Stdlib-only SEC EDGAR public-domain corpus fetcher, cleaner, and BM25 ablation.

Fetches multi-year Form 10-K and DEF 14A filings directly from sec.gov,
strips HTML/iXBRL markup into clean line-indexed plain text files suitable
for Context Autopsy's general folder preset (`--preset folder`), and records
exact clickable sec.gov Archive URLs in `sec_manifest.json`.

Also supports a controlled 128K BM25 retrieval ablation over the exact same
packed archive using generic corporate-disclosure queries fixed before
inspecting retrieval coverage (zero issuer-specific keywords).

Stdlib only. Live Savant runs require SUBQ_API_KEY in the environment.
"""
from __future__ import annotations

import argparse
import gzip
import html
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import time
import urllib.request
from collections import Counter

import ablation
import context_autopsy
import packer
import savant_client

DEFAULT_USER_AGENT = "ContextAutopsyResearch research@contextautopsy.org"

# Generic corporate-disclosure queries derived solely from standard 10-K and
# DEF 14A contradiction categories. Fixed before measuring retrieval coverage;
# deliberately zero company-specific, product-specific, or ticker keywords.
SEC_GENERIC_QUERIES = [
    "reportable segments operating segment reorganization financial reporting",
    "quarterly cash dividend suspended reduced capital allocation policy",
    "long-term target guidance production schedule roadmap timeline delayed",
    "executive compensation performance metric annual bonus incentive target",
    "restructuring plan workforce reduction headcount cost savings target",
    "divestiture spin-off strategic transaction acquisition subsidiary sale",
    "risk factor litigation regulatory compliance material weakness disclosure",
    "capital expenditures gross margin revenue outlook fiscal year commitment",
]

_BLOCK_TAGS = {
    "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "br", "hr", "section", "article", "blockquote", "header", "footer",
    "table", "thead", "tbody", "tfoot", "ul", "ol", "dl", "dt", "dd",
}
_CELL_TAGS = {"td", "th"}
_SKIP_TAGS = {"script", "style", "noscript", "title", "ix:header", "ix:hidden"}
_HIDDEN_STYLE_RE = re.compile(r"display\s*:\s*none", re.IGNORECASE)
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_PIPE_CLEAN_RE = re.compile(r"(?:\s*\|\s*){2,}")


class _SECHTMLCleaner(HTMLParser):
    """Stream HTML/iXBRL into clean paragraph and table-row lines."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._skip_stack: list[str] = []
        self._lines: list[str] = []
        self._cur: list[str] = []
        self._in_cell = False

    def _flush(self) -> None:
        if not self._cur:
            return
        raw = "".join(self._cur)
        self._cur.clear()
        text = html.unescape(raw).replace("\xa0", " ").replace("\u200b", "")
        text = _WS_RE.sub(" ", text).strip()
        text = _PIPE_CLEAN_RE.sub(" | ", text).strip(" |")
        if not text:
            return
        # Drop bare page numbers or solitary decorative punctuation.
        if re.fullmatch(r"[-–—=_*•·\s\d]{1,6}", text):
            return
        self._lines.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self._skip_stack:
            if t in _SKIP_TAGS or t == self._skip_stack[-1]:
                self._skip_stack.append(t)
            return
        style = ""
        for k, v in attrs:
            if k and k.lower() == "style" and v:
                style = v
                break
        if t in _SKIP_TAGS or (style and _HIDDEN_STYLE_RE.search(style)):
            self._skip_stack.append(t)
            return
        if t in _BLOCK_TAGS:
            self._flush()
        elif t in _CELL_TAGS:
            if self._cur and not self._cur[-1].endswith(" | "):
                self._cur.append(" | ")
            self._in_cell = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._skip_stack:
            if t == self._skip_stack[-1]:
                self._skip_stack.pop()
            return
        if t in _BLOCK_TAGS:
            self._flush()
        elif t in _CELL_TAGS:
            self._in_cell = False

    def handle_data(self, data: str) -> None:
        if self._skip_stack:
            return
        if data:
            self._cur.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self._skip_stack:
            self._cur.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self._skip_stack:
            self._cur.append(f"&#{name};")

    def get_lines(self) -> list[str]:
        self._flush()
        return self._lines


def clean_sec_html(raw_html: str) -> str:
    """Convert raw SEC EDGAR HTML/iXBRL into clean line-indexed plain text."""
    parser = _SECHTMLCleaner()
    parser.feed(raw_html)
    parser.close()
    lines = parser.get_lines()
    # Collapse exact adjacent duplicate lines (e.g., repeated running headers).
    deduped: list[str] = []
    for line in lines:
        if deduped and line == deduped[-1] and len(line) < 120:
            continue
        deduped.append(line)
    return "\n".join(deduped) + ("\n" if deduped else "")


def _sec_get(url: str, user_agent: str = DEFAULT_USER_AGENT) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept-Encoding": "gzip",
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = resp.read()
        if resp.headers.get("Content-Encoding", "").lower() == "gzip":
            data = gzip.decompress(data)
        return data


def build_sec_url(cik: str, accession: str, primary_doc: str) -> str:
    cik_num = str(int(cik))
    acc_clean = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_clean}/{primary_doc}"


def fetch_sec_archive(
    cik: str,
    out_dir: Path,
    *,
    ticker: str = "",
    forms: tuple[str, ...] = ("10-K", "DEF 14A"),
    min_year: int = 2020,
    max_filings: int = 14,
    user_agent: str = DEFAULT_USER_AGENT,
    delay_s: float = 0.25,
) -> dict:
    """Fetch and clean multi-year SEC EDGAR filings into out_dir/filings/."""
    cik_padded = str(int(cik)).zfill(10)
    sub_url = f"https://data.sec.gov/submissions/CIK{cik_padded}.json"
    submissions = json.loads(_sec_get(sub_url, user_agent=user_agent).decode("utf-8"))
    entity_name = submissions.get("name") or ticker or cik_padded
    tickers = submissions.get("tickers") or []
    ticker_label = (ticker or (tickers[0] if tickers else cik_padded)).upper()

    recent = submissions["filings"]["recent"]
    selected = []
    for form, fdate, rdate, acc, doc in zip(
        recent["form"],
        recent["filingDate"],
        recent["reportDate"],
        recent["accessionNumber"],
        recent["primaryDocument"],
    ):
        if form not in forms:
            continue
        if int(fdate[:4]) < min_year:
            continue
        selected.append({
            "form": form,
            "filing_date": fdate,
            "report_date": rdate,
            "accession": acc,
            "primary_document": doc,
            "sec_url": build_sec_url(cik_padded, acc, doc),
        })
        if len(selected) >= max_filings:
            break

    # Chronological order (oldest first) for clean multi-year packing.
    selected.sort(key=lambda r: (r["filing_date"], r["form"]))

    filings_dir = out_dir / "filings"
    filings_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for item in selected:
        form_slug = item["form"].replace(" ", "")
        fname = f"{ticker_label}-{item['filing_date']}-{form_slug}.txt"
        dest = filings_dir / fname
        if dest.exists() and dest.stat().st_size > 1000:
            cleaned = dest.read_text(encoding="utf-8")
        else:
            raw_bytes = _sec_get(item["sec_url"], user_agent=user_agent)
            raw_html = raw_bytes.decode("utf-8", errors="replace")
            header = (
                f"SEC EDGAR Filing | Entity: {entity_name} ({ticker_label}) | "
                f"CIK: {cik_padded} | Form: {item['form']} | "
                f"Filed: {item['filing_date']} | Report Date: {item['report_date'] or 'N/A'} | "
                f"Accession: {item['accession']} | Source: {item['sec_url']}\n"
            )
            cleaned = header + clean_sec_html(raw_html)
            dest.write_text(cleaned, encoding="utf-8")
            time.sleep(delay_s)
        lines = cleaned.splitlines()
        records.append({
            **item,
            "filename": fname,
            "lines": len(lines),
            "chars": len(cleaned),
            "est_tokens": packer.estimate_tokens(cleaned),
        })

    manifest = {
        "entity_name": entity_name,
        "ticker": ticker_label,
        "cik": cik_padded,
        "forms": list(forms),
        "min_year": min_year,
        "filings_count": len(records),
        "filings": records,
    }
    (out_dir / "sec_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def build_bm25_subset_with_queries(
    corpus_text: str,
    queries: list[str],
    *,
    budget_tokens: int = 128_000,
    chunk_lines: int = 80,
) -> tuple[str, dict]:
    """Select top-scoring BM25 chunks across fixed generic queries up to budget."""
    files = ablation.parse_corpus(corpus_text)
    chunks = ablation.chunk_corpus(files, chunk_lines=chunk_lines)
    docs = [ablation.TOKEN_RE.findall(c["text"].lower()) for c in chunks]
    df = Counter()
    for d in docs:
        df.update(set(d))
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / max(n, 1)

    best_score: dict[int, float] = {}
    for q in queries:
        qterms = ablation.TOKEN_RE.findall(q.lower())
        scored = []
        for idx, d in enumerate(docs):
            tf = Counter(d)
            score = 0.0
            for t in qterms:
                if t not in tf:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                denom = tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl)
                score += idf * tf[t] * 2.5 / denom
            if score > 0:
                scored.append((score, idx))
        scored.sort(reverse=True)
        for sc, idx in scored[:80]:
            if sc > best_score.get(idx, 0.0):
                best_score[idx] = sc

    ranked_indices = sorted(
        best_score.keys(), key=lambda i: best_score[i], reverse=True
    )
    selected_idx: list[int] = []
    used_tokens = 0
    for idx in ranked_indices:
        ch = chunks[idx]
        rendered_one = ablation.render_chunks([ch])
        est = packer.estimate_tokens(rendered_one)
        if used_tokens + est > budget_tokens and selected_idx:
            continue
        selected_idx.append(idx)
        used_tokens += est
        if used_tokens >= budget_tokens:
            break

    selected_idx.sort()
    selected_chunks = [chunks[i] for i in selected_idx]
    packed_subset = ablation.render_chunks(selected_chunks)
    files_covered = sorted({c["path"] for c in selected_chunks})
    stats = {
        "budget_tokens": budget_tokens,
        "est_tokens_used": packer.estimate_tokens(packed_subset),
        "chunks_total": len(chunks),
        "chunks_selected": len(selected_chunks),
        "files_covered": len(files_covered),
        "char_fraction": round(len(packed_subset) / max(1, len(corpus_text)), 4),
        "queries": list(queries),
        "selected_ranges": [
            {
                "path": c["path"],
                "start": c["lines"][0][0],
                "end": c["lines"][-1][0],
            }
            for c in selected_chunks if c.get("lines")
        ],
    }
    return packed_subset, stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_fetch = sub.add_parser("fetch", help="Fetch and clean SEC EDGAR filings")
    p_fetch.add_argument("--cik", required=True, help="SEC CIK (e.g. 0000050863)")
    p_fetch.add_argument("--ticker", default="", help="Optional ticker label")
    p_fetch.add_argument("--min-year", type=int, default=2020)
    p_fetch.add_argument("--max-filings", type=int, default=14)
    p_fetch.add_argument("--out", required=True, help="Output directory")
    p_fetch.add_argument("--user-agent", default=DEFAULT_USER_AGENT)

    p_ab = sub.add_parser("ablation", help="Run controlled 128K BM25 ablation on SEC filings folder")
    p_ab.add_argument("filings_dir", help="Path to cleaned filings/ directory")
    p_ab.add_argument("--full-budget", type=int, default=packer.DEFAULT_BUDGET_TOKENS)
    p_ab.add_argument("--bm25-budget", type=int, default=128_000)
    p_ab.add_argument("--passes", type=int, default=2)
    p_ab.add_argument("--model", default=savant_client.DEFAULT_MODEL)
    p_ab.add_argument("--reasoning", default="low")
    p_ab.add_argument("--out", required=True)
    p_ab.add_argument("--dry-run", action="store_true")

    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        manifest = fetch_sec_archive(
            a.cik, Path(a.out), ticker=a.ticker,
            min_year=a.min_year, max_filings=a.max_filings,
            user_agent=a.user_agent,
        )
        total_est = sum(f["est_tokens"] for f in manifest["filings"])
        total_lines = sum(f["lines"] for f in manifest["filings"])
        print(
            f"fetched {manifest['filings_count']} filings for "
            f"{manifest['entity_name']} ({manifest['ticker']}): "
            f"{total_lines:,} lines, ~{total_est:,} est. tokens"
        )
        return 0

    filings_dir = Path(a.filings_dir).resolve()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    packed = packer.pack_folder(filings_dir, budget_tokens=a.full_budget, exclude=[out])
    subset_text, subset_stats = build_bm25_subset_with_queries(
        packed.corpus_text, SEC_GENERIC_QUERIES, budget_tokens=a.bm25_budget,
    )
    print(
        f"full pack: {packed.manifest['files_included']} files, "
        f"~{packed.manifest['est_tokens_used']:,} est. tokens, "
        f"truncated={sum(1 for x in packed.manifest['included'] if x['truncated'])}"
    )
    print(
        f"bm25 subset: {subset_stats['chunks_selected']}/{subset_stats['chunks_total']} chunks "
        f"({subset_stats['files_covered']} files, {subset_stats['char_fraction']*100:.2f}% chars, "
        f"~{subset_stats['est_tokens_used']:,} est. tokens)"
    )
    (out / "bm25_subset_stats.json").write_text(json.dumps(subset_stats, indent=2) + "\n")
    if a.dry_run:
        return 0
    multi = context_autopsy.run_passes(
        filings_dir, subset_text, passes=a.passes, preset="folder",
        model=a.model, reasoning=a.reasoning, max_retries=2,
        manifest=packed.manifest,
    )
    (out / "bm25_passes_summary.json").write_text(
        json.dumps(multi["passes_summary"], indent=2) + "\n"
    )
    (out / "bm25_verified.json").write_text(
        json.dumps(multi["union_report"], indent=2) + "\n"
    )
    ps = multi["passes_summary"]
    print(
        f"BM25 128K --passes {a.passes}: completed={ps['passes_completed']}/{ps['passes_requested']}, "
        f"prompt_tokens={ps['total_usage']['prompt_tokens']:,}, "
        f"cost=${ps['total_cost_usd_list']:.4f}, union={multi['union_report']['counts']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
