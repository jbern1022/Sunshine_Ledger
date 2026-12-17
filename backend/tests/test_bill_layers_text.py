import pytest
from app.pipeline.bill_layers_text import (
    is_bare_definition,
    bill_section_numbers,
    extract_effect_section,
    extract_fiscal_section,
    fiscal_option_kind,
    is_conditional,
    is_substantive_finding,
    law_as_amended,
    normalize_ws,
    overstates_modal,
    restates_bill,
    section_for_quote,
    section_number,
    strip_page_artifacts,
    verify_quotes,
)

SENATE = """BILL ANALYSIS AND FISCAL IMPACT STATEMENT
I. Summary:
Short summary.
II. Present Situation:
Current law says X.
III. Effect of Proposed Changes:
Section 1 amends s. 17.11, F.S., to remove references to FLAIR.
Section 2 amends s. 110.113, F.S., by removing the direct deposit requirement.
IV. Constitutional Issues:
A. Municipality/County Mandates Restrictions:
None.
V. Fiscal Impact Statement:
A. Tax/Fee Issues:
None.
B. Private Sector Impact:
Indeterminate.
C. Government Sector Impact:
The department may incur costs to update systems.
VI. Technical Deficiencies:
None.
"""

HOUSE = """FLORIDA HOUSE OF REPRESENTATIVES
SUMMARY
Effect of the Bill:
Summary box effect.
Fiscal or Economic Impact:
Summary box fiscal.
JUMP TO SUMMARY ANALYSIS RELEVANT INFORMATION
ANALYSIS
EFFECT OF THE BILL:
The bill requires counties to publish notices online.
JUMP TO SUMMARY ANALYSIS RELEVANT INFORMATION
It also repeals s. 50.011, F.S.
FISCAL OR ECONOMIC IMPACT:
STATE GOVERNMENT:
None.
LOCAL GOVERNMENT:
Counties may save publication costs.
PRIVATE SECTOR:
Newspapers may lose notice revenue.
RELEVANT INFORMATION
SUBJECT OVERVIEW:
Background.
"""

HOUSE_SUMMARY_ONLY = """FLORIDA HOUSE OF REPRESENTATIVES
SUMMARY
Effect of the Bill:
Summary box effect.
Fiscal or Economic Impact:
The bill has no fiscal impact on state or local government.
JUMP TO SUMMARY ANALYSIS RELEVANT INFORMATION
ANALYSIS
EFFECT OF THE BILL:
Body effect.
RELEVANT INFORMATION
"""

BILL = """Section 1. Subsection (2) of section 110.113, Florida Statutes, is amended to read:
110.113 Pay periods.
(2) Salary payments may be made by direct deposit.
Section 2. This act shall take effect July 1, 2027.
"""


def test_normalize_ws_collapses_runs():
    assert normalize_ws("  a \n\t b  ") == "a b"


def test_verify_quotes_keeps_exact_and_whitespace_variants():
    kept, dropped = verify_quotes(
        [
            {"section_ref": "Section 2", "quote": "This act shall take effect July 1, 2027."},
            {"section_ref": "Section 1", "quote": "(2) Salary payments   may be made\nby direct deposit."},
        ],
        BILL,
    )
    assert len(kept) == 2 and dropped == []


def test_verify_quotes_drops_paraphrase_and_invention():
    kept, dropped = verify_quotes(
        [
            {"section_ref": "Section 2", "quote": "The act takes effect on July 1, 2027."},
            {"section_ref": "Section 9", "quote": "Employers must pay a $500 fee."},
            {"section_ref": "Section 1", "quote": ""},
        ],
        BILL,
    )
    assert kept == [] and len(dropped) == 3


def test_verify_quotes_drops_definitions_lead_in_and_short_fragments():
    text = (
        "Section 1. 393.063 Definitions.—For the purposes of this chapter, the term:\n"
        "(1) \"Agency\" means the Agency for Persons with Disabilities.\n"
        "Section 2. This act shall take effect July 1, 2027.\n"
    )
    kept, dropped = verify_quotes(
        [
            {"section_ref": "Section 1",
             "quote": "393.063 Definitions.—For the purposes of this chapter, the term:"},
            {"section_ref": "Section 1", "quote": "Short bit here:"},
            {"section_ref": "Section 2", "quote": "This act shall take effect July 1, 2027."},
        ],
        text,
    )
    assert [c["quote"] for c in kept] == ["This act shall take effect July 1, 2027."]
    assert len(dropped) == 2


def test_verify_quotes_drops_definitions_lead_in_even_without_trailing_colon():
    # A Definitions.— lead-in never states a provision on its own, even if
    # the model happens to quote it without the trailing colon.
    text = (
        "Section 1. 393.063 Definitions.—For the purposes of this chapter, "
        "the term means something specific.\n"
        "Section 2. This act shall take effect July 1, 2027.\n"
    )
    kept, dropped = verify_quotes(
        [{"section_ref": "Section 1",
          "quote": "393.063 Definitions.—For the purposes of this chapter, the term"}],
        text,
    )
    assert kept == [] and len(dropped) == 1


def test_bill_section_numbers():
    assert bill_section_numbers(BILL) == {"1", "2"}


def test_section_number_parses_common_forms():
    assert section_number("Section 3") == "3"
    assert section_number("Sec. 12") == "12"
    assert section_number("section 4, subsection (2)") == "4"
    assert section_number("the whole bill") is None
    assert section_number(None) is None


def test_section_number_rejects_statute_citations():
    assert section_number("Section 110.113, F.S.") is None
    assert section_number("s. 20.19") is None


def test_is_conditional():
    assert is_conditional("Employers may need to update payroll.")
    assert is_conditional("Counties are expected to save money.")
    assert not is_conditional("Employers will need to update payroll.")
    assert not is_conditional("The bill removes the requirement.")


def test_is_conditional_excludes_month_may_with_day():
    assert not is_conditional("Beginning May 1, 2027, employers will be required to file reports.")
    assert is_conditional("Employers may need to update payroll.")


def test_bill_section_case_insensitive():
    assert bill_section_numbers("SECTION 1. Something.\nsection 2. Something else.\n") == {"1", "2"}


def test_section_for_quote_uses_last_heading_before_quote():
    text = (
        "Section 1. Subsection (2) of section 110.113, Florida Statutes, is amended to read:\n"
        "(2) Salary payments may be made by direct deposit.\n"
        "Section 2. This act shall take effect July 1, 2027.\n"
    )
    assert section_for_quote("Salary payments may be made by direct deposit.", text) == "Section 1"
    assert section_for_quote("This act shall take effect July 1, 2027.", text) == "Section 2"


def test_section_for_quote_returns_none_before_any_heading_or_when_not_found():
    text = "Preamble text.\nSection 1. Body text here.\n"
    assert section_for_quote("Preamble text.", text) is None
    assert section_for_quote("Nowhere in the text.", text) is None


def test_is_substantive_finding_keeps_real_statements():
    assert is_substantive_finding(
        "The bill will have a significant, negative fiscal impact to residential "
        "facilities and adult day training programs who must conduct level 2 "
        "background screenings on all employees."
    )
    assert is_substantive_finding("Staff found no private sector impact.")
    assert is_substantive_finding("Staff found the private sector impact indeterminate.")


def test_is_substantive_finding_drops_bare_tokens():
    assert not is_substantive_finding("None")
    assert not is_substantive_finding("None.")
    assert not is_substantive_finding("N/A")
    assert not is_substantive_finding("Indeterminate.")
    assert not is_substantive_finding("")
    assert not is_substantive_finding(None)


def test_extract_senate_effect_section():
    section = extract_effect_section(SENATE)
    assert section.startswith("Section 1 amends s. 17.11")
    assert "Constitutional Issues" not in section


def test_extract_house_effect_section_uses_body_and_strips_navigation():
    section = extract_effect_section(HOUSE)
    assert "requires counties to publish notices online" in section
    assert "repeals s. 50.011" in section
    assert "JUMP TO SUMMARY" not in section
    assert "Summary box effect" not in section


def test_extract_senate_fiscal_section():
    section = extract_fiscal_section(SENATE)
    assert "Indeterminate." in section
    assert "may incur costs" in section
    assert "Technical Deficiencies" not in section


def test_extract_house_fiscal_section():
    section = extract_fiscal_section(HOUSE)
    assert "LOCAL GOVERNMENT:" in section and "Newspapers may lose" in section
    assert "SUBJECT OVERVIEW" not in section


def test_extract_house_fiscal_falls_back_to_summary_box():
    assert extract_fiscal_section(HOUSE_SUMMARY_ONLY) == "The bill has no fiscal impact on state or local government."


def test_extract_returns_none_when_absent():
    assert extract_effect_section("Unrelated document text.") is None
    assert extract_fiscal_section("Unrelated document text.") is None


def test_law_as_amended_removes_deletion_and_collapses_space():
    assert law_as_amended("An [deleted: No] agency") == "An agency"


def test_law_as_amended_unwraps_addition():
    text = (
        "McDermid syndrome, [deleted: or] Prader-Willi syndrome, "
        "[added: or Tatton-Brown-Rahman syndrome;] that manifests"
    )
    assert law_as_amended(text) == (
        "McDermid syndrome, Prader-Willi syndrome, or Tatton-Brown-Rahman syndrome; that manifests"
    )


def test_law_as_amended_keeps_line_structure():
    text = "Section 1. Foo [deleted: bar] baz.\nSection 2. Qux.\n"
    assert law_as_amended(text) == "Section 1. Foo baz.\nSection 2. Qux.\n"


def test_law_as_amended_drops_unterminated_deleted_fragment():
    text = "Words before [deleted: cut off with no closing bracket"
    assert law_as_amended(text) == "Words before"


def test_law_as_amended_unwraps_unterminated_added_fragment():
    text = "Words before [added: cut off with no closing"
    assert law_as_amended(text) == "Words before cut off with no closing"


def test_bill_section_rejects_statute_citation_at_line_start():
    text = "Section 316.1895, F.S., requires signage.\nSection 2. Something else.\n"
    assert bill_section_numbers(text) == {"2"}


def test_is_conditional_excludes_bare_may_not():
    assert not is_conditional("The commission may not renew licenses after the deadline.")
    assert not is_conditional("The agency may not issue, renew, or approve licenses.")


def test_is_conditional_still_true_for_plain_may_and_other_cues():
    assert is_conditional("Employers may need to update payroll.")
    assert is_conditional("Counties are expected to save money.")


def test_is_conditional_true_when_may_not_accompanies_another_conditional_cue():
    assert is_conditional("Costs may not fall, but administrative burden is expected to rise.")


def test_is_conditional_treats_may_not_be_have_need_as_forecast():
    assert is_conditional("The agency may not be able to complete the review on time.")
    assert is_conditional("The agency may not have enough staff to process applications.")
    assert is_conditional("The department may not need additional funding.")


def test_is_conditional_still_excludes_may_not_prohibition_form():
    assert not is_conditional("The commission may not issue, renew, or approve licenses.")
    assert not is_conditional("The association may not adopt rules without notice.")


def test_law_as_amended_removes_space_stranded_before_punctuation_by_deletion():
    assert law_as_amended("the [deleted: agency], as defined by rule") == "the, as defined by rule"
    assert law_as_amended("Foo [deleted: X]. Bar") == "Foo. Bar"
    assert law_as_amended("Foo [deleted: X]; bar") == "Foo; bar"
    assert law_as_amended("Foo [deleted: X]: bar") == "Foo: bar"
    assert law_as_amended("Foo [deleted: X]) bar") == "Foo) bar"


def test_law_as_amended_does_not_touch_ordinary_spacing():
    text = "Foo , bar ; baz : qux ) end . Section 2. More text here , with commas."
    assert law_as_amended(text) == text


# --- restates_bill -----------------------------------------------------

EE_BILL = (
    "Section 1. The agency shall contract with a state university to provide research services.\n"
    "Section 2. The commission may not renew licenses after the deadline.\n"
    "Section 3. This act shall take effect July 1, 2027.\n"
)


def test_restates_bill_detects_provision_with_may_inserted():
    # The classic pattern from the quality report: the bill's own sentence,
    # copied with a "may" swapped in for "shall".
    assert restates_bill(
        "The agency may contract with a state university to provide research services.",
        EE_BILL,
    )


def test_restates_bill_detects_may_not_copied_verbatim():
    assert restates_bill("The commission may not renew licenses after the deadline.", EE_BILL)


def test_restates_bill_false_for_genuine_consequence():
    assert not restates_bill(
        "Universities may see increased demand for research staff as a result of the contract requirement.",
        EE_BILL,
    )


def test_restates_bill_false_for_short_statement_with_few_content_words():
    assert not restates_bill("Costs may rise.", EE_BILL)


def test_restates_bill_is_fast_on_a_long_bill():
    import time

    long_bill = EE_BILL + (
        "Section 4. Additional unrelated provisions establish reporting deadlines, "
        "funding formulas, and administrative procedures for various agencies. " * 150
    )
    assert len(long_bill) > 12_000
    start = time.monotonic()
    for _ in range(20):
        restates_bill(
            "Universities may see increased demand for research staff as a result of the contract requirement.",
            long_bill,
        )
    elapsed = time.monotonic() - start
    assert elapsed < 2.0


def test_restates_bill_catches_h1171_paraphrase_default_autojunk_would_miss():
    # Real pair from the 2026-09-23 quality report. Both sentences are long
    # (> 200 chars), which is exactly where SequenceMatcher's default
    # autojunk=True heuristic collapses the ratio on ordinary English prose
    # and would let this restated provision through.
    bill_text = (
        "Section 1. 379.3671 Marine life; endangered and threatened species.\n"
        "(3) The commission may not issue, renew, or approve an "
        "education-exhibition special activity license or other authorization "
        "that would allow a person to collect or transport any endangered or "
        "threatened marine animal from state waters for purposes prohibited "
        "in subsection (2).\n"
        "Section 2. This act shall take effect July 1, 2027.\n"
    )
    model_statement = (
        "The Fish and Wildlife Conservation Commission may not issue, renew, "
        "or approve licenses that would allow the collection or "
        "transportation of endangered or threatened marine animals for "
        "educational or exhibition purposes."
    )
    assert restates_bill(model_statement, bill_text)


def test_restates_bill_skips_ratio_when_lengths_rule_out_a_match(monkeypatch):
    """ratio() can't exceed 2*min(len)/(len_a+len_b); a sentence far longer
    than the statement is skipped without the O(n*m) ratio() call, even
    when it shares plenty of content words."""
    import difflib

    calls = {"ratio": 0}
    real_ratio = difflib.SequenceMatcher.ratio

    def counting_ratio(self):
        calls["ratio"] += 1
        return real_ratio(self)

    monkeypatch.setattr(difflib.SequenceMatcher, "ratio", counting_ratio)
    long_sentence = (
        "Section 1. The agency shall contract with a state university to provide research "
        "services, together with laboratory space, staffing plans, annual budgets, reporting "
        "schedules, audit procedures, data-sharing agreements, and publication rules that the "
        "agency and the university jointly adopt and revise each fiscal year.\n"
    )
    assert not restates_bill("The agency may contract with a state university.", long_sentence)
    assert calls["ratio"] == 0


def test_restates_bill_skips_ratio_when_quick_ratio_is_too_low(monkeypatch):
    """quick_ratio() is a cheap upper bound on ratio(): when it is already
    below 0.6, ratio() is never computed."""
    import difflib

    calls = {"ratio": 0}
    real_ratio = difflib.SequenceMatcher.ratio

    def counting_ratio(self):
        calls["ratio"] += 1
        return real_ratio(self)

    monkeypatch.setattr(difflib.SequenceMatcher, "ratio", counting_ratio)
    bill = "Section 1. Agency university contract research xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx.\n"
    # Same length ballpark and the same content words, but almost no shared
    # characters beyond them.
    stmt = "Agency university contract research zzzzzzzzzzzzzzzzzzzzzzzzzzzzzz."
    assert not restates_bill(stmt, bill)
    assert calls["ratio"] == 0


H0763_ALLOWANCE = (
    "A bill to be entitled An act relating to child welfare; requiring a caregiver to provide a weekly "
    "cash allowance to each child in his or her care beginning when the child attains a certain age.\n"
    "Section 3. Section 409.1451, Florida Statutes, is amended to read:\n"
    "(a) The Legislature finds that an allowance teaches a child the value and use of money. "
    "Caregivers should provide each child in their care, beginning when the child attains 6 years "
    "of age, a weekly cash allowance to help the child learn to manage money. "
    "(b) Caregivers licensed by the department must provide a minimum allowance of $20 per week "
    "from the caregivers' existing board rate to children aged 13 through 17 in their care. "
    "A new medical report may be required only when there is a change in the dosage.\n"
)


def test_overstates_modal_flags_should_restated_as_must():
    assert overstates_modal(
        "Caregivers must provide a weekly cash allowance to children aged 6 and older.", H0763_ALLOWANCE
    )


def test_overstates_modal_accepts_requirement_the_bill_imposes():
    assert not overstates_modal(
        "Caregivers must provide at least $20 per week to children aged 13 through 17.", H0763_ALLOWANCE
    )


def test_overstates_modal_accepts_non_requirement_wording():
    assert not overstates_modal(
        "Caregivers are encouraged to give children 6 and older a weekly cash allowance.", H0763_ALLOWANCE
    )


def test_overstates_modal_treats_may_be_required_as_mandatory_wording():
    assert not overstates_modal(
        "Requires a new medical report only when there is a change in the dosage.", H0763_ALLOWANCE
    )


def test_overstates_modal_ignores_weak_matches():
    assert not overstates_modal("Requires the agency to publish annual reports.", H0763_ALLOWANCE)
    # Four words in common with the "should" sentence is not enough to
    # say which sentence the statement came from.
    assert not overstates_modal("Caregivers must provide each child money.", H0763_ALLOWANCE)


def test_fiscal_option_kind():
    assert fiscal_option_kind("Staff found no fiscal impact on local governments.") == "none"
    assert fiscal_option_kind("Staff found the tax/fee impact none.") == "none"
    assert fiscal_option_kind("Staff found no private sector impact.") == "none"
    assert fiscal_option_kind("Staff found the private sector impact indeterminate.") == "indeterminate"
    assert fiscal_option_kind("The impact on state revenues is insignificant.") == "insignificant"
    assert fiscal_option_kind(
        "Expanding eligibility for IFS has an indeterminate, significant, negative fiscal impact."
    ) is None
    assert fiscal_option_kind("The department may incur costs to update systems.") is None


def test_overstates_modal_checks_each_clause_separately():
    text = (
        "Section 1. The physical placement of a speed detection system may be outside the boundaries "
        "of the school zone but within the roadway maintained as a school zone. Any notice of violation "
        "issued using a speed detection system must be based solely on a violation occurring within "
        "the boundaries of the school zone.\n"
    )
    assert not overstates_modal(
        "The physical placement of speed detection systems can be outside the boundaries of the school "
        "zone, and any violation notices must be based on violations occurring within the school zone boundaries.",
        text,
    )
    assert overstates_modal(
        "The physical placement of speed detection systems must be outside the boundaries of the school zone.",
        text,
    )


def test_overstates_modal_treats_may_not_as_a_prohibition():
    text = (
        "Section 1. An interlocal agreement entered into before October 1, 2024, may not extend "
        "beyond October 1, 2031.\n"
    )
    assert not overstates_modal(
        "Prohibits interlocal agreements entered into before October 1, 2024 from extending beyond "
        "October 1, 2031, and requires such agreements to end by that date.",
        text,
    )


def test_overstates_modal_splits_clauses_before_a_modal():
    text = (
        "Section 1. A candidate may not have changed his or her name during the 365-day period. "
        "The candidacy may be challenged by a qualified candidate or a political party with "
        "qualified candidates in the same race by filing an action in the circuit court.\n"
    )
    assert not overstates_modal(
        "Not changing one's name during the 365-day period is mandatory and can be challenged by a "
        "qualified candidate or a political party with qualified candidates in the same race by filing "
        "an action in the circuit court.",
        text,
    )


def test_overstates_modal_ignores_negated_requirement():
    text = (
        "Section 1. For speed detection systems installed before July 1, 2026, capturing the beacon "
        "status in photographic or video evidence is not required for proof of the beacon status "
        "until January 1, 2028. A county may provide proof of the school zone speed limit in force "
        "at the time of violation without evidence of the beacon status.\n"
    )
    assert not overstates_modal(
        "Proof of beacon status is not required until January 1, 2028, for speed detection systems "
        "installed before July 1, 2026.",
        text,
    )


def test_overstates_modal_splits_after_which_clause():
    text = (
        "Section 6. (a) A unit of blood or blood component collected as an autologous or directed "
        "donation for a specific patient must be reserved for that patient until one of the following "
        "occurs. (b) When a reserved unit is no longer needed or medically appropriate for the "
        "designated patient, the unit may revert to general inventory and be used for other patients.\n"
    )
    assert not overstates_modal(
        "A unit of blood or blood component collected for a specific patient must be reserved for that "
        "patient until it is no longer needed or medically appropriate, after which it may revert to "
        "general inventory for other patients if still suitable.",
        text,
    )


HOUSE_PAGE_BREAK = (
    "Section 1. Subsections (46) and (47) of section 393.063,\n"
    "Florida Statutes, are renumbered as subsections (47) and (48),\n"
    "hb565 -02-er\n"
    "ENROLLED\n"
    "CS/CS/HB 565 2026 Legislature\n"
    "respectively, and a new subsection (46) is added to that section.\n"
    "The Legislature finds\n"
    "hb495-01-c1\n"
    "that golf courses are agricultural.\n"
    "CS/HB 91, Engrossed 1 2026 Legislature\n"
    "Section 2. This act shall take effect July 1, 2026.\n"
)

LEGISTAR_NUMBERED = (
    "facility colloquially referred to as Sax Seafood.  7\n"
    "Section 2.   Oversight Department. The Downtown Investment 8\n"
    "Authority and the Department of Public Works shall oversee the Project 9\n"
    "described herein. 10\n"
    "11\n"
    "Section 3.  Effective Date . This Ordinance shall become 12\n"
    "- 2 -\n"
)


def test_strip_page_artifacts_removes_house_page_headers():
    out = strip_page_artifacts(HOUSE_PAGE_BREAK)
    assert "hb565" not in out and "hb495" not in out and "ENROLLED" not in out
    assert "Legislature\n" not in out
    assert "(48),\nrespectively" in out
    assert "The Legislature finds\nthat golf" in out
    assert out.endswith("Section 2. This act shall take effect July 1, 2026.\n")


def test_strip_page_artifacts_removes_legistar_line_numbers():
    out = strip_page_artifacts(LEGISTAR_NUMBERED)
    assert out == (
        "facility colloquially referred to as Sax Seafood.\n"
        "Section 2.   Oversight Department. The Downtown Investment\n"
        "Authority and the Department of Public Works shall oversee the Project\n"
        "described herein.\n"
        "Section 3.  Effective Date . This Ordinance shall become\n"
    )


def test_strip_page_artifacts_keeps_numbers_that_are_text():
    text = (
        "The fee is increased to 25\n"
        "dollars under subsection 2\n"
        "and the rate is 1.98\n"
        "Section 4. This act shall take effect July 1, 2027.\n"
    )
    assert strip_page_artifacts(text) == text


def test_verify_quotes_tolerates_curly_quotes_and_keeps_bill_characters():
    text = "Section 1. There are hereby appropriated, within the City\u2019s budget, the sums listed below."
    kept, dropped = verify_quotes(
        [{"quote": "There are hereby appropriated, within the City's budget, the sums listed below."}], text
    )
    assert dropped == []
    assert kept[0]["quote"] == "There are hereby appropriated, within the City\u2019s budget, the sums listed below."


def test_verify_quotes_repairs_mojibake():
    text = "Section 1. The term \u201cclass A opening protection\u201d means all glazed openings are impact-rated."
    mangled = "The term \u00e2\u20ac\u0153class A opening protection\u00e2\u20ac\u009d means all glazed openings are impact-rated."
    kept, _ = verify_quotes([{"quote": mangled}], text)
    assert kept[0]["quote"] == "The term \u201cclass A opening protection\u201d means all glazed openings are impact-rated."


def test_verify_quotes_still_rejects_changed_words():
    text = "Section 1. The agency may issue licenses to qualified applicants each year."
    _, dropped = verify_quotes([{"quote": "The agency shall issue licenses to qualified applicants each year."}], text)
    assert len(dropped) == 1


def test_verify_quotes_rejects_statute_catchline():
    text = ("Section 1. 119.0712 Executive branch agency-specific exemptions from inspection or copying "
            "of public records.\u2014 (2) The department shall redact e-mail addresses.")
    _, dropped = verify_quotes(
        [{"quote": "119.0712 Executive branch agency-specific exemptions from inspection or copying of public records.\u2014"}],
        text,
    )
    assert len(dropped) == 1


# R6 (HB 1389 validation): "Section 1" is the bill's numbering; the reference
# a reader can look up is the statute it amends.
def _hb1389_law():
    from pathlib import Path

    from app.pipeline.bill_layers_text import law_as_amended

    return law_as_amended((Path(__file__).parent / "fixtures" / "bill_text" / "hb1389_2026_enrolled.txt").read_text())


def _statute(quote, law):
    from app.pipeline.bill_layers_text import quote_position, statute_at

    return statute_at(law, quote_position(quote, law))


def test_statute_reference_follows_subsection_paragraph_and_subparagraph():
    law = _hb1389_law()
    assert _statute("A county must authorize multifamily and mixed-use residential as allowable uses", law) == "s. 125.01055(7)(a)1."
    assert _statute("A county may not restrict height below the height authorized under this paragraph", law) == "s. 125.01055(7)(d)1."
    assert _statute("the county may restrict the height of the proposed development to 150 percent", law) == "s. 125.01055(7)(d)2."
    assert _statute("Farms and farm operations as those terms are defined in s. 823.14(3) and uses associated therewith, including the packaging and sale of products raised on the premises, are not industrial use.", law) == "s. 125.01055(7)(n)2."
    assert _statute("Any area of critical state concern, as designated in ss. 380.055", law) == "s. 125.01055(7)(o)6."


def test_statute_reference_in_the_parallel_municipal_section():
    law = _hb1389_law()
    assert _statute("A municipality may not restrict height below the height authorized under this paragraph", law) == "s. 166.04151(7)(d)1."


def test_whole_section_amendments_and_unnumbered_lines():
    law = _hb1389_law()
    assert _statute("It is unlawful to discriminate in land use decisions", law) == "s. 760.26"
    assert _statute("multifamily project that was issued a building permit on or after July 1, 2026", law) == "s. 196.1978(3)(o)8."
    assert _statute("\"Person\" includes one or more individuals", law) == "s. 760.22(8)"


def test_no_statute_for_a_free_standing_section():
    law = _hb1389_law()
    assert _statute("are intended to be remedial and clarifying in nature", law) is None
    assert _statute("OPPAGA shall also evaluate the potential of tiny homes", law) is None


def test_no_statute_when_the_quote_is_not_found():
    from app.pipeline.bill_layers_text import statute_at

    assert statute_at("Section 1. Text.", None) is None


# R5 (HB 1389 validation): an entry can rest on law the bill leaves as is.
def test_change_regions_match_law_as_amended():
    from app.pipeline.bill_layers_text import change_regions, law_as_amended

    raw = ("Section 1. Section 1.01, Florida Statutes, is amended to read:\n"
           "(1) Fees may be waived[added: ;][deleted: , and] in any case.\n"
           "(2) The clerk shall keep [deleted: paper] records [added: online].\n")
    plain, regions = change_regions(raw)
    assert plain == law_as_amended(raw)
    assert [plain[a:b] for a, b in regions] == [";", "", "", "online"]


def test_a_quote_on_unchanged_text_restates_existing_law():
    from app.pipeline.bill_layers_text import change_regions, restates_existing_law

    raw = ("Section 1. Section 1.01, Florida Statutes, is amended to read:\n"
           "(1) A clerk shall keep records of every filing.\n"
           "(2) The clerk shall publish [added: each record online within 10 days].\n"
           "Section 2. Section 1.02, Florida Statutes, is created to read:\n"
           "1.02 Fees.—A clerk may charge a fee for copies.\n")
    plain, regions = change_regions(raw)
    assert restates_existing_law(plain, regions, "A clerk shall keep records of every filing.") is True
    assert restates_existing_law(plain, regions, "The clerk shall publish each record online within 10 days.") is False
    # A created section is new law throughout, marked or not.
    assert restates_existing_law(plain, regions, "A clerk may charge a fee for copies.") is False


def test_a_deletion_inside_the_quote_is_a_change():
    from app.pipeline.bill_layers_text import change_regions, restates_existing_law

    raw = ("Section 1. Section 1.01, Florida Statutes, is amended to read:\n"
           "(1) Industrial use includes junk yards, [deleted: meat packing facilities,] electrical generating plants.\n")
    plain, regions = change_regions(raw)
    assert restates_existing_law(plain, regions, "Industrial use includes junk yards, electrical generating plants.") is False


def test_text_with_no_markers_is_never_called_existing_law():
    from app.pipeline.bill_layers_text import change_regions, restates_existing_law

    raw = "Section 1. Section 1.01, Florida Statutes, is amended to read:\n(1) A clerk shall keep records.\n"
    plain, regions = change_regions(raw)
    assert restates_existing_law(plain, regions, "A clerk shall keep records.") is False


# F3 (HB 1389 v2, 2026-10-02): two valid entries were dropped because the
# model lowercased the quote's first letter ("a municipality may not ...").
def test_a_quote_with_only_its_first_letter_lowercased_is_kept_as_the_bill_wrote_it():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. A municipality may not restrict the height of a proposed development below three stories."
    kept, dropped = verify_quotes([{"quote": "a municipality may not restrict the height of a proposed development below three stories."}], text)
    assert dropped == []
    assert kept[0]["quote"] == "A municipality may not restrict the height of a proposed development below three stories."


def test_other_case_differences_still_fail_verification():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. A municipality may not restrict the height of a proposed development below three stories."
    kept, _ = verify_quotes([{"quote": "A Municipality may not restrict the height of a proposed development below three stories."}], text)
    assert kept == []


# HB 1389 (2026-10-03): the model wrote "practice, it must issue" where the
# amended law reads "practice it must issue" (the comma was in deleted text).
def test_a_quote_that_differs_only_in_commas_is_kept_as_the_bill_wrote_it():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. If the court finds that a person has engaged in a discriminatory housing practice it must issue an order."
    kept, dropped = verify_quotes([{"quote": "If the court finds that a person has engaged in a discriminatory housing practice, it must issue an order."}], text)
    assert dropped == []
    assert kept[0]["quote"] == "If the court finds that a person has engaged in a discriminatory housing practice it must issue an order."


def test_a_comma_the_model_drops_is_restored_from_the_bill():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. The clerk shall keep the records, and the agency shall publish them annually."
    kept, _ = verify_quotes([{"quote": "The clerk shall keep the records and the agency shall publish them annually."}], text)
    assert kept[0]["quote"] == "The clerk shall keep the records, and the agency shall publish them annually."


def test_missing_words_still_fail_even_with_commas_ignored():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. The clerk shall keep the records, including, but not limited to, filings, and publish them annually."
    kept, _ = verify_quotes([{"quote": "The clerk shall keep the records and publish them annually."}], text)
    assert kept == []


# HB 1389 (2026-10-27): the House PDF wraps "one-quarter" across a line
# ("within one-\nquarter of a mile"); the model writes the word whole, and the
# airport exception's first list item was dropped as an unverifiable quote.
def test_a_hyphen_at_a_line_wrap_does_not_break_a_quote():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 7. (a) A proposed development near a runway within one-\nquarter of a mile laterally from the runway edge."
    kept, dropped = verify_quotes([{"quote": "a proposed development near a runway within one-quarter of a mile laterally from the runway edge"}], text)
    assert dropped == []
    # The bill's own characters are published, line wrap collapsed to a space.
    assert kept[0]["quote"] == "A proposed development near a runway within one- quarter of a mile laterally from the runway edge"


def test_a_suspended_hyphen_is_still_matched_as_written():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. The pre- and post-construction inspections shall be filed."
    kept, dropped = verify_quotes([{"quote": "The pre- and post-construction inspections shall be filed."}], text)
    assert dropped == [] and kept[0]["quote"] == "The pre- and post-construction inspections shall be filed."


def test_a_hyphen_gap_does_not_make_different_words_match():
    from app.pipeline.bill_layers_text import verify_quotes

    text = "Section 1. The board may adopt one- year rules."
    kept, _ = verify_quotes([{"quote": "The board may adopt one-month rules."}], text)
    assert kept == []


def test_a_quote_with_a_wrapped_hyphen_can_be_located_in_the_text():
    from app.pipeline.bill_layers_text import quote_position

    text = "Section 7. (a) A proposed development within one-\nquarter of a mile."
    assert quote_position("A proposed development within one- quarter of a mile", text) == text.index("A proposed")


# HB 1389 (2026-10-03): the model quoted '0-120 percent AMI.' where the bill
# has "0-120 percent AMI." (single vs double quotes).
def test_single_and_double_quotes_match_and_the_bills_are_published():
    from app.pipeline.bill_layers_text import verify_quotes

    text = 'Section 1. renter households for the category entitled "0-120 percent AMI." and the county\'s count.'
    kept, _ = verify_quotes([{"quote": "renter households for the category entitled '0-120 percent AMI.' and the county's count."}], text)
    assert kept[0]["quote"] == 'renter households for the category entitled "0-120 percent AMI." and the county\'s count.'


@pytest.mark.parametrize("quote", [
    '"Machine learning system" means an artificial intelligence system that can learn.',
    '(48) "Spacing" means the distance between sprinklers or other emitters.',
    '220.197 Resilient building tax credit program.— (1) As used in this section, the term "resilient building" means any of the following',
    '“Radio-over-Internet Protocol (RoIP) Gateway” system means hardware or software.',
    '(a) "Citrus" has the same meaning as provided in s. 581.011',
])
def test_a_definition_filed_under_anyone_is_not_an_affected_group(quote):
    assert is_bare_definition({"group": "Anyone", "quote": quote})


@pytest.mark.parametrize("group,quote", [
    ("Anyone", "It is unlawful to possess a skimming device."),
    ("Anyone", 'A person who sells a product labeled "organic" which includes additives commits a misdemeanor.'),
    ("Anyone", 'A person may not use the term "nurse" unless licensed, which means certified.'),
    ("Carriers", '"Carrier" means an insurer that must keep records.'),
    ("Anyone", None),
])
def test_rules_and_named_groups_are_kept(group, quote):
    assert not is_bare_definition({"group": group, "quote": quote})
