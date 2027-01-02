"""Nightly job: write new Bill Says / Interpretation / Expected Effect
versions for bills whose inputs changed.

Per bill, up to six blocks (Who it affects is the sixth). A block is regenerated only when its input
hash (input text + model + method version) differs from the current
version's, so a new committee staff analysis re-versions the staff blocks
and leaves the Sunshine Ledger blocks alone, and vice versa.

One bill's failure (bad model JSON, Ollama hiccup) is counted and the batch
moves on -- same isolation rule as summarize_batch.

Usage:
    python -m app.pipeline.bill_layers_batch [--limit N] [--dry-run]
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db import SessionLocal
from app.logging_setup import quiet_http_logging
from app.models import Bill, BillLayer, Entity, Source, StaffAnalysis
from app.federal.lens_text import build_federal_who, selected_text as federal_selected_text
from app.federal.policy import eligible_for_generation
from app.pipeline import bill_layers as gen
from app.pipeline import bill_layers_quarantine as quarantine
from app.pipeline.bill_layers_store import current_layer, layer_input_hash, store_layer_version
from app.pipeline.bill_layers_text import extract_effect_section, extract_fiscal_section
from app.pipeline.summarize import LAYERS_SEED, OllamaClient
from app.pipeline.sources import text_digest

logger = logging.getLogger(__name__)


@dataclass
class LayerJob:
    layer: str
    origin: str
    input_text: str
    input_hash: str


def latest_staff_analysis(db: Session, entity_id) -> StaffAnalysis | None:
    return db.execute(
        select(StaffAnalysis)
        .where(StaffAnalysis.entity_id == entity_id, StaffAnalysis.text.isnot(None), StaffAnalysis.text != "")
        .order_by(StaffAnalysis.analysis_date.desc().nulls_last(), StaffAnalysis.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def staff_label(analysis: StaffAnalysis) -> str:
    committee = analysis.committee or "committee not stated"
    when = analysis.analysis_date.isoformat() if analysis.analysis_date else "undated"
    return f"Staff analysis, {committee}, {when}"


def _staff_input(section: str | None, analysis: StaffAnalysis) -> str:
    # The label is part of the input so a newer analysis re-versions the
    # block even when the extracted text is identical: its scope changed.
    return f"{staff_label(analysis)}\n{section if section else f'<no section>|{analysis.id}'}"


def _cut_short(current: BillLayer) -> bool:
    """A Who block the entry cap cut before the cap was raised: run it again."""
    return gen.cut_at_an_older_cap(current.scope_note, len(current.items or []))


def plan_jobs(db: Session, entity: Entity, model: str) -> list[LayerJob]:
    bill = entity.bill
    candidates: list[tuple[str, str, str]] = []
    if bill.source_system == "congress":
        # Federal bills get only the Who-it-affects layer, and only from the
        # sections that mention a nationwide category (app/federal/lens_text.py).
        selected = federal_selected_text(bill.full_text) if bill.full_text else ""
        if selected and settings.layers_who_it_affects:
            h = layer_input_hash("who_it_affects", "sunshine_ledger_ai", selected, model)
            current = current_layer(db, entity.id, "who_it_affects", "sunshine_ledger_ai")
            if current is None or current.input_hash != h or _cut_short(current):
                return [LayerJob("who_it_affects", "sunshine_ledger_ai", selected, h)]
        return []
    if bill.full_text:
        for layer, origin in (
            ("bill_says", "bill_text"),
            ("interpretation", "sunshine_ledger_ai"),
            ("expected_effect", "sunshine_ledger_ai"),
        ):
            candidates.append((layer, origin, bill.full_text))
        if settings.layers_who_it_affects:
            candidates.append(("who_it_affects", "sunshine_ledger_ai", bill.full_text))
    analysis = latest_staff_analysis(db, entity.id)
    if analysis is not None:
        candidates.append(("interpretation", "legislative_staff", _staff_input(extract_effect_section(analysis.text), analysis)))
        candidates.append(("expected_effect", "legislative_staff", _staff_input(extract_fiscal_section(analysis.text), analysis)))

    # A local record's framing (gen.prompt_title) is part of what the model is
    # asked, so it is hashed too; state titles add nothing, keeping their hashes.
    framing = gen.prompt_title(entity)[len(entity.name):]
    jobs: list[LayerJob] = []
    for layer, origin, text in candidates:
        hashed = text + framing if (framing and origin == "sunshine_ledger_ai") else text
        h = layer_input_hash(layer, origin, hashed, model)
        current = current_layer(db, entity.id, layer, origin)
        if current is None or current.input_hash != h or (layer == "who_it_affects" and _cut_short(current)):
            jobs.append(LayerJob(layer, origin, text, h))
    return jobs


def _sources_for(entity: Entity, job: LayerJob, analysis: StaffAnalysis | None) -> list[Source]:
    now = datetime.now(timezone.utc)
    bill = entity.bill
    if job.origin == "legislative_staff" and analysis is not None:
        return [Source(
            url=analysis.source_url,
            document_reference=analysis.committee,
            publisher="Florida Legislature staff",
            source_type="fl_staff_analysis",
            retrieved_at=now,
            metadata_json={"analysis_date": analysis.analysis_date.isoformat() if analysis.analysis_date else None,
                           "used_for": f"bill_layer:{job.layer}", "content_sha256": text_digest(job.input_text)},
        )]
    # Name the document the text came from: its version and the official
    # copy (R7, HB 1389 validation). A Florida bill's text is the
    # Legislature's own PDF whether flsenate.gov or LegiScan served it.
    version = (entity.external_ids or {}).get("text_version") or {}
    reference = bill.bill_number
    if version.get("type"):
        reference += f", {version['type']} text" + (f", {version['date']}" if version.get("date") else "")
    official = bill.source_system == "legiscan" and entity.jurisdiction_name == "FL"
    metadata = {"used_for": f"bill_layer:{job.layer}", "content_sha256": text_digest(job.input_text)}
    if version:
        metadata["text_version"] = {"type": version.get("type"), "date": version.get("date")}
    return [Source(
        url=version.get("url") or bill.full_text_url or "",
        document_reference=reference,
        publisher=("Florida Legislature" if official else "Congress.gov (U.S. Government Publishing Office text)"
                   if bill.source_system == "congress" else f"{entity.jurisdiction_name or ''} via {bill.source_system}".strip()),
        source_type=f"{bill.source_system}_bill_text",
        retrieved_at=now,
        metadata_json=metadata,
    )]


def run_job(db: Session, entity: Entity, job: LayerJob, client, analysis: StaffAnalysis | None):
    bill = entity.bill
    title = gen.prompt_title(entity)
    if (job.layer, job.origin) == ("bill_says", "bill_text"):
        result = gen.build_bill_says(bill.bill_number, entity.name, bill.full_text, client)
    elif (job.layer, job.origin) == ("interpretation", "sunshine_ledger_ai"):
        result = gen.build_ai_interpretation(bill.bill_number, title, bill.full_text, client)
    elif (job.layer, job.origin) == ("expected_effect", "sunshine_ledger_ai"):
        result = gen.build_ai_expected_effect(bill.bill_number, title, bill.full_text, client,
                                              local_jurisdiction=gen.local_jurisdiction(entity))
    elif (job.layer, job.origin) == ("who_it_affects", "sunshine_ledger_ai"):
        build = build_federal_who if bill.source_system == "congress" else gen.build_who_it_affects
        result = build(bill.bill_number, title, bill.full_text, client)
    elif (job.layer, job.origin) == ("interpretation", "legislative_staff"):
        result = gen.build_staff_interpretation(extract_effect_section(analysis.text), staff_label(analysis), client)
    else:
        result = gen.build_staff_expected_effect(extract_fiscal_section(analysis.text), staff_label(analysis), client)
    for d in result.dropped:
        logger.info("%s %s/%s dropped item: %s", bill.bill_number, job.layer, job.origin, d)
    return store_layer_version(
        db, bill_entity_id=entity.id, layer=job.layer, origin=job.origin, result=result,
        input_hash=job.input_hash, generated_by=f"llm:{client.model}",
        sources=_sources_for(entity, job, analysis),
    )


def _bills(db: Session) -> list[Entity]:
    return list(db.execute(
        select(Entity).join(Bill, Bill.entity_id == Entity.id)
        .where(Entity.entity_type == "bill", eligible_for_generation()).options(selectinload(Entity.bill))
        .order_by(Bill.last_action_date.desc().nulls_last())
    ).scalars().all())


def process_bills(
    db: Session,
    client,
    *,
    limit: int | None = None,
    max_minutes: float | None = None,
    clock=time.monotonic,
    report: dict | None = None,
) -> tuple[int, int]:
    """Returns (block versions written, bills failed). `limit` caps bills
    that have work, not bills scanned. `max_minutes`, if given, is a wall
    clock budget: once elapsed time (measured with `clock`, injectable for
    tests) reaches it, no new bill is started -- a bill already started
    still finishes. `max_minutes=0` starts no bill at all.

    A bill that has failed QUARANTINE_AFTER runs in a row on the same inputs
    is skipped (see bill_layers_quarantine), and is not counted as failed.
    If `report` is given it is filled in with: `skipped` (bill number and last
    error of each quarantined bill), `new_failures` (bills that failed this
    run, with the error and how many nights in a row) and `unreachable` (how
    many failures were Ollama being unreachable)."""
    written = failed = processed = 0
    report = report if report is not None else {}
    report.update(skipped=[], new_failures=[], unreachable=0)
    start = clock()
    for entity in _bills(db):
        if not entity.bill:
            continue
        jobs = plan_jobs(db, entity, client.model)
        if not jobs:
            continue
        number = entity.bill.bill_number
        fp = quarantine.fingerprint([j.input_hash for j in jobs])
        held = quarantine.quarantine_state(db, entity.id, fp)
        if held is not None:
            report["skipped"].append({"bill": number, "error": held.get("last_error", ""), "count": held["count"]})
            continue
        if limit is not None and processed >= limit:
            break
        if max_minutes is not None and (clock() - start) >= max_minutes * 60:
            break
        processed += 1
        analysis = latest_staff_analysis(db, entity.id)
        try:
            for job in jobs:
                if run_job(db, entity, job, client, analysis) is not None:
                    written += 1
        except Exception as exc:  # noqa: BLE001 -- one bad bill shouldn't kill the batch
            db.rollback()
            failed += 1
            logger.warning("FAIL %s: %s", number, exc)
            if isinstance(exc, _UNREACHABLE):
                # Ollama being down is not this bill's fault: never count it toward quarantine.
                report["unreachable"] += 1
                continue
            count = quarantine.record_failure(db, entity.id, fp, f"{type(exc).__name__}: {exc}")
            report["new_failures"].append({"bill": number, "error": str(exc)[:200], "count": count})
        else:
            quarantine.clear(db, entity.id)
    return written, failed


# Failures that mean "cannot reach Ollama", not "this bill is bad".
_UNREACHABLE = (httpx.ConnectError, httpx.ConnectTimeout)

# Failures with nothing written at or above this many bills in one run look
# systemic (the model or Ollama is broken), not like one bad bill.
SYSTEMIC_FAILURES = 3


def exit_code(*, written: int, failed: int, unreachable: int = 0) -> int:
    """Non-zero only for a SYSTEMIC failure, so run-ingestion.sh's step
    recording is not tripped by one or two bad bills: nothing written AND
    either Ollama could not be reached, or SYSTEMIC_FAILURES or more bills
    failed. Bills that keep failing are quarantined and listed separately."""
    if written > 0:
        return 0
    return 1 if unreachable > 0 or failed >= SYSTEMIC_FAILURES else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    quiet_http_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="Max bills with work to process this run.")
    parser.add_argument("--max-minutes", type=float, default=180, help="Wall clock budget in minutes; no new bill starts once elapsed.")
    parser.add_argument("--dry-run", action="store_true", help="List planned jobs; no model calls, no writes.")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.dry_run:
            n = 0
            for entity in _bills(db):
                jobs = plan_jobs(db, entity, settings.ollama_layers_model) if entity.bill else []
                if jobs:
                    n += 1
                    print(f"{entity.bill.bill_number}: " + ", ".join(f"{j.layer}/{j.origin}" for j in jobs))
                    if args.limit and n >= args.limit:
                        break
            print(f"\n{n} bill(s) with work.")
        else:
            client = OllamaClient(
                model=settings.ollama_layers_model, timeout=300, temperature=0, num_predict=4096, seed=LAYERS_SEED
            )
            report: dict = {}
            ok, bad = process_bills(db, client, limit=args.limit, max_minutes=args.max_minutes, report=report)
            print(f"\nDone: {ok} block version(s) written, {bad} bill(s) failed.")
            for f in report["new_failures"]:
                note = " (quarantined from the next run)" if f["count"] >= quarantine.QUARANTINE_AFTER else ""
                print(f"  NEW FAILURE {f['bill']} (night {f['count']} of {quarantine.QUARANTINE_AFTER}){note}: {f['error']}")
            if report["unreachable"]:
                print(f"  OLLAMA UNREACHABLE for {report['unreachable']} bill(s)")
            if report["skipped"]:
                print(f"Known failures, skipped (retried when the bill text changes or after {quarantine.QUARANTINE_DAYS} days):")
                for s in report["skipped"]:
                    print(f"  {s['bill']}: failed {s['count']} runs in a row; last error: {s['error']}")
            sys.exit(exit_code(written=ok, failed=bad, unreachable=report["unreachable"]))
    finally:
        db.close()
