"""Export a fixed, reproducible sample of bills and their CURRENT Sunshine Ledger AI layers as JSONL for the
independent grader (grade_layers.py; Todoist 6hxjxV7MMf42RJ2p). Reads only; writes nothing to the database.

Runs inside the backend container, which already has the app and database settings. No deploy needed: the
script is piped in on stdin. From the repo root on the Mac:

    C=$(docker --context sunshine-vm ps -q -f label=com.docker.compose.project=sunshineledger \
          -f label=com.docker.compose.service=backend)
    docker --context sunshine-vm exec -i "$C" python - --state 12 --local 8 --bill "HB 1389" \
        < infra/aws/grader/export_sample.py > grader-sample.jsonl

One JSON object per line: id, bill_number, session, level, jurisdiction, name, text,
layers{interpretation|expected_effect|who_it_affects: {version, items}}. Progress goes to stderr.
Only the sunshine_ledger_ai origin is sampled (legislative staff text is not the model's work).
The same --seed gives the same bills as long as the set of eligible bills has not changed.
"""

from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import func, select, text

from app.db import SessionLocal
from app.models import Bill, BillLayer, Entity

GRADED = ("interpretation", "expected_effect", "who_it_affects")
MAX_TEXT = 150_000  # characters; longer texts are cut and flagged, so the grader never sees a silent truncation


def eligible(db, level_filter):
    """Bills with full text and at least one current AI layer the grader checks."""
    has_layer = (
        select(BillLayer.bill_entity_id)
        .where(BillLayer.origin == "sunshine_ledger_ai", BillLayer.layer.in_(GRADED), BillLayer.superseded_at.is_(None))
        .distinct()
    )
    q = (
        select(Entity, Bill)
        .join(Bill, Bill.entity_id == Entity.id)
        .where(Bill.full_text.isnot(None), func.length(Bill.full_text) > 200, Entity.id.in_(has_layer))
    )
    return q.where(level_filter)


def record(db, entity, bill) -> dict | None:
    rows = db.execute(
        select(BillLayer).where(
            BillLayer.bill_entity_id == entity.id,
            BillLayer.origin == "sunshine_ledger_ai",
            BillLayer.layer.in_(GRADED),
            BillLayer.superseded_at.is_(None),
        )
    ).scalars().all()
    layers = {r.layer: {"version": r.version, "items": r.items or []} for r in rows if r.items}
    if not layers:
        return None
    body = bill.full_text or ""
    truncated = len(body) > MAX_TEXT
    return {
        "id": str(entity.id),
        "bill_number": bill.bill_number,
        "session": bill.session,
        "level": entity.jurisdiction_level or "unknown",
        "jurisdiction": entity.jurisdiction_name or "",
        "name": entity.name,
        "text": body[:MAX_TEXT],
        "text_truncated": truncated,
        "layers": layers,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=int, default=12, help="random state bills")
    ap.add_argument("--local", type=int, default=8, help="random county/city records")
    ap.add_argument("--bill", action="append", default=[], help="always include this bill number (repeatable)")
    ap.add_argument("--seed", type=float, default=0.20261215, help="Postgres setseed value, between -1 and 1")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        db.execute(text("SELECT setseed(:s)"), {"s": args.seed})
        picked: list[tuple] = []
        for bn in args.bill:
            row = db.execute(eligible(db, Bill.bill_number == bn).order_by(Bill.session.desc()).limit(1)).first()
            if row:
                picked.append(tuple(row))
            else:
                print(f"--bill {bn}: no bill with text and current AI layers", file=sys.stderr)
        seen = {e.id for e, _ in picked}
        for level_filter, n in (
            (Entity.jurisdiction_level == "state", args.state),
            (Entity.jurisdiction_level.in_(("county", "city")), args.local),
        ):
            rows = db.execute(eligible(db, level_filter).order_by(func.random()).limit(n + len(seen))).all()
            picked += [tuple(r) for r in rows if r[0].id not in seen][:n]
            seen |= {r[0].id for r in rows}

        written = statements = 0
        for entity, bill in picked:
            rec = record(db, entity, bill)
            if rec is None:
                continue
            print(json.dumps(rec, ensure_ascii=False))
            written += 1
            statements += sum(len(v["items"]) for v in rec["layers"].values())
            print(f"{rec['bill_number']:<14} {rec['level']:<7} {len(rec['text']):>7} chars"
                  f"{' (TRUNCATED)' if rec['text_truncated'] else ''}", file=sys.stderr)
        print(f"{written} records, {statements} statements, seed {args.seed}", file=sys.stderr)
    finally:
        db.close()


if __name__ == "__main__":
    main()
