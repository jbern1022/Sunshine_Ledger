"""Set aside bills whose layer generation keeps failing, so one bad bill is not
retried (and reported as a failed run) every night.

Why: the layers run uses temperature 0 and a fixed seed, so the same bill text
gives the same model output. A bill that failed once (an Ollama HTTP 500, or
malformed JSON) fails the same way every night. On 2026-12-20/21 the only bills
left in the queue were two such bills, so each run wrote nothing, failed two,
and flagged the whole ingestion as failed.

Rule: a bill that has failed QUARANTINE_AFTER nights in a row on the same
inputs is skipped, until either its inputs change (new bill text, new staff
analysis, a model or method change: all of which change the job input hashes)
or QUARANTINE_DAYS pass (a model or Ollama upgrade gets a fresh try). A success
clears the record. A failure to reach Ollama at all is NOT the bill's fault and
is never recorded.

State lives in `crawl_checkpoints` (a generic keyed JSON store), one row per
failing bill under the key `bill_layers_fail:<entity id>`, so there is no schema
change. Rows exist only for bills that are currently failing.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CrawlCheckpoint

QUARANTINE_AFTER = 3
QUARANTINE_DAYS = 7
KEY_PREFIX = "bill_layers_fail:"
_ERROR_CHARS = 300


def _key(entity_id) -> str:
    return f"{KEY_PREFIX}{entity_id}"


def fingerprint(input_hashes: list[str]) -> str:
    """One value for everything that went into this bill's planned jobs."""
    return hashlib.sha256("|".join(sorted(input_hashes)).encode()).hexdigest()


def _row(db: Session, entity_id) -> CrawlCheckpoint | None:
    return db.execute(select(CrawlCheckpoint).where(CrawlCheckpoint.key == _key(entity_id))).scalar_one_or_none()


def quarantine_state(db: Session, entity_id, fp: str, *, now: datetime | None = None) -> dict | None:
    """The failure record if this bill should be skipped now, else None."""
    now = now or datetime.now(timezone.utc)
    row = _row(db, entity_id)
    if row is None:
        return None
    state = row.state
    if state.get("fingerprint") != fp or int(state.get("count", 0)) < QUARANTINE_AFTER:
        return None
    last = datetime.fromisoformat(state["last_failed_at"])
    if now - last >= timedelta(days=QUARANTINE_DAYS):
        return None
    return state


def record_failure(db: Session, entity_id, fp: str, error: str, *, now: datetime | None = None) -> int:
    """Count one more failure on these inputs (restarting at 1 if they changed).
    Returns the consecutive-failure count."""
    now = now or datetime.now(timezone.utc)
    row = _row(db, entity_id)
    prior = int(row.state.get("count", 0)) if row is not None and row.state.get("fingerprint") == fp else 0
    state = {
        "count": prior + 1,
        "fingerprint": fp,
        "last_error": error[:_ERROR_CHARS],
        "last_failed_at": now.isoformat(),
    }
    if row is None:
        db.add(CrawlCheckpoint(key=_key(entity_id), state=state, updated_at=now))
    else:
        row.state, row.updated_at = state, now
    db.commit()
    return state["count"]


def clear(db: Session, entity_id) -> None:
    row = _row(db, entity_id)
    if row is not None:
        db.delete(row)
        db.commit()
