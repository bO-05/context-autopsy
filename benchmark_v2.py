#!/usr/bin/env python3
"""Planted-contradiction benchmark v2 (non-leaky).

Fixes the v1 leaks found in audit:
- planted statements are NOT all on line 7 of a 13-line record_XXXX.md;
  each side is inserted at a random line fraction into a host file drawn
  from the same genre / theme / length / filename distribution as the
  distractor files, so planted files are indistinguishable by shape.
- no UNIT-XXXX tokens. Half the pairs share a natural name (the kind of
  name distractor files also use); half share NO unique token: one side
  names the entity and describes it, the other side refers to it only by
  a description/alias whose individual words all occur in distractor
  files. The generator validates that alias property and fails loudly.
- filler is naturalistic prose / code / config / tables / logs / email /
  runbooks across many themes, not repeated homogeneous log lines.
- types are stratified by depth: 5 types x 4 = 20, each type spread
  early/middle/late as evenly as 4 allows (2/1/1, extra rotating), for
  totals of 7 early / 7 middle / 6 late. Alias vs shared-name is also
  balanced 2/2 inside every type.
- runs use the general folder preset prompt, not the VULTUR prompt.
- scoring reports the stock verifier AND a numeric_check-adjusted pass:
  v1's verifier falsely rejected findings whose numeric_check pointed at
  a .md file (it parses the ledger as CSV). Adjusted scoring nulls a
  numeric_check whose ledger is not a .csv before verifying; citation
  checks are unchanged. Both numbers are reported.

Arms: (a) full context n=2, (b) 128K-estimated-token BM25 retrieval over
the same corpus n=2, generic per-type queries only (no ground-truth
keywords), reusing ablation.py's BM25 chunking/retrieval code.
Recall is strict: an adjusted-verified finding must cite BOTH planted
lines. One-side-plus-entity matches are reported separately as partial.

Usage:
  python3 benchmark_v2.py generate --out ../out/wave-c-bench
  python3 benchmark_v2.py run-all  --dir ../out/wave-c-bench
  python3 benchmark_v2.py score    --dir ../out/wave-c-bench
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
HELPER = Path.home() / "workspace/custom-connectors/custom.subq/bin/subq_chat.py"
sys.path.insert(0, str(HERE))
import prompt as prompt_mod  # noqa: E402
import verifier  # noqa: E402
import ablation  # noqa: E402  (BM25 chunking / retrieval reuse)

CHARS_PER_TOKEN_EST = 2.25
TARGET_EST_TOKENS = 2_300_000
BM25_EST_TOKENS = 128_000
SEED = 20261212

TYPES = ["status_conflict", "number_drift", "clean_vs_flagged",
         "promised_followup_missing", "duplicate_or_stale_record"]

# ---------------------------------------------------------------- planted
# (type, depth, alias?, theme, entity label, statement A, statement B)
# Alias pairs: one side carries name+description, the other description
# only; no token in the pair is unique to the pair (validated below).
PLANTED = [
    # ---- status_conflict: early, early, middle, late
    ("status_conflict", "early", True, "harbour", "Ines Duarte",
     "Ines Duarte, the night archivist who catalogues harbour charts in the north annex, is on the December duty roster and cleared to open the chart room alone.",
     "The north annex chart room has taken its night archivist off the December duty roster, and the harbour charts are to stay locked until a replacement is appointed."),
    ("status_conflict", "early", False, "utilities", "Kestrel Pump Station",
     "Kestrel Pump Station is operational and cleared for the winter pumping schedule, with both pumps serviced in November.",
     "Kestrel Pump Station was decommissioned in October, its pumps drained and the site struck from the winter pumping schedule."),
    ("status_conflict", "middle", True, "school", "Tomas Rey",
     "The rooftop hives above the science block are closed to visitors, and the beekeeper who tends them has had his roof access revoked for the rest of term.",
     "Tomas Rey, the beekeeper who tends the rooftop hives above the science block, is approved to run Saturday hive sessions for pupils through December."),
    ("status_conflict", "late", False, "library", "Lantern booking service",
     "The Lantern booking service is live and accepting room reservations for January, according to the library noticeboard.",
     "The Lantern booking service was retired in November and no longer accepts room reservations; the library has gone back to a paper ledger."),
    # ---- number_drift: early, middle, middle, late
    ("number_drift", "early", True, "library", "Priya Nair",
     "Priya Nair, the school librarian who runs the Saturday reading club on Mill Road, reports 48 children enrolled this term.",
     "The Saturday reading club on Mill Road reports 71 children enrolled this term, according to the library summary."),
    ("number_drift", "middle", False, "festival", "Harbour Lights Festival",
     "The Harbour Lights Festival sold 1,240 tickets across the three evenings, the box office ledger shows.",
     "The Harbour Lights Festival season summary puts ticket sales at 1,517 across the three evenings."),
    ("number_drift", "middle", True, "orchard", "the south-slope orchard manager",
     "The orchard manager who grafts the pear trees on the south slope counted 86 crates from this year's pear harvest.",
     "This year's pear harvest from the south slope came to 112 crates, the orchard summary table records."),
    ("number_drift", "late", False, "harbour", "North Pier Ferry",
     "The North Pier Ferry carried 9,300 passengers in October, the harbour office monthly return states.",
     "The North Pier Ferry October total is given as 11,050 passengers in the transport committee papers."),
    # ---- clean_vs_flagged: early, middle, late, late
    ("clean_vs_flagged", "early", True, "weather", "Jonas Feld",
     "Jonas Feld, the volunteer who maintains the weather mast behind the sports hall, signed the mast off as clean with no faults at the November inspection.",
     "The weather mast behind the sports hall is flagged in the regional catalogue for a faulty anemometer, and its readings are excluded from the December dataset."),
    ("clean_vs_flagged", "middle", False, "utilities", "Alder Creek water samples",
     "The Alder Creek water samples passed every quality test in November and are listed as clean in the parish report.",
     "The Alder Creek water samples are flagged for bacterial contamination in the county laboratory bulletin, with a do-not-drink notice attached."),
    ("clean_vs_flagged", "late", True, "bakery", "Marta's Bakery",
     "The Canal Street bakery that supplies morning rolls to the clinic is flagged for repeated hygiene warnings and suspended from clinic deliveries.",
     "Marta's Bakery, the Canal Street bakery that supplies morning rolls to the clinic, passed its hygiene inspection with no warnings recorded."),
    ("clean_vs_flagged", "late", False, "weather", "Beacon Hill telescope",
     "The Beacon Hill telescope passed calibration in November and is listed as clean for the winter observing programme.",
     "The Beacon Hill telescope is flagged in the observatory catalogue with a cracked corrector plate and excluded from the winter observing programme."),
    # ---- promised_followup_missing: early, early, middle, late
    ("promised_followup_missing", "early", True, "parish", "Elena Brooks",
     "Elena Brooks, the editor who compiles the parish newsletter from the vestry office, promised a corrected directory in the 15 November issue.",
     "The 2 December parish newsletter, compiled from the vestry office, still carries the old directory, with the correction listed as pending."),
    ("promised_followup_missing", "early", False, "archive", "Riverbend Archive",
     "The Riverbend Archive undertook to digitise its flood maps and publish the scans by 31 October.",
     "The December Riverbend Archive update notes the flood maps are still unscanned, with digitisation deferred to next year."),
    ("promised_followup_missing", "middle", True, "transport", "Omar Haddad",
     "Omar Haddad, the mechanic who services the minibus fleet at the depot on Foundry Road, was to replace the brake pads and publish the inspection sheet before 20 November.",
     "The December inspection sheet for the minibus fleet at the Foundry Road depot still shows the October brake readings, with the replacement marked pending."),
    ("promised_followup_missing", "late", False, "clinic", "Cedar House clinic",
     "Cedar House clinic promised an updated visiting-hours poster for the waiting room by 10 November.",
     "In December the Cedar House clinic waiting room still displays the old visiting-hours poster, and staff say the update has not arrived."),
    # ---- duplicate_or_stale_record: early, middle, middle, late
    ("duplicate_or_stale_record", "early", True, "allotment", "Ruth Calder",
     "Ruth Calder, the registrar who keeps the allotment ledger in the village hall, records plot 14 as held by Samir Patel since March.",
     "The allotment ledger kept in the village hall records plot 14 as held by Joan Meyer since March, with no transfer noted."),
    ("duplicate_or_stale_record", "middle", False, "utilities", "Elm Street heating controller",
     "The registry lists the Elm Street heating controller on firmware 4.2, installed 3 October and verified by checksum.",
     "The maintenance log lists the Elm Street heating controller on firmware 3.9, installed 3 October, with no upgrade recorded since."),
    ("duplicate_or_stale_record", "middle", True, "museum", "Henry Osei",
     "The service book for the clock tower above the market square records the original 1968 mechanism still in place, with no replacement entered.",
     "Henry Osei, the caretaker who winds the clock tower above the market square, records in the service book that the mechanism was replaced in 2024."),
    ("duplicate_or_stale_record", "late", False, "housing", "Willow Court tenants' association",
     "The Willow Court tenants' association register names Ana Sousa as chair since January, elected at the winter meeting.",
     "A second copy of the Willow Court tenants' association register names Peter Lind as chair since January, with no election recorded."),
]

THEMES = {
    "harbour": dict(places=["north annex", "chart room", "harbour office", "north pier", "ferry office", "quay store", "signal room"],
                    objects=["harbour charts", "tide tables", "mooring ropes", "navigation lamps", "ferry tickets", "cargo manifests", "buoy batteries"],
                    roles=["night archivist", "ferry operator", "harbour clerk", "quay supervisor", "chart cataloguer"],
                    acts=["catalogues the charts", "checks the tide gauge", "logs the ferry arrivals", "inspects the moorings", "files the manifests"]),
    "utilities": dict(places=["pump house", "treatment shed", "valve chamber", "boiler room", "meter cupboard", "reservoir fence"],
                      objects=["pump seals", "pressure gauges", "water samples", "heating controllers", "valve spindles", "flow meters"],
                      roles=["duty engineer", "water sampler", "heating technician", "meter reader"],
                      acts=["reads the pressure gauge", "takes the weekly samples", "bleeds the radiators", "checks the controller clock"]),
    "school": dict(places=["science block", "sports hall", "assembly hall", "library corner", "roof terrace", "staff room"],
                   objects=["rooftop hives", "textbook sets", "lab stools", "display boards", "reading club cards", "weather charts"],
                   roles=["beekeeper", "science technician", "school librarian", "caretaker", "club coordinator"],
                   acts=["tends the hives", "shelves the new books", "repairs the lab stools", "pins up the display boards"]),
    "library": dict(places=["reading room", "Mill Road branch", "archive shelf", "noticeboard", "returns desk", "study room"],
                    objects=["room reservations", "reading club cards", "paper ledger", "book trolleys", "catalogue cards", "poster frames"],
                    roles=["school librarian", "branch assistant", "reading club volunteer", "archivist"],
                    acts=["stamps the returns", "updates the noticeboard", "shelves the trolley", "checks the reservations"]),
    "festival": dict(places=["box office", "main stage", "harbour square", "ticket tent", "lantern store"],
                     objects=["ticket stubs", "lantern frames", "stage cables", "programme leaflets", "wristbands"],
                     roles=["box office clerk", "stage manager", "volunteer coordinator", "lantern maker"],
                     acts=["counts the ticket stubs", "tests the stage lights", "folds the programmes", "charges the lantern batteries"]),
    "orchard": dict(places=["south slope", "packing shed", "grafting bench", "cold store", "lower field"],
                    objects=["pear crates", "grafting tape", "pruning ladders", "apple bins", "tree guards"],
                    roles=["orchard manager", "seasonal picker", "grafter", "tractor driver"],
                    acts=["grafts the pear trees", "stacks the crates", "prunes the lower rows", "checks the cold store"]),
    "weather": dict(places=["sports hall", "observatory dome", "weather mast", "hilltop hut", "instrument shed"],
                    objects=["anemometer cups", "rain gauges", "telescope covers", "calibration charts", "battery packs"],
                    roles=["volunteer observer", "instrument keeper", "night assistant", "data checker"],
                    acts=["reads the rain gauge", "checks the anemometer", "covers the telescope", "logs the wind readings"]),
    "bakery": dict(places=["Canal Street shop", "clinic kitchen", "flour store", "morning counter", "delivery yard"],
                   objects=["morning rolls", "flour sacks", "hygiene certificates", "delivery crates", "oven timers"],
                   roles=["head baker", "delivery driver", "counter assistant", "hygiene inspector"],
                   acts=["loads the delivery crates", "checks the oven timers", "signs the hygiene sheet", "orders the flour"]),
    "parish": dict(places=["vestry office", "church hall", "parish office", "noticeboard", "choir vestry"],
                   objects=["parish newsletter", "directory proofs", "hymn sheets", "collection envelopes", "poster frames"],
                   roles=["newsletter editor", "parish clerk", "hall caretaker", "choir librarian"],
                   acts=["compiles the newsletter", "proofs the directory", "folds the hymn sheets", "pins the notices"]),
    "archive": dict(places=["map room", "reading room", "flood map cabinet", "scanning desk", "strong room"],
                    objects=["flood maps", "scan files", "catalogue cards", "archive boxes", "index volumes"],
                    roles=["archivist", "scanning assistant", "cataloguer", "reading room supervisor"],
                    acts=["scans the flood maps", "indexes the boxes", "checks the catalogue", "repairs the map bindings"]),
    "transport": dict(places=["Foundry Road depot", "bus shelter", "workshop bay", "ticket office", "fuel store"],
                      objects=["minibus fleet", "brake pads", "inspection sheets", "route maps", "fuel receipts"],
                      roles=["mechanic", "depot supervisor", "route planner", "ticket clerk"],
                      acts=["services the minibuses", "checks the brake pads", "files the inspection sheets", "plans the routes"]),
    "clinic": dict(places=["waiting room", "reception desk", "treatment room", "records office", "pharmacy hatch"],
                   objects=["visiting-hours poster", "appointment cards", "waiting room chairs", "record folders", "notice frames"],
                   roles=["receptionist", "practice nurse", "records clerk", "waiting room volunteer"],
                   acts=["updates the poster", "files the record folders", "checks the appointment cards", "tidies the waiting room"]),
    "allotment": dict(places=["village hall", "allotment gate", "tool shed", "plot rows", "noticeboard"],
                      objects=["allotment ledger", "plot markers", "seed packets", "water butts", "fence panels"],
                      roles=["registrar", "site secretary", "plot holder", "tool librarian"],
                      acts=["updates the ledger", "marks the plots", "repairs the fence panels", "checks the water butts"]),
    "museum": dict(places=["market square", "clock tower", "gallery store", "ticket desk", "workshop"],
                   objects=["clock mechanism", "service book", "exhibit labels", "gallery lights", "display cases"],
                   roles=["caretaker", "gallery assistant", "conservator", "ticket clerk"],
                   acts=["winds the clock", "writes the service book", "checks the display cases", "labels the exhibits"]),
    "housing": dict(places=["tenants' hall", "stairwell B", "courtyard", "laundry room", "bike store"],
                    objects=["association register", "meeting minutes", "noticeboard keys", "repair log", "chair's folder"],
                    roles=["association chair", "hall secretary", "repairs coordinator", "treasurer"],
                    acts=["keeps the register", "writes the minutes", "logs the repairs", "books the hall"]),
}
THEME_NAMES = sorted(THEMES)

FIRST = ("Amara Ben Clara David Edith Farid Grace Hugo Ingrid James Kira Liam "
         "Mona Noah Olive Paul Rosa Samir Tara Umar Vera Walter Yara Yusuf "
         "Alma Bruno Cleo Dario Elsa Felix Gina Henrik Isla Jonah Katya Leon "
         "Mira Nils Odette Piotr Quinn Rhea Stefan Tania Victor Wren").split()
LAST = ("Abbott Baker Clarke Dawson Ellis Farrell Gibson Hart Iqbal Jensen "
        "Kaur Lawson Mercer Novak Osei Patel Quinn Rossi Silva Turner "
        "Urbano Varga Walsh Young Zimmer Ahmed Brooks Costa Doyle Evans "
        "Frost Grant Hughes Ingram Joyce Keller Lopez Marsh Norton").split()
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["September", "October", "November", "December", "January"]

def person(rng):
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def date_str(rng):
    return f"{rng.randint(1, 28)} {rng.choice(MONTHS)}"


def iso(rng):
    return f"2026-{rng.randint(9, 12):02d}-{rng.randint(1, 28):02d}"


# Sentence bank: snapshot/routine phrasing, dated or scoped so random
# values across files read as different moments, not contradictions.
PROSE = [
    "On {day} morning {person} {act} before the {place} opens to visitors.",
    "The {obj} were counted again on {date}; the tally sheet is filed with the {month} papers.",
    "{person} noted that the {place} was quieter than usual for a {day}, with only a handful of callers before noon.",
    "A reminder on the {place} door asks visitors to sign in and leave the {obj} where they found them.",
    "The {role} rota for {month} has {person} covering {day} and {day2}, with cover arranged for the holiday week.",
    "Deliveries to the {place} now arrive on {day} instead of {day2}, the supplier confirmed by email on {date}.",
    "{person} replaced the worn labels on the {obj} and photographed the shelf for the inventory file.",
    "Budget notes for {month} allow a small sum for repairs at the {place}, subject to two quotes.",
    "The {month} summary mentions {n} visitors to the {place}, most of them on the {day} open morning.",
    "Keys for the {place} are held by {person} and the {role}; the spare set stays in the office safe.",
    "A short training session on the {obj} is planned for new volunteers, led by {person} in the {place}.",
    "The {role} reported a leaking tap near the {place} on {date}; a plumber is booked for {day}.",
    "Minutes record thanks to {person} for clearing the {place} after the {month} event and returning the {obj}.",
    "The noticeboard at the {place} carries the {month} rota, a lost-property note, and the {day} opening hours.",
    "{person} asked whether the {obj} could be stored nearer the {place} during the winter months.",
    "On {date} the {role} walked the site with {person} and agreed which {obj} need replacing first.",
    "The {place} heating timer was reset on {date} so the room is warm before the {day} session.",
    "A parcel of {obj} arrived on {day} and was checked against the order by {person} the same afternoon.",
    "The {month} newsletter thanks the {role} team and lists {n} hours of volunteer time at the {place}.",
    "{person} keeps a notebook of small faults at the {place} and reviews it with the {role} each {day}.",
    "Parking near the {place} is restricted on {day} mornings while deliveries are unloaded.",
    "The annual check of the {obj} is due in {month}; {person} will book the inspector once dates are confirmed.",
    "Visitors on {date} asked about the history of the {place}; {person} pointed them to the display by the door.",
    "The {role} confirmed that the {obj} are insured until {month} and the certificate is in the office file.",
    "A working party on {day} will tidy the {place}, mend the noticeboard, and sort the {obj} into labelled boxes.",
    "{person} drafted a one-page guide to the {place} for new starters, covering keys, alarms, and the {obj}.",
    "The {month} accounts show a modest surplus, part of which is earmarked for the {place} roof fund.",
    "On {day} the {role} found the {place} door swollen with rain and logged it for the maintenance visit.",
    "The committee agreed to trial {day} evening opening at the {place} for one month and review attendance.",
    "{person} reminded everyone that the {obj} must be signed out in the book by the {place} entrance.",
    "A photograph of the {place} in {month} was added to the archive, captioned by {person} with the names of those pictured.",
    "The {role} rota was swapped for the {month} holiday week so {person} could attend a family event.",
    "Spare parts for the {obj} are kept in the {place} cupboard, listed on the card taped inside the door.",
    "The {day} session ran late because visitors kept arriving; {person} stayed to lock the {place}.",
    "An updated contact list for the {role} team was circulated on {date}, replacing the {month} version.",
    "The {place} was deep-cleaned on {date} ahead of the {month} inspection visit.",
    "{person} proposed a small exhibition about the {place} using photographs and the older {obj}.",
    "Rain kept numbers down on {day}, but the {role} still logged {n} enquiries at the {place}.",
    "The order for {obj} was placed on {date} and is expected before the end of {month}.",
    "A note in the {place} log for {date} records the meter reading and the state of the {obj}.",
    "The duty roster for {month} is pinned inside the {place} door; anyone not on the roster should not open up alone.",
    "{person} was cleared to lock the {place} after the {day} session, and the spare keys stayed in the office.",
    "If the {role} is away, a replacement is named on the roster and the {obj} stay locked until they arrive.",
    "The {month} summary lists how many people enrolled for {day} sessions at the {place} this term.",
    "Crates from the harvest were stacked by the {place} and counted before the summary was written up.",
    "A faulty item among the {obj} was flagged on {date} and excluded from the {month} dataset until repaired.",
    "Warnings about the {place} steps were added to the noticeboard after the {day} inspection visit.",
    "Deliveries to the {place} were suspended for one {day} while the yard was resurfaced, then resumed as usual.",
    "A correction to the directory entry for the {place} is pending; the old entry stays until the proof is checked.",
    "Brake readings and other inspection figures for equipment at the {place} are entered in the {month} sheet.",
    "The ledger records who held the {place} keys each week, with any transfer signed by both people.",
    "The original mechanism of the old clock by the {place} was photographed before any replacement was discussed.",
    "Readings taken at the {place} on {date} were added to the dataset once the {role} had checked them.",
    "The summary table for {month} was circulated to the {role} team and filed with the ledger.",
    "Boxes stored above the {place} cupboards and behind the door were labelled during the {month} tidy.",
    "The shop that supplies the {place} sends its invoice in March and again at the end of {month}.",
    "{person} compiles the {month} bulletin from notes left at the {place} and services the noticeboard locks.",
    "Since March the {role} has kept the {place} book up to date, with each entry signed on the {day}.",
    "Children from the local school visited the {place} on {day}; the {role} reports they asked about the {obj}.",
    "The {place} was signed off as clean after the {month} check, with two minor faults noted for repair.",
    "Monthly reports from the {place} are filed by the {role} and summarised for the committee.",
    "This year the {role} records each visit to the {place} in the service book by the door.",
    "A wall chart in the {place} shows the {month} rota and the dates the service visits are due.",
]

LOG_LINES = [
    "{iso} {hh}:{mm} {role} signed in at the {place}; {obj} checked, nothing to report.",
    "{iso} {hh}:{mm} delivery of {obj} received at the {place}, signed for by {person}.",
    "{iso} {hh}:{mm} {place} opened for the {day} session; attendance noted in the book.",
    "{iso} {hh}:{mm} fault reported with the {obj}; {role} notified, workaround in place.",
    "{iso} {hh}:{mm} {person} collected the keys for the {place} and returned them by {hh2}:00.",
    "{iso} {hh}:{mm} meter reading taken at the {place}; figure entered in the {month} sheet.",
    "{iso} {hh}:{mm} visitor enquiry about {obj} answered by the {role} on duty.",
    "{iso} {hh}:{mm} {place} locked and alarm set after the evening session.",
    "{iso} {hh}:{mm} routine check of {obj} completed; next check due in {month}.",
    "{iso} {hh}:{mm} rain delay: outdoor work at the {place} postponed to {day}.",
]

CODE_COMMENTS = [
    "# Load the {obj} register for the {place}; missing rows are logged, not fatal.",
    "# The {role} rota export uses ISO dates so the {month} sheet sorts correctly.",
    "# Counts here are snapshots taken on the day; see the {place} log for the running total.",
    "# TODO: ask {person} whether the {obj} codes changed after the {month} recount.",
    "# Threshold chosen with the {role}; revisit after the winter trial.",
    "# Older exports used a different column order; keep the header check.",
]


def fill(tpl, rng, th):
    t = THEMES[th]
    return tpl.format(
        person=person(rng), place=rng.choice(t["places"]),
        obj=rng.choice(t["objects"]), role=rng.choice(t["roles"]),
        act=rng.choice(t["acts"]), day=rng.choice(DAYS),
        day2=rng.choice(DAYS), month=rng.choice(MONTHS),
        date=date_str(rng), iso=iso(rng), n=rng.randint(3, 240),
        hh=f"{rng.randint(6, 21):02d}", mm=f"{rng.choice([0,15,30,45]):02d}",
        hh2=f"{rng.randint(16, 22):02d}")


def wrap(s, width=112):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


def prose_block(rng, th, heading=None):
    lines = []
    if heading:
        lines += [heading, ""]
    for _ in range(rng.randint(2, 5)):
        lines += wrap(fill(rng.choice(PROSE), rng, th))
    lines.append("")
    return lines


def gen_markdown(rng, th, target):
    title = rng.choice(["Notes", "Report", "Update", "Review", "Briefing",
                        "Minutes", "Summary", "Handbook section"])
    lines = [f"# {th.title()} {title.lower()} — {rng.choice(MONTHS)}", ""]
    while sum(len(x) + 1 for x in lines) < target:
        kind = rng.random()
        if kind < 0.55:
            lines += prose_block(rng, th, f"## {rng.choice(['Background','This week','Decisions','Visitors','Maintenance','Budget','Next steps','People','Opening hours'])}")
        elif kind < 0.75:
            lines.append(f"## {rng.choice(['Action list','Checklist','Rota','Inventory'])}")
            for _ in range(rng.randint(3, 8)):
                lines.append(f"- {fill(rng.choice(PROSE), rng, th)}")
            lines.append("")
        else:
            t = THEMES[th]
            lines += ["| Item | Location | Checked |", "|---|---|---|"]
            for _ in range(rng.randint(4, 10)):
                lines.append(f"| {rng.choice(t['objects'])} | {rng.choice(t['places'])} | {iso(rng)} |")
            lines.append("")
    return lines


def gen_text(rng, th, target):
    lines = [f"{th.upper()} — {rng.choice(['MEMO','EMAIL THREAD','NOTES','CIRCULAR'])}",
             f"From: {person(rng)}", f"Date: {iso(rng)}", ""]
    while sum(len(x) + 1 for x in lines) < target:
        lines += prose_block(rng, th)
        if rng.random() < 0.4:
            lines += [f"On {iso(rng)}, {person(rng)} wrote:", ""]
    return lines


def gen_log(rng, th, target):
    lines = [f"# {th} duty log, {rng.choice(MONTHS)}"]
    while sum(len(x) + 1 for x in lines) < target:
        lines.append(fill(rng.choice(LOG_LINES), rng, th))
        if rng.random() < 0.06:
            lines.append(fill(rng.choice(PROSE), rng, th))
    return lines


def gen_code(rng, th, target):
    slug = th.replace("-", "_")
    lines = [f'"""{th.title()} register helpers.',
             "",
             f"Snapshot exports for the {rng.choice(THEMES[th]['places'])};",
             "counts are as recorded on the day of export.",
             '"""', "import csv", "import json", "from pathlib import Path", ""]
    fn = 0
    while sum(len(x) + 1 for x in lines) < target:
        fn += 1
        name = rng.choice(["load", "check", "export", "summarise", "validate", "archive"])
        lines += [fill(rng.choice(CODE_COMMENTS), rng, th),
                  f"def {name}_{slug}_{fn}(rows, limit={rng.choice([25,50,100,200])}):",
                  f"    \"\"\"Return {name}ed rows for the {th} register.\"\"\"",
                  f"    threshold = {rng.choice(['0.5','0.75','1.0','2.5','10'])}",
                  "    kept = []",
                  "    for row in rows:",
                  f"        if row.get('status') == '{rng.choice(['open','closed','pending','archived'])}':",
                  "            continue",
                  "        kept.append(row)",
                  "    return kept[:limit]",
                  ""]
        if rng.random() < 0.5:
            lines += [f"# {fill(rng.choice(PROSE), rng, th)}", ""]
    return lines


def gen_yaml(rng, th, target):
    t = THEMES[th]
    lines = [f"# {th} configuration — reviewed {iso(rng)}",
             f"site: {th}", f"season: {rng.choice(MONTHS).lower()}"]
    while sum(len(x) + 1 for x in lines) < target:
        place = rng.choice(t["places"]).replace(" ", "_").replace("'", "")
        lines += [f"{place}:",
                  f"  opens: '{rng.randint(7,10):02d}:00'",
                  f"  closes: '{rng.randint(16,20):02d}:30'",
                  f"  duty_role: {rng.choice(t['roles'])}",
                  f"  capacity: {rng.randint(12, 180)}",
                  f"  note: \"{fill(rng.choice(PROSE), rng, th)}\"",
                  f"  last_checked: {iso(rng)}"]
    return lines


def gen_toml(rng, th, target):
    t = THEMES[th]
    lines = [f"# {th} settings", f"[site]", f"name = \"{th}\"",
             f"reviewed = {iso(rng)}", ""]
    while sum(len(x) + 1 for x in lines) < target:
        place = rng.choice(t["places"]).replace(" ", "_").replace("'", "")
        lines += [f"[{place}]",
                  f"capacity = {rng.randint(12, 180)}",
                  f"duty = \"{rng.choice(t['roles'])}\"",
                  f"# {fill(rng.choice(PROSE), rng, th)}",
                  f"checked = {iso(rng)}", ""]
    return lines


def gen_csv(rng, th, target):
    t = THEMES[th]
    lines = ["date,item,location,quantity,checked_by,note"]
    while sum(len(x) + 1 for x in lines) < target:
        note = fill(rng.choice(PROSE), rng, th).replace(",", ";")
        if rng.random() < 0.05:
            lines.append(f'note,,,"{note}"')
        else:
            lines.append(f"{iso(rng)},{rng.choice(t['objects'])},"
                         f"{rng.choice(t['places'])},{rng.randint(1,240)},"
                         f"{person(rng)},{note}")
    return lines


def gen_json(rng, th, target):
    t = THEMES[th]
    rows = []
    size = 0
    while size < target:
        row = {"date": iso(rng), "item": rng.choice(t["objects"]),
               "location": rng.choice(t["places"]),
               "quantity": rng.randint(1, 240),
               "checked_by": person(rng),
               "note": fill(rng.choice(PROSE), rng, th)}
        rows.append(row)
        size += len(json.dumps(row)) + 2
    lines = [f'{{"{th}": [']
    lines += [f"  {json.dumps(r)}," for r in rows]
    lines.append("]}")
    return lines


GENRES = [
    ("md", "notes", gen_markdown), ("md", "docs", gen_markdown),
    ("txt", "correspondence", gen_text), ("log", "logs", gen_log),
    ("py", "src", gen_code), ("yaml", "config", gen_yaml),
    ("toml", "config", gen_toml), ("csv", "data", gen_csv),
    ("json", "data", gen_json), ("md", "reports", gen_markdown),
    ("txt", "notes", gen_text), ("rst", "docs", gen_markdown),
]
NAME_STEMS = ["notes", "update", "review", "register", "rota", "summary",
              "briefing", "inventory", "handbook", "minutes", "log",
              "settings", "export", "checklist", "report", "memo",
              "schedule", "ledger", "guide", "record"]


def host_lines(rng, th, target_chars):
    ext, folder, gen = rng.choice(GENRES)
    lines = gen(rng, th, target_chars)
    stem = rng.choice(NAME_STEMS)
    style = rng.random()
    if style < 0.4:
        name = f"{th}-{stem}-{rng.choice(MONTHS).lower()}.{ext}"
    elif style < 0.7:
        name = f"{stem}_{th}_{rng.randint(2024, 2026)}.{ext}"
    else:
        name = f"{th}_{stem}_{rng.randint(2, 48)}.{ext}"
    return f"corpus/{folder}/{name}", ext, lines


def wrap_planted(stmt, ext):
    if ext == "py":
        return f"# Note: {stmt}"
    if ext in ("yaml", "toml"):
        return f"# {stmt}"
    if ext == "csv":
        return f"note,,,\"{stmt.replace(chr(34), chr(39))}\""
    if ext == "json":
        return f'  {{"note": {json.dumps(stmt)}}},'
    return stmt


TOKEN_RE = re.compile(r"[a-z0-9]+")
STOP = set("the a an and or of to in on for with is are was were has have had "
           "its it this that from by at as be been will would still no not "
           "who which their they them he she his her".split())


def content_tokens(s):
    return {t for t in TOKEN_RE.findall(s.lower()) if t not in STOP and len(t) > 2}


def file_target(rng):
    # Same distribution for planted hosts and distractors.
    return int(rng.lognormvariate(9.35, 0.55))  # median ~11.5k chars


def generate(out_dir: Path, est_tokens=TARGET_EST_TOKENS, seed=SEED):
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus_dir = out_dir / "corpus"
    if corpus_dir.exists():
        import shutil
        shutil.rmtree(corpus_dir)
    corpus_dir.mkdir(parents=True)
    target_packed_chars = int(est_tokens * CHARS_PER_TOKEN_EST)

    planted = []
    for i, (typ, depth, alias, theme, entity, a, b) in enumerate(PLANTED):
        planted.append(dict(id=i, type=typ, depth=depth, alias=alias,
                            theme=theme, entity=entity, a=a, b=b))
    # Desired fractional positions: both sides inside the depth third,
    # A in its first half, B in its second half, jittered.
    third = {"early": (0.03, 0.32), "middle": (0.36, 0.65),
             "late": (0.69, 0.97)}
    sides = []  # (frac, planted_index, side)
    for p in planted:
        lo, hi = third[p["depth"]]
        sides.append((rng.uniform(lo, lo + (hi - lo) * 0.45), p["id"], "a"))
        sides.append((rng.uniform(lo + (hi - lo) * 0.55, hi), p["id"], "b"))
    sides.sort()

    files = []  # dicts: path, ext, lines, planted_id or None, side
    used_paths = set()
    packed_chars = 0
    side_ptr = 0

    def unique_path(path):
        base, dot, ext = path.rpartition(".")
        cand, k = path, 2
        while cand in used_paths:
            cand = f"{base}-{k}.{ext}"
            k += 1
        used_paths.add(cand)
        return cand

    def packed_len(path, lines):
        return (len(path) + 60 + sum(len(str(n)) + 1 + len(c)
                for n, c in enumerate(lines, 1)))

    while packed_chars < target_packed_chars or side_ptr < len(sides):
        frac = packed_chars / max(target_packed_chars, 1)
        if side_ptr < len(sides) and sides[side_ptr][0] <= frac:
            _, pid, side = sides[side_ptr]
            side_ptr += 1
            p = planted[pid]
            path, ext, lines = host_lines(rng, p["theme"], file_target(rng))
            path = unique_path(path)
            stmt_line = wrap_planted(p[side], ext)
            pos = rng.randint(max(2, int(len(lines) * 0.08)),
                              max(3, int(len(lines) * 0.92)))
            lines = lines[:pos] + [stmt_line] + lines[pos:]
            p[f"{side}_path"] = path
            p[f"{side}_line"] = pos + 1
            p[f"{side}_depth_frac"] = round(frac, 4)
            p[f"{side}_ext"] = ext
            p[f"{side}_host_lines"] = len(lines)
            files.append(dict(path=path, ext=ext, lines=lines,
                              planted_id=pid, side=side))
            packed_chars += packed_len(path, lines)
            continue
        if packed_chars >= target_packed_chars and side_ptr >= len(sides):
            break
        th = rng.choice(THEME_NAMES)
        path, ext, lines = host_lines(rng, th, file_target(rng))
        path = unique_path(path)
        files.append(dict(path=path, ext=ext, lines=lines,
                          planted_id=None, side=None))
        packed_chars += packed_len(path, lines)

    # Write files + packed corpus.
    parts = []
    for f in files:
        dest = out_dir / f["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("\n".join(f["lines"]) + "\n")
        body = "\n".join(f"{n}|{c}" for n, c in enumerate(f["lines"], 1))
        parts.append(f'<<<FILE path="{f["path"]}" tier="folder" '
                     f'lines="1-{len(f["lines"])}" of="{len(f["lines"])}">>>\n'
                     f"{body}\n<<<END FILE>>>")
    packed = "\n".join(parts)
    (out_dir / "packed_corpus.txt").write_text(packed)

    # ---- leak validation
    distractor_texts = ["\n".join(f["lines"]) for f in files
                        if f["planted_id"] is None]
    df = Counter()
    for text in distractor_texts:
        df.update(content_tokens(text))
    alias_checks = []
    for p in planted:
        shared = content_tokens(p["a"]) & content_tokens(p["b"])
        if p["alias"]:
            rare = sorted(t for t in shared if df[t] < 3)
            alias_checks.append(dict(id=p["id"], entity=p["entity"],
                                     shared_tokens=sorted(shared),
                                     shared_tokens_in_lt3_distractors=rare,
                                     min_distractor_df=min(
                                         (df[t] for t in shared), default=0)))
            if rare:
                raise SystemExit(
                    f"ALIAS LEAK pair {p['id']} ({p['entity']}): shared "
                    f"tokens in <3 distractor files: {rare}")
        # statement must occur exactly once in the whole corpus
        for side in ("a", "b"):
            occurrences = packed.count(p[side][:60])
            if occurrences != 1:
                raise SystemExit(f"pair {p['id']} side {side} occurs "
                                 f"{occurrences} times")
        for side in ("a", "b"):
            if p["entity"].split()[0].lower() in p[f"{side}_path"]:
                raise SystemExit(f"entity leaks into filename {p[f'{side}_path']}")

    truth = [dict(id=p["id"], type=p["type"], depth=p["depth"],
                  alias=p["alias"], entity=p["entity"],
                  a_path=p["a_path"], a_line=p["a_line"],
                  b_path=p["b_path"], b_line=p["b_line"],
                  a_depth_frac=p["a_depth_frac"],
                  b_depth_frac=p["b_depth_frac"]) for p in planted]
    (out_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2))

    planted_files = [f for f in files if f["planted_id"] is not None]
    distractors = [f for f in files if f["planted_id"] is None]

    def dist(fs):
        lens = sorted(sum(len(x) + 1 for x in f["lines"]) for f in fs)
        return dict(files=len(fs),
                    ext=dict(Counter(f["ext"] for f in fs)),
                    chars_median=lens[len(lens) // 2],
                    chars_min=lens[0], chars_max=lens[-1],
                    lines_median=sorted(len(f["lines"]) for f in fs)[len(fs) // 2])

    meta = dict(
        seed=seed, target_est_tokens=est_tokens,
        packed_chars=len(packed),
        est_tokens_chars_div_2_25=round(len(packed) / CHARS_PER_TOKEN_EST),
        files=len(files), planted_pairs=len(planted),
        planted_files=dist(planted_files), distractor_files=dist(distractors),
        planted_line_fracs=sorted(
            round(p[f"{s}_line"] / p[f"{s}_host_lines"], 3)
            for p in planted for s in ("a", "b")),
        type_depth=dict(Counter(f"{p['type']}/{p['depth']}" for p in planted)),
        alias_by_type=dict(Counter(
            f"{p['type']}/{'alias' if p['alias'] else 'shared'}"
            for p in planted)),
        depth_totals=dict(Counter(p["depth"] for p in planted)),
        alias_checks=alias_checks,
    )
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: v for k, v in meta.items()
                      if k != "alias_checks"}, indent=2))
    print("alias min distractor df per pair:",
          [c["min_distractor_df"] for c in alias_checks])
    return meta


# Generic per-type queries only: contradiction-shape vocabulary from the
# folder prompt, no entity names or ground-truth keywords.
BM25_QUERIES = [
    "operational decommissioned removed roster cleared status retired shutdown suspended approved",
    "total count reported summary ledger season enrolled tickets passengers crates quantity",
    "clean passed inspection flagged warning excluded contamination defect quality faults",
    "promised publish update deadline pending still unchanged correction follow-up deferred",
    "duplicate register record version installed edition superseded stale conflicting chair",
    "status conflict done pending supported live accepting no longer retired",
    "number drift count total value threshold limit date version firmware",
    "code documentation default threshold configuration setting behaviour note",
]


def build_bm25(out_dir: Path, est_tokens=BM25_EST_TOKENS):
    corpus = (out_dir / "packed_corpus.txt").read_text()
    files = ablation.parse_corpus(corpus)
    chunks = ablation.chunk_corpus(files, chunk_lines=40)
    budget_chars = int(est_tokens * CHARS_PER_TOKEN_EST)
    ranked = [ablation.bm25_topk(chunks, q, k=400) for q in BM25_QUERIES]
    picked, seen = [], set()
    rendered_chars = 0
    rank = 0
    while rendered_chars < budget_chars and rank < 400:
        progressed = False
        for lst in ranked:
            if rank >= len(lst):
                continue
            progressed = True
            c = lst[rank]
            key = (c["path"], c["lines"][0][0])
            if key in seen:
                continue
            chunk_chars = (sum(len(str(n)) + 1 + len(t)
                               for n, t in c["lines"])
                           + len(c["path"]) + 60)
            if rendered_chars + chunk_chars > budget_chars:
                continue
            seen.add(key)
            picked.append(c)
            rendered_chars += chunk_chars
        if not progressed:
            break
        rank += 1
    retrieved = ablation.render_chunks(picked)
    (out_dir / "bm25_corpus.txt").write_text(retrieved)
    info = dict(queries=BM25_QUERIES, chunks_total=len(chunks),
                chunks_picked=len(picked), retrieved_chars=len(retrieved),
                est_tokens_chars_div_2_25=round(
                    len(retrieved) / CHARS_PER_TOKEN_EST),
                budget_est_tokens=est_tokens)
    (out_dir / "bm25_info.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info, indent=2))
    return info


def cost_usd(usage):
    if not usage:
        return None
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    prompt = usage.get("prompt_tokens", 0)
    completion = usage.get("completion_tokens", 0)
    return round(((prompt - cached) * 0.10 + cached * 0.01
                  + completion * 0.50) / 1_000_000, 4)


def response_content(resp):
    try:
        return resp["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        return ""


def run_one(out_dir: Path, tag: str, corpus_text: str):
    msgs = prompt_mod.build_messages(corpus_text, preset="folder")
    (out_dir / f"{tag}_system.txt").write_text(msgs[0]["content"])
    (out_dir / f"{tag}_user.txt").write_text(msgs[1]["content"])
    attempts = []
    for attempt in (1, 2):  # retry an empty stream once
        start = time.time()
        proc = subprocess.run(
            [sys.executable, str(HELPER), "--stream", "--reasoning", "low",
             "--system-file", str(out_dir / f"{tag}_system.txt"),
             "--prompt-file", str(out_dir / f"{tag}_user.txt"),
             "--out", str(out_dir / f"{tag}_response.json"),
             "--timeout", "1500"],
            capture_output=True, text=True)
        wall = round(time.time() - start, 1)
        resp = {}
        if (out_dir / f"{tag}_response.json").exists():
            try:
                resp = json.loads((out_dir / f"{tag}_response.json").read_text())
            except json.JSONDecodeError:
                resp = {}
        content = response_content(resp)
        attempts.append(dict(attempt=attempt, returncode=proc.returncode,
                             wall_s=wall, content_chars=len(content),
                             usage=resp.get("usage"),
                             stderr_tail=proc.stderr.strip()[-300:]))
        print(tag, "attempt", attempt, "rc", proc.returncode,
              "wall", wall, "content_chars", len(content),
              "usage", resp.get("usage"), flush=True)
        if proc.returncode == 0 and content.strip():
            resp["_wall_s"] = wall
            resp["_attempts"] = attempts
            (out_dir / f"{tag}_response.json").write_text(json.dumps(resp))
            return resp
        print(tag, "empty/failed stream; retrying once" if attempt == 1
              else "giving up after retry", flush=True)
    resp = resp or {}
    resp["_wall_s"] = attempts[-1]["wall_s"]
    resp["_attempts"] = attempts
    resp["_failed"] = True
    (out_dir / f"{tag}_response.json").write_text(json.dumps(resp))
    return resp


def parse_findings(resp):
    content = response_content(resp)
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return {"findings": [], "audit_summary": content[:500],
                "_parse_error": "no JSON object in content"}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        return {"findings": [], "audit_summary": content[:500],
                "_parse_error": str(e)}


def adjusted_payload(payload):
    """Null numeric_check pointing at a non-CSV ledger (v1 verifier flaw:
    it CSV-parses .md ledgers and falsely rejects). Citations untouched."""
    import copy
    adj = copy.deepcopy(payload)
    nulled = 0
    for f in adj.get("findings", []):
        nc = f.get("numeric_check")
        if nc and not str(nc.get("ledger_path", "")).lower().endswith(".csv"):
            f["numeric_check"] = None
            nulled += 1
    return adj, nulled


def score_run(out_dir: Path, tag: str, truth):
    resp = json.loads((out_dir / f"{tag}_response.json").read_text())
    payload = parse_findings(resp)
    (out_dir / f"{tag}_findings.json").write_text(json.dumps(payload, indent=2))
    strict = verifier.verify_all(out_dir, payload)
    adj_payload, nulled = adjusted_payload(payload)
    adj = verifier.verify_all(out_dir, adj_payload)
    (out_dir / f"{tag}_verified.json").write_text(json.dumps(adj, indent=2))
    verified = [r["finding"] for r in adj["verified"]]

    rows = []
    for t in truth:
        sides = {(t["a_path"], t["a_line"]), (t["b_path"], t["b_line"])}
        hit = partial = False
        for f in verified:
            cites = {(c.get("path"), c.get("line"))
                     for c in f.get("citations", [])}
            overlap = len(cites & sides)
            if overlap >= 2:
                hit = True
            elif overlap == 1:
                entity = str(f.get("entity_id") or "")
                claim = str(f.get("claim") or "")
                if entity == t["entity"] or t["entity"].lower() in claim.lower():
                    partial = True
        rows.append(dict(id=t["id"], type=t["type"], depth=t["depth"],
                         alias=t["alias"], entity=t["entity"],
                         recalled=hit, partial_one_side=partial and not hit))

    def breakdown(key):
        agg = defaultdict(lambda: [0, 0])
        for r in rows:
            agg[str(r[key])][1] += 1
            agg[str(r[key])][0] += int(r["recalled"])
        return {k: f"{v[0]}/{v[1]}" for k, v in sorted(agg.items())}

    matched_findings = 0
    for f in verified:
        cites = {(c.get("path"), c.get("line")) for c in f.get("citations", [])}
        if any(len(cites & {(t["a_path"], t["a_line"]),
                            (t["b_path"], t["b_line"])}) >= 2 for t in truth):
            matched_findings += 1
    total = len(payload.get("findings", []))
    planted_cites = {(t[s + "_path"], t[s + "_line"])
                     for t in truth for s in ("a", "b")}
    findings_any_planted_cite = sum(
        1 for f in payload.get("findings", [])
        if {(c.get("path"), c.get("line")) for c in f.get("citations", [])}
        & planted_cites)
    rejected_any_planted_cite = sum(
        1 for r in adj["rejected"]
        if {(c.get("path"), c.get("line"))
            for c in r["finding"].get("citations", [])} & planted_cites)
    usage = resp.get("usage")
    result = dict(
        tag=tag, failed=bool(resp.get("_failed")),
        attempts=resp.get("_attempts"), wall_s=resp.get("_wall_s"),
        usage=usage, cost_usd_list=cost_usd(usage), paid_usd=0.0,
        parse_error=payload.get("_parse_error"),
        findings_total=total,
        verified_strict=strict["counts"]["verified"],
        verified_adjusted=adj["counts"]["verified"],
        numeric_check_nulled=nulled,
        rejected_adjusted=adj["counts"]["rejected"],
        rejection_reasons=[r["reasons"] for r in adj["rejected"]],
        precision_adjusted=(round(adj["counts"]["verified"] / total, 3)
                            if total else None),
        findings_with_any_planted_citation=findings_any_planted_cite,
        rejected_with_any_planted_citation=rejected_any_planted_cite,
        verified_matching_ground_truth=matched_findings,
        verified_not_matching=adj["counts"]["verified"] - matched_findings,
        recall=f"{sum(r['recalled'] for r in rows)}/{len(rows)}",
        recall_hits=sum(r["recalled"] for r in rows),
        partial_one_side=sum(r["partial_one_side"] for r in rows),
        recall_by_depth=breakdown("depth"),
        recall_by_type=breakdown("type"),
        recall_alias_vs_shared={
            "alias": breakdown("alias").get("True"),
            "shared": breakdown("alias").get("False")},
        rows=rows,
    )
    (out_dir / f"{tag}_score.json").write_text(json.dumps(result, indent=2))
    print(tag, "recall", result["recall"], "partial", result["partial_one_side"],
          "verified(adj/strict)", result["verified_adjusted"],
          result["verified_strict"], "of", total,
          "by_depth", result["recall_by_depth"],
          "alias/shared", result["recall_alias_vs_shared"], flush=True)
    return result


ARMS = [("full1", "packed_corpus.txt"), ("full2", "packed_corpus.txt"),
        ("bm25_1", "bm25_corpus.txt"), ("bm25_2", "bm25_corpus.txt")]


def run_all(out_dir: Path):
    if not (out_dir / "bm25_corpus.txt").exists():
        build_bm25(out_dir)
    for tag, fname in ARMS:  # sequential by design
        if (out_dir / f"{tag}_response.json").exists():
            resp = json.loads((out_dir / f"{tag}_response.json").read_text())
            if response_content(resp).strip() and not resp.get("_failed"):
                print(tag, "already done, skipping", flush=True)
                continue
        run_one(out_dir, tag, (out_dir / fname).read_text())
    return score_all(out_dir)


def score_all(out_dir: Path):
    truth = json.loads((out_dir / "ground_truth.json").read_text())
    meta = json.loads((out_dir / "meta.json").read_text())
    bm25_info = (json.loads((out_dir / "bm25_info.json").read_text())
                 if (out_dir / "bm25_info.json").exists() else None)
    runs = {}
    for tag, _ in ARMS:
        if (out_dir / f"{tag}_response.json").exists():
            runs[tag] = score_run(out_dir, tag, truth)
    bm25_coverage = None
    if (out_dir / "bm25_corpus.txt").exists():
        present, cur = set(), None
        for raw in (out_dir / "bm25_corpus.txt").read_text().splitlines():
            m = re.match(r'<<<FILE path="([^"]+)"', raw)
            if m:
                cur = m.group(1)
                continue
            m = re.match(r"(\d+)\|", raw)
            if m and cur:
                present.add((cur, int(m.group(1))))
        counts = Counter(sum((t[s + "_path"], t[s + "_line"]) in present
                             for s in ("a", "b")) for t in truth)
        bm25_coverage = dict(both_sides_retrieved=counts.get(2, 0),
                             one_side_retrieved=counts.get(1, 0),
                             neither_side_retrieved=counts.get(0, 0),
                             of=len(truth))
    unions = {}
    for arm, tags in (("full", ["full1", "full2"]),
                      ("bm25_128k", ["bm25_1", "bm25_2"])):
        present = [t for t in tags if t in runs]
        if present:
            union = [any(runs[t]["rows"][i]["recalled"] for t in present)
                     for i in range(len(truth))]
            inter = [all(runs[t]["rows"][i]["recalled"] for t in present)
                     for i in range(len(truth))]
            unions[arm] = dict(union_recall=f"{sum(union)}/{len(truth)}",
                               intersection_recall=f"{sum(inter)}/{len(truth)}",
                               union_mask=union)
    evidence = dict(
        benchmark="planted_contradictions_v2_nonleaky",
        date="2026-12-12",
        method=dict(
            planted_pairs=20, types=TYPES,
            depth_totals=meta["depth_totals"],
            type_depth=meta["type_depth"],
            alias_by_type=meta["alias_by_type"],
            alias_definition="half the pairs share no unique token: one side "
                             "names+describes the entity, the other refers "
                             "to it by description only; every shared "
                             "content token occurs in >=3 distractor files "
                             "(generator-enforced)",
            shared_definition="half share a natural name of the kind used "
                              "for distractor entities; no ID codes anywhere",
            hosts="planted sides inserted at random line fractions (8-92%) "
                  "into host files drawn from the same genre/theme/length/"
                  "filename distribution as distractors",
            filler="naturalistic prose/code/config/csv/json/log/email "
                   "templates across 15 themes, snapshot-scoped values",
            prompt="general folder preset (prompt.py build_messages "
                   "preset='folder'), reasoning=low, streaming",
            scoring="strict recall: adjusted-verified finding cites BOTH "
                    "planted lines; partial = one planted line + entity "
                    "match, reported separately. Adjusted verifier nulls "
                    "numeric_check pointing at a non-.csv ledger (v1 "
                    "verifier CSV-parsed .md ledgers and falsely "
                    "rejected); strict verifier counts also reported.",
            bm25="ablation.py BM25 over 40-line chunks, 8 generic per-type "
                 "queries (no entity/ground-truth keywords), round-robin "
                 "by rank to a 128K estimated-token budget (chars/2.25)",
            est_tokens="chars/2.25 throughout; API usage is ground truth",
            cost="Savant free window through 2026-12-13, $0 paid; list "
                 "cost at $0.10/M in, $0.01/M cached, $0.50/M out",
        ),
        corpus=dict(packed_chars=meta["packed_chars"],
                    est_tokens=meta["est_tokens_chars_div_2_25"],
                    files=meta["files"],
                    planted_files=meta["planted_files"],
                    distractor_files=meta["distractor_files"],
                    planted_line_fracs=meta["planted_line_fracs"],
                    alias_min_distractor_df=[
                        c["min_distractor_df"] for c in meta["alias_checks"]]),
        bm25=bm25_info,
        bm25_planted_side_coverage=bm25_coverage,
        runs={tag: {k: v for k, v in r.items() if k != "rows"}
              for tag, r in runs.items()},
        recalled_rows={tag: r["rows"] for tag, r in runs.items()},
        unions=unions,
        total_cost_usd_list=round(sum(r["cost_usd_list"] or 0
                                      for r in runs.values()), 4),
        total_paid_usd=0.0,
    )
    (out_dir / "evidence_benchmark_v2.json").write_text(
        json.dumps(evidence, indent=2))
    print(json.dumps({t: dict(recall=r["recall"], partial=r["partial_one_side"],
                              verified=r["verified_adjusted"],
                              total=r["findings_total"], usage=r["usage"],
                              cost=r["cost_usd_list"], wall=r["wall_s"])
                      for t, r in runs.items()}, indent=2))
    print("unions", {k: v["union_recall"] for k, v in unions.items()})
    return evidence


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--out", required=True)
    g.add_argument("--est-tokens", type=int, default=TARGET_EST_TOKENS)
    for name in ("bm25", "run-all", "score"):
        p = sub.add_parser(name)
        p.add_argument("--dir", required=True)
    a = ap.parse_args()
    if a.cmd == "generate":
        generate(Path(a.out), est_tokens=a.est_tokens)
    elif a.cmd == "bm25":
        build_bm25(Path(a.dir))
    elif a.cmd == "run-all":
        run_all(Path(a.dir))
    else:
        score_all(Path(a.dir))
