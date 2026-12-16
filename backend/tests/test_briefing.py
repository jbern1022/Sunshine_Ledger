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


def page(**extra):
    return briefing.render_html(snapshot(bill(**extra)))


def test_page_is_phone_first_and_sources_are_folded():
    claim = {"claim_type": "what_it_does", "claim_text": "Short.", "generated_by": "manual_review", "sources": [SOURCE]}
    html = page(claims=[claim])
    assert 'name="viewport"' in html and "<details open" not in html
    assert html.index("Short.") < html.index("https://example.gov/bill/1\">Legislature")
    assert "beforeprint" in html


def test_page_groups_items_flags_exceptions_and_separates_existing_law():
    new = {"text": "May build.", "quote": "q", "group": "Owners", "exceptions": [{"text": "airports", "quote": "q"}]}
    old = {"text": "Still 40 percent.", "quote": "q", "group": "Owners", "restates_existing_law": True}
    html = page(layers={"bill_says": [], "who_it_affects": layer([new, old])})
    assert "<summary>Owners (1)</summary>" in html and "Has 1 exception" in html
    assert html.index("May build.") < html.index("Existing law, unchanged (1)") < html.index("Still 40 percent.")
    assert "Drafted by AI (qwen2.5:14b). Not reviewed by a person." in html


def test_page_escapes_text_and_refuses_script_links():
    evil = {**SOURCE, "url": "javascript:alert(1)"}
    claim = {"claim_type": "what_it_does", "claim_text": "<script>x</script>", "generated_by": "manual_review",
             "sources": [evil]}
    html = page(claims=[claim])
    assert "<script>x" not in html and "&lt;script&gt;x" in html and "javascript:" not in html


def test_output_format_follows_the_file_name(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing, "fetch", lambda url: bill())
    out = tmp_path / "b.html"
    briefing.main(["b1", "--out", str(out)])
    assert out.read_text().startswith("<!doctype html>")


def test_summary_is_split_into_short_paragraphs_without_rewording():
    claim = {"claim_type": "what_it_does", "claim_text": "One. Two s. 420 here. Three.",
             "generated_by": "manual_review", "sources": [SOURCE]}
    assert "<p>One. Two s. 420 here.</p><p>Three.</p>" in page(claims=[claim])


def test_only_the_summary_is_open_at_first():
    item = {"text": "May build.", "quote": "q", "group": "Owners"}
    html = page(layers={"bill_says": [], "who_it_affects": layer([item])})
    assert "<summary>Who it affects (1, AI-drafted)</summary>" in html
    assert html.index("Who it affects (1") < html.index("May build.")


def test_votes_name_who_voted_which_way_no_first():
    vote = {"date": "2026-03-04", "description": "Third Reading", "yea": 1, "nay": 1, "passed": True,
            "votes": [{"person_name": "Ana Yes", "vote": "Yea"}, {"person_name": "Bo No", "vote": "Nay"}]}
    html = page(votes=[vote])
    assert "<summary>How they voted (1 vote)</summary>" in html
    assert html.index("<summary>No (1)</summary>") < html.index("Bo No") < html.index("Ana Yes")


def test_votes_come_right_after_who_it_affects():
    html = page(layers={"bill_says": layer([{"text": "T.", "quote": "q"}]), "who_it_affects": []})
    assert html.index(">Who it affects") < html.index(">How they voted") < html.index(">The bill&#x27;s own words")


def test_voters_show_party_district_and_counties():
    vote = {"date": "2026-03-04", "description": "Third Reading", "yea": 0, "nay": 2, "passed": True, "votes": [
        {"person_entity_id": "p1", "person_name": "Ana", "vote": "Nay"},
        {"person_entity_id": "p2", "person_name": "Bo", "vote": "Nay"}]}
    data = snapshot(bill(votes=[vote]))
    data["people"] = {"p1": {"party": "D", "district": "HD-092"}}
    html = briefing.render_html(data)
    assert "Democrat · House district 92 · Palm Beach County" in html
    assert "party not recorded · district not recorded" in html
    assert "Democrat: 1, party not recorded: 1" in html


def test_a_public_sample_says_so_and_refuses_private_notes(tmp_path):
    html = briefing.render_html(snapshot(bill()), sample=True)
    assert "Sample briefing." in html and 'content="noindex"' in html
    with pytest.raises(SystemExit):
        briefing.main(["b1", "--out", str(tmp_path / "s.html"), "--sample", "--notes", "n.txt"])


def test_a_district_from_the_other_chamber_is_not_shown():
    """A senator whose current record still holds their old House seat (HB 1389, 2026-12-16)."""
    vote = {"date": "2026-03-06", "description": "Third Reading", "chamber": "S", "yea": 1, "nay": 0, "passed": True,
            "votes": [{"person_entity_id": "p1", "person_name": "Ana", "vote": "Yea"}]}
    data = snapshot(bill(votes=[vote]))
    data["people"] = {"p1": {"party": "R", "district": "HD-028"}}
    html = briefing.render_html(data)
    assert "House district 28" not in html and "Republican · district at the time of this vote not on record" in html


def test_a_failed_bill_is_not_said_to_take_effect():
    data = snapshot(bill(status="Failed", effective={"when": "July 1, 2026", "has_exceptions": False}))
    for out in (briefing.render(data), briefing.render_html(data)):
        assert "ould have taken effect" in out and "Takes effect" not in out


def test_a_source_that_stopped_updating_is_disclosed():
    record = bill(source_system="legistar", jurisdiction_name="Jacksonville")
    statuses = [{"key": "legistar_broward", "jurisdiction": "Broward County", "stale": False, "last_checked_at": "x"},
                {"key": "legistar_jax", "jurisdiction": "Jacksonville", "stale": True, "last_checked_at": "2026-12-06T04:00:00Z"}]
    stale = briefing.stale_bills([record], statuses)
    assert stale == {"b1": "2026-12-06T04:00:00Z"}
    data = {**snapshot(record), "stale": stale}
    for out in (briefing.render(data), briefing.render_html(data)):
        assert "Jacksonville H1: our source has not updated since 2026-12-06" in out
