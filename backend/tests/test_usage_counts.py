"""Privacy-safe usage counts (docs/USAGE_COUNTS_DESIGN.md).

Daily totals only: no identifiers, no bill or person ids, no IP or user agent
stored. Off by default because it changes a promise on /privacy.
"""

import datetime as dt

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import UsageCount

ORIGIN = "http://localhost:3000"
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15"


@pytest.fixture()
def enabled(monkeypatch):
    monkeypatch.setattr(settings, "usage_counts_enabled", True)
    monkeypatch.setattr(settings, "cors_allowed_origins", ORIGIN)


def _post(client, body, *, origin=ORIGIN, ua=BROWSER_UA):
    headers = {}
    if origin:
        headers["Origin"] = origin
    if ua is not None:
        headers["User-Agent"] = ua
    return client.post("/usage", json=body, headers=headers)


def _rows(db):
    return {(r.event, r.page_kind): r.count for r in db.execute(select(UsageCount)).scalars()}


def test_off_by_default_answers_404_and_writes_nothing(client, db_session):
    assert settings.usage_counts_enabled is False
    resp = _post(client, {"event": "page_view", "page_kind": "bill"})
    assert resp.status_code == 404
    assert _rows(db_session) == {}


def test_counts_a_page_view_as_a_daily_total(client, db_session, enabled):
    for _ in range(3):
        assert _post(client, {"event": "page_view", "page_kind": "bill"}).status_code == 204
    _post(client, {"event": "source_click", "page_kind": "bill"})

    rows = db_session.execute(select(UsageCount)).scalars().all()
    assert {(r.event, r.page_kind, r.count) for r in rows} == {("page_view", "bill", 3), ("source_click", "bill", 1)}
    assert all(r.day == dt.datetime.now(dt.timezone.utc).date() for r in rows)


def test_stores_nothing_but_day_event_kind_and_count(db_session):
    """The table itself is the privacy guarantee: no column could hold an
    identifier, a URL, an IP or a user agent."""
    assert set(UsageCount.__table__.columns.keys()) == {"day", "event", "page_kind", "count"}


@pytest.mark.parametrize(
    "body",
    [
        {"event": "page_view", "page_kind": "bill", "bill_id": "abc"},  # identifiers refused, not ignored
        {"event": "search", "page_kind": "browse"},  # unknown event
        {"event": "page_view", "page_kind": "/bills/0b3edc73"},  # a path is not a kind
        {"event": "page_view"},
    ],
)
def test_rejects_anything_outside_the_fixed_vocabulary(client, db_session, enabled, body):
    assert _post(client, body).status_code == 422
    assert _rows(db_session) == {}


@pytest.mark.parametrize(
    "ua",
    [
        "",
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "Mozilla/5.0 (X11; Linux x86_64) HeadlessChrome/120.0 Safari/537.36",
        "python-requests/2.31",
        "curl/8.4.0",
    ],
)
def test_drops_crawlers_and_scripts_silently(client, db_session, enabled, ua):
    """Answered like a success so a crawler learns nothing, but not counted."""
    assert _post(client, {"event": "page_view", "page_kind": "home"}, ua=ua).status_code == 204
    assert _rows(db_session) == {}


@pytest.mark.parametrize("origin", [None, "https://evil.example"])
def test_drops_requests_not_from_the_site(client, db_session, enabled, origin):
    assert _post(client, {"event": "page_view", "page_kind": "home"}, origin=origin).status_code == 204
    assert _rows(db_session) == {}


def test_admin_readout_requires_auth(client, enabled):
    assert client.get("/usage/admin").status_code == 401


def test_admin_readout_lists_daily_rows(client, db_session, enabled, monkeypatch):
    _post(client, {"event": "bill_read", "page_kind": "bill"})
    resp = client.get("/usage/admin", auth=("testadmin", "testpass"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["rows"] == [
        {"day": dt.datetime.now(dt.timezone.utc).date().isoformat(), "event": "bill_read", "page_kind": "bill", "count": 1}
    ]


def _seed(db, day, event, kind, count):
    db.add(UsageCount(day=day, event=event, page_kind=kind, count=count))
    db.commit()


def test_weekly_is_404_when_counts_are_off(client):
    assert client.get("/usage/weekly").status_code == 404


def test_weekly_is_public_and_sums_monday_weeks(client, db_session, enabled):
    monday = dt.date(2026, 11, 23)  # a Monday, a finished week
    _seed(db_session, monday, "page_view", "bill", 10)
    _seed(db_session, monday + dt.timedelta(days=3), "page_view", "home", 5)
    _seed(db_session, monday + dt.timedelta(days=6), "bill_read", "bill", 8)
    _seed(db_session, monday + dt.timedelta(days=6), "source_click", "bill", 2)
    resp = client.get("/usage/weekly")  # no auth
    assert resp.status_code == 200
    body = resp.json()
    assert body["counting_since"] == "2026-11-23"
    (wk,) = body["weeks"]
    assert wk["week_start"] == "2026-11-23" and wk["week_end"] == "2026-11-29"
    assert wk["complete"] is True
    assert (wk["page_views"], wk["bill_reads"], wk["source_clicks"]) == (15, 8, 2)
    assert wk["page_views_by_kind"] == {"bill": 10, "home": 5}
    assert wk["source_clicks_per_100_bill_reads"] == 25.0


def test_weekly_marks_the_current_week_partial_and_handles_no_reads(client, db_session, enabled):
    _seed(db_session, dt.datetime.now(dt.timezone.utc).date(), "page_view", "home", 1)
    wk = client.get("/usage/weekly").json()["weeks"][0]
    assert wk["complete"] is False
    assert wk["source_clicks_per_100_bill_reads"] is None


def test_weekly_with_no_rows_is_empty(client, enabled):
    assert client.get("/usage/weekly").json() == {"counting_since": None, "weeks": []}


def test_weekly_exposes_only_totals(client, db_session, enabled):
    _seed(db_session, dt.date(2026, 11, 23), "page_view", "bill", 1)
    wk = client.get("/usage/weekly").json()["weeks"][0]
    assert set(wk) == {
        "week_start", "week_end", "complete", "page_views", "bill_reads", "source_clicks",
        "page_views_by_kind", "source_clicks_per_100_bill_reads",
    }
