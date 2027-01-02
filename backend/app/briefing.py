"""A cited briefing on up to ten bills, built from the public API.

    python3 -m app.briefing BILL_ID [BILL_ID ...] --out briefing.md [--notes notes.txt]
    python3 -m app.briefing --from briefing.snapshot.json --out rebuilt.md

Standard library only, so it runs on an operator's machine without the app's dependencies.
Design: docs/superpowers/specs/2026-12-16-briefing-export-design.md.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
from html import escape
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://sunshineledger-api.josephbernal.com"
SITE = "https://sunshineledger.josephbernal.com"
MAX_BILLS = 10
MAX_QUOTE = 300
TITLE_MAX = 100
STATUS_PAGE = "https://d21z9fmiu2i8g3.cloudfront.net/"
SOURCE_NAMES = {"legiscan": "LegiScan", "legistar": "Legistar", "iqm2": "iQM2"}
TAG_NOTE = ("Each line is tagged. Official record: copied from the official record by a data service, not rechecked by "
            "Sunshine Ledger. AI-drafted: written by a model, not reviewed by a person. News report: what a news "
            "outlet reported.")
SIDES = {"for": "Supported", "against": "Opposed", "concern": "Raised concerns"}
# Which counties each legislative district covers (2022 state plan): every county with at least 2% of the
# district's area, largest first. Built 2026-12-16 from the stored district lines and U.S. Census TIGERweb counties.
COUNTIES_FILE = Path(__file__).parent / "data" / "fl_district_counties.json"
PARTIES = {"D": "Democrat", "R": "Republican"}


def fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "sunshine-ledger-briefing"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def _day(value: str | None) -> str:
    return (value or "date not recorded")[:10]


def _label(version: dict) -> str:
    who = version["generated_by"]
    drafted = f"Drafted by AI ({who[4:]})." if who.startswith("llm:") else f"Source: {who.replace('_', ' ')}."
    reviewed = ("Not reviewed by a person." if version.get("review_status") == "not_reviewed"
                else f"Review status: {str(version.get('review_status')).replace('_', ' ')}.")
    return f"*{drafted} {reviewed}*"


def _latest(sources: list[dict]) -> list[dict]:
    """Each source once, with its most recent retrieval."""
    latest: dict[tuple, dict] = {}
    for source in sorted(sources, key=lambda s: s["retrieved_at"]):
        latest[(source["url"], source.get("publisher"), source.get("document_reference"))] = source
    return list(latest.values())


def _method(version: dict) -> str:
    return (f"Scope: {version['scope_note']}. Evidence: {version['evidence_state'].replace('_', ' ')}. "
            f"Version {version['version']}, method {version['method_version']}.")


def _sources(sources: list[dict]) -> list[str]:
    lines = []
    for source in _latest(sources):
        name = ", ".join(x for x in (source.get("publisher"), source.get("document_reference")) if x)
        lines.append(f"- [{name or source['source_type']}]({source['url']}), retrieved {_day(source['retrieved_at'])}")
    return lines


def _quote(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= MAX_QUOTE:
        return text
    return text[:MAX_QUOTE].rsplit(" ", 1)[0] + " … [quote shortened]"


def _item(item: dict) -> list[str]:
    where = f" ({item['section_ref']})" if item.get("section_ref") else ""
    group = f"**{item['group']}:** " if item.get("group") else ""
    quote = item.get("quote")
    # Bill Says is often the bill's own words: print those once, as the quote.
    verbatim = bool(quote) and " ".join(quote.split()) == " ".join(item["text"].split())
    lines = [f"- {group or ('From the bill' + where + ':' if verbatim else '')}"
             f"{'' if verbatim else item['text'] + where}"]
    if quote:
        lines.append(f"  > {_quote(quote)}")
    if item.get("restates_existing_law"):
        lines.append("  - Existing law that this bill does not change.")
    lines += [f"  - Condition: {c['text']}" for c in item.get("conditions") or []]
    lines += [f"  - Except: {e['text']}" for e in item.get("exceptions") or []]
    return lines


def _layer(title: str, blocks: list[dict]) -> list[str]:
    lines = [f"### {title}", ""]
    blocks = [b for b in blocks if b["current"]["items"]]
    if not blocks:
        return lines + ["Nothing available for this bill.", ""]
    for block in blocks:
        version = block["current"]
        lines += [_label(version), "", f"Scope: {version['scope_note']}. Evidence: "
                  f"{version['evidence_state'].replace('_', ' ')}. Version {version['version']}, "
                  f"method `{version['method_version']}`.", ""]
        for item in sorted(version["items"], key=lambda i: i.get("group") or ""):
            lines += _item(item)
        lines += ["", "Sources:", ""] + _sources(version["sources"]) + [""]
    return lines


def _bill(record: dict, site: str, positions: list[dict] | None = None, companions: list[dict] | None = None) -> list[str]:
    lines = [f"## {record['jurisdiction_name']} {record['bill_number']}: {record['name']}", "",
             f"- Session: {record['session']}",
             f"- Official status: {record['status']}",
             f"- Last action: {record.get('last_action') or 'none recorded'} ({_day(record.get('last_action_date'))})",
             f"- Primary sponsor: {record.get('primary_sponsor') or 'not recorded'}"]
    if record.get("effective"):
        effective = record["effective"]
        lines.append(f"- {_effect_words(record['status'])}: {effective['when']}"
                     + (" (some sections have their own dates)" if effective["has_exceptions"] else ""))
    if record.get("full_text_url"):
        lines.append(f"- [Official bill page]({record['full_text_url']})")
    lines += [f"- [Full record and latest corrections]({site}/bills/{record['entity_id']})", ""]
    if not record.get("full_text"):
        lines += ["**The bill's text is not stored.** Check the official page before relying on anything here.", ""]
    for dispute in record.get("disputes") or []:
        lines += [f"**Under challenge since {_day(dispute['disputed_since'])}:** a "
                  f"{dispute['category'].replace('_', ' ')} report about a {dispute['object_type']} is open.", ""]

    lines += ["### Summary", ""]
    summaries = [c for c in record["claims"] if c["claim_type"] == "what_it_does"]
    for claim in summaries:
        who = claim["generated_by"]
        label = (f"Drafted by AI ({who[4:]})." if who.startswith("llm:") else f"Method: {who.replace('_', ' ')}.")
        lines += [f"*{label}*", "", claim["claim_text"], "", "Sources:", ""] + _sources(claim["sources"]) + [""]
    if not summaries:
        lines += ["No summary available for this bill.", ""]

    lines += ["### What happened and who weighed in", ""] + [f"- {'' if t.startswith('No official reason') else f'[{_origin(record)}] '}{t}" for t in _outcome(record)]
    lines += [f"- [{_origin(record)}] {_companion_text(c)} [Record]({site}/bills/{c['entity_id']})" for c in companions or []]
    lines += ["", POSITIONS_NOTE, ""]
    lines += [f"- [News report] {_position_text(p)} [Source]({p['url']})" for p in _positions(positions)] or ["No positions on record."]
    lines.append("")
    lines += _layer("Bill Says", record["layers"].get("bill_says") or [])
    lines += _layer("Who It Affects", record["layers"].get("who_it_affects") or [])

    lines += ["### Changes and history", ""]
    steps = [a for a in record["actions"] if a["important"]]
    lines += [f"- {_day(a['date'])}: {a['action']}" for a in steps] or ["No action history recorded."]
    if record["votes"]:
        lines += ["", "Votes:", ""]
        lines += [f"- {_day(v['date'])}, {v['description']}: {v['yea']} yes, {v['nay']} no, "
                  f"{'passed' if v['passed'] else 'did not pass'}" for v in record["votes"]]
    if record.get("provision_dates"):
        lines += ["", "Dates for particular provisions:", ""]
        lines += [f"- {p['kind'].replace('_', ' ')}: {p['when']}"
                  + (f" ({p['section']})" if p.get("section") else "") for p in record["provision_dates"]]

    lines += ["", "### Corrections to our statements", ""]
    lines += [f"- {_day(c['decided_at'])}: {c['change_type'].replace('_', ' ')} ({c['severity']}). {c['explanation']}"
              for c in record["corrections"]] or ["None recorded at retrieval."]
    lines += ["", "### Open questions", "", "What these records cannot answer:", ""]
    lines += [f"- {q}" for q in _questions(record, companions or [], positions)]
    return lines + [""]


def fetch_people(api: str, bills: list[dict]) -> dict:
    """Party and district of everyone who voted on these bills."""
    wanted = {one.get("person_entity_id") for b in bills for v in b.get("votes") or [] for one in v.get("votes") or []}
    found: dict = {}
    offset = 0
    while wanted - set(found):
        items = fetch(f"{api}/people?jurisdiction_name=FL&limit=200&offset={offset}").get("items") or []
        if not items:
            break
        found.update({p["entity_id"]: {"party": p.get("party"), "district": p.get("district")}
                      for p in items if p["entity_id"] in wanted})
        offset += len(items)
    return found


def _effect_words(status: str) -> str:
    """The date comes from the bill's text, so a dead bill never took effect."""
    status = (status or "").lower()
    if status.startswith(("passed", "enacted", "adopted")):
        return "Takes effect"
    if status.startswith(("failed", "vetoed", "withdrawn", "replaced", "died", "tabled")):
        return "Would have taken effect"
    return "If enacted, takes effect"


_SOURCE_PREFIX = {"legiscan": "legiscan", "legistar": "legistar_", "iqm2": "iqm2_"}


def stale_bills(bills: list[dict], statuses: list[dict]) -> dict:
    """Bill id -> when its source last updated, for sources that are behind."""
    found = {}
    for record in bills:
        prefix = _SOURCE_PREFIX.get(record.get("source_system") or "")
        matches = [s for s in statuses if prefix and s["key"].startswith(prefix)]
        if len(matches) > 1:
            matches = [s for s in matches if s.get("jurisdiction") == record.get("jurisdiction_name")]
        if matches and matches[0].get("stale"):
            found[record["entity_id"]] = matches[0].get("last_checked_at")
    return found


def _stale_lines(snapshot: dict) -> list[str]:
    stale = snapshot.get("stale") or {}
    return [f"{r['jurisdiction_name']} {r['bill_number']}: our source has not updated since "
            f"{_day(stale[r['entity_id']])}. The record may be out of date; check the official page."
            for r in snapshot["bills"] if r["entity_id"] in stale]


def _failed(status: str) -> bool:
    return (status or "").lower().startswith(("failed", "vetoed", "withdrawn", "replaced", "died", "tabled"))


def _outcome(record: dict) -> list[str]:
    """What the official record shows, in plain sentences. No reason is guessed."""
    out = [f"{record['status']}: {record.get('last_action') or 'no action recorded'} "
           f"({_day(record.get('last_action_date'))})."]
    votes = [f"{v['description']} ({_day(v['date'])}): {v['yea']} yes, {v['nay']} no" for v in record.get("votes") or []]
    if votes:
        out.append("Votes: " + "; ".join(votes) + ".")
    if _failed(record["status"]):
        out.append("No official reason is on record for why it did not pass.")
    return out


def _positions(found: list[dict]) -> list[dict]:
    order = list(SIDES)
    return sorted(found or [], key=lambda p: (order.index(p["side"]) if p["side"] in order else 9, p["who"]))


def _position_text(p: dict) -> str:
    note = f" ({p['note']})" if p.get("note") else ""
    return f"{SIDES.get(p['side'], p['side'])}: {p['who']}{note}. {p['source']}, {_day(p.get('date'))}."


POSITIONS_NOTE = ("Positions below come from news reports, not from lobbying records. Sunshine Ledger has not "
                  "loaded committee appearance or lobbying records for this bill.")


def _group_key(name: str) -> str:
    name = name.lower().strip()
    return name[:-1] if name.endswith("s") else name


def _groups(items: list[dict]) -> list[tuple[str, list[dict]]]:
    """One entry per group of people. "Carrier" and "Carriers" are one group. Largest first."""
    found: dict[str, list[dict]] = {}
    for item in items:
        found.setdefault(_group_key(item.get("group") or "Other"), []).append(item)
    out = []
    for members in found.values():
        names = [m.get("group") or "Other" for m in members]
        out.append((max(set(names), key=lambda n: (names.count(n), n.endswith("s"))), members))
    return sorted(out, key=lambda g: (-len(g[1]), g[0]))


def _kinds(items: list[dict]) -> str:
    duties = sum(1 for i in items if i.get("change_kind") == "obligation")
    perms = sum(1 for i in items if i.get("change_kind") == "permission")
    other = len(items) - duties - perms
    parts = [f"{duties} {'duty' if duties == 1 else 'duties'}" if duties else "",
             _count(perms, "permission") if perms else "", _count(other, "provision") if other else ""]
    return ", ".join(p for p in parts if p)


def _origin(record: dict) -> str:
    return f"Official record, via {SOURCE_NAMES.get(record.get('source_system') or '', 'its data source')}"


def _tag(label: str) -> str:
    return f'<span class="tag">{_e(label)}</span> '


def _companion_text(c: dict) -> str:
    return (f"Companion bill {c['bill_number']} ({c.get('primary_sponsor') or 'sponsor not recorded'}): {c['status']}, "
            f"{c.get('last_action') or 'no action recorded'} ({_day(c.get('last_action_date'))}). "
            f"Steps recorded: {c.get('steps', 0)}.")


def _compact(record: dict) -> dict:
    keys = ("entity_id", "bill_number", "name", "status", "last_action", "last_action_date", "primary_sponsor", "session")
    return {**{k: record.get(k) for k in keys}, "steps": len([a for a in record.get("actions") or [] if a.get("important")])}


def _questions(record: dict, companions: list[dict], positions: list[dict] | None) -> list[str]:
    """What the records cannot answer, from the gaps in them. Nothing here is a guess about why."""
    out = []
    if _failed(record["status"]):
        out.append("Why did it not pass? No official reason is on record.")
        out.append("Was it placed on a committee agenda, and what did the chair decide? Our records do not include "
                   "committee agenda history.")
    out.append("Who testified, registered or lobbied for and against it? Our records do not include committee "
               "appearance or lobbying records.")
    if positions:
        out.append("Is the list of positions complete? It comes from news reports and may be incomplete.")
    out += [f"Why did companion {c['bill_number']} stop at: {c.get('last_action') or 'no action recorded'}?"
            for c in companions if _failed(c["status"])]
    drafted = any(c["generated_by"].startswith("llm:") for c in record["claims"]) or any(
        b["current"]["generated_by"].startswith("llm:") for layer in record["layers"].values() for b in layer)
    if drafted:
        out.append("Are the AI-drafted statements correct? None have been reviewed by a person.")
    return out


def render(snapshot: dict, notes: str | None = None) -> str:
    lines = ["# Sunshine Ledger briefing", "",
             f"Retrieved {snapshot['retrieved_at']} from {snapshot['api']}. {len(snapshot['bills'])} bill(s).", "",
             "## Limitations", "",
             "- This is a snapshot. Bills, summaries and corrections can change after the time above.",
             "- Statements labeled as drafted by AI or not reviewed have not been checked by a person. "
             "Confirm them against the quoted source before relying on them.",
             "- Interpretation and Expected Effect are left out. They are on each bill's page.",
             "- This is not legal advice.",
             f"- {TAG_NOTE}",
             f"- Independent uptime and freshness record for this service: {STATUS_PAGE}",
             *[f"- {line}" for line in _stale_lines(snapshot)], ""]
    for record in snapshot["bills"]:
        lines += _bill(record, snapshot["site"], (snapshot.get("positions") or {}).get(record["entity_id"]),
                       (snapshot.get("companions") or {}).get(record["entity_id"]))
    if notes:
        lines += ["## Private notes (not evidence)", "",
                  "Written by the person who prepared this briefing. Sunshine Ledger has not checked them.", "",
                  notes.strip(), ""]
    return "\n".join(lines)


STYLE = """
:root{color-scheme:light dark;--ink:#1c2430;--soft:#5b6574;--line:#e3e6ea;--bg:#fff;--accent:#0b5cad;--flag:#8a4b00}
@media(prefers-color-scheme:dark){:root{--ink:#e8ebef;--soft:#a3adbb;--line:#2c333d;--bg:#12161c;--accent:#7db7ff;--flag:#f0b462}}
body{margin:0;background:var(--bg);color:var(--ink);font:1.0625rem/1.6 -apple-system,system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:38rem;margin:0 auto;padding:1.25rem 1.125rem 4rem}
h1{font-size:1.35rem;margin:0}h2{font-size:1.1rem;font-weight:500;line-height:1.35;margin:2.5rem 0 .25rem}
h3{font-size:1.05rem;margin:2rem 0 .25rem}p{margin:.6rem 0}a{color:var(--accent)}
.tag{display:inline-block;font-size:.72rem;font-weight:600;border:1px solid var(--line);border-radius:.6rem;padding:0 .45rem;margin-right:.3rem;color:var(--soft)}
.meta,.note,.flag{font-size:.875rem;color:var(--soft)}.flag{color:var(--flag)}
ul{list-style:none;margin:0;padding:0}li{padding:.75rem 0;border-bottom:1px solid var(--line)}
summary{cursor:pointer;min-height:44px;display:flex;align-items:center;gap:.5rem;list-style:none;color:var(--accent);font-size:.9rem}
summary::-webkit-details-marker{display:none}summary::before{content:"\\25B8"}
details[open]>summary::before{content:"\\25BE"}
.section{border-bottom:1px solid var(--line)}.section .section{margin-left:0}.section>summary{color:var(--ink);font-size:1rem;font-weight:600}
blockquote{margin:.5rem 0;padding-left:.75rem;border-left:3px solid var(--line);color:var(--soft);font-size:.95rem}
@media(min-width:48rem){main{max-width:54rem;padding:1.25rem 2rem 3rem}body{line-height:1.5}
h2{margin-top:1.5rem}h3{margin-top:1.25rem}p{margin:.45rem 0}li{padding:.5rem 0}summary{min-height:32px}}
@media print{body{font-size:11pt}summary::before{content:""}}
"""
# A closed arrow section does not print, so open them all first.
PRINT = 'addEventListener("beforeprint",()=>document.querySelectorAll("details").forEach(d=>d.open=true))'


def _e(value) -> str:
    return escape(str(value))


def _fold(title: str, body: str, css: str = "") -> str:
    return f'<details class="{css}"><summary>{_e(title)}</summary>{body}</details>'


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def _links(sources: list[dict]) -> str:
    rows = []
    for source in _latest(sources):
        name = _e(", ".join(x for x in (source.get("publisher"), source.get("document_reference")) if x)
                  or source["source_type"])
        if source["url"].startswith(("https://", "http://")):
            name = f'<a href="{_e(source["url"])}">{name}</a>'
        rows.append(f"<li>{name}, retrieved {_day(source['retrieved_at'])}</li>")
    return f"<ul>{''.join(rows)}</ul>"


def _rows(rows: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{_e(r)}</li>" for r in rows) + "</ul>"


def _html_item(item: dict) -> str:
    conditions, exceptions = item.get("conditions") or [], item.get("exceptions") or []
    limits = [_count(len(found), word) for found, word in ((conditions, "condition"), (exceptions, "exception")) if found]
    where = f" ({item['section_ref']})" if item.get("section_ref") else ""
    detail = "".join(f"<p><strong>Condition:</strong> {_e(c['text'])}</p>" for c in conditions)
    detail += "".join(f"<p><strong>Except:</strong> {_e(e['text'])}</p>" for e in exceptions)
    if item.get("quote"):
        detail += f"<blockquote>{_e(item['quote'])}</blockquote>"
    flag = f'<div class="flag">Has {_e(" and ".join(limits))}</div>' if limits else ""
    text = item["text"][:1].upper() + item["text"][1:] if not item["text"].startswith("(") else item["text"]
    return f"<li>{_e(text)}{flag}{_fold('Source' + where, detail)}</li>"


def _paragraphs(text: str, size: int = 3) -> str:
    """Stored wording, two sentences to a paragraph. A break needs a capital after the stop, so "s. 420" stays whole."""
    sentences = re.split(r"(?<=[.!?]) (?=[A-Z])", text.strip())
    return "".join(f"<p>{_e(' '.join(sentences[i:i + size]))}</p>" for i in range(0, len(sentences), size))


def _when(value: str) -> str:
    day = datetime.strptime(value[:10], "%Y-%m-%d")
    return f"{day:%B} {day.day}, {day.year}"


def _by_group(items: list[dict]) -> str:
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item.get("group") or "Other", []).append(item)
    return "".join(_fold(f"{name} ({len(groups[name])})", f"<ul>{''.join(map(_html_item, groups[name]))}</ul>", "section")
                   for name in sorted(groups))


def _seat(person: dict, counties: dict, chamber_voted: str | None = None) -> str:
    """"Republican · House district 92 · Palm Beach County"."""
    party = person.get("party")
    parts = [PARTIES.get(party, party) if party else "party not recorded"]
    code = person.get("district")
    if not code:
        return f"{parts[0]} · district not recorded"
    chamber, number = code.split("-")
    # The record holds today's seat. A seat in the other chamber cannot be the one held at this vote.
    if chamber_voted and chamber != {"H": "HD", "S": "SD"}.get(chamber_voted, chamber):
        return f"{parts[0]} · district at the time of this vote not on record"
    parts.append(f"{ {'HD': 'House', 'SD': 'Senate'}.get(chamber, chamber)} district {int(number)}")
    names = [name for name, _ in counties.get(code, [])]
    if names:
        shown = names[:3] + ([f"{len(names) - 3} more"] if len(names) > 3 else [])
        listed = ", ".join(shown[:-1]) + (" and " if len(shown) > 1 else "") + shown[-1]
        parts.append(f"{listed} {'County' if len(names) == 1 else 'counties'}")
    return " · ".join(parts)


def _voters(cast: list[dict], people: dict, counties: dict, chamber: str | None) -> str:
    seats = [(one["person_name"], people.get(one.get("person_entity_id"), {})) for one in cast]
    tally: dict[str, int] = {}
    for _, person in seats:
        party = person.get("party")
        name = PARTIES.get(party, party) if party else "party not recorded"
        tally[name] = tally.get(name, 0) + 1
    split = ", ".join(f"{name}: {number}" for name, number in sorted(tally.items(), key=lambda t: -t[1]))
    rows = "".join(f"<li><strong>{_e(name)}</strong><div class=meta>{_e(_seat(person, counties, chamber))}</div></li>"
                   for name, person in sorted(seats, key=lambda seat: seat[0]))
    return f"<p class=note>{_e(split)}</p><ul>{rows}</ul>"


def _votes(votes: list[dict], people: dict) -> str:
    """Each roll call with who voted which way. Names only: no scoring, no commentary."""
    counties = json.loads(COUNTIES_FILE.read_text())
    out = []
    for vote in votes:
        cast: dict[str, list[dict]] = {}
        for one in vote.get("votes") or []:
            cast.setdefault(one["vote"], []).append(one)
        order = sorted(cast, key=lambda way: {"nay": 0, "yea": 1}.get(way.lower(), 2))
        names = "".join(_fold(f"{ {'nay': 'No', 'yea': 'Yes'}.get(way.lower(), way)} ({len(cast[way])})",
                              _voters(cast[way], people, counties, vote.get("chamber"))) for way in order)
        out.append(f"<li>{_e(_day(vote['date']))}, {_e(vote['description'])}<br>{_e(vote['yea'])} yes, "
                   f"{_e(vote['nay'])} no, {'passed' if vote['passed'] else 'did not pass'}"
                   f"{names or '<p class=note>Names not recorded.</p>'}</li>")
    if not out:
        return "<p>No votes recorded.</p>"
    return ("<p class=note>Party and district are the member's current ones on record. Counties are those the "
            f"district covers.</p><ul>{''.join(out)}</ul>")


def _html_bill(record: dict, site: str, people: dict, positions: list[dict] | None = None,
               companions: list[dict] | None = None) -> str:
    effective = record.get("effective")
    facts = [record["status"],
             f"{_effect_words(record['status'])} {effective['when']}" if effective else None]
    name = " ".join((record["name"] or "").split())
    shown = name if len(name) <= TITLE_MAX else name[:TITLE_MAX].rsplit(" ", 1)[0] + "…"
    out = [f"<h2>{_e(record['jurisdiction_name'])} {_e(record['bill_number'])}: {_e(shown)}</h2>",
           f'<p class="meta">{_e(" · ".join(f for f in facts if f))}<br>{_e(record["session"])}, sponsor '
           f"{_e(record.get('primary_sponsor') or 'not recorded')}</p>",
           f'<p class="meta"><a href="{_e(site)}/bills/{_e(record["entity_id"])}">Latest record</a></p>']
    if shown != name:
        out.append(_fold("Full title", f"<p>{_e(name)}</p>"))
    if not record.get("full_text"):
        out.append('<p class="flag">The bill\'s text is not stored. Check the official page first.</p>')
    for dispute in record.get("disputes") or []:
        out.append(f'<p class="flag">Under challenge since {_day(dispute["disputed_since"])}: a '
                   f"{_e(dispute['category'].replace('_', ' '))} report about a {_e(dispute['object_type'])}.</p>")

    out.append("<h3>In short</h3>")
    summaries = [c for c in record["claims"] if c["claim_type"] == "what_it_does"]
    for claim in summaries:
        who = claim["generated_by"]
        label = f"Drafted by AI ({who[4:]})." if who.startswith("llm:") else f"Method: {who.replace('_', ' ')}."
        out.append(_paragraphs(claim["claim_text"]) + f'<p class="note">{_tag("AI-drafted") if who.startswith("llm:") else ""}{_e(label)}</p>'
                   + _fold("Sources", _links(claim["sources"])))
    if not summaries:
        out.append("<p>No summary available for this bill.</p>")

    split = len(out)
    rows = "".join(
        f"<li>{_tag('News report')}{_e(_position_text(p))}" + (f' <a href="{_e(p["url"])}">Source</a>'
                                          if str(p.get("url", "")).startswith(("https://", "http://")) else "") + "</li>"
        for p in _positions(positions))
    out.append(_fold("What happened and who weighed in",
                     "".join(f"<p>{'' if t.startswith('No official reason') else _tag(_origin(record))}{_e(t)}</p>" for t in _outcome(record))
                     + "".join(f'<p>{_tag(_origin(record))}{_e(_companion_text(c))} '
                               f'<a href="{_e(site)}/bills/{_e(c["entity_id"])}">Record</a></p>' for c in companions or [])
                     + f'<p class="note">{_e(POSITIONS_NOTE)}</p>'
                     + (f"<ul>{rows}</ul>" if rows else "<p>No positions on record.</p>"), "section"))

    blocks = [b["current"] for b in record["layers"].get("who_it_affects") or [] if b["current"]["items"]]
    affects: list[str] = []
    for version in blocks:
        items = version["items"]
        old = [i for i in items if i.get("restates_existing_law")]
        new = [i for i in items if not i.get("restates_existing_law")]
        affects.append(f'<p class="note">{_tag("AI-drafted") if version["generated_by"].startswith("llm:") else ""}'
                       f'{_e(_label(version).strip("*"))}</p>')
        affects.append("<ul>" + "".join(
            f"<li><strong>{_e(name)}</strong><div class=meta>{_e(_kinds(members))}</div></li>"
            for name, members in _groups(new)) + "</ul>")
        detail = _by_group(new)
        if old:
            detail += _fold(f"Existing law, unchanged ({len(old)})", _by_group(old), "section")
        affects.append(_fold(f"All {len(items)} provisions, with the bill's words", detail, "section"))
        affects.append(_fold("Where this comes from", f"<p class='note'>{_e(_method(version))}</p>"
                         + _links(version["sources"])))
    drafted = any(v["generated_by"].startswith("llm:") for v in blocks)
    # The AI label is in the heading too: it has to be seen before anyone opens the section.
    counted = len(_groups([i for v in blocks for i in v["items"] if not i.get("restates_existing_law")]))
    title = "Who it affects" + (f" ({_count(counted, 'group')}{', AI-drafted' if drafted else ''})"
                                if blocks else " (nothing available)")
    out.append(_fold(title, "".join(affects) or "<p>Nothing available for this bill.</p>", "section"))

    out.append(_fold(f"How they voted ({_count(len(record["votes"]), "vote")})", f'<p>{_tag(_origin(record))}</p>' + _votes(record["votes"], people), "section"))

    for block in record["layers"].get("bill_says") or []:
        version = block["current"]
        if not version["items"]:
            continue
        body = f'<p class="note">{_e(_label(version).strip("*"))} {_e(_method(version))}</p>'
        body += "".join(f"<blockquote>{_e(i.get('quote') or i['text'])}</blockquote>" for i in version["items"])
        out.append(_fold("The bill's own words", body + _links(version["sources"]), "section"))

    history = [f"Last action: {record.get('last_action') or 'none recorded'}"]
    history += [f"{_day(a['date'])}: {a['action']}" for a in record["actions"] if a["important"]]
    history += [f"{p['kind'].replace('_', ' ')}: {p['when']}" for p in record.get("provision_dates") or []]
    out.append(_fold("Dates and history", f"<p>{_tag(_origin(record))}</p>" + _rows(history or ["No action history recorded."]),
                     "section"))
    fixes = [f"{_day(c['decided_at'])}: {c['change_type'].replace('_', ' ')} ({c['severity']}). {c['explanation']}"
             for c in record["corrections"]]
    out.append(_fold(f"Corrections we've made ({len(fixes)})", _rows(fixes), "section") if fixes
               else '<p class="note">No corrections recorded at retrieval.</p>')
    out.append(_fold("Open questions: what these records cannot answer",
                     _rows(_questions(record, companions or [], positions)), "section"))
    return "".join(out[:split]) + _fold("More information", "".join(out[split:]), "section")


def render_html(snapshot: dict, notes: str | None = None, sample: bool = False) -> str:
    """The reading version: phone width first, detail folded behind arrows."""
    body = [f"<h1>Sunshine Ledger briefing</h1><p class='meta'>{_count(len(snapshot['bills']), 'bill')}, "
            f"retrieved {_when(snapshot['retrieved_at'])}</p>",
            f'<p class="note">{_e(TAG_NOTE)}</p>']
    if sample:
        body.insert(0, f'<p class="flag">Sample briefing. It is a fixed copy from the date below; the live record may '
                       f'have changed. <a href="{_e(snapshot["site"])}">Back to Sunshine Ledger</a></p>')
    body += [f'<p class="flag">{_e(line)}</p>' for line in _stale_lines(snapshot)]
    body += [_html_bill(record, snapshot["site"], snapshot.get("people") or {},
                           (snapshot.get("positions") or {}).get(record["entity_id"]),
                           (snapshot.get("companions") or {}).get(record["entity_id"])) for record in snapshot["bills"]]
    if notes:
        body.append("<h3>Private notes (not evidence)</h3><p class='note'>Written by the person who prepared this. "
                    f"Sunshine Ledger has not checked them.</p><p>{_e(notes.strip())}</p>")
    blob = base64.b64encode(json.dumps(snapshot, sort_keys=True).encode()).decode()
    body.append('<p class="note"><a download="briefing-snapshot.json" '
                f'href="data:application/json;base64,{blob}">Download the data this page was built from (JSON)</a>. '
                "It holds every record used, so each line can be checked. Private notes are not in it.</p>")
    body.append(_fold("Limitations", _rows([
        "This is a snapshot. Bills, summaries and corrections can change after the time above.",
        "Statements drafted by AI or not reviewed have not been checked by a person.",
        "Interpretation and Expected Effect are left out. They are on each bill's page.",
        "This is not legal advice."]) + f'<p class="note">Independent uptime and freshness record: '
                 f'<a href="{STATUS_PAGE}">public status page</a>.</p>', "section"))
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            + ('<meta name="robots" content="noindex">' if sample else "") +
            f"<title>Sunshine Ledger briefing</title><style>{STYLE}</style></head>"
            f"<body><main>{''.join(body)}</main><script>{PRINT}</script></body></html>")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bill_ids", nargs="*")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--from", dest="saved", type=Path, help="rebuild from a saved snapshot")
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--companion", action="append", default=[], metavar="BILL=COMPANION",
                        help="a companion bill's record id, for the bill id before the =")
    parser.add_argument("--positions", type=Path, help="JSON of reported positions, keyed by bill id")
    parser.add_argument("--sample", action="store_true", help="mark an .html briefing as a public sample")
    parser.add_argument("--api", default=API)
    parser.add_argument("--site", default=SITE)
    args = parser.parse_args(argv)
    if bool(args.saved) == bool(args.bill_ids):
        parser.error("give bill ids, or --from a snapshot")
    if args.sample and (args.notes or args.out.suffix != ".html"):
        parser.error("a public sample is an .html file without private notes")
    if len(args.bill_ids) > MAX_BILLS:
        parser.error(f"a briefing holds at most {MAX_BILLS} bills")

    if args.saved:
        snapshot = json.loads(args.saved.read_text())
    else:
        snapshot = {"retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "api": args.api, "site": args.site,
                    "bills": [fetch(f"{args.api}/bills/{bill_id}") for bill_id in args.bill_ids]}
        snapshot["people"] = fetch_people(args.api, snapshot["bills"])
        for spec in args.companion:
            bill_id, other = spec.split("=", 1)
            snapshot.setdefault("companions", {}).setdefault(bill_id, []).append(_compact(fetch(f"{args.api}/bills/{other}")))
        if args.positions:
            snapshot["positions"] = json.loads(args.positions.read_text())
        snapshot["stale"] = stale_bills(snapshot["bills"], fetch(f"{args.api}/sources/status"))
        args.out.with_suffix(".snapshot.json").write_text(json.dumps(snapshot, indent=1, sort_keys=True))
    notes = args.notes.read_text() if args.notes else None
    if args.out.suffix == ".html":
        args.out.write_text(render_html(snapshot, notes, sample=args.sample))
    else:
        args.out.write_text(render(snapshot, notes))
    print(f"wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
