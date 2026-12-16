"""A cited briefing on up to ten bills, built from the public API.

    python3 -m app.briefing BILL_ID [BILL_ID ...] --out briefing.md [--notes notes.txt]
    python3 -m app.briefing --from briefing.snapshot.json --out rebuilt.md

Standard library only, so it runs on an operator's machine without the app's dependencies.
Design: docs/superpowers/specs/2026-12-16-briefing-export-design.md.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://sunshineledger-api.josephbernal.com"
SITE = "https://sunshineledger.josephbernal.com"
MAX_BILLS = 10
MAX_QUOTE = 300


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


def _sources(sources: list[dict]) -> list[str]:
    latest: dict[tuple, dict] = {}
    for source in sorted(sources, key=lambda s: s["retrieved_at"]):
        latest[(source["url"], source.get("publisher"), source.get("document_reference"))] = source
    lines = []
    for source in latest.values():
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


def _bill(record: dict, site: str) -> list[str]:
    lines = [f"## {record['jurisdiction_name']} {record['bill_number']}: {record['name']}", "",
             f"- Session: {record['session']}",
             f"- Official status: {record['status']}",
             f"- Last action: {record.get('last_action') or 'none recorded'} ({_day(record.get('last_action_date'))})",
             f"- Primary sponsor: {record.get('primary_sponsor') or 'not recorded'}"]
    if record.get("effective"):
        effective = record["effective"]
        lines.append(f"- Takes effect: {effective['when']}"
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
    return lines + [""]


def render(snapshot: dict, notes: str | None = None) -> str:
    lines = ["# Sunshine Ledger briefing", "",
             f"Retrieved {snapshot['retrieved_at']} from {snapshot['api']}. {len(snapshot['bills'])} bill(s).", "",
             "## Limitations", "",
             "- This is a snapshot. Bills, summaries and corrections can change after the time above.",
             "- Statements labeled as drafted by AI or not reviewed have not been checked by a person. "
             "Confirm them against the quoted source before relying on them.",
             "- Interpretation and Expected Effect are left out. They are on each bill's page.",
             "- This is not legal advice.", ""]
    for record in snapshot["bills"]:
        lines += _bill(record, snapshot["site"])
    if notes:
        lines += ["## Private notes (not evidence)", "",
                  "Written by the person who prepared this briefing. Sunshine Ledger has not checked them.", "",
                  notes.strip(), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bill_ids", nargs="*")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--from", dest="saved", type=Path, help="rebuild from a saved snapshot")
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--api", default=API)
    parser.add_argument("--site", default=SITE)
    args = parser.parse_args(argv)
    if bool(args.saved) == bool(args.bill_ids):
        parser.error("give bill ids, or --from a snapshot")
    if len(args.bill_ids) > MAX_BILLS:
        parser.error(f"a briefing holds at most {MAX_BILLS} bills")

    if args.saved:
        snapshot = json.loads(args.saved.read_text())
    else:
        snapshot = {"retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "api": args.api, "site": args.site,
                    "bills": [fetch(f"{args.api}/bills/{bill_id}") for bill_id in args.bill_ids]}
        args.out.with_suffix(".snapshot.json").write_text(json.dumps(snapshot, indent=1, sort_keys=True))
    args.out.write_text(render(snapshot, args.notes.read_text() if args.notes else None))
    print(f"wrote {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
