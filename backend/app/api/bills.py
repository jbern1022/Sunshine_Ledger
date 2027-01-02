from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.bill_layers_admin import review_state, approved_items
from app.pipeline.bill_layers_text import is_bare_definition
from app.auth import require_admin
from app.federal.policy import eligible_for_generation
from app.db import get_db
from app.models import (
    Bill,
    BillLayer,
    BillTextVersion,
    BillLayerSource,
    BillTag,
    Claim,
    DemographicOverlay,
    Entity,
    Event,
    Relationship,
    StaffAnalysis,
    Tag,
)
from app.api.corrections import bill_accountability
from app.api.reader_status import reader_status_expr, reader_status_filter
from app.pipeline.effective_date import effective_clause, provision_dates
from app.pipeline.item_kind import item_kind
from app.pipeline.rule_delegations import find_rule_delegations
from app.pipeline.statute_versions import online_sunshine_url, statute_versions
from app.pipeline.topic_tagging import set_bill_tag_active
from app.api.staff_excerpt import staff_excerpt
from app.pipeline.summarize import REVIEWED_GENERATED_BY
from app.schemas.bill import (
    ActionOut,
    AmendmentOut,
    BillDetail,
    BillLayersOut,
    CivicOut,
    BillListItem,
    BillListResponse,
    BillTagUpdate,
    EffectiveOut,
    ProvisionDateOut,
    RuleDelegationOut,
    ClaimOut,
    DemographicMetricOut,
    DemographicOverlayOut,
    IndividualVoteOut,
    LayerBlockOut,
    LayerItemOut,
    LayerVersionOut,
    NewsItemOut,
    RollCallOut,
    SourceOut,
    SponsorOut,
    FiledTextOut,
    SessionCount,
    StatusCount,
    TagCount,
    TagOut,
    TextVersionOut,
    TextVersionsOut,
)

router = APIRouter(prefix="/bills", tags=["bills"])


def _what_it_does(claims: list[Claim]) -> str | None:
    # A person-reviewed summary wins over any model one.
    for claim in sorted(claims, key=lambda c: c.generated_by != REVIEWED_GENERATED_BY):
        if claim.claim_type == "what_it_does":
            return claim.claim_text
    return None


def _to_list_item(
    entity: Entity, *, primary_sponsor: str | None = None, tags: list[TagOut] | None = None
) -> BillListItem:
    bill = entity.bill
    claims = entity.claims
    source_count = len({s.source_id for c in claims for s in c.source_links})
    return BillListItem(
        entity_id=entity.id,
        bill_number=bill.bill_number,
        name=entity.name,
        session=bill.session,
        chamber=bill.chamber,
        status=bill.status,
        jurisdiction_level=entity.jurisdiction_level,
        jurisdiction_name=entity.jurisdiction_name,
        geo_scope_type=bill.geo_scope_type,
        geo_scope_names=bill.geo_scope_names,
        introduced_date=bill.introduced_date,
        last_action_date=bill.last_action_date,
        last_action=bill.last_action,
        what_it_does=_what_it_does(claims),
        source_count=source_count,
        full_text_url=bill.full_text_url,
        primary_sponsor=primary_sponsor,
        tags=tags or [],
        source_system=bill.source_system,
        item_type=(entity.attributes or {}).get("item_type"),
        item_kind=item_kind((entity.attributes or {}).get("item_type")),
    )


def _tag_out(bill_tag: BillTag, tag: Tag) -> TagOut:
    return TagOut(
        bill_tag_id=bill_tag.id,
        slug=tag.slug,
        label=tag.label,
        tag_source=bill_tag.tag_source,
        active=bill_tag.active,
    )


def _active_tags_by_bill(db: Session, entity_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[TagOut]]:
    """One batched query for a whole page of bills, rather than one query per
    bill. Only active (non-hidden) badges are returned -- callers rendering
    a bill's public badges should never see a hidden one."""
    if not entity_ids:
        return {}
    stmt = (
        select(BillTag, Tag)
        .join(Tag, Tag.id == BillTag.tag_id)
        .where(BillTag.bill_entity_id.in_(entity_ids), BillTag.active.is_(True))
    )
    result: dict[uuid.UUID, list[TagOut]] = {}
    for bill_tag, tag in db.execute(stmt).all():
        result.setdefault(bill_tag.bill_entity_id, []).append(_tag_out(bill_tag, tag))
    return result


def _pick_primary_sponsor(sponsors: list[Entity]) -> Entity | None:
    """The bill's primary sponsor among its `sponsor` relationships.

    Florida committee substitutes list the committees that produced them as
    sponsors too (HB 1389: Commerce Committee, the Housing subcommittee,
    then Rep. Mike Redondo) -- 1,065 state bills as of 2026-09-25. A
    committee has no district, so prefer the first sponsor that has one
    (a legislator), and fall back to the first sponsor for bills whose only
    sponsors are committees, or local bills, whose sponsors carry no
    district at all.
    """
    for sponsor in sponsors:
        attributes = sponsor.attributes or {}
        if attributes.get("district") and not attributes.get("committee"):
            return sponsor
    return sponsors[0] if sponsors else None


def _sponsors_in_order(stmt):
    return stmt.order_by(Relationship.created_at, Relationship.id)


def _primary_sponsors_by_bill(db: Session, entity_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """One batched query for a whole page of bills, rather than one query per bill."""
    if not entity_ids:
        return {}
    stmt = _sponsors_in_order(
        select(Relationship.to_entity_id, Entity)
        .join(Entity, Entity.id == Relationship.from_entity_id)
        .where(Relationship.to_entity_id.in_(entity_ids), Relationship.relationship_type == "sponsor")
    )
    sponsors: dict[uuid.UUID, list[Entity]] = {}
    for bill_entity_id, sponsor in db.execute(stmt).all():
        sponsors.setdefault(bill_entity_id, []).append(sponsor)
    return {bill_id: _pick_primary_sponsor(entities).name for bill_id, entities in sponsors.items()}


@router.get("", response_model=BillListResponse)
def list_bills(
    q: str | None = Query(None, description="Free-text search over bill number and title"),
    jurisdiction_name: str | None = Query(None, description="e.g. FL, Miami, Jacksonville"),
    jurisdiction_level: str | None = Query(None, description="state | city | county"),
    status: str | None = Query(None),
    session: str | None = Query(None, description="e.g. '2025 Regular Session' (see /bills/sessions)"),
    geo_scope_name: str | None = Query(None, description="e.g. 'Miami-Dade County' -- matches Bill.geo_scope_names"),
    tag: str | None = Query(None, description="Tag slug, e.g. 'housing' -- matches bills with that active badge"),
    sponsor_entity_id: uuid.UUID | None = Query(
        None, description="Only bills sponsored or co-sponsored by this legislator entity"
    ),
    district: str | None = Query(None, description="e.g. 'HD-101' -- bills sponsored from that district while the sponsor held the seat"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> BillListResponse:
    stmt = (
        select(Entity)
        .join(Bill, Bill.entity_id == Entity.id)
        .where(Entity.entity_type == "bill")
        .options(selectinload(Entity.bill), selectinload(Entity.claims).selectinload(Claim.source_links))
    )

    if jurisdiction_name:
        stmt = stmt.where(Entity.jurisdiction_name == jurisdiction_name)
    elif not sponsor_entity_id:
        # "All jurisdictions" leaves out federal bills that only appeared
        # because of a roll call; a few hundred of them would bury the
        # state and local bills. Choose the United States, or follow a
        # sponsor, to see them.
        from app.federal.policy import eligible_for_generation

        stmt = stmt.where(eligible_for_generation())
    if jurisdiction_level:
        stmt = stmt.where(Entity.jurisdiction_level == jurisdiction_level)
    if status:
        # Grouped as readers see them (D9): "Introduced" leaves out ended
        # bills LegiScan never moved on; "Died" finds them.
        stmt = stmt.where(reader_status_filter(status))
    if session:
        stmt = stmt.where(Bill.session == session)
    if geo_scope_name:
        stmt = stmt.where(Bill.geo_scope_names.any(geo_scope_name))
    if tag:
        stmt = stmt.where(
            Entity.id.in_(
                select(BillTag.bill_entity_id)
                .join(Tag, Tag.id == BillTag.tag_id)
                .where(Tag.slug == tag, BillTag.active.is_(True))
            )
        )
    if sponsor_entity_id:
        sponsored_bill_ids = select(Relationship.to_entity_id).where(
            Relationship.from_entity_id == sponsor_entity_id,
            Relationship.relationship_type.in_(["sponsor", "co_sponsor"]),
        )
        stmt = stmt.where(Entity.id.in_(sponsored_bill_ids))
    if district:
        from app.districts.service import BadDistrictCode, sponsored_bill_ids

        try:
            stmt = stmt.where(Entity.id.in_(sponsored_bill_ids(district)))
        except BadDistrictCode:
            raise HTTPException(status_code=422, detail="district must look like HD-101, SD-024 or CD-012")
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Entity.name.ilike(like), Bill.bill_number.ilike(like)))

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    stmt = stmt.order_by(Bill.last_action_date.desc().nulls_last()).offset(offset).limit(limit)
    entities = db.execute(stmt).scalars().all()

    sponsors_by_bill = _primary_sponsors_by_bill(db, [e.id for e in entities])
    tags_by_bill = _active_tags_by_bill(db, [e.id for e in entities])
    items = [
        _to_list_item(e, primary_sponsor=sponsors_by_bill.get(e.id), tags=tags_by_bill.get(e.id))
        for e in entities
    ]

    return BillListResponse(total=total, items=items)


# Declared before /{entity_id} for the same route-ordering reason as /statuses.
@router.get("/tags", response_model=list[TagCount])
def list_tags(db: Session = Depends(get_db)) -> list[TagCount]:
    """Active badge categories with counts of (active-tagged) bills carrying
    each, for building a filter UI. Only active Tags are listed -- a
    deactivated badge category shouldn't appear as a filter option."""
    stmt = (
        select(Tag.slug, Tag.label, func.count(BillTag.id).label("n"))
        .join(BillTag, BillTag.tag_id == Tag.id)
        .where(Tag.active.is_(True), BillTag.active.is_(True))
        .group_by(Tag.slug, Tag.label)
        .order_by(func.count(BillTag.id).desc(), Tag.label)
    )
    return [TagCount(slug=slug, label=label, count=n) for slug, label, n in db.execute(stmt).all()]


# Under /bills/admin so the Cloudflare Access rule for admin paths covers it
# (it was /bills/tags/{id}, outside every /admin prefix, so only HTTP Basic guarded it).
@router.patch("/admin/tags/{bill_tag_id}", response_model=TagOut)
def update_bill_tag(
    bill_tag_id: uuid.UUID,
    body: BillTagUpdate,
    db: Session = Depends(get_db),
    _admin: str = Depends(require_admin),
) -> TagOut:
    """Toggle one badge's visibility on a bill (hide/reactivate). Admin-only,
    same as the flag-review endpoints in app/api/flags.py -- this controls
    what badge is publicly shown on a bill, not a read-only action. Logs a
    tag_hidden/tag_reactivated Event; never deletes the assignment."""
    try:
        bill_tag = set_bill_tag_active(db, bill_tag_id, active=body.active)
    except ValueError:
        raise HTTPException(status_code=404, detail="Bill tag not found")

    return _tag_out(bill_tag, bill_tag.tag)


# Declared before /{entity_id}: FastAPI matches routes in definition order,
# so a dynamic path defined first would swallow "/bills/statuses" and try to
# parse "statuses" as a UUID.
def _session_order(session: str) -> tuple[int, bool, str]:
    """Newest year first; within a year the regular session, then specials."""
    year = int(session[:4]) if session[:4].isdigit() else 0
    return (-year, "Regular" not in session, session)


# Declared before /{entity_id} for the same route-ordering reason as /statuses.
@router.get("/sessions", response_model=list[SessionCount])
def list_sessions(
    jurisdiction_name: str | None = Query(None, description="Scope counts to one jurisdiction"),
    db: Session = Depends(get_db),
) -> list[SessionCount]:
    """Legislative sessions with bill counts, newest first. State bill
    numbers repeat every session (HB 117 exists in 2024, 2025 and 2026), so
    this is how to look at one session at a time."""
    stmt = (
        select(Bill.session, func.count().label("n"))
        .join(Entity, Entity.id == Bill.entity_id)
        .where(Entity.entity_type == "bill", Bill.session.isnot(None))
        .group_by(Bill.session)
    )
    if jurisdiction_name:
        stmt = stmt.where(Entity.jurisdiction_name == jurisdiction_name)
    else:
        stmt = stmt.where(eligible_for_generation())  # same scope as the unfiltered bill list
    rows = sorted(db.execute(stmt).all(), key=lambda row: _session_order(row[0]))
    return [SessionCount(session=session, count=n) for session, n in rows]


@router.get("/statuses", response_model=list[StatusCount])
def list_statuses(
    jurisdiction_name: str | None = Query(None, description="Scope counts to one jurisdiction"),
    db: Session = Depends(get_db),
) -> list[StatusCount]:
    """Distinct bill statuses with counts, for building a filter.

    Driven by what's actually in the data rather than a hardcoded list. The
    three sources use different vocabularies -- LegiScan has
    Introduced/Engrossed/Passed/Vetoed/Failed, Legistar adds Enacted and
    In Committee, iQM2 has its own ("Recommended Approval with Conditions")
    -- so any fixed list would drift out of step with reality.

    Ordered by count so the statuses that describe most bills come first;
    the long tail of one-off municipal statuses sorts to the bottom rather
    than crowding the top of a dropdown.

    Counted as readers see them (app/api/reader_status.py), so each count
    matches what the filter returns.
    """
    shown = reader_status_expr().label("shown")
    stmt = (
        select(shown, func.count().label("n"))
        .join(Entity, Entity.id == Bill.entity_id)
        .where(Entity.entity_type == "bill", Bill.status.isnot(None))
        .group_by(shown)
        .order_by(func.count().desc(), shown)
    )
    if jurisdiction_name:
        stmt = stmt.where(Entity.jurisdiction_name == jurisdiction_name)
    else:
        stmt = stmt.where(eligible_for_generation())

    return [StatusCount(status=status, count=n) for status, n in db.execute(stmt).all()]


def _parse_iso_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _filed_version(db: Session, entity_id: uuid.UUID) -> BillTextVersion | None:
    return db.execute(
        select(BillTextVersion).where(BillTextVersion.bill_entity_id == entity_id)
        .order_by(BillTextVersion.version_date.asc().nulls_last()).limit(1)
    ).scalar_one_or_none()


def _text_versions(db: Session, entity: Entity, bill: Bill) -> TextVersionsOut | None:
    """Filed vs current text versions, only when both texts are stored.
    Lengths only: the filed text is served by /bills/{id}/versions/filed."""
    if not bill.full_text:
        return None
    filed = _filed_version(db, entity.id)
    if filed is None:
        return None
    current = (entity.external_ids or {}).get("text_version") or {}
    return TextVersionsOut(
        filed=TextVersionOut(
            version_type=filed.version_type,
            version_date=filed.version_date,
            url=(entity.external_ids or {}).get("filed_text_url"),
            characters=len(filed.text),
        ),
        current=TextVersionOut(
            version_type=current.get("type"),
            version_date=_parse_iso_date(current.get("date")),
            url=current.get("url") or bill.full_text_url,
            characters=len(bill.full_text),
        ),
    )


def _bill_geography(db: Session, entity: Entity, bill: Bill) -> tuple[str, str] | None:
    """Which geography a bill's demographic overlay should be keyed to.
    Local bills already carry a real county (geo_scope_names); state bills
    have no inherent geography of their own, so this uses the primary
    sponsor's district instead -- same logic as the district-sponsorship
    map (app/api/map.py). Returns None when neither is resolvable (e.g. a
    state bill with no primary sponsor on file)."""
    if entity.jurisdiction_level in ("city", "county"):
        if bill.geo_scope_names:
            return "county", bill.geo_scope_names[0]
        return None

    sponsor = _pick_primary_sponsor(
        db.execute(
            _sponsors_in_order(
                select(Entity)
                .join(Relationship, Relationship.from_entity_id == Entity.id)
                .where(Relationship.to_entity_id == entity.id, Relationship.relationship_type == "sponsor")
            )
        ).scalars().all()
    )
    district = (sponsor.attributes or {}).get("district") if sponsor else None
    if not district:
        return None
    return "district", district


def _demographic_overlays_for_bill(
    db: Session, entity: Entity, bill: Bill, tags: list[TagOut]
) -> list[DemographicOverlayOut]:
    """ACS/BLS context for this bill's active badges, at whatever geography
    _bill_geography resolves. A badge with no matching overlay row (either
    because it has no table mapping yet, or the geography couldn't be
    resolved) simply contributes nothing -- never an error."""
    if not tags:
        return []
    geography = _bill_geography(db, entity, bill)
    if geography is None:
        return []
    geography_type, geography_id = geography

    slugs = [t.slug for t in tags]
    overlays = db.execute(
        select(DemographicOverlay).where(
            DemographicOverlay.geography_type == geography_type,
            DemographicOverlay.geography_id == geography_id,
            DemographicOverlay.badge_slug.in_(slugs),
        )
    ).scalars().all()

    label_by_slug = {t.slug: t.label for t in tags}
    return [
        DemographicOverlayOut(
            badge_slug=o.badge_slug,
            badge_label=label_by_slug.get(o.badge_slug, o.badge_slug),
            source=o.source,
            geography_type=o.geography_type,
            geography_id=o.geography_id,
            as_of=o.as_of,
            metrics=[DemographicMetricOut(**m) for m in o.metrics],
        )
        for o in overlays
    ]


_ORIGIN_ORDER = {"bill_text": 0, "legislative_staff": 1, "sunshine_ledger_ai": 2, "sunshine_ledger_editorial": 3}
# Sources whose sponsors and roll calls are collected: an empty list there means the record has none.
_SOURCES_WITH_RECORD = {"legiscan", "congress"}


def _layer_version_out(row: BillLayer) -> LayerVersionOut:
    status, reviewed_at = review_state(row)
    items, evidence_state, scope_note = row.items, row.evidence_state, row.scope_note
    if row.layer == "who_it_affects":
        # Stored rows predate the extraction guard; the rows are left as they are.
        items = [i for i in row.items if not is_bare_definition(i)]
        if row.items and not items:
            evidence_state = "insufficient_evidence"
            scope_note = "Only definitions of terms were found, so no affected group is named."
    return LayerVersionOut(
        id=row.id, version=row.version, evidence_state=evidence_state,
        review_status=status, reviewed_at=reviewed_at, scope_note=scope_note,
        items=[LayerItemOut(**i) for i in items], generated_by=row.generated_by,
        method_version=row.method_version, created_at=row.created_at, superseded_at=row.superseded_at,
        sources=[SourceOut.model_validate(link.source) for link in row.source_links],
    )


def _layers_for_bill(db: Session, entity_id: uuid.UUID) -> BillLayersOut:
    rows = db.execute(
        select(BillLayer)
        .where(BillLayer.bill_entity_id == entity_id, BillLayer.layer != "civic_brief")
        .options(selectinload(BillLayer.source_links).selectinload(BillLayerSource.source), selectinload(BillLayer.reviews))
        .order_by(BillLayer.version.desc())
    ).scalars().all()
    grouped: dict[tuple[str, str], list[BillLayer]] = {}
    for row in rows:
        grouped.setdefault((row.layer, row.origin), []).append(row)

    out = BillLayersOut()
    for (layer, origin), versions in sorted(grouped.items(), key=lambda kv: _ORIGIN_ORDER[kv[0][1]]):
        current = next((v for v in versions if v.superseded_at is None), None)
        if current is None:
            continue
        getattr(out, layer).append(LayerBlockOut(
            origin=origin,
            current=_layer_version_out(current),
            earlier_versions=[_layer_version_out(v) for v in versions if v.id != current.id],
        ))
    return out


def _civic_for_bill(db: Session, entity_id: uuid.UUID, *, source_system: str | None, summary_by: str | None,
                    has_sponsors: bool, has_votes: bool) -> CivicOut:
    """Approved brief entries, and why each section is filled or empty. Unapproved entries are never returned."""
    brief = db.execute(
        select(BillLayer)
        .where(BillLayer.bill_entity_id == entity_id, BillLayer.layer == "civic_brief", BillLayer.superseded_at.is_(None))
        .options(selectinload(BillLayer.reviews))
    ).scalar_one_or_none()
    stored = brief.items if brief else []
    public = [stored[i] for i in approved_items(brief) if i < len(stored)] if brief else []

    def card(kind: str) -> str:
        if any(i.get("kind") == kind for i in public):
            return "verified"
        return "not_reviewed" if any(i.get("kind") == kind for i in stored) else "not_collected"

    def record(present: bool) -> str:
        if present:
            return "verified"
        return "none_found" if source_system in _SOURCES_WITH_RECORD else "unavailable"

    summary = "not_collected" if summary_by is None else "verified" if summary_by == "manual_review" else "not_reviewed"
    return CivicOut(
        brief_items=public,
        sections={"summary": summary, "benefits": card("benefit"), "costs": card("cost"),
                  "sponsors": record(has_sponsors), "votes": record(has_votes)},
    )


@router.get("/{entity_id}/statutes")
def get_statute_versions(entity_id: uuid.UUID, db: Session = Depends(get_db)) -> list[dict]:
    """Each statute section the bill changes, before and after, from the bill's own markings."""
    bill = db.get(Bill, entity_id)
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")
    return [s | {"url": online_sunshine_url(s["statute"])} for s in statute_versions(bill.full_text)]


@router.get("/{entity_id}/versions/filed", response_model=FiledTextOut)
def get_filed_text(entity_id: uuid.UUID, db: Session = Depends(get_db)) -> FiledTextOut:
    """The bill's filed (first) text version, for the text comparison."""
    filed = _filed_version(db, entity_id)
    if filed is None:
        raise HTTPException(status_code=404, detail="No filed version stored for this bill")
    entity = db.get(Entity, entity_id)
    return FiledTextOut(
        version_type=filed.version_type,
        version_date=filed.version_date,
        url=((entity.external_ids or {}) if entity else {}).get("filed_text_url"),
        characters=len(filed.text),
        text=filed.text,
    )


@router.get("/{entity_id}/text")
def get_bill_text(entity_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, str]:
    """The current full text, for pages too large to carry it (the state budget is 1.9 MB)."""
    bill = db.get(Bill, entity_id)
    if bill is None or not bill.full_text:
        raise HTTPException(status_code=404, detail="No text stored for this bill")
    return {"text": bill.full_text}


@router.get("/{entity_id}/amendments/{amendment_event_id}/text")
def get_amendment_text(entity_id: uuid.UUID, amendment_event_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, str]:
    """One amendment's text, fetched when a reader opens its comparison."""
    event = db.get(Event, amendment_event_id)
    text = (event.attributes or {}).get("amendment_text") if event is not None else None
    if event is None or event.entity_id != entity_id or event.event_type != "AMENDED" or not text:
        raise HTTPException(status_code=404, detail="No amendment text")
    return {"text": text}


@router.get("/{entity_id}", response_model=BillDetail)
def get_bill(entity_id: uuid.UUID, db: Session = Depends(get_db)) -> BillDetail:
    stmt = (
        select(Entity)
        .where(Entity.id == entity_id, Entity.entity_type == "bill")
        .options(
            selectinload(Entity.bill),
            selectinload(Entity.claims).selectinload(Claim.source_links),
            selectinload(Entity.events).selectinload(Event.source),
        )
    )
    entity = db.execute(stmt).scalar_one_or_none()
    if entity is None or entity.bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")

    bill = entity.bill

    claims_out = [
        ClaimOut(
            id=c.id,
            claim_type=c.claim_type,
            claim_text=c.claim_text,
            generated_by=c.generated_by,
            source_count=len(c.source_links),
            sources=[SourceOut.model_validate(link.source) for link in c.source_links],
        )
        for c in entity.claims
    ]

    sponsor_stmt = _sponsors_in_order(
        select(Relationship, Entity)
        .join(Entity, Entity.id == Relationship.from_entity_id)
        .where(Relationship.to_entity_id == entity_id, Relationship.relationship_type.in_(["sponsor", "co_sponsor"]))
    )
    sponsor_rows = db.execute(sponsor_stmt).all()
    sponsors_out = [
        SponsorOut(
            entity_id=e.id,
            name=e.name,
            relationship_type=r.relationship_type,
            is_committee=bool((e.attributes or {}).get("committee")),
        )
        for r, e in sponsor_rows
    ]
    primary = _pick_primary_sponsor([e for r, e in sponsor_rows if r.relationship_type == "sponsor"])
    primary_sponsor = primary.name if primary else None
    tags_out = _active_tags_by_bill(db, [entity_id]).get(entity_id, [])
    list_item = _to_list_item(entity, primary_sponsor=primary_sponsor, tags=tags_out)

    news_out = [
        NewsItemOut(id=e.id, title=e.title, url=e.source.url, publisher=e.source.publisher, published_date=e.event_date)
        for e in entity.events
        if e.event_type == "news_mention" and e.source is not None
    ]

    vote_events = [e for e in entity.events if e.event_type == "vote"]
    votes_out: list[RollCallOut] = []
    if vote_events:
        roll_call_ids = [e.attributes.get("roll_call_id") for e in vote_events]
        individual_stmt = (
            select(Relationship, Entity)
            .join(Entity, Entity.id == Relationship.from_entity_id)
            .where(
                Relationship.to_entity_id == entity_id,
                Relationship.relationship_type == "voted",
                Relationship.attributes["roll_call_id"].as_string().in_(roll_call_ids),
            )
        )
        individual_by_roll_call: dict[str, list[IndividualVoteOut]] = {}
        for rel, person in db.execute(individual_stmt).all():
            individual_by_roll_call.setdefault(rel.attributes.get("roll_call_id"), []).append(
                IndividualVoteOut(
                    person_entity_id=person.id,
                    person_name=person.name,
                    vote=rel.attributes.get("vote", "Unknown"),
                )
            )

        for e in sorted(vote_events, key=lambda e: e.event_date):
            roll_call_id = e.attributes.get("roll_call_id")
            votes_out.append(
                RollCallOut(
                    id=e.id,
                    roll_call_id=roll_call_id,
                    chamber=e.attributes.get("chamber"),
                    description=e.title,
                    date=e.event_date,
                    yea=e.attributes.get("yea"),
                    nay=e.attributes.get("nay"),
                    nv=e.attributes.get("nv"),
                    absent=e.attributes.get("absent"),
                    total=e.attributes.get("total"),
                    passed=bool(e.attributes.get("passed")),
                    source_url=e.source.url if e.source else None,
                    votes=individual_by_roll_call.get(roll_call_id, []),
                )
            )

    amendments_out = [
        AmendmentOut(
            id=e.id,
            amendment_id=e.attributes.get("amendment_id"),
            date=e.event_date,
            chamber=e.attributes.get("chamber"),
            adopted=bool(e.attributes.get("adopted")),
            description=e.title,
            amendment_text=e.attributes.get("amendment_text"),
            number=e.attributes.get("amendment_number"),
            label=e.attributes.get("label"),
            sponsor=e.attributes.get("sponsor"),
            last_action=e.attributes.get("last_action"),
        )
        for e in sorted(
            (e for e in entity.events if e.event_type == "AMENDED"), key=lambda e: e.event_date
        )
    ]

    actions_out = [
        ActionOut(
            date=e.event_date,
            chamber=e.attributes.get("chamber"),
            action=e.title,
            important=bool(e.attributes.get("importance")),
        )
        for e in sorted(
            (e for e in entity.events if e.event_type == "action"),
            key=lambda e: (e.event_date, e.attributes.get("seq", 0)),
        )
    ]

    return BillDetail(
        **list_item.model_dump(),
        full_text=bill.full_text,
        sponsors=sponsors_out,
        claims=claims_out,
        news=news_out,
        votes=votes_out,
        demographic_overlays=_demographic_overlays_for_bill(db, entity, bill, tags_out),
        amendments=amendments_out,
        actions=actions_out,
        layers=_layers_for_bill(db, entity_id),
        statute_sections=len(statute_versions(bill.full_text)),
        civic=_civic_for_bill(
            db, entity_id,
            source_system=list_item.source_system,
            summary_by=next((c.generated_by for c in claims_out if c.claim_type == "what_it_does"), None),
            has_sponsors=bool(sponsors_out),
            has_votes=bool(votes_out),
        ),
        **dict(zip(("disputes", "corrections", "responses"), bill_accountability(db, entity_id))),
        text_versions=_text_versions(db, entity, bill),
        effective=(
            EffectiveOut(when=clause[0], has_exceptions=clause[1])
            if (clause := effective_clause(bill.full_text))
            else None
        ),
        provision_dates=[ProvisionDateOut(**d) for d in provision_dates(bill.full_text)],
        # Only delegations the bill adds: it also reprints existing law, whose rules are not left open by this bill.
        rule_delegations=[
            RuleDelegationOut(agency=d.agency, modal=d.modal, quote=d.quote)
            for d in find_rule_delegations(bill.full_text or "")
            if d.is_new
        ],
        staff_analysis=staff_excerpt(db, entity_id),
        has_staff_analysis=db.execute(
            select(StaffAnalysis.id).where(
                StaffAnalysis.entity_id == entity_id,
                StaffAnalysis.text.isnot(None),
                StaffAnalysis.text != "",
            ).limit(1)
        ).first() is not None,
    )
