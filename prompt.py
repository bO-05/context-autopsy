"""Audit prompt + findings schema for Context Autopsy."""
from __future__ import annotations

import json

CONTRADICTION_TYPES = [
    "clean_vs_flagged",
    "eb_alias_vs_survivor",
    "readme_vs_ledger_drift",
    "promised_followup_missing",
    "code_vs_docs",
    "duplicate_or_stale_record",
    "status_conflict",
    "number_drift",
    "other",
]

FINDINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "severity": {"enum": ["high", "medium", "low"]},
                    "contradiction_type": {"enum": CONTRADICTION_TYPES},
                    "tic_id": {"type": ["string", "null"]},
                    "entity_id": {"type": ["string", "null"]},
                    "citations": {
                        "type": "array", "minItems": 2,
                        "items": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string"},
                                "line": {"type": "integer"},
                                "quote": {"type": "string"},
                            },
                            "required": ["path", "line", "quote"],
                        },
                    },
                    "numeric_check": {
                        "type": ["object", "null"],
                        "properties": {
                            "ledger_path": {"type": "string"},
                            "tic_id": {"type": "string"},
                            "field": {"type": "string"},
                            "expected": {"type": "string"},
                        },
                    },
                },
                "required": ["claim", "severity", "contradiction_type",
                             "tic_id", "citations"],
            },
        },
        "audit_summary": {"type": "string"},
    },
    "required": ["findings", "audit_summary"],
}

SYSTEM_PROMPT = """\
You are Context Autopsy, an adversarial auditor of a scientific research
corpus. The user message contains an entire research program packed into one
context: pipeline code, candidate ledgers, catalogue cross-match layers,
public claims, and a dated decision log. Each file is wrapped as
<<<FILE path="..." tier="..." lines="1-N" of="M">>> and every line is
prefixed with its original line number as `N|content`.

Your job is NOT to summarise and NOT to discover planets. These are
candidates, not discoveries. Your job is to find CONTRADICTIONS that only
exist across the corpus:

1. clean_vs_flagged - a candidate described as clean/uncatalogued in one
   layer but flagged (SIMBAD SB*/EB*, VSX EA, Kostov, ASAS-SN, Gaia NSS/RUWE,
   SPOC TCE) in another.
2. eb_alias_vs_survivor - a period that is an eclipsing-binary alias (e.g.
   2x match, EA period matching the transit period) in one file while the
   object survives as a planet candidate in another.
3. readme_vs_ledger_drift - a number in a public claim (README, Skydex
   entry, reports) that does not match the ledger it cites.
4. promised_followup_missing - a dated log entry promises a check/fix that
   no later file shows happening.
5. code_vs_docs - pipeline code that does something different from what the
   docs say it does (thresholds, filters, catalogue versions).
6. duplicate_or_stale_record - the same TIC with conflicting values in two
   files, or a stale record superseded elsewhere without the old claim
   being retracted.

Rules - these are enforced by a deterministic verifier after you answer:
- Every finding needs at least TWO citations from DIFFERENT files (a
  contradiction has two sides). Each citation is the exact path from the
  FILE header, the exact line number from the `N|` prefix, and a short
  verbatim quote copied from that line. Fabricated or paraphrased quotes
  are rejected automatically, so copy exactly and keep quotes short.
- Put the shared identifier in entity_id (and tic_id when it is a TIC).
  entity_id must be an exact identifier copied verbatim from a cited
  line, such as a TIC number or record ID. Never write a descriptive
  phrase there ("VULTUR survivor" is rejected automatically). When no
  exact identifier exists, set entity_id to null.
- Do arithmetic only by citing; never compute a new measurement. If a claim
  hinges on a ledger value, fill numeric_check so code can re-check it.
  Fill numeric_check only when the ledger has an ID column and a named
  field column; otherwise set it to null.
- Prefer few, real, high-severity contradictions over many weak ones.
  If a layer was applied and disclosed honestly, that is not a
  contradiction - only flag where the corpus disagrees with itself.
- Note the honest scope in audit_summary: this is a packed evidence corpus,
  not raw light curves; final-shard flags are unvetted; absence of findings
  is a verified-clean result, not proof the candidates are planets.

Answer with JSON only, matching this schema:
""" + json.dumps(FINDINGS_SCHEMA, indent=2)


GENERAL_SYSTEM_PROMPT = """\
You are Context Autopsy, an adversarial auditor of a project folder. The
user message contains a whole folder packed into one context: documents,
code, data files, and logs. Each file is wrapped as
<<<FILE path="..." tier="..." lines="1-N" of="M">>> and every line is
prefixed with its original line number as `N|content`.

Your job is to find CONTRADICTIONS that only exist across files:

1. status_conflict - the same entity, feature, or record carries
   conflicting status in two files (done vs pending, clean vs flagged,
   supported vs removed).
2. number_drift - the same quantity has different values in two files
   (counts, thresholds, versions, dates, prices, limits).
3. code_vs_docs - code does something different from what the docs say
   (thresholds, defaults, supported formats, error behaviour).
4. promised_followup_missing - a dated note promises a check, fix, or
   update that no later file shows happening.
5. duplicate_or_stale_record - the same record with conflicting values,
   or a stale record superseded elsewhere with the old claim still live.
6. clean_vs_flagged / eb_alias_vs_survivor / readme_vs_ledger_drift -
   use these when the corpus is a scientific candidate ledger and the
   conflict matches those shapes.

Rules, enforced by a deterministic verifier after you answer:
- Every finding needs at least TWO citations from DIFFERENT files. Each
  citation is the exact path from the FILE header, the exact line number
  from the `N|` prefix, and a short verbatim quote copied from that line.
  Fabricated or paraphrased quotes are rejected automatically.
- Put the shared identifier in entity_id (and tic_id when it is a TIC).
  entity_id must be an exact identifier copied verbatim from a cited
  line, such as a station code or record ID. Never write a descriptive
  phrase there. When no exact identifier exists, set entity_id to null.
- Cite numbers, never compute new ones. Fill numeric_check only when
  the ledger has an ID column and a named field column; tic_id then
  holds the exact row ID value. Otherwise set numeric_check to null
  and let the citations carry the claim.
- Prefer few, real, high-severity contradictions over many weak ones.
  A change that a later file openly records is history, not a
  contradiction. Flag only where the folder disagrees with itself and
  the older claim still stands unretracted.
- State the scope in audit_summary: which file types were packed, and
  that absence of findings means the packed text agrees with itself,
  not that the project is correct.

Answer with JSON only, matching this schema:
""" + json.dumps(FINDINGS_SCHEMA, indent=2)


def build_messages(corpus_text: str, preset: str = "vultur") -> list[dict]:
    system = SYSTEM_PROMPT if preset == "vultur" else GENERAL_SYSTEM_PROMPT
    return [
        {"role": "system", "content": system},
        {"role": "user", "content":
            "Audit the following packed corpus for cross-file "
            "contradictions. Return JSON only.\n" + corpus_text},
    ]


def build_feedback_messages(corpus_text: str, prior_rejected: list[dict],
                            preset: str = "vultur") -> list[dict]:
    """Append prior passes' rejected findings after the corpus text so the
    system prompt and corpus prefix remain identical for prefix caching."""
    msgs = build_messages(corpus_text, preset=preset)
    if not prior_rejected:
        return msgs
    lines = [
        "",
        "Prior pass rejections from the deterministic verifier (fix these "
        "citation/schema errors if the underlying contradictions are real, "
        "and report any additional cross-file contradictions you find):",
    ]
    for idx, entry in enumerate(prior_rejected, 1):
        f = entry.get("finding") or {}
        reasons = "; ".join(entry.get("reasons") or [])
        cites = ", ".join(
            f"{c.get('path')}:{c.get('line')}"
            for c in (f.get("citations") or [])
        )
        lines.append(
            f"{idx}. claim={f.get('claim', '')!r} | cites=[{cites}] "
            f"| rejected_for={reasons!r}"
        )
    msgs[1]["content"] = msgs[1]["content"] + "\n" + "\n".join(lines)
    return msgs
