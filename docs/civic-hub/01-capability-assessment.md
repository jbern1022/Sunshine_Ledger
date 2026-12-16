# Phase 1: capability assessment (2026-12-16)

Reviewed: models, layer design (2026-09-23), API, bill page, reference files, Notion Evidence & Source Hierarchy,
Corrections & Historical Integrity, and the affected-population and structure rules of the Evidence Graph Data Model v1.
Not reviewed: Trust & Accountability Doctrine, the rest of the data model page.

Key: **Now** = data and code exist. **Extend** = existing components. **New** = pipeline or source needed.
**Owner** = needs human-written or approved content. **Blocked** = no reliable source known.

| Requirement | State | Note |
|---|---|---|
| Identifier, jurisdiction, status, sponsors, effective date, official link | Now | |
| Last-verified date | Extend | Only "record last checked" is supportable; verification of claims is not recorded per bill |
| Headline | Owner | No field |
| Level 1 summary | Now for HB 1389 | Its summary is `manual_review`. Other bills' summaries are unreviewed AI: must not show at Level 1 |
| Card A benefits, Card B costs | Extend + Owner | Who It Affects has `change_kind` and checked quotes, but no benefit/cost judgement; not reviewed |
| Card C sponsors, committee path, floor change | Now | 7 named roll calls, 3 committee and 4 floor |
| Card C organizations, lobbying, testimony | New (P1/P2) | None collected. Contributions table relations never count as support |
| What changes: new/modified/repealed | Extend + Owner | Text markers give the baseline for amended sections; classification needs review |
| Effective dates per provision | Extend | Bill-level only today (known gap in the data model page) |
| Questions this record raises | Extend + Owner | Templates over record facts; owner approves wording |
| Affected populations (Level 2) | Now, as drafts | 0 human reviews exist across 32,170 current layer versions |
| Expected effects | Now | AI blocks may appear at Level 3 only until reviewed; Sunshine AI expected effect for HB 1389 is "insufficient evidence" |
| Participation | New for contacts | No email, phone or URL on any of 285 Florida people records. Official record and directory links are possible now |
| Vote change between votes | Now | Computed from named roll calls |
| Party and district at vote date | New | Seat history exists for federal offices only (134 rows, us_house and us_senate) |
| Amendment comparison | Now | 5 amendments, 3 with text |
| Implementation, outcomes | New (P1/P2) | Dates only |
| Evidence, sources, retrieval dates, method versions | Now | |
| Corrections, versions, challenges | Now | |
| Conflicting-source display | New | No structure records two disagreeing values |
| Charts with table equivalents; WCAG 2.2 AA | Extend | No automated accessibility check in the repo today |

## HB 1389 investigation so far

| §8 item | Result |
|---|---|
| Party/district at vote date | Unresolved: no state seat history |
| Chamber-district mismatches | Defect confirmed (Leek, Truenow, Bracy Davis). Fix on `fix/voter-district`, not deployed |
| Absent vs not voting | Named votes match stated totals on all 7. Not checked against journals |
| Airport | Consistent in text: excluded, with a new exception on airport approval |
| Two-thirds opt-out | Existing law per text markers; other opt-out rules changed, first applying to the 2027 roll |
| AI "who it affects" errors | Odd and duplicate groups seen; full review not done |
| Geographic limits, 40%/30 years | Present in text; 40%/30 years is existing law |
| Two corrections of 2026-12-14 | Present |
| Status, dates, totals | Match stored record (76-29, 98-4); not re-checked on the Legislature's site |
