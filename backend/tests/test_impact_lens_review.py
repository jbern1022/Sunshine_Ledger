from app.impact_lens import review
from app.impact_lens.mapper import map_layer
from app.models import BillLayerCriteriaReview
from tests.test_impact_lens_mapper import ENTRY, GOOD_ANSWER, FakeClient, _who_layer


def _mapped_layer(db_session, bill_factory, items):
    layer = _who_layer(bill_factory(), items)
    db_session.add(layer)
    db_session.commit()
    map_layer(db_session, layer, FakeClient(GOOD_ANSWER), generated_by="llm:test")
    return layer


def test_approve_records_once_and_is_a_no_op_the_second_time(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])
    row = review.criteria_rows(db_session, layer)[0]
    assert not review.is_approved(row)

    assert review.approve(db_session, row, reviewer="joe", note="checked") is True
    db_session.refresh(row)
    assert review.is_approved(row)
    assert review.approve(db_session, row, reviewer="joe") is False
    assert db_session.query(BillLayerCriteriaReview).filter_by(criteria_id=row.id).count() == 1


def test_describe_lists_tier_and_approval_per_entry_and_marks_unmapped(db_session, bill_factory):
    layer = _who_layer(bill_factory(), [ENTRY, {**ENTRY, "group": "Renters"}])
    db_session.add(layer)
    db_session.commit()
    # Map only entry 0; entry 1 stays unmapped.
    from app.impact_lens.mapper import map_entry
    from app.models import BillLayerCriteria
    from app.impact_lens.mapper import METHOD_VERSION
    from app.impact_lens.vocabulary import VOCABULARY_VERSION

    db_session.add(BillLayerCriteria(
        bill_layer_id=layer.id, entry_index=0, vocabulary_version=VOCABULARY_VERSION, method_version=METHOD_VERSION,
        generated_by="llm:test", criteria=map_entry(ENTRY, 0, FakeClient(GOOD_ANSWER)),
    ))
    db_session.commit()

    from app.models import Bill
    bill = db_session.get(Bill, layer.bill_entity_id)
    lines = review.describe(bill, layer, review.criteria_rows(db_session, layer))
    assert "2 entries, 1 mapped" in lines[0]
    assert "needs_review" in lines[1] and "not approved" in lines[1]  # an exclusion makes it need review
    assert "not mapped" in lines[2]


def test_reject_records_once_beats_approval_and_blocks_a_later_approval(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])
    row = review.criteria_rows(db_session, layer)[0]
    assert review.approve(db_session, row, reviewer="joe") is True

    assert review.reject(db_session, row, reviewer="joe", note="wrong county") is True
    db_session.refresh(row)
    assert review.review_state(row) == "rejected" and not review.is_approved(row)
    assert review.reject(db_session, row, reviewer="joe") is False  # already rejected: no second row
    assert db_session.query(BillLayerCriteriaReview).filter_by(criteria_id=row.id, decision="rejected").count() == 1

    import pytest
    with pytest.raises(review.RejectedMapping):
        review.approve(db_session, row, reviewer="joe")


def test_reject_works_on_an_unreviewed_row(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])
    row = review.criteria_rows(db_session, layer)[0]
    assert review.review_state(row) == "unreviewed"
    assert review.reject(db_session, row, reviewer="joe") is True
    db_session.refresh(row)
    assert review.review_state(row) == "rejected"


def test_the_cli_lists_the_same_rows_readers_are_served_after_a_method_bump(db_session, bill_factory):
    from app.impact_lens.mapper import METHOD_VERSION
    from app.impact_lens.vocabulary import VOCABULARY_VERSION
    from app.models import BillLayerCriteria
    from app.impact_lens.mapper import map_entry

    layer = _who_layer(bill_factory(), [ENTRY])
    db_session.add(layer)
    db_session.commit()
    db_session.add(BillLayerCriteria(
        bill_layer_id=layer.id, entry_index=0, vocabulary_version=VOCABULARY_VERSION, method_version="older-method",
        generated_by="llm:test", criteria=map_entry(ENTRY, 0, FakeClient(GOOD_ANSWER)),
    ))
    db_session.commit()
    assert METHOD_VERSION != "older-method"
    # The endpoint serves the older-method row (the newest at the current vocabulary), so the CLI must find it.
    assert 0 in review.criteria_rows(db_session, layer)


def test_describe_shows_a_rejected_mapping(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])
    row = review.criteria_rows(db_session, layer)[0]
    review.reject(db_session, row, reviewer="joe")
    db_session.refresh(row)
    from app.models import Bill
    bill = db_session.get(Bill, layer.bill_entity_id)
    lines = review.describe(bill, layer, review.criteria_rows(db_session, layer))
    assert "rejected" in lines[1] and "not approved" not in lines[1]


def test_queue_lists_needs_review_rows_without_a_decision_and_drops_decided_ones(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])  # an exclusion makes it needs_review
    queue = review.review_queue(db_session)
    assert [(i, g) for _b, _l, i, g in queue] == [(0, ENTRY["group"])]
    assert review.review_queue(db_session, limit=0) == []

    row = review.criteria_rows(db_session, layer)[0]
    review.approve(db_session, row, reviewer="joe")
    assert review.review_queue(db_session) == []


def test_queue_drops_a_rejected_row(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])
    review.reject(db_session, review.criteria_rows(db_session, layer)[0], reviewer="joe")
    assert review.review_queue(db_session) == []


def test_describe_shows_an_unclear_reason_with_its_question_and_quote(db_session, bill_factory):
    # Approving a mapping approves its "unclear" reason, so the reviewer has to see it.
    from app.impact_lens.mapper import METHOD_VERSION, map_entry
    from app.impact_lens.vocabulary import VOCABULARY_VERSION
    from app.models import Bill, BillLayerCriteria

    layer = _who_layer(bill_factory(), [ENTRY, {**ENTRY, "group": "Renters"}])
    db_session.add(layer)
    db_session.commit()
    unclear = map_entry(ENTRY, 0, FakeClient(GOOD_ANSWER))
    unclear["ambiguous"] = {"reason": "agency_rules", "question": "Which landlords?", "quote": "as defined by department rule"}
    older = map_entry(ENTRY, 1, FakeClient(GOOD_ANSWER))
    older["ambiguous"] = {"question": "Which renters?", "quote": "certain renters"}  # before reasons existed
    for idx, crit in ((0, unclear), (1, older)):
        db_session.add(BillLayerCriteria(
            bill_layer_id=layer.id, entry_index=idx, vocabulary_version=VOCABULARY_VERSION,
            method_version=METHOD_VERSION, generated_by="llm:test", criteria=crit,
        ))
    db_session.commit()

    bill = db_session.get(Bill, layer.bill_entity_id)
    text = "\n".join(review.describe(bill, layer, review.criteria_rows(db_session, layer)))
    assert "unclear: agency_rules" in text
    assert "question: Which landlords?" in text and 'quote: "as defined by department rule"' in text
    assert "unclear: no reason given" in text


def test_describe_adds_no_unclear_lines_when_the_entry_is_clear(db_session, bill_factory):
    layer = _mapped_layer(db_session, bill_factory, [ENTRY])
    from app.models import Bill
    bill = db_session.get(Bill, layer.bill_entity_id)
    lines = review.describe(bill, layer, review.criteria_rows(db_session, layer))
    assert not any("unclear:" in line for line in lines)
