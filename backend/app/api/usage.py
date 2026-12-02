"""Privacy-safe usage counts (docs/USAGE_COUNTS_DESIGN.md).

Daily totals of three events by page kind. Nothing identifying is accepted
or stored; the request's user agent and Origin are read only to drop
crawlers and cross-site posts, then discarded.
"""


import datetime as dt
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth import require_admin
from app.config import settings
from app.db import get_db
from app.models import UsageCount
from app.rate_limit import limiter

router = APIRouter(prefix="/usage", tags=["usage"])

Event = Literal["page_view", "bill_read", "source_click"]
PageKind = Literal[
    "home", "browse", "bill", "person", "district", "map", "promises", "corrections", "methodology", "other"
]

# Crawlers, headless browsers and HTTP libraries. Matching drops the event;
# the user agent itself is never stored.
_NOT_A_READER = re.compile(
    r"bot|crawl|spider|slurp|headless|lighthouse|preview|python|curl|wget|httpx|okhttp|java/|go-http|node-fetch|axios",
    re.IGNORECASE,
)


class UsageEvent(BaseModel):
    # Extra fields are refused, not ignored: a client that tries to send an id
    # is a bug to surface, not data to drop quietly.
    model_config = ConfigDict(extra="forbid")

    event: Event
    page_kind: PageKind


def _is_reader(request: Request) -> bool:
    ua = request.headers.get("user-agent") or ""
    if not ua or _NOT_A_READER.search(ua):
        return False
    return request.headers.get("origin") in settings.cors_allowed_origins_list


@router.post("", status_code=204)
@limiter.limit("60/minute")
def record(request: Request, body: UsageEvent, db: Session = Depends(get_db)) -> Response:
    if not settings.usage_counts_enabled:
        raise HTTPException(status_code=404)
    # Dropped events get the same 204, so a crawler learns nothing from the answer.
    if _is_reader(request):
        stmt = insert(UsageCount).values(
            day=dt.datetime.now(dt.timezone.utc).date(), event=body.event, page_kind=body.page_kind, count=1
        )
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=["day", "event", "page_kind"], set_={"count": UsageCount.count + 1}
            )
        )
        db.commit()
    return Response(status_code=204)


def _monday(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=day.weekday())


@router.get("/weekly")
def weekly(db: Session = Depends(get_db)) -> dict:
    """Public weekly totals (Monday-start weeks, UTC) for /methodology and the grant dossier.

    Only what the daily table holds: page views, 15-second bill reads and source clicks, with the
    ratio that says whether readers verify. No visitor or return-visit numbers exist to publish.
    Off together with the counts: 404 until switched on, so the page never shows a zeroed table.
    """
    if not settings.usage_counts_enabled:
        raise HTTPException(status_code=404)
    rows = db.execute(select(UsageCount)).scalars().all()
    today = dt.datetime.now(dt.timezone.utc).date()
    weeks: dict[dt.date, dict] = {}
    for r in rows:
        wk = weeks.setdefault(
            _monday(r.day),
            {"page_views": 0, "bill_reads": 0, "source_clicks": 0, "page_views_by_kind": {}},
        )
        if r.event == "page_view":
            wk["page_views"] += r.count
            wk["page_views_by_kind"][r.page_kind] = wk["page_views_by_kind"].get(r.page_kind, 0) + r.count
        elif r.event == "bill_read":
            wk["bill_reads"] += r.count
        elif r.event == "source_click":
            wk["source_clicks"] += r.count
    out = []
    for start in sorted(weeks, reverse=True):
        wk = weeks[start]
        reads = wk["bill_reads"]
        out.append(
            {
                "week_start": start.isoformat(),
                "week_end": (start + dt.timedelta(days=6)).isoformat(),
                # The current week is still filling in; show it, but say so.
                "complete": start + dt.timedelta(days=6) < today,
                **wk,
                "source_clicks_per_100_bill_reads": round(100 * wk["source_clicks"] / reads, 1) if reads else None,
            }
        )
    return {
        "counting_since": min(r.day for r in rows).isoformat() if rows else None,
        "weeks": out,
    }


@router.get("/admin")
def readout(db: Session = Depends(get_db), _: str = Depends(require_admin)) -> dict:
    rows = db.execute(
        select(UsageCount).order_by(UsageCount.day.desc(), UsageCount.event, UsageCount.page_kind)
    ).scalars()
    return {
        "rows": [
            {"day": r.day.isoformat(), "event": r.event, "page_kind": r.page_kind, "count": r.count} for r in rows
        ]
    }
