# Phase 2: implementation plan (2026-12-16)

## Gaps that shape the plan

1. Level 1 allows only reviewed text or statute quotes. Almost nothing is reviewed, so most bills get a
   record-only Level 1 (title, status, sponsors, votes) and AI text moves to Level 3.
2. Benefits, costs and the headline need owner-approved content.
3. No state seat history, contacts, or advocacy data.

## Data model and API (all backward-compatible)

- `bill_layers`: add layer `civic_brief`, origin `sunshine_ledger_editorial` (widen one check constraint).
  Items: kind (headline, benefit, cost, change, question), category, group, direct/possible, new/modified/inherited,
  quote, section, conditions, exceptions, evidence state.
- `bill_layer_reviews`: add nullable `item_index`, so each entry is reviewed on its own, as the data model page requires.
- `GET /bills/{id}`: add `civic`: reviewed brief items, `vote_change` (computed), and a data state per section
  (not collected, collected not reviewed, unavailable, none found, verified).
- No new tables in P0. No new dependency except an accessibility checker for tests.

## Components (data in, nothing bill-specific)

AtAGlance, ImpactCard (benefits, costs), PushCard (with "Who opposed this?"), ChangeList, RecordQuestions,
VoteChange (chart + table), ParticipationLinks, Level (disclosure wrapper), DataState. Reuse BillLayers,
WhoItAffects, LegislativeTimeline, TextComparison, AmendmentDiff, Accountability.

## Build order

| Slice | Content | Needs owner |
|---|---|---|
| A | Vote-change and committee-path facts (backend, test-first), with fixtures for §9 cases | No |
| B | At a glance, Card C fallback, vote chart and table, levels, data states | No |
| C | `civic_brief` layer, per-item review, API | No |
| D | HB 1389 headline, benefits, costs, changes, questions: drafts, then approval | **Yes** |
| E | Participation links, evidence and corrections placement | No |
| F | Accessibility checks, previews at 375/768/1280, report | No |

A bill switches to the new layout only when slice B's data exists; cards A and B appear only with approved items.

## Tests

Fixtures for each §9 bill case; API tests per data state; component tests for degradation and the Level 1 rule
(an unreviewed item must never render at Level 1).

## ADR and governance conflicts

| Conflict | Proposed resolution |
|---|---|
| Layer design has no human-written origin | Extend it (above); record in that spec |
| Layer design reviews a whole block; data model page requires per entry | `item_index` |
| Current page leads with an unreviewed AI summary | New layout moves it to Level 3 |
| "Verification date" is not recorded | Show "record last checked" until it is |
| District and party shown from today's roster | Say "current" or omit; never imply vote-date |

None needs a stop under §1 (no breaking migration, cost, weakened safeguard or overridden ADR).

## Deferred (P1/P2)

State seat history; member contacts; hearings and comment guides (existing Civic Hub tasks); amendment-tied vote
changes; organization support and opposition; lobbying; campaign finance; parcel maps; fiscal analysis; outcomes.

## Unresolved, owner decides

Approval workflow for cards; whether record-only layout applies to all bills at once or HB 1389 first.
