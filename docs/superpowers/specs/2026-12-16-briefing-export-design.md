# Cited briefing export, first version

Owner approved 2026-12-16. Todoist `6hxXqWr59h5mHp2G`; rules from `docs/PRO_FEATURE_MATRIX.md` (features 13 and 14).

**What:** `python3 -m app.briefing BILL_ID... --out briefing.md` (1 to 10 bills), run from `backend/` by an operator.
Reads the public API only. No login, screens, pricing or PDF.

**Each bill:** official status and actions, votes, summary, Bill Says, Who It Affects (with quotes and source links),
dates, corrections, open disputes, limitations, sources with retrieval dates, method versions.

**Rules**
- Unreviewed and AI-drafted text is labeled wherever it appears. Missing text is stated as missing.
- The data used is saved next to the briefing (`.snapshot.json`); `--from SNAPSHOT` rebuilds it byte for byte.
- Private notes (`--notes FILE`) get their own marked section and are never written to the snapshot.
- A bill that cannot be fetched stops the run; a briefing is never silently short.
- Interpretation and Expected Effect layers are left out, and the briefing says so.

**Reading version (owner approved 2026-12-16):** `--out name.html` writes one self-contained page, designed for a
phone first and a narrow centred column on a PC. Sources, quotes, conditions and history fold behind arrows;
AI and review labels and "has exceptions" stay visible. Printing opens every arrow. Statements are shown as
stored, never reworded.
