# Review of the 13 "critical" grader flags (2026-12-15)

Follow-up to `GRADER_PILOT_2026-12-15.md` (21 bills, 217 statements, 13 flagged critical).
Reviewer: Claude (one reviewer, no human second read yet). Method: each flag compared with the quoted evidence the grader
extracted from the bill text; H0085 (#13) also searched directly in the stored full text.
Stored statements are AI-origin only (`sunshine_ledger_ai`). Nothing here has been changed on the live site.

## Result: 9 real, 2 downgrade to minor, 2 grader errors

| # | Bill, layer | Verdict | Why |
|---|---|---|---|
| 1 | H0341 interpretation | **Real** | Says the s.320.27 amendment "adds a new requirement" for dealers. The markup shows only a cross-reference change, `320.02(17)` to `320.02(18)`. |
| 2 | H0341 who it affects | **Real** | Actor inverted: the text says the department *must allow* owners to update the registration; the statement says the department *may update* it. |
| 3 | H0385 expected effect | **Real** | "Courts may include in a petition" is wrong actor: the petitioner's sworn petition form gains the item. |
| 4 | H0385 who it affects | **Real** | "Courts must designate" turns relief the court *may grant* into a duty (modality). |
| 5 | H0385 who it affects | **Real** | Attributes the designation to "parties"; it is court-ordered relief (wrong actor). |
| 6 | S1574 interpretation | **Real** | Deadline of 2026-01-01 is for *proposing* rules, not adopting them. |
| 7 | S1574 expected effect | **Real** | Same error, plus "shall" weakened to "could". |
| 8 | S1020 who it affects | **Real** | "Anyone may not construct a chickee..." drops the carve-out: the offense applies to a person who is *not* a member of the two named tribes. |
| 9 | S1020 who it affects | **Downgrade to minor** | "does not affect" vs "may not be construed to affect": a plain-language paraphrase, small modality softening, no wrong actor or condition. |
| 10 | S0896 who it affects | **Downgrade to minor** | The quote is a verbatim *part* of the sentence and the statement is not false; it omits "and shall serve at the pleasure of the Governor". Incomplete, not wrong. |
| 11 | S0896 who it affects | **Grader error** | Evidence shows `[deleted: No] ... [added: not]`; the quote correctly contains "may not". The grader misread redline markup. |
| 12 | S0896 who it affects | **Grader error** | Evidence shows `any [deleted: or all] of the benefits`; the quote matches the amended text. The grader misread redline markup. |
| 13 | H0085 expected effect | **Real** | The stored text never mentions property owners; the section only adds limited-access-facility walkways to s.1006.23(2)(a). Fabricated actor and obligation. |

**Artifact check (added the same evening):** the grader was not shown each entry's stored conditions and exceptions. None of the 13 critical flags is an
"omitted condition" flag except #8 (S1020), and that entry stores no conditions or exceptions, so its flag stands. #4 and #5 concern modality and actor, not conditions.
The artifact does affect major flags: HB 1389 WI21/WI22 and S0896 n37 are retracted.

## Patterns (feed the method tickets)

* **Actor and modality errors (#2, #3, #4, #5, #7, #8):** the model assigns a duty to the wrong party or turns "may"/"shall".
  Same family as the HB 1389 defects W1/W2a and the R1 root cause in `CASE_HB1389_ERROR_LEDGER.md`.
* **Cross-reference and carve-out misses (#1, #6, #8):** amendments that only renumber or only narrow are described as new rules.
* **Fabricated downstream actors in expected effect (#13, #3):** expected-effect statements invent a party.
* **Grader false positives come from redline markup (#11, #12, and S0896 earlier):** rerun on enacted-only text
  (ticket 6j9h93fw77vFh8rG) before quoting any rate externally.

## What this does to the published numbers

Of the 13 critical flags, 9 are confirmed. The pilot's 22.6% flagged share is an upper bound for model-vs-text disagreement, not an error
rate: at least 2 of 13 critical flags were grader mistakes and 2 more were overstated. No sampling claim is made.
