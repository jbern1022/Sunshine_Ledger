"""Redline-aware summaries (HB 1389 audit, 2026-12-01, root causes R1 and R2)."""
from app.pipeline.bill_layers_text import changes_digest, describes_unchanged_law, with_changes_digest
from app.pipeline.summarize import UNCHANGED_LAW_RETRY_NOTE, check_bill_what_it_does

AMENDING = """A bill to be entitled An act relating to housing.

Section 1. Subsection (7) of section 100.01, Florida Statutes, is amended to read:
100.01 Housing.
(7) A county must authorize multifamily residential as an allowable use in any area zoned for commercial use if at least 40 percent of the units are affordable for at least 30 years. [added: A county may not restrict the height of such a development through setbacks or stepbacks on property owned by a school district.] [deleted: Meat packing facilities are industrial uses.]
Section 2. [added: The Office of Government Accountability shall evaluate mezzanine finance for owner-occupied housing.]
Section 3. This act shall take effect July 1, 2026.
"""
PLAIN = "Section 1. A county shall pay a fee of 40 percent of the cost for at least 30 years.\nSection 2. This act takes effect July 1, 2026.\n"

EXISTING = "This bill requires counties to authorize multifamily residential use in any area zoned for commercial use if at least 40 percent of the units are affordable for at least 30 years."
NEW = "The bill bars a county from restricting the height of such a development through setbacks or stepbacks on property owned by a school district."


def test_digest_lists_every_section_and_skips_fragments():
    d = changes_digest(AMENDING)
    lines = d.splitlines()
    assert [l.split(":")[0].split(" (")[0] for l in lines] == ["Section 1", "Section 2", "Section 3"]
    assert "ADDS" in lines[0] and "REMOVES" in lines[0] and "setbacks or stepbacks" in lines[0]
    assert "amends or creates s. 100.01" in lines[0]
    assert "evaluate mezzanine finance" in lines[1]
    assert "no marked changes" in lines[2] and "take effect July 1, 2026" in lines[2]
    assert "40 percent" not in d  # existing law is not in the digest


def test_digest_is_none_without_markers():
    assert changes_digest(PLAIN) is None


def test_prompt_gets_digest_after_marker_line_only_when_there_are_markers():
    prompt = 'Text:\n"""\nx\n"""\n\nIn the text, [deleted: …] marks wording the bill removes.\n\nWrite it.'
    out = with_changes_digest(prompt, AMENDING)
    assert out.index("Changes this bill makes") > out.index("In the text,") and out.endswith("Write it.")
    assert "unchanged" in out
    assert with_changes_digest(prompt, PLAIN) == prompt
    assert with_changes_digest("no marker line here", AMENDING) == "no marker line here"


def test_a_statement_of_unchanged_law_is_flagged_and_new_law_is_not():
    assert describes_unchanged_law(EXISTING, AMENDING)
    assert not describes_unchanged_law(NEW, AMENDING)


def test_a_bill_with_no_markers_is_never_flagged():
    assert not describes_unchanged_law("A county shall pay a fee of 40 percent of the cost for at least 30 years.", PLAIN)


class _Client:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt, json_mode=False):
        self.prompts.append(prompt)
        return self.answers.pop(0)


def _check(client, answer):
    return check_bill_what_it_does(answer, bill_number="HB 1", title="Housing", bill_text=AMENDING,
                                   status="Passed", description="Relating to housing", client=client)


def test_summary_of_unchanged_law_is_retried_with_the_digest_and_the_rule():
    c = _Client(NEW)
    text, fallback = _check(c, EXISTING)
    assert (text, fallback) == (NEW, False)
    assert len(c.prompts) == 1 and "Changes this bill makes" in c.prompts[0] and UNCHANGED_LAW_RETRY_NOTE in c.prompts[0]


def test_summary_that_repeats_unchanged_law_falls_back_to_the_description():
    text, fallback = _check(_Client(EXISTING), EXISTING)
    assert (text, fallback) == ("Relating to housing.", True)


def test_a_clean_summary_is_not_touched():
    c = _Client()
    assert _check(c, NEW) == (NEW, False) and c.prompts == []
