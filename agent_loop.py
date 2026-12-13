"""Bounded follow-up audit agent loop and cited knowledge-base writer (`autopsy-kb/`).

After initial `--passes N` complete and pass deterministic verification,
`--agent` generates targeted follow-up audit questions from verified findings,
runs bounded cached follow-up Savant passes over the exact same corpus prefix
(preserving ~99.9% prompt caching), verifies every new finding deterministically,
tracks every round in a cumulative ledger with strict round and `--max-cost`
stopping rules, and writes dated, cross-linked, cited Markdown knowledge notes
to `autopsy-kb/`.

Stdlib only.
"""
from __future__ import annotations

from datetime import date as _date
import json
from pathlib import Path
import re

import context_autopsy
import prompt as prompt_mod
import savant_client
import verifier

DEFAULT_AGENT_ROUNDS = 2
DEFAULT_MAX_QUESTIONS = 4


def _slugify(text: str, max_len: int = 44) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "finding"


def generate_followup_questions(
    verified_entries: list[dict],
    *,
    rejected_entries: list[dict] | None = None,
    asked_keys: set[str] | None = None,
    max_questions: int = DEFAULT_MAX_QUESTIONS,
) -> list[dict]:
    """Deterministically derive concrete follow-up audit questions from
    verified findings (and rejected leads when verified seeds are scarce)
    without repeating previously asked targets."""
    seen = set(asked_keys or set())
    questions: list[dict] = []

    for idx, entry in enumerate(verified_entries):
        f = entry.get("finding") or {}
        ctype = f.get("contradiction_type") or "other"
        cites = f.get("citations") or []
        files = sorted({str(c.get("path") or "") for c in cites if c.get("path")})
        entity = f.get("entity_id") or f.get("tic_id") or ""
        claim_short = str(f.get("claim") or "")[:140]
        if not files:
            continue

        # Build a targeted question key so repeated rounds explore fresh angles.
        anchors = sorted(
            f"{c.get('path')}:{c.get('line')}" for c in cites if c.get("path")
        )
        q_key = f"{ctype}|{'|'.join(anchors[:2])}|{entity.lower()}"
        if q_key in seen:
            continue
        seen.add(q_key)

        file_list = ", ".join(files[:3])
        if ctype in ("code_vs_docs", "status_conflict"):
            focus = (
                f"Following up on the verified {ctype} across {file_list} "
                f"({claim_short}): check whether other docs, changelogs, "
                f"migration guides, tests, or sibling modules still rely on "
                f"the superseded behaviour, deprecated symbol, or stale default."
            )
        elif ctype == "number_drift":
            focus = (
                f"Following up on the verified numeric drift across {file_list} "
                f"({claim_short}): check whether related tables, thresholds, "
                f"targets, or summary claims elsewhere in the corpus repeat "
                f"either conflicting figure or contradict adjacent quantities."
            )
        else:
            focus = (
                f"Following up on the verified {ctype} across {file_list} "
                f"({claim_short}): check whether linked records, downstream "
                f"references, or later dated files introduce additional "
                f"unretracted contradictions on the same subject."
            )

        questions.append({
            "key": q_key,
            "seed_finding_index": idx,
            "seed_files": files,
            "question": focus,
        })
        if len(questions) >= max_questions:
            break

    # If verified seeds did not fill max_questions, seed recovery/follow-up
    # questions from verifier-rejected leads so a 0-verified initial pass
    # still recovers real contradictions whose citations were slightly off.
    if len(questions) < max_questions and rejected_entries:
        for idx, entry in enumerate(rejected_entries):
            f = entry.get("finding") or {}
            cites = f.get("citations") or []
            files = sorted({str(c.get("path") or "") for c in cites if c.get("path")})
            claim_short = str(f.get("claim") or "")[:140]
            q_key = f"rejected|{'|'.join(files[:2])}|{_slugify(claim_short, 24)}"
            if q_key in seen:
                continue
            seen.add(q_key)
            file_list = ", ".join(files[:3]) or "the packed corpus"
            questions.append({
                "key": q_key,
                "seed_finding_index": -(idx + 1),
                "seed_files": files,
                "question": (
                    f"Re-verify the rejected candidate across {file_list} "
                    f"({claim_short}) using exact filenames, `N|` line numbers, "
                    f"and verbatim quotes from the corpus, and surface any "
                    f"additional cross-file contradictions on related topics."
                ),
            })
            if len(questions) >= max_questions:
                break

    return questions


def _rejection_context_hint(root: Path | dict[str, Path] | None, entry: dict) -> str:
    """Read-only diagnostic hint for a rejected finding: shows the actual text
    at a mismatched line (like a compiler error) so the model can correct
    off-by-N line slips on dense multi-thousand-line files while the
    deterministic verifier remains strictly exact."""
    if root is None:
        return ""
    f = entry.get("finding") or {}
    hints: list[str] = []
    for c in (f.get("citations") or [])[:3]:
        rel = str(c.get("path") or "")
        ln = c.get("line")
        quote = str(c.get("quote") or "")
        if not rel or not isinstance(ln, int):
            continue
        p = None
        if isinstance(root, dict):
            parts = rel.split("/", 1)
            if len(parts) == 2 and parts[0] in root:
                p = root[parts[0]] / parts[1]
        else:
            p = Path(root) / rel
        if p is None or not p.is_file():
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        if 1 <= ln <= len(lines) and quote and quote.lower() not in lines[ln - 1].lower():
            qnorm = re.sub(r"\s+", " ", quote).strip().lower()
            # Check exact verbatim substring location in the same file.
            matches = [
                i + 1 for i, text in enumerate(lines)
                if qnorm and qnorm in re.sub(r"\s+", " ", text).lower()
            ]
            if matches:
                hints.append(
                    f"{rel}:{ln} did not contain quote (exact text appears on line {matches[0]})"
                )
            else:
                hints.append(f"{rel}:{ln} actually reads {lines[ln - 1][:90]!r}")
    return "; ".join(hints)


def build_agent_followup_messages(
    corpus_text: str,
    prior_verified: list[dict],
    questions: list[dict],
    round_idx: int,
    *,
    prior_rejected: list[dict] | None = None,
    corpus_root: Path | dict[str, Path] | None = None,
    preset: str = "folder",
) -> list[dict]:
    """Build multi-turn follow-up messages keeping msgs[0..1] byte-identical to
    the initial pass so Savant's prefix cache activates on the full corpus."""
    msgs = prompt_mod.build_messages(corpus_text, preset=preset)

    prior_findings_json = json.dumps(
        {
            "findings": [entry.get("finding") or {} for entry in prior_verified],
            "audit_summary": (
                f"{len(prior_verified)} verified finding(s) recorded before "
                f"agent round {round_idx}."
            ),
        },
        ensure_ascii=False,
    )

    followup = [
        f"AGENT FOLLOW-UP AUDIT ROUND {round_idx}:",
        "The verified findings in your previous response are already recorded. "
        "Do NOT repeat them. Using the full corpus in the first user message, "
        "investigate the targeted follow-up questions below and return ONLY "
        "genuinely new (or citation-corrected) cross-file contradictions in the exact JSON schema.",
        "",
        "Targeted follow-up audit questions:",
    ]
    for i, q in enumerate(questions, 1):
        followup.append(f"  Q{i}. {q['question']}")

    if prior_rejected:
        followup += [
            "",
            "Earlier verifier rejections (fix exact filenames, `N|` line numbers, "
            "and verbatim quotes from the corpus if the underlying contradiction is real):",
        ]
        for i, entry in enumerate(prior_rejected[:5], 1):
            f = entry.get("finding") or {}
            reasons = "; ".join(entry.get("reasons") or [])
            cites = ", ".join(
                f"{c.get('path')}:{c.get('line')}"
                for c in (f.get("citations") or [])[:3]
            )
            hint = _rejection_context_hint(corpus_root, entry)
            hint_str = f" | verifier_hint={hint!r}" if hint else ""
            followup.append(
                f"  R{i}. claim={f.get('claim', '')[:150]!r} | cites=[{cites}] "
                f"| rejected_for={reasons!r}{hint_str}"
            )

    followup += [
        "",
        "Rules remain identical: every finding needs >=2 verbatim citations from "
        "different files with exact path and line numbers copied directly from "
        "the FILE headers and `N|` prefixes. Return JSON only. If no genuinely "
        "new cross-file contradictions exist, return "
        "{\"findings\": [], \"audit_summary\": \"...\"}.",
    ]
    msgs.append({"role": "assistant", "content": prior_findings_json})
    msgs.append({"role": "user", "content": "\n".join(followup)})
    return msgs


def _estimate_cached_round_cost_usd(est_tokens: int) -> float:
    """Estimated marginal cost of one cached follow-up round (cached input +
    modest 20K completion allowance)."""
    return round(
        (max(0, est_tokens) * context_autopsy.PRICE_CACHED
         + 20_000 * context_autopsy.PRICE_OUTPUT) / 1_000_000,
        6,
    )


def run_agent_loop(
    root: Path | dict[str, Path],
    corpus_text: str,
    initial_report: dict,
    *,
    manifest: dict | None = None,
    initial_usage: dict | None = None,
    preset: str = "folder",
    model: str = savant_client.DEFAULT_MODEL,
    reasoning: str = "low",
    max_rounds: int = DEFAULT_AGENT_ROUNDS,
    max_retries: int = context_autopsy.DEFAULT_MAX_RETRIES,
    max_cost_usd: float | None = None,
    est_tokens_used: int = 0,
    call_fn=None,
) -> dict:
    """Run bounded follow-up agent rounds after initial --passes verification.

    Stops early when:
    - no verified findings exist to seed follow-up questions (`no_seed_findings`)
    - no unasked follow-up questions remain (`no_new_questions`)
    - cumulative cost + estimated cached round cost exceeds `max_cost_usd` (`max_cost_reached`)
    - a round produces 0 new verified findings (`no_new_findings`)
    - `max_rounds` completed (`max_rounds_reached`)
    """
    caller = call_fn or savant_client.call_savant

    # Start union pool from initial verified & rejected entries, preserving
    # discovery provenance (`discovered_in`).
    union_verified: list[dict] = []
    for entry in initial_report.get("verified") or []:
        copy = dict(entry)
        copy.setdefault("discovered_in", "initial")
        union_verified.append(copy)
    union_rejected: list[dict] = [dict(e) for e in (initial_report.get("rejected") or [])]

    cum_cost = context_autopsy.cost_usd(initial_usage) or 0.0
    round_usages: list[dict | None] = []
    rounds_ledger: list[dict] = []
    asked_keys: set[str] = set()
    stop_reason = "max_rounds_reached"

    if max_rounds <= 0:
        stop_reason = "max_rounds_zero"
    elif not union_verified and not union_rejected:
        stop_reason = "no_seed_findings"

    for r_idx in range(1, max(0, max_rounds) + 1):
        if not union_verified and not union_rejected:
            stop_reason = "no_seed_findings"
            break

        questions = generate_followup_questions(
            union_verified,
            rejected_entries=union_rejected,
            asked_keys=asked_keys,
            max_questions=DEFAULT_MAX_QUESTIONS,
        )
        if not questions:
            stop_reason = "no_new_questions"
            break

        est_next = _estimate_cached_round_cost_usd(est_tokens_used)
        if max_cost_usd is not None and (cum_cost + est_next) > max_cost_usd:
            stop_reason = "max_cost_reached"
            rounds_ledger.append({
                "round": r_idx,
                "status": "skipped_budget",
                "questions": [q["question"] for q in questions],
                "usage": None,
                "cached_tokens": 0,
                "cost_usd_list": 0.0,
                "new_verified": 0,
                "rejected": 0,
                "error": (
                    f"projected cumulative cost ${cum_cost + est_next:.4f} "
                    f"exceeds --max-cost ${max_cost_usd:.4f}"
                ),
            })
            break

        for q in questions:
            asked_keys.add(q["key"])

        msgs = build_agent_followup_messages(
            corpus_text,
            union_verified,
            questions,
            r_idx,
            prior_rejected=union_rejected,
            corpus_root=root,
            preset=preset,
        )

        payload = None
        usage = None
        last_err = None
        attempts: list[dict] = []
        for attempt in range(1, max_retries + 2):
            try:
                resp = caller(msgs, model=model, reasoning=reasoning)
                payload = savant_client.parse_findings(resp)
                usage = resp.get("usage")
                attempts.append({"attempt": attempt, "status": "ok", "usage": usage})
                last_err = None
                break
            except RuntimeError as exc:
                last_err = str(exc)
                attempts.append({"attempt": attempt, "status": "failed", "error": last_err})
                if not context_autopsy._is_retryable_empty_stream(last_err):
                    break

        if payload is None:
            rounds_ledger.append({
                "round": r_idx,
                "status": "failed",
                "attempts": attempts,
                "questions": [q["question"] for q in questions],
                "usage": None,
                "cached_tokens": 0,
                "cost_usd_list": 0.0,
                "new_verified": 0,
                "rejected": 0,
                "error": last_err,
            })
            stop_reason = "round_failed"
            break

        round_usages.append(usage)
        rcost = context_autopsy.cost_usd(usage) or 0.0
        cum_cost += rcost
        cached = (usage or {}).get("prompt_tokens_details", {}).get("cached_tokens", 0) or 0
        rep = verifier.verify_all(root, payload, manifest=manifest)

        # Deduplicate newly verified findings against existing union_verified.
        new_added: list[dict] = []
        for entry in rep.get("verified") or []:
            finding = entry.get("finding") or {}
            if any(
                context_autopsy.same_contradiction(existing["finding"], finding)
                for existing in union_verified
            ):
                continue
            copy = dict(entry)
            copy["discovered_in"] = f"agent_round_{r_idx}"
            copy["agent_questions"] = [q["question"] for q in questions]
            union_verified.append(copy)
            new_added.append(copy)

        for entry in rep.get("rejected") or []:
            finding = entry.get("finding") or {}
            if not any(
                context_autopsy.same_contradiction(existing["finding"], finding)
                for existing in union_rejected
            ):
                copy = dict(entry)
                copy["discovered_in"] = f"agent_round_{r_idx}"
                union_rejected.append(copy)

        rounds_ledger.append({
            "round": r_idx,
            "status": "completed",
            "attempts": attempts,
            "questions": [q["question"] for q in questions],
            "usage": usage,
            "cached_tokens": cached,
            "cost_usd_list": round(rcost, 6),
            "verified_returned": rep["counts"]["verified"],
            "new_verified": len(new_added),
            "rejected": rep["counts"]["rejected"],
            "error": None,
        })

        if len(new_added) == 0:
            stop_reason = "no_new_findings"
            break

    agent_total_usage = context_autopsy.sum_usages(round_usages)
    combined_usage = context_autopsy.sum_usages([initial_usage, *round_usages])
    combined_report = {
        "counts": {
            "verified": len(union_verified),
            "rejected": len(union_rejected),
        },
        "audit_summary": initial_report.get("audit_summary", ""),
        "verified": union_verified,
        "rejected": union_rejected,
    }
    agent_summary = {
        "max_rounds": max_rounds,
        "rounds_completed": sum(1 for r in rounds_ledger if r["status"] == "completed"),
        "stop_reason": stop_reason,
        "initial_verified": len(initial_report.get("verified") or []),
        "final_verified": len(union_verified),
        "agent_new_verified": len(union_verified) - len(initial_report.get("verified") or []),
        "agent_usage": agent_total_usage,
        "agent_cost_usd_list": round(context_autopsy.cost_usd(agent_total_usage) or 0.0, 6),
        "combined_usage": combined_usage,
        "combined_cost_usd_list": round(context_autopsy.cost_usd(combined_usage) or 0.0, 6),
        "rounds": rounds_ledger,
    }
    return {
        "combined_report": combined_report,
        "agent_summary": agent_summary,
    }


def write_knowledge_base(
    kb_dir: Path,
    corpus_label: str,
    combined_report: dict,
    agent_summary: dict,
    *,
    run_date: str | None = None,
) -> dict:
    """Write dated, cited Markdown knowledge notes + INDEX.md + LEDGER.md to autopsy-kb/."""
    kb_dir = Path(kb_dir)
    kb_dir.mkdir(parents=True, exist_ok=True)
    day = run_date or _date.today().isoformat()

    verified = combined_report.get("verified") or []
    note_meta: list[dict] = []

    # First pass: determine filenames and file sets for cross-linking.
    for idx, entry in enumerate(verified, 1):
        f = entry.get("finding") or {}
        slug = _slugify(f.get("claim", f"finding-{idx}"))
        fname = f"{day}-{idx:02d}-{slug}.md"
        files = sorted({
            str(c.get("path") or "")
            for c in (f.get("citations") or [])
            if c.get("path")
        })
        note_meta.append({
            "idx": idx,
            "filename": fname,
            "files": set(files),
            "severity": f.get("severity", "medium"),
            "type": f.get("contradiction_type", "other"),
            "discovered_in": entry.get("discovered_in", "initial"),
            "claim": f.get("claim", ""),
            "entry": entry,
        })

    # Write individual dated knowledge notes.
    written_files: list[str] = []
    for item in note_meta:
        entry = item["entry"]
        f = entry.get("finding") or {}
        related = [
            other for other in note_meta
            if other["idx"] != item["idx"] and (other["files"] & item["files"])
        ]
        lines = [
            "---",
            f"date: {day}",
            f"corpus: {corpus_label}",
            f"severity: {item['severity']}",
            f"contradiction_type: {item['type']}",
            f"discovered_in: {item['discovered_in']}",
            f"verification_scope: {entry.get('verification_scope', 'full')}",
        ]
        if entry.get("repro"):
            lines.append(f"repro_status: {entry['repro'].get('status')}")
        lines += [
            "---",
            "",
            f"# [{item['severity'].upper()}] {item['type']}: {item['claim'][:90]}",
            "",
            item["claim"],
            "",
            "## Verified citations",
            "",
        ]
        for c in f.get("citations") or []:
            lines.append(
                f"- `{c.get('path')}:{c.get('line')}` — \"{c.get('quote', '')}\""
            )
        if entry.get("warnings"):
            lines += ["", "## Verifier warnings", ""]
            for w in entry["warnings"]:
                lines.append(f"- {w}")
        if entry.get("agent_questions"):
            lines += ["", "## Follow-up questions that surfaced this note", ""]
            for q in entry["agent_questions"]:
                lines.append(f"- {q}")
        if related:
            lines += ["", "## Related notes (shared files)", ""]
            for other in related:
                lines.append(
                    f"- [{other['filename']}]({other['filename']}) — "
                    f"[{other['severity']}] {other['claim'][:100]}"
                )
        lines.append("")
        (kb_dir / item["filename"]).write_text("\n".join(lines), encoding="utf-8")
        written_files.append(item["filename"])

    # Write LEDGER.md.
    ledger_lines = [
        f"# Context Autopsy Agent Ledger — {corpus_label}",
        "",
        f"- Date: {day}",
        f"- Stop reason: `{agent_summary['stop_reason']}`",
        f"- Rounds completed: {agent_summary['rounds_completed']}/{agent_summary['max_rounds']}",
        f"- Verified findings: {agent_summary['initial_verified']} initial -> "
        f"{agent_summary['final_verified']} final (+{agent_summary['agent_new_verified']} from agent loop)",
        f"- Agent marginal list cost: ${agent_summary['agent_cost_usd_list']:.4f}",
        f"- Combined total list cost: ${agent_summary['combined_cost_usd_list']:.4f}",
        "",
        "| Round | Status | Prompt tokens | Cached tokens | New verified | Rejected | List cost |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in agent_summary.get("rounds") or []:
        u = r.get("usage") or {}
        ledger_lines.append(
            f"| {r['round']} | {r['status']} | {u.get('prompt_tokens', 0):,} | "
            f"{r.get('cached_tokens', 0):,} | {r.get('new_verified', 0)} | "
            f"{r.get('rejected', 0)} | ${r.get('cost_usd_list', 0.0):.4f} |"
        )
    ledger_lines.append("")
    (kb_dir / "LEDGER.md").write_text("\n".join(ledger_lines), encoding="utf-8")
    written_files.append("LEDGER.md")

    # Write INDEX.md.
    index_lines = [
        f"# Context Autopsy Knowledge Base — {corpus_label}",
        "",
        f"- Updated: {day}",
        f"- Verified notes: {len(note_meta)} "
        f"({agent_summary['initial_verified']} initial + "
        f"{agent_summary['agent_new_verified']} agent follow-up)",
        f"- Agent stop reason: `{agent_summary['stop_reason']}` | "
        f"Ledger: [LEDGER.md](LEDGER.md)",
        "",
        "| # | Severity | Type | Source | Note |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for item in note_meta:
        index_lines.append(
            f"| {item['idx']} | {item['severity']} | `{item['type']}` | "
            f"`{item['discovered_in']}` | "
            f"[{item['claim'][:90]}]({item['filename']}) |"
        )
    index_lines.append("")
    (kb_dir / "INDEX.md").write_text("\n".join(index_lines), encoding="utf-8")
    written_files.append("INDEX.md")

    return {
        "kb_dir": str(kb_dir),
        "date": day,
        "notes_count": len(note_meta),
        "files_written": written_files,
    }
