# SkillDrift — Production Development Roadmap & Validation Plan

> **How to Execute This Roadmap**: Milestones are ordered strictly by technical dependency (`M0 → M8`). Every objective specifies exact files, concrete implementation requirements, Definition of Done (DoD), and objective verification commands so an engineer or AI coding agent can execute milestone-by-milestone without re-auditing the repository.
>
> **Approved Product & Stack Baseline**:
> - **V1 Auth Model**: Public, anonymous, read-only dashboard; operational/infrastructure surfaces (Solr, pipeline, DB roles, future admin ops) locked down. User accounts/watchlists deferred to optional V2.
> - **Production Hosting Topology**: Preserve Python/FastAPI + Neon PostgreSQL + Vercel + GitHub Actions daily pipeline + secured Railway Solr (or Postgres FTS fallback).
> - **Analytics Engine**: Retain PySpark, fixing driver-RAM loading, skill extraction accuracy, and statistical methodology.

---

## Milestone Overview & Dependency Graph

```mermaid
flowchart LR
    M0["M0: Repo Stabilization &<br/>Critical Bug Fixes"]
    M1["M1: Core Product &<br/>Data Integrity"]
    M2["M2: Backend, Search &<br/>DB Completeness"]
    M3["M3: Security &<br/>Operational Hardening"]
    M4["M4: Frontend Architecture &<br/>UI/UX Refinement"]
    M5["M5: Performance, A11y<br/>& SEO"]
    M6["M6: Comprehensive Testing<br/>& QA Gates"]
    M7["M7: Deployment, Monitoring<br/>& Infra"]
    M8["M8: Staging Validation<br/>& Production Launch"]

    M0 --> M1
    M0 --> M2
    M0 --> M3
    M1 --> M4
    M2 --> M4
    M3 --> M7
    M4 --> M5
    M1 --> M6
    M2 --> M6
    M4 --> M6
    M5 --> M6
    M6 --> M7
    M7 --> M8
```

---

## Milestone 0: Repository Stabilization & Foundational Fixes

*Eliminate active resource leaks, broken deployment routing, silent production data corruption risks, and critical UI/health bugs before building new features.*

### M0-1: Fix Per-Request Database Engine & HTTP Session Leaks
- **Why it matters**: Creating a fresh SQLAlchemy `Engine` and `requests.Session` per HTTP request leaks connection pools and sockets, exhausting Neon PostgreSQL connections under modest traffic.
- **Current state**: `get_repository()` and `get_search()` instantiate new objects per request (`skilldrift/api_app.py:57-62`); `get_jobs_engine()`/`get_trends_engine()` call `create_engine()` every time (`skilldrift/db.py:69-79`); `SolrSearch.__init__` creates an unclosed `requests.Session()`.
- **Exact implementation requirements**:
  1. Cache engines per normalized URL (or store singleton `jobs_engine`, `trends_engine`, and shared `requests.Session` / `httpx.Client` on `app.state` inside `lifespan`, disposing/closing them on shutdown).
  2. When `VERCEL` env var is set, configure SQLAlchemy with `NullPool` (relying on Neon's PgBouncer pooled connection string) so serverless lambdas do not hold idle pooled sockets across freezes.
  3. Pass the shared `jobs_engine` into `TrendRepository(trends_engine, jobs_engine)` and `SolrSearch(settings, jobs_engine, session)` via FastAPI dependencies.
- **Affected files**: `skilldrift/db.py`, `skilldrift/api_app.py`, `skilldrift/repository.py`, `skilldrift/search.py`, `tests/test_api.py`.
- **Dependencies**: None.
- **Priority**: Critical | **Complexity**: S
- **Definition of Done**: Repeated calls to `/health`, `/stats`, `/skills/trending`, and `/search` reuse the exact same engine and HTTP session instances; shutdown cleanly disposes engines and closes the HTTP session.
- **Verification**: Unit test asserting `get_jobs_engine() is get_jobs_engine()` (or `app.state` identity) and `TestClient` 100-request burst test verifying zero new engine creations.

### M0-2: Fix Truthful `GET /health` Semantics & Status Codes
- **Why it matters**: Monitoring and Railway/Vercel probes cannot detect Solr or DB failures if `/health` returns `200` and `"search": "ok"` while Solr is down.
- **Current state**: `SolrSearch.ping()` falls back to DB `SELECT 1` and returns `True` (`skilldrift/search.py:63-77`); `GET /health` always returns HTTP `200` (`skilldrift/api_app.py:80-91`).
- **Exact implementation requirements**:
  1. Make `SolrSearch.ping()` check **only** Solr (`/admin/ping`) and return `False` when Solr is unreachable.
  2. Expand `HealthResponse` to report `status` (`"ok"` | `"degraded"` | `"unhealthy"`), `database` (`"ok"` | `"unavailable"`), `solr` (`"ok"` | `"unavailable"`), and `search_mode` (`"solr"` | `"database_fallback"` | `"unavailable"`).
  3. Return HTTP `503` when `database != "ok"` (hard failure) and HTTP `200` with `status="degraded"` when DB is healthy and search is operating in database fallback mode.
- **Affected files**: `skilldrift/search.py`, `skilldrift/schemas.py`, `skilldrift/api_app.py`, `tests/test_api.py`.
- **Dependencies**: M0-1.
- **Priority**: Critical | **Complexity**: S
- **Definition of Done**: Stopping Solr causes `/health` to return `status="degraded"`, `solr="unavailable"`, `search_mode="database_fallback"`; stopping DB returns HTTP `503`.
- **Verification**: Automated tests in `tests/test_api.py` covering healthy, Solr-down, and DB-down combinations.

### M0-3: Fix Vercel Routing Split & Remove Dead Bundled-SQLite Fallback
- **Why it matters**: Today's Vercel deployment silently falls back to hardcoded demo data because `vercel.json` has no API rewrites and `.vercelignore` excludes `data/`.
- **Current state**: `vercel.json` has only headers; `api/index.py` is unrouted; `skilldrift/config.py:63-73` and `api_app.py:31-38` contain dead `bundled_read_only` SQLite checks on Vercel.
- **Exact implementation requirements**:
  1. Decide and implement canonical routing in `vercel.json`: rewrite `/health`, `/stats`, `/skills/(.*)`, and `/search` to `/api/index.py` (or mount all API routes cleanly under `/api/*` and update `app.js` default base to `/api` with backwards-compatible routes).
  2. Remove the dead `bundled_read_only` SQLite logic for Vercel; require `DATABASE_URL` when `VERCEL=1` and raise a clear startup/503 error if missing.
  3. Ensure static assets (`/`, `/styles.css`, `/app.js`) serve cleanly on both Vercel CDN and local `uvicorn`.
- **Affected files**: `vercel.json`, `api/index.py`, `skilldrift/config.py`, `skilldrift/api_app.py`, `app.js`.
- **Dependencies**: M0-1.
- **Priority**: Critical | **Complexity**: M
- **Definition of Done**: `vercel dev` (or Vercel preview deploy) serves the dashboard at `/` and returns live Neon PostgreSQL JSON from `/health`, `/stats`, `/skills/trending`, and `/search` with zero manual user configuration.
- **Verification**: Verified HTTP 200 responses from preview deployment for `/`, `/health`, `/stats`, `/skills/trending`, and `/search?q=python`.

### M0-4: Fix Critical Frontend Bugs (`source_url` XSS, Dialog `×` Cancel, `0 || "--"` Stats)
- **Why it matters**: Eliminates an active XSS vector, broken modal close UX, and broken zero-value KPI rendering immediately.
- **Current state**: `app.js:183` interpolates raw `source_url` into `href`; `index.html:160` uses `type="submit"` on close `×` causing `settingsForm` to save; `app.js:107-111` uses `|| "--"` hiding `0`.
- **Exact implementation requirements**:
  1. Add `safeHttpUrl(raw)` in `app.js` using `new URL(raw)` and permitting strictly `protocol === "https:" || protocol === "http:"`; omit link if invalid.
  2. Change `<button class="icon-button" ... type="submit">` to `type="button"` with an explicit click listener calling `els.settingsDialog.close()`.
  3. Replace `|| "--"` in `renderStats()` with nullish formatting (`value ?? "--"`, rendering `0` as `"0"`).
  4. Add CSS rules in `styles.css` for `.pill[data-tone="positive"]`, `.pill[data-tone="warning"]`, and `.pill[data-tone="error"]`.
- **Affected files**: `app.js`, `index.html`, `styles.css`.
- **Dependencies**: None.
- **Priority**: Critical | **Complexity**: S
- **Definition of Done**: `javascript:alert(1)` in `source_url` renders no link; clicking `×` closes settings without mutating `localStorage`; `0` rising/declining skills render `"0"`; health pill changes color by tone.
- **Verification**: Manual browser check + Playwright assertions added in M6.

### M0-5: Repository Hygiene, Safe Pipeline Runners & Migration Script Guard
- **Why it matters**: Prevents accidental synthetic data injection into production Neon DB, eliminates duplicate deploy files, and removes 2+ MB binary artifacts from Git.
- **Current state**: `data/jobs.db`, `data/trends.db`, `spark.err.txt`, `spark.out.txt` are tracked in Git; `run_pipeline.ps1`/`.sh` unconditionally run `simulate_history.py`; `migrate_to_neon.py` executes at import time; `Dockerfile.solr` & `railway.json` are duplicated in `deploy/solr/`; `public/` is empty; `SkillDrift_instr.md` is stale.
- **Exact implementation requirements**:
  1. Remove `data/jobs.db`, `data/trends.db`, `spark.err.txt`, `spark.out.txt` from Git index (`git rm --cached`) and update `.gitignore` to ignore `data/*.db`, `spark.*.txt`.
  2. Guard `simulate_history()` against running when `ENVIRONMENT=production` (unless `--allow-production-simulation` is explicitly passed) and remove `simulate_history.py` from default `run_pipeline.ps1`/`.sh` (gate behind `-IncludeDemoHistory` / `--demo`).
  3. Wrap `migrate_to_neon.py` execution inside `def main()` + `if __name__ == "__main__":`, call `initialize_databases()` first, and accept `--jobs-db` / `--trends-db` CLI args.
  4. Consolidate Solr Docker/Railway files to a single canonical path (`deploy/solr/Dockerfile` + `deploy/solr/railway.json` or root — delete the duplicate), delete empty `public/` and legacy `dashboard/index.html`, and archive/remove stale `SkillDrift_instr.md`.
  5. Remove unused `jquery` and `php` entries from `DEMO_SLOPES` in `skilldrift/simulation.py` (or add them to `SKILLS` if intended).
- **Affected files**: `.gitignore`, `run_pipeline.ps1`, `run_pipeline.sh`, `skilldrift/simulation.py`, `migrate_to_neon.py`, `Dockerfile.solr`, `railway.json`, `deploy/solr/*`, `dashboard/index.html`, `SkillDrift_instr.md`.
- **Dependencies**: None.
- **Priority**: High | **Complexity**: S
- **Definition of Done**: `git ls-files` shows zero `.db` or `spark.*.txt` files; importing `migrate_to_neon` performs zero DB I/O; `simulate_history.py` refuses to run with `ENVIRONMENT=production`.
- **Verification**: `git ls-files data/ spark.*`, `python -c "import migrate_to_neon"`, and pytest test for production simulation guard.

---

## Milestone 1: Core Product & Data Integrity

*Fix SkillDrift's core analytical credibility and deliver the end-to-end user experience promised by the product.*

### M1-1: Fix Skill Extraction Accuracy & RemoteOK Tag Pollution
- **Why it matters**: `golang` currently reports `30.0%` demand across 0 actual Go jobs because RemoteOK auto-tags non-tech roles `golang` and `skills.py` matches English `"go"`. Without accurate extraction, every trend chart is misleading.
- **Current state**: `skilldrift/skills.py` matches `(?i)(?<![\w])(?:go|golang)(?![\w])` across concatenated `title + tags + description`; `java` lacks trailing `(?![\w])`; `ts`/`js` match case-insensitively.
- **Exact implementation requirements**:
  1. Tighten `SKILL_PATTERNS` in `skilldrift/skills.py`:
     - `golang`: match `(?i)(?<![\w])golang(?![\w])` or contextual Go phrases (`Go developer`, `Go engineer`, `Go/Golang`, `written in Go`, case-sensitive `\bGo\b` only alongside engineering terms) — never case-insensitive English `"go"`.
     - `java`: fix to `(?i)(?<![\w])java(?![\w])` (cannot match `javascript`, `javadoc`, `javabean`).
     - `javascript` / `typescript`: remove ambiguous short case-insensitive `js` / `ts` standalone matches or require explicit tech boundary/casing (`(?<![\w])(?:javascript|java\s*script)(?![\w])`, etc.).
  2. Ignore noisy upstream `tags` for skills known to be falsely auto-tagged by RemoteOK (e.g., evaluate `golang` against `title + description` only, or filter out known RemoteOK boilerplate tag clusters).
  3. Add a deterministic tech-role classifier/filter (or tag `is_tech_role` boolean) so non-tech roles (*Administrative Assistant*, *Payroll Specialist*, *Social Media Manager*) do not distort the tech-skill denominator.
  4. Normalize UTF-8/CP1252 mojibake at write time in `skilldrift/ingestion.py` (`_plain_text`) and validate `source_url` scheme (`http`/`https`) on ingestion.
- **Affected files**: `skilldrift/skills.py`, `skilldrift/ingestion.py`, `skilldrift/trends.py`, `tests/test_skills.py` (new), `tests/test_ingestion.py` (new).
- **Dependencies**: M0-5.
- **Priority**: Critical | **Complexity**: M
- **Definition of Done**: Re-running trend computation on the `2026-06-19` dataset reports `0.0%` for `golang` (matching actual Go job count = 0), zero mojibake rows on fresh ingestion, and ≥25 precision/recall regex test cases pass.
- **Verification**: `pytest tests/test_skills.py tests/test_ingestion.py` + audit script confirming 0 false positives on sampled non-tech RemoteOK postings.

### M1-2: Expand Job Data Sources Beyond Single ~100-Job Feed
- **Why it matters**: With N=100 mixed jobs/day from RemoteOK alone, 15/26 tracked skills sit at `0.0%` and a single posting swings demand by `±1.0%` (exceeding the `0.3%` drift threshold).
- **Current state**: Only `fetch_jobs()` for RemoteOK exists (`skilldrift/ingestion.py`).
- **Exact implementation requirements**:
  1. Refactor `skilldrift/ingestion.py` into a pluggable provider interface (`JobProvider` protocol returning normalized job dicts with `source` identifier).
  2. Keep `RemoteOKProvider` and add at least 2 additional free, legally permissible public tech job APIs (e.g., **Remotive API** `https://remotive.com/api/remote-jobs`, **Arbeitnow API** `https://www.arbeitnow.com/api/job-board-api`, or **Himalayas / Muse**), respecting each provider's rate limits and attribution requirements.
  3. Deduplicate cross-source identical postings (or preserve source-scoped IDs with normalized company+title dedup metadata) and target ≥500–1,500 daily tech postings.
  4. Handle per-provider partial failures gracefully (if 1 of 3 providers is down, persist the other 2 and log degraded status in `pipeline_runs`).
- **Affected files**: `skilldrift/ingestion.py`, `skilldrift/providers/` (new package), `ingest.py`, `skilldrift/config.py`, `tests/test_ingestion.py`.
- **Dependencies**: M1-1.
- **Priority**: Critical | **Complexity**: L
- **Definition of Done**: `python ingest.py` ingests from ≥3 providers into `job_snapshots`, achieving ≥500 distinct tech jobs per snapshot with partial-failure resilience.
- **Verification**: Unit tests with mocked provider HTTP payloads + live dry-run `python ingest.py` verifying row counts per `source`.

### M1-3: Wire Up Skill Detail View, Time-Series Chart & Full Trend Browsing
- **Why it matters**: Viewing how a skill's demand changed over time is SkillDrift's core promise, yet `GET /skills/{skill_name}` is unused and 14/26 skills are hidden.
- **Current state**: Clicking `"View details"` in `app.js:294-301` runs a keyword search; `limit=12` is hardcoded; no direction tabs or charts exist.
- **Exact implementation requirements**:
  1. Add direction filter tabs (`All`, `Rising`, `Declining`, `Stable`) and sort control (`Biggest change`, `Highest demand`, `A–Z`), fetching all tracked skills (`limit=100`).
  2. Add lightweight inline SVG sparklines on trend cards (optional summary endpoint field or lazy fetch) and wire `"View details"` to open a dedicated **Skill Detail drawer/modal** calling `GET /skills/{skill_name}`.
  3. Render an accessible SVG line chart of `trend: [{date, pct}]` with min/max/latest markers, a screen-reader-accessible data table toggle, drift summary, and a `"Search matching jobs"` CTA button.
  4. Sync active state (`?q=`, `?direction=`, `?skill=`) with `window.history.replaceState` / `URLSearchParams` so views are shareable and bookmarkable.
  5. Display an explicit, unmistakable banner whenever live data contains `:simulated` rows or when the UI is in Demo Mode.
- **Affected files**: `index.html`, `styles.css`, `app.js` (or modular `static/js/*`), `skilldrift/schemas.py`, `skilldrift/repository.py`.
- **Dependencies**: M0-4, M1-1.
- **Priority**: Critical | **Complexity**: L
- **Definition of Done**: Users can filter all 26+ skills by direction, open any skill to inspect its historical SVG chart from `GET /skills/{skill_name}`, share a `?skill=python` URL that restores the view on load, and trigger a job search from inside the detail view.
- **Verification**: Playwright E2E test verifying `GET /skills/python` network request, SVG chart rendering, direction filtering, and URL reload restoration.

---

## Milestone 2: Backend, Search & Database Completeness

*Make data storage, schema evolution, trend math, search indexing, and cloud artifacts production-grade.*

### M2-1: Introduce Alembic Migrations, Primary Key, Indexes & Audit Tables
- **Why it matters**: `Table.create(checkfirst=True)` cannot evolve production Neon schemas; unindexed queries degrade linearly as snapshots accumulate.
- **Current state**: `skilldrift/db.py` defines 2 tables with no PK on `job_snapshots`, zero secondary indexes, and no migration tool.
- **Exact implementation requirements**:
  1. Add `alembic` to `requirements.txt` / `pyproject.toml` and initialize `alembic/` with an initial migration that matches current tables and upgrades them cleanly.
  2. Add composite `PRIMARY KEY (id, snapshot_date)` on `job_snapshots` (migrating safely from `uq_job_snapshot`).
  3. Add indexes: `idx_job_snapshots_date (snapshot_date DESC)`, `idx_job_snapshots_source (source)`, and PostgreSQL `tsvector` generated column + GIN index on `(title, company, tags, description)` for fast DB search.
  4. Add `skill_daily_metrics(skill, snapshot_date, mention_count, total_jobs, demand_pct, is_simulated)` and `pipeline_runs(id, started_at, finished_at, status, stage, jobs_fetched, jobs_inserted, skills_computed, error_message)` tables.
  5. Stop calling `Table.create()` during FastAPI `lifespan` in production (run `alembic upgrade head` in deploy/pipeline workflow instead).
- **Affected files**: `alembic.ini`, `alembic/*`, `skilldrift/db.py`, `skilldrift/api_app.py`, `pyproject.toml`, `requirements.txt`.
- **Dependencies**: M0-1.
- **Priority**: High | **Complexity**: M
- **Definition of Done**: `alembic upgrade head` succeeds on both fresh SQLite and Neon PostgreSQL; `EXPLAIN ANALYZE` confirms index usage on `/stats` and DB search queries.
- **Verification**: Migration up/down test in pytest + `EXPLAIN` plan check on Postgres.

### M2-2: Fix Trend Methodology, Real/Simulated Isolation & Scalable PySpark Loading
- **Why it matters**: First-vs-last drift over unbounded history becomes meaningless after months, mixes synthetic rows with real data, and `pd.read_sql` will OOM Spark's driver as rows grow.
- **Current state**: `skilldrift/trends.py` loads the entire `job_snapshots` table via `pd.read_sql`, ignores `source` (`:simulated`), and computes `trend[-1]["pct"] - trend[0]["pct"]`.
- **Exact implementation requirements**:
  1. Bound the Spark query to a configurable lookback window (`--window-days 30`, default 30 days, max 365) pushed down in SQL (`WHERE snapshot_date >= :cutoff`) and exclude `%:simulated` rows by default (`--include-simulated` opt-in for local dev only).
  2. Replace raw `pd.read_sql` of all descriptions with chunked Parquet export or Spark JDBC read (or select only needed columns within the bounded window) so driver memory stays bounded.
  3. Compute both **window drift** (`latest - earliest` in window) AND **OLS linear regression slope** (`slope_per_day`), plus `mention_count`, `total_jobs`, `contains_simulated`, and `low_sample_warning` (e.g., when total daily jobs `< 200` or mentions `< 5`).
  4. Persist daily metrics to `skill_daily_metrics` and summary metrics (with `computed_at`) to `skill_trends`, removing the redundant `DELETE` + `ON CONFLICT DO UPDATE` conflict.
  5. Expose `computed_at`, `contains_simulated`, `window_days`, `sample_size`, and `low_sample_warning` in `SkillSummary`, `SkillDetail`, and a new typed `DatasetStatsResponse` schema for `GET /stats`.
- **Affected files**: `skilldrift/trends.py`, `skilldrift/schemas.py`, `skilldrift/repository.py`, `skilldrift/api_app.py`, `trend_engine.py`.
- **Dependencies**: M1-1, M2-1.
- **Priority**: High | **Complexity**: L
- **Definition of Done**: PySpark trend job computes bounded-window trends excluding simulated rows by default, writes `pipeline_runs` + `skill_daily_metrics` + `skill_trends`, and `/stats` uses `response_model=DatasetStatsResponse`.
- **Verification**: Unit + Spark integration tests in `tests/test_trends.py` verifying regression slope, simulated exclusion, and bounded lookback window.

### M2-3: Deduplicate Solr Indexing, Enable Pruning & Add Search Pagination
- **Why it matters**: Indexing `{id}_{snapshot_date}` duplicates every job up to 7x+ in search results and leaks expired jobs forever; users also cannot paginate beyond 20 results.
- **Current state**: `indexer.py` indexes every historical snapshot row with composite ID and never deletes stale docs; `GET /search` has no `offset` and hides whether Solr or DB served results.
- **Exact implementation requirements**:
  1. Update `indexer.py` to index **one document per unique job `id`** using the job's latest snapshot (`id = row["id"]`, storing `first_seen_date` and `last_seen_date`), and prune Solr documents older than the retention window (e.g., 30 days inactive) via `delete(q=...)`.
  2. Ensure `indexer.py` supports BasicAuth credentials from `SOLR_USERNAME` / `SOLR_PASSWORD` (M3-1) and uses explicit schema / field definitions rather than schemaless guessing where possible.
  3. Upgrade `GET /search` to accept `offset: int = Query(default=0, ge=0, le=1000)` and return `engine: Literal["solr", "database_fallback"]`, `limit`, and `offset` in `SearchResponse`.
  4. Upgrade `_database_search()` to use PostgreSQL Full-Text Search (`to_tsvector` / `websearch_to_tsquery`) on Postgres while retaining `ILIKE` on SQLite.
- **Affected files**: `indexer.py`, `skilldrift/search.py`, `skilldrift/schemas.py`, `skilldrift/api_app.py`, `tests/test_search.py` (new).
- **Dependencies**: M0-1, M2-1.
- **Priority**: High | **Complexity**: M
- **Definition of Done**: Searching `"python"` in Solr returns zero duplicate job IDs across multi-day snapshots, supports `offset` pagination, reports `engine`, and DB fallback uses Postgres FTS index.
- **Verification**: Unit tests for Solr dedup + pagination + Postgres FTS query generation.

### M2-4: Wire Production S3 Run Artifacts Properly
- **Why it matters**: `.github/workflows/pipeline.yml` passes `--skip-s3` despite configuring AWS secrets, leaving the S3 artifact pipeline untested and unused in production.
- **Current state**: `skilldrift/storage.py` defaults to LocalStack (`"test"`/`"test"`) and `pipeline.yml:39` passes `--skip-s3`.
- **Exact implementation requirements**:
  1. Remove hardcoded `"test"` AWS credential defaults when `ENVIRONMENT=production` (require explicit env vars or IAM/OIDC role).
  2. Update `pipeline.yml` to run `trend_engine.py` with S3 upload enabled whenever `S3_BUCKET` is configured (and gracefully skip only if `S3_BUCKET` is unset), and add mocked `boto3` tests in `tests/test_storage.py`.
- **Affected files**: `skilldrift/config.py`, `skilldrift/storage.py`, `.github/workflows/pipeline.yml`, `tests/test_storage.py` (new).
- **Dependencies**: M2-2.
- **Priority**: Medium | **Complexity**: S
- **Definition of Done**: Daily pipeline uploads timestamped `summary.json` to S3 when configured; unit tests verify key format, bucket creation handling, and failure resilience.
- **Verification**: `pytest tests/test_storage.py` + manual `workflow_dispatch` verifying S3 object creation.

---

## Milestone 3: Authentication, Authorization & Application Security

*Lock down all exposed infrastructure, enforce defense-in-depth HTTP headers, rate limiting, and supply-chain security.*

### M3-1: Lock Down Apache Solr Authentication & Network Exposure
- **Why it matters**: Public Railway Solr currently allows unauthenticated read, write, and `DELETE *:*` from anywhere on the internet.
- **Current state**: `Dockerfile.solr` runs `solr-precreate jobs_core` with no `security.json` or BasicAuth; `SOLR_URL` has no credentials.
- **Exact implementation requirements**:
  1. Configure Solr BasicAuth (`security.json` baked or bootstrapped from `SOLR_ADMIN_PASSWORD` / `SOLR_QUERY_PASSWORD` env vars) with separate read-only query role (for FastAPI) and write role (for `indexer.py`), OR move Solr exclusively onto Railway Private Networking so it has no public ingress at all.
  2. Add `solr_username` and `solr_password` (`SecretStr`) to `skilldrift/config.py` and pass HTTP BasicAuth in `SolrSearch` and `indexer.py` (never embed passwords in logged URLs).
  3. Provision separate least-privilege Neon PostgreSQL roles: read-only (`SELECT`) for the FastAPI web service, and read-write for the daily GitHub Actions pipeline.
- **Affected files**: `deploy/solr/Dockerfile`, `deploy/solr/security.json` (or init script), `skilldrift/config.py`, `skilldrift/search.py`, `indexer.py`, `.env.example`.
- **Dependencies**: M0-5.
- **Priority**: Critical | **Complexity**: M
- **Definition of Done**: Unauthenticated requests to Solr `/select`, `/update`, and `/admin` return `401 Unauthorized` (or Solr is unreachable from public internet); API DB user cannot `INSERT`/`DELETE`.
- **Verification**: `curl -i https://<solr-host>/solr/jobs_core/update` returns `401` (or connection refused on private network).

### M3-2: Security Headers, Rate Limiting & Production API Hardening
- **Why it matters**: Protects users from clickjacking/MIME/script injection and protects the API/DB from search scraping or DoS floods.
- **Current state**: Only 2 headers in `vercel.json` (`X-Content-Type-Options`, `Referrer-Policy`); no headers on FastAPI; no rate limiting; `/docs` exposed in prod; Docker containers run as `root`.
- **Exact implementation requirements**:
  1. Add `Content-Security-Policy` (restricting `default-src 'self'`, `script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, explicit `connect-src`), `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy` in both `vercel.json` and FastAPI response middleware.
  2. Move the inline `<script>window.SKILLDRIFT_DEMO = ...</script>` out of `index.html` into an external static JS file so CSP does **not** require `'unsafe-inline'`.
  3. Add rate limiting (e.g., `60 req/min` per IP on `/search`, `120 req/min` on `/skills/*` and `/stats`, via Vercel WAF rules and/or FastAPI middleware).
  4. Disable `/docs`, `/redoc`, and `/openapi.json` when `ENVIRONMENT == "production"`, tighten CORS `allow_headers` to `["Accept", "Content-Type"]`, and add non-root `USER` directives to `Dockerfile.api` and `Dockerfile.pipeline`.
  5. Gate or hide the `"Connect data source"` custom API dialog behind a dev/debug flag in production builds (and validate `https://` origin if enabled).
- **Affected files**: `vercel.json`, `skilldrift/api_app.py`, `index.html`, `app.js`, `Dockerfile.api`, `Dockerfile.pipeline`.
- **Dependencies**: M0-3, M0-4.
- **Priority**: Critical | **Complexity**: M
- **Definition of Done**: All responses include strict CSP (without `unsafe-inline` scripts), HSTS, and frame protection; `/docs` returns `404` when `ENVIRONMENT=production`; rapid burst on `/search` returns `429`.
- **Verification**: Automated header & `/docs` tests in `tests/test_security.py` + `curl -I` check against staging.

### M3-3: Dependency Pinning & Automated Vulnerability Scanning
- **Why it matters**: Loose dependency ranges (`fastapi>=0.115,<1`, `boto3>=1.34,<2`) already caused a `StarletteDeprecationWarning` and risk breaking builds or introducing CVEs.
- **Current state**: `requirements.txt` / `requirements-pipeline.txt` / `requirements-dev.txt` use wide ranges; no lockfile or vulnerability scanner in CI.
- **Exact implementation requirements**:
  1. Standardize on Python `3.11` (or `3.12` across Docker, CI, and `pyproject.toml`) and generate pinned lockfiles (`requirements.lock` / `uv.lock`).
  2. Add `pip-audit` and secret-scanning check (e.g., Gitleaks or GitHub Secret Scanning) to `.github/workflows/ci.yml`.
- **Affected files**: `pyproject.toml`, `requirements*.txt`, `.github/workflows/ci.yml`, `Dockerfile.api`, `Dockerfile.pipeline`.
- **Dependencies**: M0-5.
- **Priority**: High | **Complexity**: S
- **Definition of Done**: CI fails on known high/critical CVEs and uses reproducible locked package versions; zero deprecation warnings in pytest.
- **Verification**: Clean `ci.yml` run with `pip-audit` passing.

---

## Milestone 4: Frontend Architecture & UI/UX Refinement

*Turn the static prototype into a maintainable, responsive, trustworthy web application.*

### M4-1: Modularize Frontend JS & Self-Host Fonts
- **Why it matters**: A single 339-line `app.js` mixing API, state, sanitization, and DOM templates becomes fragile once charts, filters, and pagination are added; external Google Fonts leak visitor IPs and add LCP latency.
- **Current state**: Monolithic `app.js`, external Google Fonts `<link>` in `index.html`.
- **Exact implementation requirements**:
  1. Split `app.js` into native ES modules under `static/js/` (`api.js`, `state.js`, `sanitize.js`, `charts.js`, `ui.js`, `main.js`) — zero bundler/framework overhead required.
  2. Self-host `Inter` WOFF2 font subset in `static/fonts/` with `font-display: swap` and remove external `fonts.googleapis.com` requests (simplifying CSP and improving privacy/LCP).
  3. Add cache-busting query versions or content hashes for CSS/JS assets.
- **Affected files**: `index.html`, `styles.css`, `static/js/*`, `static/fonts/*`, `skilldrift/api_app.py`.
- **Dependencies**: M1-3, M3-2.
- **Priority**: High | **Complexity**: M
- **Definition of Done**: Zero external font requests in browser Network tab; JS cleanly separated by responsibility; all features work identically on Vercel and local `uvicorn`.
- **Verification**: Browser DevTools network check + Playwright smoke test.

### M4-2: Loading Skeletons, Search Pagination, Skill Comparison & Attribution Footer
- **Why it matters**: Eliminates `"--"` layout flash, lets users browse beyond the first 20 search matches, enables SkillDrift's signature "Rust vs Go" comparison, and satisfies RemoteOK attribution terms.
- **Current state**: No skeletons, no pagination, no skill comparison, and no footer/attribution/methodology notice.
- **Exact implementation requirements**:
  1. Add CSS skeleton placeholders for KPI cards, trend grid, and search results during network fetches, plus explicit error banners with `"Retry"` buttons (never silently masquerading transient API errors as "Demo mode" without telling the user).
  2. Add `"Load more"` / page controls to job search results using `offset` & `total` from M2-3, plus job `snapshot_date` and `source` badges on result cards.
  3. Add a lightweight 2-skill comparison selector inside the trend section (overlaying two `GET /skills/{name}` curves on one SVG chart).
  4. Add a clean site footer with: data source attributions & links (RemoteOK + M1-2 providers), methodology explanation (window length, threshold, real-only policy), and a concise Privacy Notice.
- **Affected files**: `index.html`, `styles.css`, `static/js/*`.
- **Dependencies**: M1-3, M2-3, M4-1.
- **Priority**: High | **Complexity**: M
- **Definition of Done**: Users see smooth skeletons while loading, can paginate through search results, can compare any two tracked skills side-by-side, and see proper data attribution + methodology in the footer.
- **Verification**: Playwright E2E tests for pagination, retry on mocked 503, 2-skill comparison, and footer links.

---

## Milestone 5: Performance, Accessibility (WCAG 2.1 AA) & SEO

*Make the site fast, inclusive, and discoverable.*

### M5-1: HTTP Caching & Response Compression
- **Why it matters**: Skill trends change once every 24 hours; caching at CDN/browser cuts Neon DB load by >95% and reduces TTFB to <100ms.
- **Current state**: Zero `Cache-Control` or `ETag` headers on API endpoints or static assets served by FastAPI.
- **Exact implementation requirements**:
  1. Add `Cache-Control: public, max-age=60, s-maxage=300, stale-while-revalidate=3600` and `ETag` (derived from latest `computed_at` / `latest_snapshot`) on `GET /skills/trending`, `GET /skills/{skill_name}`, and `GET /stats`; `Cache-Control: public, max-age=60, s-maxage=120` on `GET /search`; `Cache-Control: no-store` on `GET /health`.
  2. Add `GZipMiddleware` to FastAPI for responses `>= 500 bytes`.
- **Affected files**: `skilldrift/api_app.py`, `vercel.json`, `tests/test_api.py`.
- **Dependencies**: M2-2.
- **Priority**: Medium | **Complexity**: S
- **Definition of Done**: API responses include appropriate `Cache-Control` and `ETag` headers; conditional `If-None-Match` returns `304 Not Modified`.
- **Verification**: Automated header + `304` test in `tests/test_api.py`.

### M5-2: WCAG 2.1 AA Accessibility Hardening
- **Why it matters**: Ensures keyboard-only and screen-reader users can use every chart, card, dialog, and search control without barriers.
- **Current state**: Missing skip link, missing `:focus-visible` styles, non-semantic `<p>` trend card headings, missing `prefers-reduced-motion`, unverified contrast on muted text/placeholders, 40px icon button.
- **Exact implementation requirements**:
  1. Add a visible-on-focus skip-to-main-content link (`<a class="skip-link" href="#main-content">`).
  2. Add a high-contrast global `:focus-visible` outline (`2px solid var(--accent)`, `outline-offset: 2px`) across all buttons, links, inputs, and chips.
  3. Change trend card titles from `<p class="skill-name">` to `<h3>`; add `aria-labelledby` to all `<dialog>` elements; enlarge touch targets to `>= 44x44px`.
  4. Add `@media (prefers-reduced-motion: reduce)` disabling `scroll-behavior: smooth` and CSS animations/transitions.
  5. Verify and adjust `--muted` and placeholder colors to guarantee `>= 4.5:1` contrast ratio against card backgrounds; provide accessible `<title>`/`<desc>` + tabular fallback on all SVG charts.
- **Affected files**: `index.html`, `styles.css`, `static/js/*`.
- **Dependencies**: M4-2.
- **Priority**: High | **Complexity**: S
- **Definition of Done**: Zero critical or serious `axe-core` violations across desktop and mobile viewports; complete keyboard-only navigation verified.
- **Verification**: Automated `@axe-core/playwright` check in E2E suite + Lighthouse Accessibility score `>= 95`.

### M5-3: SEO, Social Previews & Crawlability
- **Why it matters**: Enables proper link cards when shared on LinkedIn/X/Slack and organic indexing by search engines.
- **Current state**: Only `<title>` and `<meta name="description">`; no favicon, OG/Twitter tags, `robots.txt`, or `sitemap.xml`.
- **Exact implementation requirements**:
  1. Add SVG + ICO favicon, Apple touch icon, Open Graph (`og:title`, `og:description`, `og:image`, `og:type`, `og:url`), Twitter Card tags, canonical link, and `WebApplication` JSON-LD schema in `index.html`.
  2. Add `robots.txt` and `sitemap.xml` at web root.
  3. Dynamically update `document.title` and meta description when viewing a specific skill (`?skill=python` → `"Python Job Demand Trend — SkillDrift"`).
- **Affected files**: `index.html`, `robots.txt`, `sitemap.xml`, `static/img/*`, `static/js/ui.js`.
- **Dependencies**: M4-1.
- **Priority**: Medium | **Complexity**: S
- **Definition of Done**: Favicon, OG/Twitter tags, `robots.txt`, and `sitemap.xml` return HTTP 200 with valid markup; Lighthouse SEO score `>= 95`.
- **Verification**: Lighthouse CI SEO audit + HTML metadata check.

---

## Milestone 6: Testing, Reliability & Quality Assurance

*Raise confidence from 3 unit tests (47% coverage) to an automated, multi-layered QA gate.*

### M6-1: Backend Unit, Integration & Pipeline Test Suite (≥80% Coverage)
- **Why it matters**: Core modules (`ingestion.py`, `skills.py`, `trends.py`, `storage.py`, `indexer.py`) currently have **0% test coverage**, allowing major bugs like the `golang` 30% false positive to ship unnoticed.
- **Current state**: 3 tests in `tests/` (47% total coverage).
- **Exact implementation requirements**:
  1. `tests/test_skills.py`: Positive/negative boundary cases for all 26+ skills (`go` vs `golang`, `java` vs `javascript`, `ts`, `react`, `node.js`, `llm`, `rag`).
  2. `tests/test_ingestion.py`: Mocked HTTP responses for all providers, HTML stripping, mojibake repair, `source_url` scheme rejection, retry behavior, idempotent DB upsert.
  3. `tests/test_search.py`: Solr happy path, field normalization, pagination (`offset`), Solr failure → DB fallback, truthful `ping()`, and double failure → `SearchUnavailable`.
  4. `tests/test_trends.py`: PySpark integration test on synthetic multi-day fixtures validating demand %, regression slope, status thresholds, rolling window cutoff, and `:simulated` exclusion.
  5. `tests/test_storage.py`: Mocked `boto3` S3 upload, bucket auto-create, key format, and prod credential guard.
  6. Expand `tests/test_api.py` and `tests/test_repository.py`: cover `/stats`, `/health` degraded/503, `/skills/{name}` 404/503, cache headers, rate limits, security headers, and `/docs` disabled in prod.
  7. Enforce `--cov-fail-under=80` in `.github/workflows/ci.yml`.
- **Affected files**: `tests/*`, `.github/workflows/ci.yml`, `pyproject.toml`.
- **Dependencies**: M1-1, M1-2, M2-1, M2-2, M2-3, M3-2.
- **Priority**: Critical | **Complexity**: L
- **Definition of Done**: `pytest --cov=skilldrift --cov-fail-under=80` passes cleanly in CI including a real local PySpark test.
- **Verification**: GitHub Actions `CI` workflow green with `>= 80%` coverage and 0 warnings.

### M6-2: Frontend E2E, Responsive, Security & Accessibility Automated Suite
- **Why it matters**: Verifies the real browser experience end-to-end across desktop and mobile viewports before every release.
- **Current state**: Zero frontend or E2E tests exist.
- **Exact implementation requirements**:
  1. Add Playwright test suite (`tests/e2e/`) running against a local FastAPI test server with seeded SQLite data.
  2. Cover: initial dashboard load, KPI zero-state accuracy, direction filtering, opening Skill Detail chart modal (`GET /skills/{name}`), URL deep-link reload, search & pagination, retry on mocked 503, `javascript:` XSS neutralization, dialog `×` cancel behavior, mobile (`375x812`) & desktop (`1440x900`) zero horizontal overflow, and `axe-core` WCAG 2.1 AA scan.
  3. Wire E2E job into `.github/workflows/ci.yml`.
- **Affected files**: `tests/e2e/*`, `.github/workflows/ci.yml`.
- **Dependencies**: M4-2, M5-2.
- **Priority**: High | **Complexity**: M
- **Definition of Done**: Playwright E2E + `axe-core` suite passes in CI across desktop and mobile viewports with zero failures.
- **Verification**: `playwright test` green in CI.

---

## Milestone 7: Deployment, Monitoring & Production Infrastructure

*Make daily operations observable, resilient, and self-alerting.*

### M7-1: Structured Observability, Request IDs & Error Tracking
- **Why it matters**: Plain text logs with no error tracking or request correlation make diagnosing production 503s or slow queries guesswork.
- **Current state**: `skilldrift/logging.py` uses basic text format; no Sentry or structured request logging.
- **Exact implementation requirements**:
  1. Emit JSON logs in `ENVIRONMENT=production` with `timestamp`, `level`, `logger`, `request_id`, `method`, `path`, `status_code`, `duration_ms`, and `search_engine`.
  2. Add FastAPI middleware attaching `X-Request-ID` to every request/response.
  3. Integrate optional Sentry SDK (`SENTRY_DSN` env var) for both FastAPI and CLI pipeline scripts (no-op if unset).
- **Affected files**: `skilldrift/logging.py`, `skilldrift/api_app.py`, `skilldrift/config.py`, `ingest.py`, `indexer.py`, `trend_engine.py`.
- **Dependencies**: M0-1, M3-2.
- **Priority**: High | **Complexity**: S
- **Definition of Done**: Production logs are valid single-line JSON with `request_id` and latency; unhandled errors report to Sentry when `SENTRY_DSN` is set.
- **Verification**: Log output assertion in pytest + test exception verified in staging Sentry.

### M7-2: Harden Daily Pipeline Workflow, Failure Alerting & Data Retention
- **Why it matters**: Today's `pipeline.yml` can overlap runs, silently skips S3, never runs DB migrations, and alerts nobody when ingestion or Spark fails.
- **Current state**: `.github/workflows/pipeline.yml` runs on `20 2 * * *` without concurrency locks, migrations, or alerting.
- **Exact implementation requirements**:
  1. Add `concurrency: { group: daily-pipeline, cancel-in-progress: false }` and `timeout-minutes: 25` to `.github/workflows/pipeline.yml`.
  2. Run `alembic upgrade head` before Stage 1, run `ingest.py`, `indexer.py`, and `trend_engine.py` (with S3 enabled when `S3_BUCKET` is set), and verify post-run `/health` and `/stats` freshness.
  3. Add a failure notification step (e.g., auto-open/comment on a GitHub Issue or send webhook/email alert) whenever the pipeline fails.
  4. Add an external uptime monitor (e.g., Better Stack / UptimeRobot / Checkly) polling `GET /health` every 5 minutes and checking `latest_snapshot` age `< 36 hours`.
  5. Implement a raw-data archival/retention job (archive `job_snapshots` older than 180 days to S3 Parquet, keeping `skill_daily_metrics` forever) and confirm Neon automated PITR/backup settings.
- **Affected files**: `.github/workflows/pipeline.yml`, `skilldrift/retention.py` (new), `README.md`.
- **Dependencies**: M2-1, M2-4, M3-1, M7-1.
- **Priority**: High | **Complexity**: M
- **Definition of Done**: Scheduled pipeline runs cleanly end-to-end against Neon + secured Solr + S3, alerts on injected failure, and uptime check monitors live `/health`.
- **Verification**: Successful `workflow_dispatch` run + verified failure alert test on a staging branch.

---

## Milestone 8: Final Production Readiness & Launch

*Accumulate genuine historical data, validate under realistic load, and execute launch sign-off.*

### M8-1: Real Multi-Day Data Accumulation & Simulated Data Purge
- **Why it matters**: Launching with `:simulated` rows in Neon violates `README.md`'s own rule ("Do not present simulated drift as a real market conclusion").
- **Current state**: Bundled `data/jobs.db` is 82.6% simulated (`476/576` rows); Neon DB cleanliness is unverified.
- **Exact implementation requirements**:
  1. Purge any `%:simulated` rows from production Neon `job_snapshots`.
  2. Run the automated daily pipeline for **at least 7 consecutive real days** (minimum 7 real daily snapshots) prior to public launch so every trend curve and drift metric reflects authentic hiring data.
- **Affected files**: Operational runbook / Neon DB.
- **Dependencies**: M1-2, M2-2, M7-2.
- **Priority**: Critical | **Complexity**: S (calendar wait: 7 days)
- **Definition of Done**: `GET /stats` in production reports `simulated_records == 0`, `snapshot_count >= 7`, and `latest_snapshot` within 24 hours.
- **Verification**: `curl https://<prod-domain>/stats` output recorded in launch sign-off.

### M8-2: Pre-Launch Load Smoke Test, Security Audit & Go-Live
- **Why it matters**: Confirms the full deployed stack holds up under real traffic, meets Core Web Vitals, and passes every checklist gate.
- **Current state**: Never load-tested or Lighthouse-audited against production.
- **Exact implementation requirements**:
  1. Run a 5-minute load smoke test (e.g., `k6` or `locust` at 20 concurrent users across `/`, `/skills/trending`, `/skills/python`, `/search?q=python`) verifying p95 latency `< 500ms`, 0% 5xx error rate, and stable Neon connection count.
  2. Run Lighthouse against production URL verifying Performance `>= 90`, Accessibility `>= 95`, Best Practices `>= 95`, SEO `>= 95`, LCP `< 2.5s`, CLS `< 0.1`.
  3. Complete every item in [`docs/PRODUCTION_CHECKLIST.md`](./PRODUCTION_CHECKLIST.md) and tag `v1.0.0-prod`.
- **Affected files**: `docs/PRODUCTION_CHECKLIST.md`.
- **Dependencies**: M6-1, M6-2, M7-2, M8-1.
- **Priority**: Critical | **Complexity**: S
- **Definition of Done**: Load test, Lighthouse thresholds, security header check, and all checklist items pass with zero P0/P1 open issues.
- **Verification**: Recorded test outputs & green production `/health` + `/stats`.

---

## Phase 6 — Comprehensive Testing Strategy & Acceptance Criteria

### Existing vs Required Test Matrix

| Validation Category | Currently Exists | Must Be Created | Target Gate / Tool |
|---|---|---|---|
| **1. Unit Testing** | `test_repository.py` (1 test), `test_simulation.py` (1 test) | `test_skills.py`, `test_ingestion.py`, `test_search.py`, `test_storage.py`, `test_config.py`, expanded `test_repository.py` | `pytest --cov=skilldrift --cov-fail-under=80` |
| **2. Integration Testing** | None | `test_trends.py` (real local PySpark + SQLite/Postgres), Alembic upgrade/downgrade test, `indexer.py` dedup test | `pytest tests/integration/` in CI |
| **3. API Contract Testing** | `test_api.py` (1 test, mocked repo/search) | Full endpoint matrix (`/`, `/health` ok/degraded/503, `/stats` schema, `/skills/trending`, `/skills/{name}`, `/search` pagination/422/503, `Cache-Control`/`ETag`, `429`) | FastAPI `TestClient` + OpenAPI schema validation |
| **4. End-to-End User Journeys** | None | Playwright suite: land → view stats → filter direction → inspect Skill Detail chart → deep-link reload → search & paginate → retry error → dialog cancel | Playwright (`tests/e2e/`) in CI |
| **5. Auth & Authz Testing** | None | Unauthenticated Solr `401` check, read-only Neon API role write-denial check, `/docs` disabled in `ENVIRONMENT=production` | `tests/test_security.py` + staging smoke script |
| **6. Security Testing** | None | `javascript:` URI XSS test in `source_url`, CSP/HSTS/X-Frame-Options header assertions, rate-limit `429` test, `pip-audit`, secret scan | `pytest`, Playwright, `pip-audit`, Gitleaks |
| **7. Responsive Testing** | None | Playwright viewport matrix (`320px`, `375px`, `768px`, `1024px`, `1440px`) checking zero horizontal overflow (`scrollWidth <= innerWidth`) and `>= 44px` tap targets | Playwright mobile/desktop projects |
| **8. Accessibility Testing** | None | Automated WCAG 2.1 AA scan (`@axe-core/playwright`), keyboard-only tab/Escape/Enter flow, reduced-motion check | 0 critical/serious `axe` violations; Lighthouse A11y `>= 95` |
| **9. Performance Testing** | None | `k6` 20-VU smoke test (p95 `< 500ms`, 0% 5xx), Lighthouse CWV (LCP `< 2.5s`, CLS `< 0.1`, INP `< 200ms`), `EXPLAIN ANALYZE` index verification | `k6`, Lighthouse CI, PostgreSQL `EXPLAIN` |
| **10. Database Integrity Testing** | None | Composite PK uniqueness, idempotent re-ingestion, mojibake-free UTF-8 persistence, real vs `:simulated` isolation, migration rollback | `pytest` against SQLite + Neon staging branch |
| **11. Production Deploy Verification** | None | Automated post-deploy smoke script checking `/`, `/health` (`status=ok`), `/stats` (`simulated_records=0`, `latest_snapshot <= 36h`), `/skills/python`, `/search?q=python`, security headers | Post-deploy GitHub Action / smoke script |

### Measurable Acceptance Criteria by Core Product Capability

| Product Capability | Measurable Acceptance Criteria |
|---|---|
| **Data Ingestion & Signal Accuracy** | Daily run ingests `>= 500` unique tech jobs across `>= 3` sources with `0` mojibake strings; `golang` false-positive rate on non-tech postings is `0%`; `simulated_records == 0` in production. |
| **Trend Analytics & Provenance** | Every tracked skill exposes `current_pct`, `drift`, `slope_per_day`, `snapshots`, `sample_size`, `computed_at`, and `contains_simulated`; rolling 30-day window excludes `:simulated` rows by default. |
| **Skill Detail & Visualization** | Clicking any skill opens an accessible SVG trend chart powered by `GET /skills/{skill_name}`, updates URL (`?skill=<name>`), and restores cleanly on reload. |
| **Full-Text Job Search** | Returns deduplicated jobs (`0` duplicate IDs across dates), supports `offset` pagination, reports `engine` (`solr` or `database_fallback`), neutralizes non-HTTP(S) `source_url`s, and completes in `< 500ms` p95. |
| **Reliability & Observability** | `/health` accurately reflects DB and Solr state (returning `503` on DB down, `degraded` on Solr down); zero DB connection leaks under 100+ concurrent requests; daily pipeline alerts within 5 minutes of failure. |
| **Security & Compliance** | Solr inaccessible without auth; strict CSP/HSTS headers present; `/docs` disabled in prod; rate limiting active; RemoteOK + all data sources visibly attributed in footer. |
