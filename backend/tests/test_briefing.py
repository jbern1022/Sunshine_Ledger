import json

import pytest

from app import briefing

SOURCE = {"url": "https://example.gov/bill/1", "publisher": "Legislature", "document_reference": "H1",
          "source_type": "legiscan_bill", "retrieved_at": "2026-12-01T04:00:00Z"}


def layer(items, review="not_reviewed", state="supported", generated_by="llm:qwen2.5:14b"):
    return [{"origin": "sunshine_ledger_ai", "earlier_versions": [], "current": {
        "version": 3, "evidence_state": state, "review_status": review, "scope_note": "Bill text",
        "items": items, "generated_by": generated_by, "method_version": "m/1", "sources": [SOURCE]}}]


def bill(**extra):
    record = {
        "entity_id": "b1", "bill_number": "H1", "name": "Housing", "session": "2026", "jurisdiction_name": "FL",
        "status": "Passed", "last_action": "Chapter No. 2026-1", "last_action_date": "2026-06-29",
        "primary_sponsor": "A. Member", "full_text": "text", "full_text_url": "https://example.gov/bill/1",
        "claims": [], "actions": [], "votes": [], "corrections": [], "disputes": [], "effective": None,
        "provision_dates": [], "layers": {"bill_says": [], "who_it_affects": []},
    }
    return {**record, **extra}


def snapshot(*bills):
    return {"retrieved_at": "2026-12-16T12:00:00Z", "api": "https://api.example", "site": "https://site.example",
            "bills": list(bills)}


def test_unreviewed_ai_text_is_labeled_and_cited():
    item = {"text": "Counties must allow it.", "quote": "A county must authorize", "section_ref": "Section 1"}
    text = briefing.render(snapshot(bill(layers={"bill_says": layer([item]), "who_it_affects": []})))
    assert "Drafted by AI (qwen2.5:14b). Not reviewed by a person." in text
    assert "> A county must authorize" in text and "Section 1" in text
    assert "[Legislature, H1](https://example.gov/bill/1)" in text and "retrieved 2026-12-01" in text


def test_missing_text_and_layers_are_stated():
    text = briefing.render(snapshot(bill(full_text=None)))
    assert "The bill's text is not stored" in text
    assert text.count("Nothing available for this bill.") == 2


def test_corrections_and_disputes_appear():
    correction = {"change_type": "correction", "severity": "material", "explanation": "Stated old law as new.",
                  "decided_at": "2026-12-14T17:00:00Z", "was_reviewed": False}
    dispute = {"object_type": "claim", "category": "factual_error", "disputed_since": "2026-12-15T00:00:00Z"}
    text = briefing.render(snapshot(bill(corrections=[correction], disputes=[dispute])))
    assert "2026-12-14: correction (material). Stated old law as new." in text
    assert "Under challenge since 2026-12-15" in text


def test_a_long_quote_is_shortened_and_says_so():
    item = {"text": "Point.", "quote": "word " * 200, "section_ref": None}
    text = briefing.render(snapshot(bill(layers={"bill_says": layer([item]), "who_it_affects": []})))
    assert "[quote shortened]" in text and "word " * 100 not in text


def test_more_than_ten_bills_is_refused():
    with pytest.raises(SystemExit):
        briefing.main([str(n) for n in range(11)] + ["--out", "x.md"])


def test_rebuild_is_identical_and_notes_stay_out_of_the_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing, "fetch", lambda url: bill())
    notes = tmp_path / "notes.txt"
    notes.write_text("Call the clerk first.")
    out, again = tmp_path / "b.md", tmp_path / "again.md"
    briefing.main(["b1", "--out", str(out), "--notes", str(notes)])
    saved = tmp_path / "b.snapshot.json"
    assert "Call the clerk" not in saved.read_text() and json.loads(saved.read_text())["bills"]
    assert "## Private notes (not evidence)" in out.read_text()
    monkeypatch.setattr(briefing, "fetch", lambda url: pytest.fail("a rebuild must not fetch"))
    briefing.main(["--from", str(saved), "--out", str(again), "--notes", str(notes)])
    assert again.read_text() == out.read_text()


def test_who_it_affects_names_the_group_and_keeps_its_limits():
    item = {"text": "May notify the county.", "quote": "may notify", "section_ref": "Section 4", "group": "Applicants",
            "conditions": [{"text": "applied before July 1", "quote": "q"}],
            "exceptions": [{"text": "airport-impacted areas", "quote": "q"}], "restates_existing_law": True}
    text = briefing.render(snapshot(bill(layers={"bill_says": [], "who_it_affects": layer([item])})))
    assert "- **Applicants:** May notify the county. (Section 4)" in text
    assert "Existing law that this bill does not change." in text
    assert "Condition: applied before July 1" in text and "Except: airport-impacted areas" in text


def test_a_quote_identical_to_the_statement_is_printed_once():
    item = {"text": "A county must allow it.", "quote": "A county must allow it.", "section_ref": "Section 1"}
    text = briefing.render(snapshot(bill(layers={"bill_says": layer([item]), "who_it_affects": []})))
    assert text.count("A county must allow it.") == 1 and "> A county must allow it." in text


def test_one_source_is_listed_once_with_its_latest_retrieval():
    claim = {"claim_type": "what_it_does", "claim_text": "S.", "generated_by": "manual_review",
             "sources": [SOURCE, {**SOURCE, "retrieved_at": "2026-12-09T00:00:00Z"}]}
    text = briefing.render(snapshot(bill(claims=[claim])))
    assert text.count("](https://example.gov/bill/1), retrieved") == 1 and "retrieved 2026-12-09" in text
