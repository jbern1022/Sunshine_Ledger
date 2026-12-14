"""A summary a person rewrote (generated_by="manual_review") must survive the
nightly pipeline, and must be what readers see.

Without this, HB 1389's corrected summary would be joined, the next night, by
a fresh model one carrying the same errors.
"""

from datetime import datetime, timezone

from sqlalchemy import select

from app.models import Claim, CorrectionRecord, Source
from app.pipeline import summarize
from app.pipeline.apply_reviewed_summary import apply_reviewed_summary
from app.pipeline.summarize_batch import select_bills_needing_summary

MODEL = "llama3.1:8b"
REVIEWED = "Reviewed text: the bill adds government-owned property."


def _claim(db, entity, *, text="model text", generated_by=f"llm:{MODEL}", claim_type="what_it_does"):
    claim = Claim(bill_entity_id=entity.id, claim_type=claim_type, claim_text=text, generated_by=generated_by)
    db.add(claim)
    db.commit()
    return claim


def _claims(db, entity, claim_type="what_it_does"):
    return db.execute(
        select(Claim.generated_by, Claim.claim_text)
        .where(Claim.bill_entity_id == entity.id, Claim.claim_type == claim_type)
    ).all()


def test_resummarizing_leaves_a_reviewed_summary_alone(db_session, bill_factory, monkeypatch):
    entity = bill_factory()
    source = Source(url="https://www.flsenate.gov/x", source_type="bill_text", publisher="Florida Senate",
                    retrieved_at=datetime.now(timezone.utc))
    db_session.add(source)
    _claim(db_session, entity, text=REVIEWED, generated_by="manual_review")
    monkeypatch.setattr(
        summarize, "generate_bill_summaries",
        lambda *a, **k: {"what_it_does": "new model text", "who_it_affects": "residents"},
    )
    monkeypatch.setattr(summarize, "check_bill_what_it_does", lambda text, **k: (text, False))

    summarize.summarize_and_store(db_session, entity, "bill text", source)

    assert _claims(db_session, entity) == [("manual_review", REVIEWED)]
    assert [text for _, text in _claims(db_session, entity, "who_it_affects")] == ["residents"]


def test_a_reviewed_city_item_is_not_queued_again(db_session, bill_factory):
    entity = bill_factory()
    entity.bill.description = "A discussion of the drainage plan for the east side."
    entity.attributes = {"item_type": "Discussion Item"}
    _claim(db_session, entity, text=REVIEWED, generated_by="manual_review")

    candidates, _ = select_bills_needing_summary(db_session, model=MODEL)

    assert candidates == []


def test_readers_see_the_reviewed_summary_over_a_model_one(client, db_session, bill_factory):
    entity = bill_factory()
    _claim(db_session, entity)
    _claim(db_session, entity, text=REVIEWED, generated_by="manual_review")

    assert client.get(f"/bills/{entity.id}").json()["what_it_does"] == REVIEWED


def _apply(db, entity, *, apply):
    return apply_reviewed_summary(
        db, bill_entity_id=entity.id, text=REVIEWED, explanation="Presented existing law as new.",
        decided_by="testadmin", apply=apply,
    )


def test_preview_writes_nothing(db_session, bill_factory):
    entity = bill_factory()
    _claim(db_session, entity)

    before = _apply(db_session, entity, apply=False)

    assert before == "model text"
    assert _claims(db_session, entity) == [(f"llm:{MODEL}", "model text")]
    assert db_session.execute(select(CorrectionRecord)).first() is None


def test_apply_replaces_the_summary_and_logs_a_public_correction(db_session, bill_factory):
    entity = bill_factory()
    claim = _claim(db_session, entity)

    _apply(db_session, entity, apply=True)

    assert _claims(db_session, entity) == [("manual_review", REVIEWED)]
    record = db_session.execute(select(CorrectionRecord)).scalar_one()
    assert (record.object_id, record.prior_text, record.current_text) == (claim.id, "model text", REVIEWED)
    assert (record.change_type, record.severity, record.trigger) == ("correction", "material", "internal_review")
    assert record.was_reviewed is False  # what was corrected had not been reviewed
