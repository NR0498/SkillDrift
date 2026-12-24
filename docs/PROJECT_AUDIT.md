# SkillDrift — Complete Repository & Implementation Audit

> **Audit Scope & Methodology**: This audit is derived from direct inspection of every source file, configuration file, CI/CD workflow, Docker/deployment manifest, and both bundled SQLite databases (`data/jobs.db`, `data/trends.db`), plus live execution of `ruff` and `pytest --cov=skilldrift`. Verified facts from code, database contents, and command output are explicitly distinguished from product assumptions. No application code was altered during this audit.

---

## 1. Executive Summary

**SkillDrift** is a technology skill demand tracker that ingests daily job posting snapshots from the RemoteOK public API, computes per-skill demand share and directional drift (`rising`, `declining`, `stable`) using a PySpark batch job, indexes postings into Apache Solr for full-text search (with a SQL `ILIKE` fallback), optionally archives run summaries to S3, and serves a dependency-free static HTML/CSS/JS dashboard backed by FastAPI and SQLite/Neon PostgreSQL.

### Current Maturity Verdict: **Early Functional Prototype / Portfolio MVP — Not Production-Ready**

While the repository has a clean modular Python package layout (`skilldrift/`), passing linting (`ruff`), and a working local happy path, direct inspection uncovered **critical correctness, architectural, security, and product gaps** that prevent reliable production use:

1. **Corrupted Core Signal (Verified in `data/trends.db` & `data/jobs.db`)**: `golang` is reported as the #1 most in-demand skill at **30.0%** (`30/100` jobs on `2026-06-19`), yet **0/100** job descriptions actually mention `"golang"`. All 30 matches come from upstream RemoteOK auto-tagging non-tech roles (*Executive Assistant*, *Data Entry*, *Payroll Specialist*) with `golang`, compounded by a regex in `skilldrift/skills.py` matching the English verb `"go"`. Meanwhile, **15 of 26 tracked skills sit at `0.0%`** because RemoteOK returns only ~100 mixed tech/non-tech jobs per pull.
2. **Core Frontend Feature Missing / Miswired**: The API exposes `GET /skills/{skill_name}` returning the full time-series `trend` array, but `app.js` **never calls it**. Clicking `"View details"` on a trend card merely runs a job search; there are no trend charts, sparklines, direction filter controls, or ways to view all 26 skills (hardcoded `limit=12`).
3. **Critical Resource Leak in API**: `get_repository()` and `get_search()` create a brand-new SQLAlchemy `Engine` (and connection pool) and `requests.Session` on **every HTTP request** without caching or disposal — risking connection exhaustion on Neon PostgreSQL under moderate load.
4. **Broken Production Routing & Unauthenticated Infrastructure**: `vercel.json` contains no rewrites to `api/index.py`, `.vercelignore` strips `data/` (breaking the `VERCEL` bundled-SQLite fallback), Railway Solr (`Dockerfile.solr`) is exposed with **zero authentication**, and `SolrSearch.ping()` masks Solr outages by falling back to DB `SELECT 1` and reporting `"search": "ok"`.
5. **Minimal Test Coverage**: Only **3 tests** exist across the entire repo (**47% line coverage**; **0%** on ingestion, skill regexes, PySpark trends, S3 storage, Solr indexer, and frontend).

---

## 2. Product Understanding (Phase 2)

### 2.1 What Problem Does SkillDrift Solve?
*Derived from `README.md`, `SkillDrift_instr.md`, `index.html`, and `skilldrift/trends.py`.*

Standard job boards show a static snapshot of what jobs exist **today**, without historical context on momentum. SkillDrift tracks how often specific technology skills appear across dated snapshots of job postings, measuring **demand share (%)** and **directional drift** (whether a skill is gaining, losing, or holding steady in hiring demand) while letting users search the underlying postings.

### 2.2 Intended Users
*Explicitly stated in `index.html` ("What this dashboard tells you") and `README.md`.*

| Persona | Primary Goal |
|---|---|
| **Job Seekers** | Check whether a target skill is growing or shrinking in live postings and jump straight to relevant openings. |
| **Career Changers & Learners** | Prioritize study time toward stable or rising skills rather than declining technologies. |
| **Hiring Teams & Tech Leads** | Monitor shifts in job-market terminology and skill prevalence across postings. |
| **Engineering Portfolio Reviewers** *(verified assumption from `README.md` & `SkillDrift_instr.md`)* | Inspect an end-to-end data pipeline (API ingestion → PySpark → Solr → S3 → FastAPI → web dashboard). |

### 2.3 Core Value Proposition
- **Directional Market Signal**: Combines percentage-based share normalization (reducing day-to-day posting volume bias) with historical snapshots to show *direction*, not just raw counts.
- **Plain-Language Presentation**: Translates metrics into accessible summaries ("appearing more often", "appearing less often", "roughly unchanged") alongside instant keyword search to verify trends against real job postings.

### 2.4 Primary User Journeys & Current End-to-End Experience

#### Journey A: First Landing & Market Overview
1. User opens `/` (`index.html`).
2. `app.js` determines `apiBase` (`localStorage` → `window.SKILLDRIFT_API_BASE` → `http://localhost:8000` on localhost → `""` relative path on deployed domains).
3. `loadDashboard()` fires parallel `GET /health`, `GET /skills/trending?direction=all&limit=12`, and `GET /stats`.
4. **Actual result on localhost with API running**: Populates 6 stat cards and top 12 skill cards sorted by `abs(drift)`.
5. **Actual result on Vercel static deploy (current config)**: Relative fetches to `/health`, `/skills/trending`, `/stats` fail unless Vercel routes them to `api/index.py` (no rewrites exist in `vercel.json`), causing silent fallback to hardcoded `window.SKILLDRIFT_DEMO` (6 fake skills, 3 fake jobs) with a `"Demo mode"` pill.

#### Journey B: Inspecting a Skill's Trend Over Time
1. User spots a skill card (e.g., `Python`, `-1.13%`) and clicks **`View details`**.
2. **Intended experience** *(derived from `GET /skills/{skill_name}`, `SkillDetail` schema, and `SkillDrift_instr.md`)*: View the skill's full historical trend curve across snapshot dates, breakdown of real vs simulated snapshots, and related jobs.
3. **Actual implementation (`app.js:294-301`)**: Copies the skill name into the search input and submits `/search?q=<skill>`. The user **never sees the time-series curve** and `GET /skills/{skill_name}` is never called.

#### Journey C: Searching Job Postings
1. User enters a query (2–200 chars) or clicks one of 4 quick-suggestion chips (`Python`, `React`, `AWS`, `Machine learning`).
2. `performSearch()` calls `GET /search?q=...&limit=20`.
3. FastAPI queries Solr (`edismax` with field boosts `title^4 company^3 tags^2 description`). If Solr fails, `SolrSearch` falls back to SQL `ILIKE` on the latest DB snapshot.
4. User sees job title, company, tags, 180-char truncated snippet, and an `"Open source"` external link.
5. **Current friction**: If Solr is active and contains 7 daily snapshots, `indexer.py` indexed each `{id}_{snapshot_date}` as a distinct document — so **the same job appears up to 7 times in search results**. No pagination, no date badge on result cards, and no URL query parameter persistence.

#### Journey D: Custom API Connection
1. User clicks `"Connect data source"` to open `<dialog id="settings-dialog">`.
2. **Bug**: Clicking the `×` close icon submits the form and saves the current input instead of closing without saving (`index.html:160`, `app.js:305-309`).

### 2.5 Differentiation vs Existing Alternatives
*Product assumption grounded in repo design:* Unlike heavyweight paid platforms (Lightcast, Revelio Labs) or static job boards (LinkedIn, Indeed, RemoteOK), SkillDrift is lightweight, transparent in its methodology (percentage share over dated snapshots), and pairs trend signals directly with full-text search over the underlying postings.

### 2.6 Missing Product Capabilities Preventing Core Value Delivery
1. **Accurate, Clean Tech-Job Signal**: Currently relies on a single small feed (~100 mixed tech/non-tech RemoteOK jobs) with noisy upstream tags (`golang` = 30% false positive).
2. **Real Historical Data Window**: Production data currently depends on either 1 real snapshot + 6 simulated days (`data/jobs.db`) or unverified scheduled runs; drift compares only `first` vs `last` day rather than rolling 7d/30d/90d windows with regression slope and sample-size confidence.
3. **Skill Detail & Time-Series Visualization**: Users cannot actually *see* a skill's trend curve, compare two skills, filter by rising/declining/stable, or inspect all 26 tracked skills.
4. **Data Provenance Transparency**: Simulated vs real snapshots are mixed together inside `skill_trends` with no per-skill or banner warning when displayed drift is driven by synthetic backfill.
5. **Shareable URLs & Search Ergonomics**: No deep-linked URLs (`?q=python`, `#skill=python`), no search pagination or sorting, and no indication of whether search came from Solr or the DB fallback.

---

## 3. Repository Structure & Hygiene Audit (Phase 1)

### 3.1 Directory & File Map

| Path | Role | Audit Notes |
|---|---|---|
| `skilldrift/api_app.py` | FastAPI application & HTTP endpoints | Serves both JSON API and static files (`/`, `/styles.css`, `/app.js`). Per-request engine/session leak; dead `bundled_read_only` Vercel branch. |
| `skilldrift/config.py` | `pydantic-settings` configuration (`Settings`) | Loads `.env`, normalizes Postgres URL to `postgresql+psycopg://`, handles `VERCEL` SQLite path fallback (broken by `.vercelignore`). |
| `skilldrift/db.py` | SQLAlchemy Core schema (`job_snapshots`, `skill_trends`) & engine factory | No `PRIMARY KEY` on `job_snapshots`; zero secondary indexes; `create_db_engine()` not cached/singleton; no Alembic migrations. |
| `skilldrift/ingestion.py` | RemoteOK API client + upsert into `job_snapshots` | Retries 3x via `urllib3.Retry`; strips HTML tags; does **not** fix UTF-8 mojibake on write; 0% test coverage. |
| `skilldrift/skills.py` | 26 tracked skills & boundary regex patterns | `golang` regex matches English `"go"`; `java` missing trailing `(?![\w])`; `js`/`ts` match case-insensitively; 0% test coverage. |
| `skilldrift/trends.py` | PySpark trend aggregation + S3 summary upload | Loads entire DB table into driver RAM via `pd.read_sql`; mixes real & `:simulated` rows; `DELETE` + `ON CONFLICT DO UPDATE` redundant; 0% test coverage. |
| `skilldrift/simulation.py` | Deterministic historical backfill generator (`:simulated`) | Seeded per-job/date probability slopes (`DEMO_SLOPES`); note `jquery` & `php` in `DEMO_SLOPES` are **not** in `SKILLS`! |
| `skilldrift/repository.py` | Data-access layer for `/skills/*`, `/stats`, `/health` | `dataset_stats()` opens a second uncached engine (`get_jobs_engine()`); `get_skill()` drops `computed_at`. |
| `skilldrift/search.py` | `SolrSearch` client + SQL `ILIKE` fallback + mojibake repair | `ping()` masks Solr failure via DB `SELECT 1`; fallback uses full-table `ILIKE` scans; 20% test coverage. |
| `skilldrift/storage.py` | S3 / LocalStack JSON summary uploader (`boto3`) | Auto-creates bucket on `head_bucket` error; 0% test coverage; unused in `.github/workflows/pipeline.yml` due to `--skip-s3`. |
| `skilldrift/schemas.py` | Pydantic response models | Missing schema for `GET /stats` (returns untyped `dict`). |
| `skilldrift/logging.py` | Basic `logging.basicConfig` setup | Plain text format; no JSON logging, correlation IDs, or redaction. |
| `index.html`, `styles.css`, `app.js` | Root static SPA dashboard | Vanilla HTML/CSS/JS; `SKILLDRIFT_DEMO` inline in HTML; multiple UI/security bugs (see Section 4 & 5). |
| `dashboard/index.html` | Legacy meta-refresh redirect to `../index.html` | Redundant legacy entrypoint from initial scaffold (`SkillDrift_instr.md`). |
| `public/` | Empty directory | Dead leftover from commit `1e9bdfa` (deleted `public/index.html`). |
| `api.py`, `api/index.py`, `api/__init__.py` | ASGI re-exports of `skilldrift.api_app:app` | `api/index.py` is Vercel entrypoint, but `vercel.json` has no routes/rewrites to it. |
| `ingest.py`, `indexer.py`, `trend_engine.py`, `simulate_history.py`, `aws_uploader.py` | CLI pipeline scripts | `indexer.py` indexes all snapshots causing duplicates; `trend_engine.py` hardcodes `.tools/java17` lookup on Windows. |
| `migrate_to_neon.py` | One-off SQLite → Neon Postgres migration script | **Executes immediately at module import time** (no `if __name__ == "__main__":`); hardcoded relative paths; does not create tables first. |
| `run_pipeline.ps1`, `run_pipeline.sh` | Local full pipeline runners | **Unconditionally run `simulate_history.py --days 6`** — dangerous if `.env` points to Neon production! |
| `Dockerfile.api`, `Dockerfile.pipeline`, `Dockerfile.solr`, `deploy/solr/Dockerfile` | Container build definitions | `Dockerfile.solr` and `deploy/solr/Dockerfile` are exact duplicates; Solr runs unauthenticated; no non-root user in `Dockerfile.api`/`Dockerfile.pipeline`. |
| `railway.json`, `deploy/solr/railway.json` | Railway Solr deployment configs | Duplicated config in two locations. |
| `vercel.json`, `.vercelignore`, `.vercel/project.json` | Vercel config | Missing API rewrites; `.vercelignore` excludes `data/` contradicting `config.py`; only 2 security headers. |
| `.github/workflows/ci.yml`, `.github/workflows/pipeline.yml` | GitHub Actions CI & daily scheduled pipeline | CI tests Python 3.11; daily pipeline (`20 2 * * *`) runs `trend_engine.py --skip-s3` (ignoring configured AWS secrets) and has no failure notifications or concurrency lock. |
| `data/jobs.db`, `data/trends.db` | SQLite databases (**committed in Git**) | 2.06 MB + 20 KB binary DBs tracked in Git via `!data/jobs.db` / `!data/trends.db` in `.gitignore`; contains `476` simulated + `100` real rows from `2026-06-19`. |
| `spark.err.txt`, `spark.out.txt` | Local Spark run logs (**committed in Git**) | Build/runtime artifacts accidentally committed in `1e9bdfa`. |
| `README.md`, `SkillDrift_instr.md` | Project documentation | `SkillDrift_instr.md` is stale (references `solr:9.4`, `dashboard/index.html`, `pyspark==3.5.1`, "no scheduled ingestion yet", and claims `data/*.db` are gitignored). `README.md` has an uncommitted local edit stripping 6 leading blank lines. |
| `tests/test_api.py`, `tests/test_repository.py`, `tests/test_simulation.py` | Pytest suite | 3 test functions total; 47% coverage. |

### 3.2 Verified Test & Lint Execution Results

Executed read-only via `.venv\Scripts\python.exe` (Python `3.12.10`) and `.venv\Scripts\ruff.exe`:

```text
$ ruff check --no-cache .
All checks passed!

$ python -m pytest -p no:cacheprovider --cov=skilldrift --cov-report=term-missing -v
3 passed, 1 warning in 12.56s
```

| Module | Statements | Missed | Coverage |
|---|---:|---:|---:|
| `skilldrift/__init__.py` | 1 | 0 | 100% |
| `skilldrift/logging.py` | 3 | 0 | 100% |
| `skilldrift/schemas.py` | 32 | 0 | 100% |
| `skilldrift/db.py` | 35 | 4 | 89% |
| `skilldrift/simulation.py` | 56 | 7 | 88% |
| `skilldrift/api_app.py` | 79 | 18 | 77% |
| `skilldrift/config.py` | 54 | 14 | 74% |
| `skilldrift/repository.py` | 50 | 20 | 60% |
| `skilldrift/search.py` | 83 | 66 | 20% |
| `skilldrift/ingestion.py` | 58 | 58 | 0% |
| `skilldrift/skills.py` | 5 | 5 | 0% |
| `skilldrift/storage.py` | 33 | 33 | 0% |
| `skilldrift/trends.py` | 68 | 68 | 0% |
| **TOTAL** | **557** | **293** | **47%** |

*(Warning observed: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead` — verify installed Starlette/FastAPI version pinning.)*

### 3.3 Environment & Secret Hygiene Check
- `.env` and `.env.local` exist locally and are properly gitignored (`git ls-files` confirmed neither is tracked).
- `.env` currently has `DATABASE_URL` set (length 147, indicating a remote PostgreSQL/Neon URL) alongside LocalStack defaults (`AWS_ACCESS_KEY_ID` len 4, `AWS_SECRET_ACCESS_KEY` len 4).
- `.env.local` contains `VERCEL_OIDC_TOKEN` (from Vercel CLI).
- `.vercel/project.json` exists locally and is gitignored.

---

## 4. Implementation Status Audit — Feature Inventory (Phase 3)

Status legend:
- **COMPLETE**: Implemented and verified working as intended.
- **PARTIAL**: Implemented, but missing essential functionality or edge-case handling.
- **BROKEN**: Implemented, but behaves incorrectly or fails under intended usage.
- **MOCKED**: Relies on synthetic/placeholder data or simulated functionality.
- **MISSING**: Required production capability is not implemented.
- **UNVERIFIED**: Cannot be confirmed working without external service credentials / live deployment testing.

| # | Feature | Status | Primary Files / Symbols | Summary of Evidence & Problems |
|---|---|---|---|---|
| 1 | **RemoteOK Daily Ingestion** | **PARTIAL** | `skilldrift/ingestion.py` (`fetch_jobs`, `save_snapshot`), `ingest.py` | Works for RemoteOK (100 real jobs verified in `data/jobs.db`), idempotent upsert on `(id, snapshot_date)`. **Problems**: Single source (~100 mixed tech/non-tech jobs), 55/576 rows have UTF-8 mojibake, no rate-limit/legal-notice attribution handling, 0% test coverage. |
| 2 | **Multi-Source Job Ingestion** | **MISSING** | *(none)* | Only RemoteOK exists. A single ~100-job feed cannot support statistically reliable market trends (15/26 skills at `0.0%`). |
| 3 | **Historical Data Backfill Simulator** | **MOCKED** | `skilldrift/simulation.py` (`simulate_history`, `DEMO_SLOPES`), `simulate_history.py` | Deterministic seeded generator works (`test_simulation.py` passes). **Problems**: Backfills 476 of 576 rows in committed `data/jobs.db`; `DEMO_SLOPES` includes `jquery`/`php` which aren't in `SKILLS`; `run_pipeline.ps1`/`.sh` execute it unconditionally (risking Neon pollution). |
| 4 | **Skill Extraction & Taxonomy** | **BROKEN** | `skilldrift/skills.py` (`SKILLS`, `SKILL_PATTERNS`, `pattern_for`) | **Verified bug**: `golang` matches 30/100 jobs (0 actual Go descriptions) due to RemoteOK auto-tags + `(?i)(?<![\w])(?:go\|golang)(?![\w])` matching English `"go"`. `java` lacks trailing boundary `(?![\w])`. `ts`/`js` match case-insensitively. Static 26-skill list, 0% tests. |
| 5 | **PySpark Trend & Drift Engine** | **PARTIAL** | `skilldrift/trends.py` (`run_trend_engine`, `_write_results`), `trend_engine.py` | Produces `skill_trends` rows (26 verified in `data/trends.db`). **Problems**: Loads full table into driver RAM (`pd.read_sql`), mixes real + `:simulated` rows silently, first-vs-last drift ignores intermediate points and lacks rolling windows/confidence intervals, redundant `DELETE` before `ON CONFLICT DO UPDATE`, 0% tests. |
| 6 | **S3 Run Summary Artifacts** | **UNVERIFIED** | `skilldrift/storage.py` (`upload_run_summary`), `aws_uploader.py`, `.github/workflows/pipeline.yml` | LocalStack upload succeeded in historical `spark.err.txt`, **but production `.github/workflows/pipeline.yml` passes `--skip-s3`**, disabling S3 in production despite defining AWS secrets. 0% test coverage. |
| 7 | **Apache Solr Indexing** | **BROKEN** | `indexer.py` (`index_jobs`), `Dockerfile.solr`, `railway.json` | **Problems**: Indexes `{id}_{snapshot_date}` for all historical dates → **duplicate job hits across dates**; never deletes removed/expired docs; Railway Solr has **zero authentication**; `indexer.py` doesn't ensure tables exist; 0% tests. |
| 8 | **Full-Text Job Search API (`GET /search`)** | **PARTIAL** | `skilldrift/api_app.py` (`search_jobs`), `skilldrift/search.py` (`SolrSearch.search`, `_database_search`) | Query length validated (`2..200`), limit capped (`1..100`), mojibake repaired on output, DB fallback prevents hard crash. **Problems**: DB fallback uses unindexed `ILIKE '%term%'` full scans; response hides whether Solr or DB fallback served the query; per-request Engine/Session leak; no pagination (`offset`/`cursor`); 20% coverage. |
| 9 | **Trending Skills API (`GET /skills/trending`)** | **PARTIAL** | `skilldrift/api_app.py` (`trending_skills`), `skilldrift/repository.py` (`list_trending`) | Supports `direction=rising\|declining\|all` and `limit=1..100`. **Problems**: Does not expose `computed_at`, `contains_simulated`, or `sample_size`; per-request Engine leak; no HTTP cache headers. |
| 10 | **Skill Detail API (`GET /skills/{skill_name}`)** | **PARTIAL** | `skilldrift/api_app.py` (`skill_detail`), `skilldrift/repository.py` (`get_skill`) | Returns `SkillDetail` with `trend: [{date, pct}]` and 404 on unknown skill. **Problems**: Drops `computed_at`, never consumed by the frontend, no window selector (`7d`/`30d`/`90d`), per-request Engine leak. |
| 11 | **Dataset Stats API (`GET /stats`)** | **PARTIAL** | `skilldrift/api_app.py` (`dataset_stats`), `skilldrift/repository.py` (`dataset_stats`) | Returns counts of records, distinct jobs, real vs simulated rows, skill status counts. **Problems**: No Pydantic `response_model` (untyped `dict`), spawns a second uncached DB engine per request, 0% test coverage. |
| 12 | **Health Check API (`GET /health`)** | **BROKEN** | `skilldrift/api_app.py` (`health`), `skilldrift/search.py` (`SolrSearch.ping`) | **Verified bug**: `SolrSearch.ping()` falls back to DB `SELECT 1`, returning `"search": "ok"` even when Solr is down — defeating health monitoring and contradicting `README.md`. Always returns HTTP `200` even when `status == "degraded"` (should return `503` for readiness probes). |
| 13 | **Dashboard Overview & KPI Cards** | **PARTIAL** | `index.html`, `app.js` (`loadDashboard`, `renderStats`), `styles.css` | Clean dark visual hierarchy and responsive grid. **Problems**: `rising \|\| "--"` bug hides `0` counts as `"--"`; `#health-pill` `data-tone` has no CSS rules; falls back to hardcoded demo data on Vercel without clear separation; no loading skeletons. |
| 14 | **Trend Cards & Skill Drill-Down UI** | **BROKEN** | `index.html`, `app.js` (`renderTrends`, click handler) | **Verified bug**: Clicking `"View details"` only populates search instead of fetching `GET /skills/{skill_name}` or showing a trend chart. No direction filter (`All`/`Rising`/`Declining`/`Stable`), no sorting, hardcoded `limit=12` hides 14/26 skills. |
| 15 | **Job Search UI** | **PARTIAL** | `index.html`, `app.js` (`performSearch`, `renderSearchResults`) | Supports search bar + 4 suggestion chips + loading button state + empty state. **Problems**: **XSS risk** on unvalidated `job.source_url` (`javascript:` URI); no pagination, no snapshot date display, no URL sync (`?q=`), no clear-search button. |
| 16 | **API Connection Settings Dialog** | **BROKEN** | `index.html:153-173`, `app.js:264-322` | **Verified bug**: `×` close button has `type="submit"` inside `settingsForm`, so clicking `×` saves/overwrites `apiBase` instead of cancelling! `apiBase` accepts arbitrary non-HTTP(S) schemes or untrusted hosts without validation; `"Use local default"` actually sets `""` (which resolves to relative/demo on non-localhost). |
| 17 | **Database Schema & Migrations** | **PARTIAL** | `skilldrift/db.py`, `migrate_to_neon.py` | Works for initial SQLite/PostgreSQL table creation (`checkfirst=True`). **Problems**: No Alembic migrations, no PK on `job_snapshots`, no indexes on `snapshot_date`/`source`/FTS, `migrate_to_neon.py` runs at import time. |
| 18 | **Vercel Deployment & Routing** | **BROKEN** | `vercel.json`, `.vercelignore`, `api/index.py`, `skilldrift/config.py` | **Problems**: No rewrites routing `/health`, `/stats`, `/skills/*`, `/search` to `api/index.py`; `.vercelignore` excludes `data/` making the `VERCEL` bundled-SQLite fallback dead code; root `index.html` overrides FastAPI root route. |
| 19 | **CI & Scheduled Daily Pipeline** | **PARTIAL** | `.github/workflows/ci.yml`, `.github/workflows/pipeline.yml` | CI runs Ruff + pytest on push/PR. Daily pipeline runs cron `20 2 * * *`. **Problems**: `--skip-s3` disables S3; no coverage threshold gate; no concurrency guard on pipeline; no failure alerts; live pipeline run is **UNVERIFIED**. |
| 20 | **Authentication, Rate Limiting & Security Headers** | **MISSING** | `skilldrift/api_app.py`, `vercel.json`, `Dockerfile.solr` | No Solr auth, no API rate limiting, no CSP/HSTS/X-Frame-Options/Permissions-Policy headers, `/docs` exposed unconditionally, no URL scheme sanitization. |
| 21 | **Observability, Error Tracking & Alerting** | **MISSING** | `skilldrift/logging.py` | Only stdlib basic logging. No structured JSON logs, request IDs, latency metrics, Sentry/error tracking, or pipeline staleness alerts. |
| 22 | **SEO, Accessibility (WCAG) & Legal Attribution** | **MISSING** | `index.html`, `styles.css` | Missing favicon, OG/Twitter tags, `robots.txt`, `sitemap.xml`, skip-to-content link, `:focus-visible` outlines, `prefers-reduced-motion`, semantic `<h3>` in trend cards, and RemoteOK attribution/privacy notice. |

---

## 5. Existing Technical Debt Register

| Severity | Item | Location | Evidence / Impact |
|---|---|---|---|
| **Critical** | Per-request SQLAlchemy `Engine` + `requests.Session` creation | `skilldrift/api_app.py:57-62`, `db.py:69-79`, `repository.py:56`, `search.py:60,72,104` | Leaks connection pools and TCP sockets on every API request; will exhaust Neon Postgres connection limits. |
| **Critical** | `golang` 30% false-positive rate & noisy regexes | `skilldrift/skills.py:32-41`, `data/jobs.db`, `data/trends.db` | 30/100 non-tech RemoteOK jobs tagged `golang` + English `"go"` regex; `java` missing `(?![\w])`. Invalidates core product accuracy. |
| **Critical** | Unauthenticated public Railway Solr deployment | `Dockerfile.solr`, `railway.json`, `deploy/solr/*` | Anyone with the URL can wipe or poison the Solr index via `/update`. |
| **Critical** | URL scheme XSS vector in search results | `app.js:183` | `href="${esc(job.source_url)}"` permits `javascript:` URIs from untrusted third-party job feeds. |
| **High** | Broken Vercel routing & dead SQLite fallback | `vercel.json`, `.vercelignore`, `config.py:63-73`, `api_app.py:31-38` | Deployed Vercel site silently falls back to hardcoded demo data; bundled DB fallback never executes because `.vercelignore` excludes `data/`. |
| **High** | Miswired `"View details"` button & unused `/skills/{name}` endpoint | `app.js:294-301`, `api_app.py:121-133` | Core product value (historical trend inspection) is invisible to users. |
| **High** | Misleading `GET /health` search probe | `skilldrift/search.py:63-77`, `api_app.py:80-91` | Reports `"search": "ok"` when Solr is down; always returns HTTP 200 even when degraded. |
| **High** | Duplicate Solr documents across snapshot dates | `indexer.py:27` | Indexing `{id}_{snapshot_date}` returns the same job up to 7x in search results. |
| **High** | Full-table driver RAM load in PySpark + silent real/simulated mixing | `skilldrift/trends.py:98-101` | `pd.read_sql("SELECT ... FROM job_snapshots")` defeats Spark distribution and mixes `:simulated` rows into live metrics. |
| **Medium** | Frontend bugs: `×` button saves dialog, `0 \|\| "--"` hides zeros, unstyled health pill | `index.html:160`, `app.js:107-111,305-309`, `styles.css` | Broken UX controls and misleading zero-state stats. |
| **Medium** | Committed binary DBs & log files + duplicate Docker/Railway files | `data/*.db`, `spark.*.txt`, `Dockerfile.solr`, `deploy/solr/*`, `public/`, `dashboard/index.html` | Bloats git history (2+ MB per commit) and creates config drift between root and `deploy/solr/`. |
| **Medium** | Module-level execution in `migrate_to_neon.py` | `migrate_to_neon.py:7-97` | Importing the module runs a live Neon write immediately. |
| **Medium** | `run_pipeline.ps1`/`.sh` unconditionally run `simulate_history.py` | `run_pipeline.ps1:9`, `run_pipeline.sh:5` | Running the local convenience script with a Neon `.env` injects synthetic rows into production. |
| **Low** | Stale documentation (`SkillDrift_instr.md`) & unused `DEMO_SLOPES` entries (`jquery`, `php`) | `SkillDrift_instr.md`, `skilldrift/simulation.py:29-30` | Confuses contributors and drifts from actual stack (`solr:9.4` vs `9.8`, `pyspark 3.5.1` vs `3.5.5`). |
