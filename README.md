# Sunshine Ledger

A Bernal Field Works project. Florida state and local bill tracker: plain-language
"what it does" / "who it affects" summaries, county/city-level impact
mapping, and hidden-by-default expandable source citations.

Full requirements: [`docs/Sunshine_Ledger_BRD.docx`](docs/Sunshine_Ledger_BRD.docx),
[`docs/Sunshine_Ledger_Project_Charter.docx`](docs/Sunshine_Ledger_Project_Charter.docx),
[`docs/Sunshine_Ledger_Phased_Roadmap.docx`](docs/Sunshine_Ledger_Phased_Roadmap.docx).

Running/debugging the live app day-to-day: [`docs/RUNBOOK.md`](docs/RUNBOOK.md).

This repo implements the full **Roadmap MVP build order, Steps 1–10**:
schema → summarization-quality gate tooling → one-bill-by-hand proof →
automated LegiScan/Legistar ingestion → browse/search frontend → map view →
Miami/Jacksonville local bills → flag-this feedback → homepage IP geo-filter
→ thin GDELT headline layer.

## Stack

- **Backend**: Python / FastAPI / SQLAlchemy 2.0 / GeoAlchemy2 / Alembic, Postgres + PostGIS
- **Frontend**: Next.js (App Router) / TypeScript / Tailwind / react-leaflet
- **LLM**: Ollama (point `OLLAMA_HOST` at your home-lab instance, e.g. the Powerstation)

## Schema (Roadmap Step 1)

Shared graph schema per the BRD glossary — `entities` / `relationships` /
`events` / `sources` / `spatial_contexts` — plus two bill-specific tables:
`bills` (1:1 extension of a `bill`-type entity) and `claims` (one row per
displayable statement, e.g. one "what it does" summary), joined to
`sources` through `claim_sources` so each claim can show its own source
count without fetching a whole bill's citations at once. See
[`backend/app/models/`](backend/app/models/).

## Running it

```bash
cp .env.example .env   # fill in LEGISCAN_API_KEY / OLLAMA_HOST when you have them
docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.pipeline.seed
```

Then open http://localhost:3010 (browse) and http://localhost:3010/map.
API docs at http://localhost:8010/docs.

`docker compose up` on a local Docker Desktop host auto-applies
`docker-compose.override.yml` (bind mounts + hot reload). Deploying to a
remote Docker host (e.g. via `docker context`) should skip it:

```bash
docker context use <your-remote-context>
docker compose -f docker-compose.yml up -d --build
docker compose -f docker-compose.yml run --rm backend alembic upgrade head
docker compose -f docker-compose.yml run --rm backend python -m app.pipeline.seed
```

Set `NEXT_PUBLIC_API_URL` in `.env` to whatever address your **browser**
can reach the API at — `localhost` only works if the frontend and your
browser are on the same machine.

### Seed data vs. real data

`python -m app.pipeline.seed` loads 8 sample bills (state + Miami +
Jacksonville) and approximate county boundary polygons, so the app is
fully browsable without any API keys. All seed bill numbers are tagged
`(DEMO)` and boundary polygons are explicitly marked as non-survey-accurate
placeholders — replace them before any real deployment:

```bash
# Real county boundaries (BRD 5.3 requires actual TIGER/Line geometry).
# Nationwide county file -- filter to Florida via state_fips="12".
# Use NAMELSAD, not NAME -- it includes the "County" suffix already used
# everywhere else (bill geo_scope_names, seed data), so scope_name matches
# with zero transformation.
docker compose exec backend python -c "
import httpx, zipfile
from pathlib import Path
from app.db import SessionLocal
from app.pipeline.load_boundaries import load_tiger_shapefile

url = 'https://www2.census.gov/geo/tiger/TIGER2024/COUNTY/tl_2024_us_county.zip'
resp = httpx.get(url, timeout=120, follow_redirects=True)
open('/tmp/tl_county.zip', 'wb').write(resp.content)
zipfile.ZipFile('/tmp/tl_county.zip').extractall('/tmp/tiger_county')

db = SessionLocal()
load_tiger_shapefile(db, Path('/tmp/tiger_county/tl_2024_us_county.shp'),
    scope_type='county', name_field='NAMELSAD', state_fips='12',
    name_filter=['Miami-Dade County', 'Duval County'])
"

# Real Florida state bills (needs LEGISCAN_API_KEY in .env). Omit `limit`
# for the full session (~1,900 bills, ~3 min at observed throughput).
docker compose exec backend python -c "
from app.db import SessionLocal
from app.pipeline.legiscan import ingest_state_bills
db = SessionLocal()
ingest_state_bills(db, limit=20)
"

# Real Jacksonville local bills (public Legistar API, no key needed)
docker compose exec backend python -c "
from app.db import SessionLocal
from app.pipeline.legistar import ingest_local_bills
db = SessionLocal()
ingest_local_bills(db, client_name='jaxcityc', limit=20)
"

# Real Miami local bills -- Miami's Legistar client ('miamifl') turned out
# to hold only a handful of legacy records with no sponsor data. The city's
# actual active legislative record lives on a different Granicus product
# (iQM2, miamifl.iqm2.com) with no public API, so this scrapes it instead:
docker compose exec backend python -m app.pipeline.miami_iqm2
```

Note on Legistar client tokens: they aren't guessable from the city name.
Miami's is `miamifl`, Jacksonville's is `jaxcityc` -- found by probing the
live API / searching the city's public portal, not from any documentation.

## Steps 8–10

- **Step 8 — flag this (BRD 5.5).** Every bill card has a "Flag this" link
  that posts to `POST /flags` (reason text + optional email). Flags route
  to manual review only — there's deliberately no public `GET /flags`
  endpoint or open-editing UI; review them directly in Postgres
  (`SELECT * FROM flags WHERE status = 'pending'`).
- **Step 9 — homepage geo-filter (BRD 5.6).** [`frontend/proxy.ts`](frontend/proxy.ts)
  detects the visitor's state/city from `CF-Connecting-IP` (once behind the
  planned Cloudflare Tunnel) or `X-Forwarded-For`, and redirects a first-time
  visit from Florida to `/?jurisdiction=<city or FL>`. A `sl_geo_resolved`
  cookie makes this a one-time default per browser — the jurisdiction
  dropdown always lets you view everything regardless of what was detected.
  Direct/local access without a reverse proxy has no IP to detect, so it's a
  safe no-op in dev.
- **Step 10 — GDELT headlines (BRD 5.7).** [`app/pipeline/gdelt.py`](backend/app/pipeline/gdelt.py)
  pulls keyword-matched headlines per bill from GDELT's free DOC 2.0 API and
  stores each as an `Event(event_type='news_mention')` + `Source`, deduped
  by URL. No sentiment/stance scoring (deferred to Phase 2 per BRD 5.7).
  Run as a periodic batch, not interactively — GDELT's free tier rate-limits
  aggressively and its window isn't published; the client throttles to one
  request per ~8s and retries on 429, but a burst across many bills can still
  get throttled, in which case affected bills are skipped for that run
  rather than failing the whole batch:
  ```bash
  docker compose exec backend python -m app.pipeline.gdelt
  ```

## Roll-call votes (state bills)

Added 2026-09-05, scoped from a Todoist note asking whether tracking how
legislators actually vote was already covered by the Phase 2
rhetoric-vs-substance work (it isn't — that compares a sponsor's statements
against a bill's text; this is the separate, plain-fact question of how a
roll call actually went). Verified live against real LegiScan endpoints
before building: `getBill` (already called for every bill) includes a
`votes` array of roll-call summaries at no extra API cost, and
`getRollCall(id)` returns each legislator's Yea/Nay/NV/Absent. Deliberately
facts only — tallies and who voted which way, no scoring or "consistency"
framing, which stays gated behind the same legal review already required
for the rhetoric-vs-substance work.

State bills only: a live check against several enacted Jacksonville
(Legistar) matters found zero recorded roll calls — most local business
passes by consent/voice vote — so this isn't worth building for local bills
right now.

[`app/pipeline/legiscan.py`](backend/app/pipeline/legiscan.py)'s
`ingest_state_bills` now syncs vote data automatically going forward for any
bill it fetches fresh detail for (`sync_votes=True` by default — pass
`sync_votes=False` to skip it). Bills already ingested before this feature
existed won't be revisited by that (their `change_hash` already matches, so
`ingest_state_bills` skips the `getBill` call entirely). The same applies to
amendment timeline entries and the action history (filed, referred, passed,
signed). Backfill all three explicitly with
`sync_state_bill_history`:

```bash
# Test on a small batch first -- also useful to gauge real per-bill cost
# before running the full corpus.
docker compose exec backend python -m app.pipeline.legiscan --sync-history --limit 20

# Preferred: read bills and roll calls from the session's LegiScan dataset
# zip -- 2 API calls for the whole session instead of one per bill (see
# backend/app/pipeline/legiscan_dataset.py). Only staff-analysis documents
# and bills outside that session still hit the API.
docker compose exec backend python -m app.pipeline.legiscan --sync-history --from-dataset "2026 Regular Session"

# Without a dataset (~1,900 bills): one getBill call per bill plus one getRollCall
# call per not-yet-recorded roll call. Each bill is marked with the
# change_hash it was synced at, so a partial or repeated run skips bills
# already done. LegiScan's free tier is 30,000 queries/month until
# 2026-09-30 and 10,000/month from 2026-10-01 -- budget before running.
docker compose exec backend python -m app.pipeline.legiscan --sync-history
```

## The build-order gates (Roadmap Section 8)

Before trusting the automated pipeline above on real bills:

1. **Step 2 gate — summarization quality.** Run
   `python -m app.pipeline.review_summaries` (needs `OLLAMA_HOST` reachable)
   against 15–20 *real* bills and read the output critically. Swap the
   bundled `sample_data/sample_bills_for_review.json` for real bill text
   pulled from LegiScan first — the bundled file is illustrative only.
2. **Step 3 proof-of-shape.** `python -m app.pipeline.one_bill_by_hand`
   pushes one bill through pull → summarize → geo-tag → store → display,
   to prove the schema/pipeline shape before trusting Step 4's automation.
3. **Step 7 gate — local data feasibility.** After ingesting Miami and
   Jacksonville for real, be honest about how much manual cleanup was
   needed before deciding whether 5-city local coverage (a later phase) is
   realistic.

## Repo layout

```
backend/
  app/models/       Entity/Relationship/Event/Source/SpatialContext + Bill/Claim/Flag
  app/api/          FastAPI routers: /bills, /map, /flags, /elections, /people
  app/pipeline/      legiscan.py, legistar.py — ingestion
                      miami_iqm2.py — Miami-specific scraper (see note above)
                      summarize.py, review_summaries.py — LLM + Step 2 gate
                      geotag.py, load_boundaries.py — BRD 5.3 geo-tagging
                      one_bill_by_hand.py — Step 3 proof
                      gdelt.py — Step 10 headline pull
                      seed.py — sample data for local dev/demo
  migrations/        Alembic
frontend/
  app/                Next.js pages: browse (/), map (/map)
  components/         BillCard (sources, flag-this, news), MapView
  middleware.ts        Step 9 IP-based geo-filter
docs/                 Source BRD / Charter / Roadmap
```

## Security notes for public exposure

Hardened ahead of exposing this beyond the LAN via Cloudflare Tunnel:

- **CORS** is a config-driven allowlist (`CORS_ALLOWED_ORIGINS`), not a
  wildcard. Add the public domain there before it's live.
- **Rate limiting** (`slowapi`): 120/min per IP globally, 5/min per IP on
  `POST /flags` specifically (the one public write endpoint).
- **Security headers**: `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy` set on every response.
- **Error responses** are plain Pydantic validation errors — no
  tracebacks; confirmed no `--reload`/debug mode in the production compose
  file (only `docker-compose.override.yml`, used for local dev, adds it).

**When wiring up the Cloudflare Tunnel ingress, only route the frontend
and backend services.** Do not add Postgres (`POSTGRES_PORT`, default
5433) to the tunnel config — it has no auth hardening applied and was
never intended to be internet-reachable.

**Keep every public hostname a single subdomain label** (e.g.
`sunshineledger-api.example.com`, not `api.sunshineledger.example.com`).
Learned this the hard way: Cloudflare's free Universal SSL only
auto-issues a certificate for one level of wildcard (`*.example.com`), so
a double-nested hostname fails the TLS handshake outright — `curl` reports
it as `TLS alert, handshake failure`, which looks like a connectivity
problem but is actually a missing certificate. Fixed by renaming to a
single-label hostname rather than paying for Advanced Certificate Manager.
Live setup: `sunshineledger.josephbernal.com` (frontend) +
`sunshineledger-api.josephbernal.com` (backend), one Cloudflare Tunnel
container routing to each by Docker Compose service name
(`frontend:3000` / `backend:8000`) — no host ports involved in that path.

Still open, worth deciding before going fully public: the public site has
no reader accounts (matches the BRD's public-read, no-accounts MVP scope)
and no CAPTCHA-equivalent on `/flags` beyond the rate limit — low risk at
current traffic levels, worth revisiting if abuse shows up. Administration
is separate: the staff endpoints (flag triage, corrections, bill-layer
review) are behind HTTP Basic auth, with credentials from `ADMIN_USERNAME`
/ `ADMIN_PASSWORD` ([`backend/app/auth.py`](backend/app/auth.py),
[`require_admin`](backend/app/api/flags.py)).

## What is built, and what is not

**Built** means the code is in `main`; the linked file is the evidence. It
does not mean verified in production, and it does not mean validated:
methodology review and validation are tracked separately, and nothing below
is claimed to have passed it.

Beyond the MVP steps above:

- Bill layers ("what the bill says", interpretation, expected effect, who it
  affects): [`bill_layers.py`](backend/app/pipeline/bill_layers.py),
  [`BillLayers.tsx`](frontend/components/BillLayers.tsx),
  [`WhoItAffects.tsx`](frontend/components/WhoItAffects.tsx)
- Impact Lens (optional "may this affect me?" check, answers stay in the
  browser): [`backend/app/impact_lens/`](backend/app/impact_lens/),
  [`ImpactLens.tsx`](frontend/components/ImpactLens.tsx)
- ACS/BLS area context on bill pages:
  [`demographic_overlay.py`](backend/app/pipeline/demographic_overlay.py),
  [`AreaContext.tsx`](frontend/components/AreaContext.tsx)
- Bill action history, votes, amendments, and filed-vs-current text
  comparison: [`LegislativeTimeline.tsx`](frontend/components/LegislativeTimeline.tsx),
  [`TextComparison.tsx`](frontend/components/TextComparison.tsx)
- Corrections log and challenge form:
  [`corrections.py`](backend/app/api/corrections.py), [`/corrections`](frontend/app/corrections/page.tsx)
- Data freshness and per-source coverage: [`sources.py`](backend/app/api/sources.py),
  [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)
- Legislator pages with sponsored bills and voting records: [`frontend/app/people/`](frontend/app/people/)
- Election calendar: [`elections.py`](backend/app/api/elections.py)

**Built, but not shown to readers:** the rhetoric-vs-substance comparison
([`rhetoric_gap.py`](backend/app/pipeline/rhetoric_gap.py)) is a backend
pipeline with no page or API route yet.

**Not built:**

- Reader accounts, watchlists and alerts (alerts also need outbound email,
  which isn't set up)
- Ballot lookup by address and federal officials
- Narrative-detection NLP and GDELT stance scoring (GDELT headlines are
  shown, without stance)
- A dedicated standalone sources page (sources currently expand inline on
  the bill card only, per BRD 5.4's "inline rather than a separate page";
  the methodology page also lists the data sources)
- The Subsidy & Tax Carve-Out, Eviction/Slumlord, and other standalone
  modules from the Roadmap
