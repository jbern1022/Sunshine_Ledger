# Independent grader pilot (Bedrock), 2026-12-15

Todoist `6hxjxV7MMf42RJ2p`; Gate 5 condition (f). Written by Claude from one run; **not reviewed by a human.**
Raw per-statement results: `grader-pilot-2026-12-15.json` (217 rows).

## What was run

| | |
|---|---|
| Grader | Claude Sonnet 4.6 on Amazon Bedrock (`us.anthropic.claude-sonnet-4-6`, us-east-2, Sunshine account 269314582841). A different model family from the local qwen2.5:14b that wrote the layers. |
| Rubric | `SOURCE_TO_CLAIM_AUDIT_TEMPLATE.md` checks C1 to C7, severities critical / major / minor, through `infra/aws/grader/grade_layers.py`. One request per bill, no batching. |
| Sample | 21 bills: 12 Florida state, 8 local, plus HB 1389 (stored as `H1389`). 217 statements: 70 interpretation, 46 expected effect, 101 who-it-affects. Current AI-written layers only (`sunshine_ledger_ai`). Seed 0.20261215. The 11-27 sample (seed 0.20261127) was never graded, so these are different bills. |
| Not graded | The summary (`what_it_does`) and the Bill Says layer. |
| Cost | 72,610 input + 15,138 output tokens, about **$0.45** at Sonnet list price ($3 / $15 per million; price assumed, not read from the bill). One earlier attempt crashed before calling Bedrock (missing `awscrt`) and cost nothing. |

## Results

The grader failed **49 of 217 statements (22.6%)**: 13 critical, 34 major, 2 minor. (One answer returned `verdict: "major"` instead of `"fail"`; counted as a fail, severity major.)

| Layer | Failed / graded | Rate | Critical | Major | Minor |
|---|---|---|---|---|---|
| Interpretation | 4 / 70 | 6% | 2 | 2 | 0 |
| Who it affects | 20 / 101 | 20% | 8 | 11 | 1 |
| Expected effect | 25 / 46 | 54% | 3 | 21 | 1 |

State bills 42 / 160 (26%); local records 7 / 57 (12%). Most-flagged checks: C2 fidelity/modality 17, C7 invented effect 15, C3 scope 7, C6 attribution 7, C5 quote 6, C1 support 2. Bills with most flags: S0896 8, H0385 7, H1389 6, H0085 5.

## How far to trust these 49

**They are candidates, not confirmed errors.** I checked 6 against the bill text:

| Finding | Verdict after checking the text |
|---|---|
| S1574: PSC must "adopt" rules by 1 Jan 2026 | **Real.** The text says "shall propose such rules for adoption ... no later than January 1, 2026". |
| S1020: "Anyone may not construct a chickee to circumvent the code" | **Real.** The offense is limited to people who are not members of the two named tribes. |
| H1389 #26 and #27: the 150% and historic-district height rules | **Real scope omissions.** Both rules apply only under conditions (adjacent on two or more sides to a single-family development of 25+ homes; National Register parcel). The entries state the rule with no condition. |
| H0385: "Courts must designate" an exchange location | Plausibly real: the text says the court "may grant such relief". Not fully checked. |
| S0896: quote "omits *not*" | **Grader error.** The sample text is redlined (`[deleted: No] ... may [added: not]`); the enacted wording does say "may not". Two other S0896 quote (C5) fails look like the same markup confusion and are unverified. |

So the real rate is somewhere between the confirmed ones and 22.6%. A human has to review the rest.

**`evidence_found = false` does not mean the grader invented evidence.** It was false for 14 of the 44 fails that quote evidence, but for H1389 #26 and #27 the passage exists and the grader had condensed it. The check only proves the quote is not verbatim. It does not prove the claim is wrong.

## HB 1389 compared with the hand audit

The hand audit (`CASE_HB1389_ERROR_LEDGER.md`: 42 sentences, 0 critical, 5 major, 2 minor) and this run overlap only on the who-it-affects layer (v12 in both). The interpretation layer is now v2; the ledger audited AI v1. The ledger also audited `what_it_does`, which the grader did not.

| | Hand audit | Grader |
|---|---|---|
| Who-it-affects (24 entries) | 2 minor (WI1 stale date, WI12 label) | 6 flagged, all major (WI2, WI10, WI16, WI17, WI21, WI22); WI21 and WI22 retracted, see correction below |
| Overlap | none | none |

* **CORRECTION 2026-12-15 (evening): the WI21/WI22 finding was wrong.** The export gave the grader each entry's group and statement but not its stored `conditions` and `exceptions`, which the site shows under every entry. The stored entries 26 and 27 do carry the conditions (25-home single-family development, adjacent on two or more sides; National Register historic district or individual listing). The hand audit was right to pass them. Same artifact: S0896 n37 (exception omitted). `grade_layers.py` now includes conditions and exceptions. Of 20 flagged who-it-affects entries, 10 have stored conditions or exceptions the grader did not see; the 22.6% headline and the who-it-affects flag rate are overstated until the rerun.
* **Grader flagged, hand audit passed, unresolved:** WI2 ("anyone may bring a civil action"; the grader says the text only waives immunity), and WI10, WI16, WI17 (the actor is named as "County", "Religious institution" or "Developer", where the text puts the duty on the owner or the development). These are judgment calls and need a human decision.
* **Hand audit found, grader did not:** WI1 (the July 1, 2026 date has passed) and WI12 (a metadata label). Both are outside what the C1 to C7 rubric catches.

## Takeaways

1. It works and is cheap: about $0.45 per 21-bill pass, so a weekly or per-release run is affordable. Gate 5 (f) "grader running" is met.
2. The grader catches a kind of error the hand audit skipped (omitted conditions, changed modality). It also gives false positives, mainly on redlined text. **Before relying on it, feed it enacted-only text** (apply the `[added]`/`[deleted]` markers) and tell it how the markers work.
3. Expected effect is the weak layer (54% flagged, mostly C7 "invents a beneficiary" and C2 "may/shall"). That agrees with the earlier finding that this layer is not reproducible.
4. Treat the output as a triage list for a human, not a verdict.

## Next steps

* ~~Add WI21 / WI22 to the ledger and fix the live entries~~: retracted, not a defect (see correction). Rerun the grader with conditions and exceptions shown, on enacted-only text.
* Have a person review the 13 critical fails, then record true-positive and false-positive counts here.
* Strip the redline markers before grading, rerun, and compare the C5 fail count.
* Add the `what_it_does` and Bill Says layers to the next run.
