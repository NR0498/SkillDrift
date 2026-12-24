# SkillDrift — Production Readiness Gap Analysis

> **Purpose**: Evaluates SkillDrift against professional production website standards across all 17 engineering, product, security, and operational dimensions. Every finding is grounded in verified repository evidence and sized appropriately to SkillDrift's actual scale (a public market-intelligence dashboard + daily batch data pipeline) without unnecessary enterprise bloat.

---

## Summary Scorecard

| # | Dimension | Current Rating | Launch Priority | Biggest Blocker |
|---|---|---|---|---|
| 1 | Product Functionality & Completeness | **Weak** | **Critical** | `golang` 30% false-positive signal, N=100 single feed, unused `/skills/{name}` & no trend charts |
| 2 | Frontend Architecture & Maintainability | **Fair** | **High** | Monolithic `app.js`, unvalidated URLs, UI bugs (`×` saves dialog, `0 \|\| "--"`, unstyled pill) |
| 3 | Backend Architecture & Reliability | **Weak** | **Critical** | Per-request SQLAlchemy `Engine` + `requests.Session` leak; misleading `/health` |
| 4 | Database Design & Data Integrity | **Weak** | **High** | No PK on `job_snapshots`, zero secondary indexes, no Alembic migrations, 55/576 mojibake rows |
| 5 | Authentication & Authorization | **Weak** | **Critical** | Unauthenticated public Railway Solr write access; no operational auth boundary |
| 6 | UI/UX Quality & Visual Consistency | **Fair** | **High** | No data visualizations, no direction tabs, no loading skeletons, 14/26 skills hidden |
| 7 | Mobile Responsiveness | **Good** | **Medium** | Core grids collapse cleanly, but untested across devices & touch targets / chart layouts missing |
| 8 | Accessibility (WCAG 2.1 AA) | **Weak** | **High** | No skip link, missing `:focus-visible`, non-semantic `<p>` card headings, no reduced-motion |
| 9 | Application Security (OWASP) | **Weak** | **Critical** | `javascript:` URI XSS in `source_url`, open Solr, missing CSP/HSTS/rate limits |
| 10 | Performance & Core Web Vitals | **Fair** | **Medium** | Zero `Cache-Control`/`ETag` on daily-changing API; unindexed DB `ILIKE` scans; render-blocking Google Fonts |
| 11 | SEO & Discoverability | **Weak** | **Medium** | Single CSR page, no OG/Twitter tags, no favicon, no `robots.txt`/`sitemap.xml`, no shareable skill URLs |
| 12 | Error Handling & Observability | **Weak** | **High** | Plain-text logs, no request IDs, no Sentry/error tracking, silent pipeline failures |
| 13 | Testing & Quality Assurance | **Weak** | **Critical** | Only 3 tests (47% coverage); 0% on ingestion, regexes, Spark trends, storage, indexer, frontend |
| 14 | Scalability & Infrastructure | **Weak** | **High** | `pd.read_sql` loads entire DB into driver RAM; duplicate Solr docs; Neon pool exhaustion risk |
| 15 | Deployment & CI/CD | **Weak** | **Critical** | Broken Vercel routing (`vercel.json` lacks rewrites), `.vercelignore` breaks fallback, `--skip-s3` in prod workflow |
| 16 | Privacy, Data Protection & Compliance | **Weak** | **High** | Missing RemoteOK attribution & terms compliance; no Privacy Policy / methodology disclaimer |
| 17 | Documentation & Maintainability | **Fair** | **Medium** | `SkillDrift_instr.md` stale/contradictory; committed DBs & logs; duplicate Solr deploy configs |

---

## Detailed Dimension-by-Dimension Assessment

### 1. Product Functionality & Feature Completeness — **Priority: Critical**
- **Existing Implementation**: Single-source ingestion (RemoteOK, ~100 jobs/day), 26-skill PySpark trend computation, top-12 trend cards, keyword search with 4 quick chips, KPI stat strip, and hardcoded demo fallback.
- **Missing Requirements**:
  - Accurate skill matching free of upstream RemoteOK tag noise (verified: `golang` reports 30.0% across 0 actual Go descriptions because RemoteOK auto-tags non-tech jobs `golang`, and `skilldrift/skills.py` matches English `"go"`).
  - Tech-job filtering or additional job feeds (e.g., Remotive, Arbeitnow, Muse, Adzuna/Greenhouse/Lever public boards) so sample size exceeds N=100 and eliminates 15/26 zero-count skills.
  - Interactive skill detail drawer/modal or route calling `GET /skills/{skill_name}` and rendering a historical trend chart/sparkline + table.
  - Direction filters (`All` / `Rising` / `Declining` / `Stable`), full access to all 26+ skills, and search pagination.
  - Rolling window drift (`7d` / `30d` / `90d`) + linear regression slope + sample-size / confidence indicator instead of raw first-vs-last subtraction.
  - Explicit visual banner & API metadata distinguishing real data from `:simulated` backfill.
- **Technical Risks**: Real users seeing `golang: 30%` on non-tech roles or clicking `"View details"` and getting a plain search will immediately distrust the platform.
- **Recommended Improvements**: Fix skill extraction rules & separate tag vs description matching, add 2–3 reliable public tech job sources, wire up `GET /skills/{skill_name}` with a lightweight SVG/Canvas trend chart, and exclude `:simulated` rows from production trend calculations by default.

### 2. Frontend Architecture & Maintainability — **Priority: High**
- **Existing Implementation**: Single-page vanilla HTML (`index.html`, 214 lines), CSS (`styles.css`, 650 lines), and JS (`app.js`, 339 lines) with zero build toolchain.
- **Missing Requirements**:
  - Clean modular JS structure (`api.js`, `state.js`, `render.js`, `charts.js`, `sanitize.js`) using native ES modules (no heavy framework required unless complexity grows).
  - Centralized URL state synchronization (`URLSearchParams` for `?q=`, `?direction=`, `?skill=`).
  - Fixes for verified frontend bugs: `×` close button submitting `settingsForm`, `rising || "--"` treating `0` as falsy, unstyled `#health-pill[data-tone]`, and `DEFAULT_DEMO_BASE` unused constant.
  - Removal of inline `window.SKILLDRIFT_DEMO` blob from `index.html` into an explicit opt-in demo module.
- **Technical Risks**: String-interpolated `innerHTML` with ad-hoc `esc()` invites DOM XSS regressions; lack of automated JS linting/testing allows UI bugs to ship silently.
- **Recommended Improvements**: Split `app.js` into focused native ES modules (`type="module"`), enforce strict URL protocol validation (`https:`/`http:` only), add Biome/ESLint + Playwright smoke tests, and eliminate dead `dashboard/index.html` and `public/`.

### 3. Backend Architecture & Reliability — **Priority: Critical**
- **Existing Implementation**: FastAPI app (`skilldrift/api_app.py`) with Pydantic response schemas, dependency injection (`Depends`), and `SQLAlchemyError` → `503` handling.
- **Missing Requirements**:
  - Singleton/lifespan-managed SQLAlchemy `Engine` instances and shared `requests.Session` / `httpx.Client` (currently created fresh per request in `get_repository()`, `dataset_stats()`, `get_search()`, and `SolrSearch`).
  - Truthful `GET /health` endpoint: separate `solr` vs `database_fallback` status, and return HTTP `503` (or dedicated `/ready`) when critical dependencies fail.
  - Typed Pydantic `response_model` for `GET /stats` (`DatasetStatsResponse`).
  - Explicit `search_engine` metadata (`"solr"` vs `"database_fallback"`) and pagination (`offset`, `limit`) on `GET /search`.
  - Clean separation of static asset serving vs API routes.
- **Technical Risks**: Connection pool exhaustion and socket/file-descriptor leaks under concurrent load on Neon PostgreSQL; monitoring probes cannot detect Solr or DB outages accurately.
- **Recommended Improvements**: Cache engines at application lifespan (`app.state` or `@lru_cache`), close HTTP sessions cleanly on shutdown, fix `SolrSearch.ping()`, add `DatasetStatsResponse`, and expose `computed_at` & provenance fields on trend responses.

### 4. Database Design & Data Integrity — **Priority: High**
- **Existing Implementation**: Two SQLAlchemy Core tables (`job_snapshots`, `skill_trends`) supporting SQLite locally and Neon PostgreSQL in production via `Table.create(checkfirst=True)`.
- **Missing Requirements**:
  - Alembic schema migrations (replacing `Table.create(checkfirst=True)` in production).
  - Explicit composite `PRIMARY KEY (id, snapshot_date)` on `job_snapshots`.
  - Secondary indexes: `idx_job_snapshots_date (snapshot_date DESC)`, `idx_job_snapshots_source (source)`, and PostgreSQL `tsvector` GIN index (or `pg_trgm`) for fast search fallback.
  - Normalized `skill_daily_metrics` table (or JSONB) + `pipeline_runs` audit table.
  - Write-time UTF-8/mojibake normalization in `skilldrift/ingestion.py` (currently 55/576 rows in `data/jobs.db` are corrupted).
  - Removal of module-level execution in `migrate_to_neon.py`.
- **Technical Risks**: Schema changes cannot be deployed safely to Neon; DB search fallback scans every row linearly; growing snapshot history degrades `/stats` and `/search` latency.
- **Recommended Improvements**: Introduce Alembic, add composite PK + indexes + `pipeline_runs` table, repair text encoding at ingestion time, and run a one-time cleanup migration on existing Neon rows.

### 5. Authentication & Authorization — **Priority: Critical**
- **Existing Implementation**: Completely open public read API + completely open public Railway Solr (`Dockerfile.solr` has no auth). No user accounts exist.
- **Missing Requirements**:
  - **Immediate (V1)**: Lock down Apache Solr with Basic Auth (`security.json`) or move Solr to private networking (Railway Private Network) so external callers cannot write/delete/administer the index; remove public exposure of `/solr/#/jobs_core` admin UI.
  - Gate any future operational endpoints (e.g., manual pipeline trigger, cache invalidation, admin diagnostics) behind server-side Bearer token / API key auth.
  - *(Optional V2)*: User accounts (e.g., Clerk/OAuth) only if personalized watchlists, saved searches, or email drift alerts are introduced later.
- **Technical Risks**: Publicly accessible Solr allows arbitrary index deletion (`<delete><query>*:*</query></delete>`) or injection of malicious job documents containing phishing/XSS payloads.
- **Recommended Improvements**: Immediately restrict Railway Solr (private network or Solr BasicAuth + read-only query user), disable public admin endpoints, and enforce least-privilege Neon DB roles (read-only role for API, read-write role for pipeline).

### 6. UI/UX Quality & Visual Consistency — **Priority: High**
- **Existing Implementation**: Polished dark glassmorphic theme (`styles.css`), Inter typography, clean KPI grid, trend cards, and plain-language microcopy.
- **Missing Requirements**:
  - Historical trend charts (inline sparklines on cards + full interactive line chart in a skill detail drawer/modal).
  - Direction filter pills (`All`, `Rising`, `Declining`, `Stable`), sort selector (`Biggest drift`, `Highest demand`, `A–Z`), and full 26+ skill view.
  - Skeleton loading states for KPI cards, trend grid, and search results (instead of `"--"` flashes).
  - Visual distinction for `#health-pill[data-tone="positive|warning|error"]` and a prominent non-dismissible banner whenever demo or simulated data is displayed.
  - Consistent error states with `"Retry"` actions and search result snapshot dates.
- **Technical Risks**: Users cannot distinguish real market data from demo/simulated data, cannot inspect trends visually, and hit dead-end interactions (`View details` → search, `×` → saves).
- **Recommended Improvements**: Build a clean Skill Detail modal/drawer with SVG trend chart, add filter/sort controls, style status pills, fix dialog cancel semantics, and add explicit data-provenance badges.

### 7. Mobile Responsiveness — **Priority: Medium**
- **Existing Implementation**: Media queries at `980px` and `720px` stack hero, stat grid, trend grid, search row, and result cards cleanly.
- **Missing Requirements**:
  - Responsive verification across `320px`, `375px`, `768px`, `1024px`, `1440px` viewports (none tested).
  - Adequate touch target sizing (`>= 44x44px`) on `.suggestion`, `.link-button`, and `.icon-button` (`40px` currently).
  - Responsive behavior for the planned Skill Detail chart modal and filter bar on narrow screens.
- **Technical Risks**: Long skill names, large drift numbers, or wide URLs in `settings-dialog` may cause horizontal overflow on `320px–360px` screens.
- **Recommended Improvements**: Add `overflow-wrap: anywhere` on result cards, raise interactive tap targets to `>= 44px`, and validate with Playwright mobile device viewports.

### 8. Accessibility (WCAG 2.1 AA) — **Priority: High**
- **Existing Implementation**: `lang="en"`, `aria-live="polite"` on `#health-pill` and `#trend-grid`, `role="search"`, native `<dialog>`, `<label for="...">` associations.
- **Missing Requirements**:
  - Skip-to-main-content link at top of `<body>`.
  - Visible `:focus-visible` keyboard focus rings on **all** interactive elements (buttons, links, chips, inputs — currently `outline: none` on inputs and no focus styles on buttons/links).
  - Semantic heading hierarchy: trend cards use `<p class="skill-name">` instead of `<h3>`, and `settings-dialog` lacks `aria-labelledby`.
  - `prefers-reduced-motion: reduce` media query to disable smooth scroll and hover transforms.
  - Contrast verification for `--muted` (`#9bb0cc`) and input placeholders (`rgba(155, 176, 204, 0.7)`) against translucent dark surfaces.
  - Accessible labels/data tables paired with any new trend charts for screen readers.
- **Technical Risks**: Keyboard-only and screen-reader users cannot navigate trend cards, buttons, or dialogs reliably; fails WCAG 2.1 AA compliance.
- **Recommended Improvements**: Add skip link, global `:focus-visible` ring, semantic `<h3>` headings, `aria-labelledby` on dialogs, reduced-motion styles, and automated `axe-core` checks in CI.

### 9. Application Security (OWASP) — **Priority: Critical**
- **Existing Implementation**: SQLAlchemy parameterized queries (protects against SQLi), HTML escaping `esc()` in `app.js`, FastAPI query validation (`min_length=2`, `max_length=200`, `limit<=100`), `X-Content-Type-Options: nosniff`, `Referrer-Policy` in `vercel.json`.
- **Missing Requirements**:
  - **URL Scheme Validation (XSS)**: Sanitize `job.source_url` (both in backend ingestion/API and frontend renderer) to allow strictly `https://` and `http://` URLs; reject `javascript:`, `data:`, `vbscript:`.
  - **API Base Validation**: Restrict/validate `apiBase` in `settings-dialog` (or hide/disable custom API override in production builds to prevent SSRF-like user-tricking or untrusted API injection).
  - **Security Headers**: Add `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: DENY` (or CSP `frame-ancestors 'none'`), and `Permissions-Policy` in both `vercel.json` and FastAPI middleware.
  - **Rate Limiting**: Protect `/search`, `/stats`, and `/skills/*` against abusive scraping or expensive DB `ILIKE` DoS (e.g., `slowapi` or Vercel WAF rate limit rules).
  - **Production Hardening**: Disable `/docs`, `/redoc`, `/openapi.json` when `ENVIRONMENT=production`; restrict `allow_headers` in CORS; remove hardcoded `"test"` AWS defaults when `ENVIRONMENT=production`; run Docker containers as non-root users; add dependency vulnerability scanning (`pip-audit` / Dependabot).
  - **Solr Query Hardening**: Escape or restrict Solr `edismax` special operators if needed and lock down Solr network/auth.
- **Technical Risks**: Stored XSS via compromised RemoteOK/Solr `source_url`; public Solr tampering; API DoS via unthrottled `ILIKE` search queries.
- **Recommended Improvements**: Remediate `source_url` XSS and Railway Solr auth immediately (Milestone 0/3), add full security header set + rate limiting, and pin dependencies with `pip-audit` in CI.

### 10. Performance & Core Web Vitals — **Priority: Medium**
- **Existing Implementation**: Tiny zero-framework frontend (~32 KB uncompressed total across HTML/CSS/JS), lazy `pyspark`/`pandas` imports in `trends.py`, parallel `Promise.all` fetch on page load.
- **Missing Requirements**:
  - **HTTP Caching**: Data changes only once per day, yet API responses send zero `Cache-Control` / `ETag` headers, hitting Neon PostgreSQL on every single page view! Adding `Cache-Control: public, s-maxage=300, stale-while-revalidate=3600` (or ETag based on `computed_at`) will cut DB load by >95%.
  - **Database Query Performance**: Add indexes for `snapshot_date` and PostgreSQL FTS (`tsvector` + GIN) so fallback search and `/stats` run in milliseconds instead of sequential scans.
  - **Frontend Asset Optimization**: Self-host or properly preload `Inter` font with `font-display: swap` (already in Google Fonts query, but external DNS+TLS adds LCP latency); add gzip/brotli compression middleware if FastAPI serves assets directly; cache-bust `/styles.css` and `/app.js` versions.
- **Technical Risks**: Cold-start + uncached Neon queries + connection leaks cause high TTFB and sporadic timeouts.
- **Recommended Improvements**: Add HTTP caching headers, singleton pooled DB engines, DB indexes, and measure Lighthouse/Core Web Vitals (LCP < 2.5s, CLS < 0.1, INP < 200ms).

### 11. SEO & Discoverability — **Priority: Medium**
- **Existing Implementation**: Basic `<title>SkillDrift</title>` and `<meta name="description">`.
- **Missing Requirements**:
  - Favicon (`favicon.ico` / SVG icon) and web manifest.
  - Open Graph (`og:title`, `og:description`, `og:image`, `og:url`) and Twitter Card metadata.
  - Canonical URL tag, `robots.txt`, and `sitemap.xml`.
  - Meaningful initial content or SSR/prerendered landing metadata so crawlers index real trends rather than `"Loading the latest trend run..."` / `"--"`.
  - Shareable URLs for individual skills (e.g., `/?skill=python` or `/skills/python` with dynamic `<title>`).
- **Technical Risks**: Poor link previews on LinkedIn/X/Slack and near-zero organic search visibility for skill demand queries.
- **Recommended Improvements**: Add complete meta/OG/favicon/robots/sitemap assets, update `document.title` on skill selection, and consider prerendering or server-injecting initial trend summary metadata.

### 12. Error Handling & Observability — **Priority: High**
- **Existing Implementation**: Basic `logging.basicConfig` text logs, FastAPI `logger.exception` returning `503` on DB/search errors, and `console.warn` in `app.js`.
- **Missing Requirements**:
  - Structured JSON logging with request ID (`X-Request-ID`), path, status code, duration_ms, and search engine used (`solr` vs `db_fallback`).
  - Error tracking (e.g., Sentry free tier) for FastAPI exceptions and pipeline failures.
  - Pipeline observability: persist each run in `pipeline_runs` (status, duration, jobs_fetched, jobs_inserted, skills_computed, error_message) and trigger alerts (GitHub issue / email / webhook) on pipeline failure or stale data (`latest_snapshot > 36h` old).
  - Frontend error reporting / actionable retry UI instead of silently dropping users into `"Demo mode"` on transient 503s.
- **Technical Risks**: Daily pipeline or Solr can fail silently for weeks without anyone noticing while users view stale trends or fake demo data.
- **Recommended Improvements**: Add JSON logging middleware + request IDs, Sentry integration, `pipeline_runs` logging, and automated staleness/failure alerting.

### 13. Testing & Quality Assurance — **Priority: Critical**
- **Existing Implementation**: 3 pytest functions (`test_api.py`, `test_repository.py`, `test_simulation.py`) achieving 47% coverage; `ruff` passes.
- **Missing Requirements**:
  - Unit tests for `skills.py` (positive & negative boundary cases: `go` vs `golang`, `java` vs `javascript`, `ts`, `react`), `ingestion.py` (HTML stripping, mojibake repair, retry/error handling, idempotent upsert), `search.py` (Solr response normalization, DB fallback, ping semantics), `storage.py` (S3 mock), `trends.py` (PySpark drift/status logic), `indexer.py`, and `repository.dataset_stats()`.
  - API tests for `/stats`, `/`, `/styles.css`, `/app.js`, 503 error paths, invalid query bounds, and response header assertions.
  - Frontend E2E tests (Playwright) covering load, skill detail view, search, XSS defense, dialog cancel/save, and responsive breakpoints.
  - CI coverage threshold gate (e.g., `--cov-fail-under=80`).
- **Technical Risks**: Regressions in core skill matching, ingestion, search, and UI already exist and go undetected by CI.
- **Recommended Improvements**: Expand pytest suite to ≥80% backend coverage, add a fast PySpark integration test in CI, and add Playwright E2E smoke tests.

### 14. Scalability & Infrastructure — **Priority: High**
- **Existing Implementation**: PySpark `local[2]` reading entire `job_snapshots` table into Pandas driver memory (`pd.read_sql`), uncached SQLAlchemy engines per request, Solr indexing every historical snapshot copy, LocalStack for dev S3.
- **Missing Requirements**:
  - Fix PySpark data loading: query only the required rolling lookback window (e.g., last 90–365 days) via JDBC or chunked Parquet export rather than unbounded `pd.read_sql("SELECT * ...")`.
  - Deduplicate Solr documents by job `id` (index latest state per unique job, plus prune expired postings) — or evaluate replacing Solr with PostgreSQL Full-Text Search (`tsvector` + `pg_trgm`) if Railway Solr cost/ops outweigh its benefits at `< 500k` jobs.
  - Database retention / archiving policy (archive raw descriptions older than 180–365 days to S3 Parquet while preserving daily skill aggregates indefinitely).
  - Proper connection pooling tuned for Neon Serverless (`pool_size`, `max_overflow`, or `NullPool` on Vercel serverless functions!).
- **Technical Risks**: Unbounded table growth causes PySpark OOM, Neon storage exhaustion, and sluggish unindexed queries; Vercel serverless with persistent SQLAlchemy pools can still leak if misconfigured across frozen lambdas.
- **Recommended Improvements**: Use `NullPool` on serverless (or bounded singleton pool on a long-lived FastAPI container) + Neon's built-in PgBouncer pooler, bound Spark lookback window, deduplicate search index, and define a 180-day raw-data retention policy.

### 15. Deployment & CI/CD — **Priority: Critical**
- **Existing Implementation**: `vercel.json`, `api/index.py`, `Dockerfile.api`, `Dockerfile.pipeline`, `Dockerfile.solr`, `deploy/solr/*`, `railway.json`, `.github/workflows/ci.yml`, `.github/workflows/pipeline.yml`.
- **Missing Requirements**:
  - **Resolve Vercel vs API hosting ambiguity**: Either add explicit `rewrites` in `vercel.json` routing `/api/*` (or `/health`, `/stats`, `/skills/*`, `/search`) to `api/index.py` with Neon `DATABASE_URL`, OR deploy FastAPI as a dedicated container (e.g., Railway) and configure `SKILLDRIFT_API_BASE` at build/deploy time so visitors never land in Demo Mode.
  - Remove dead `bundled_read_only` SQLite fallback on Vercel (`.vercelignore` already strips `data/`).
  - Consolidate duplicate `Dockerfile.solr` + `railway.json` (root vs `deploy/solr/`).
  - Enable real S3 artifact uploads in `.github/workflows/pipeline.yml` (remove `--skip-s3` or gate explicitly via env) and add `concurrency:` lock + failure notification step.
  - Remove committed `data/jobs.db`, `data/trends.db`, `spark.err.txt`, `spark.out.txt` from Git tracking.
  - Align Python version across `pyproject.toml` (`>=3.11,<3.13`), Dockerfiles (`3.11`), CI (`3.11`), and local envs (`.venv` 3.12, `.venv-python314`).
  - Pin exact dependency versions (lockfile / `requirements.lock` / `uv.lock`) for reproducible builds.
- **Technical Risks**: Current production Vercel deploy serves fake demo data; scheduled GitHub Action skips S3 and can overlap on manual dispatch; unpinned dependencies can break builds unexpectedly (already evidenced by `StarletteDeprecationWarning`).
- **Recommended Improvements**: Pick and document one canonical production topology, fix `vercel.json` routing, clean up duplicate deploy files, add lockfiles, and harden GitHub Actions workflows.

### 16. Privacy, Data Protection & Compliance — **Priority: High**
- **Existing Implementation**: No user PII collected (anonymous read-only app), `localStorage` stores only `skilldrift.apiBase`, Google Fonts loaded from `fonts.googleapis.com` / `fonts.gstatic.com`.
- **Missing Requirements**:
  - **RemoteOK Terms & Attribution**: RemoteOK's public API explicitly includes a legal notice (entry `[0]` of the JSON feed) requiring attribution and backlinks to RemoteOK. Currently the footer/UI has **no attribution to RemoteOK** or any data source.
  - **Data Methodology & Disclaimer**: Clear footer/about section stating data sources, update cadence, sample size, and that trends reflect tracked postings (never presenting `:simulated` data as real market conclusions).
  - **Privacy & Font Compliance**: Minimal Privacy Notice disclosing `localStorage` usage and self-hosting `Inter` font (eliminating third-party Google Fonts IP transmission for GDPR cleanliness).
- **Technical Risks**: Violation of RemoteOK API terms (risk of IP block/takedown); user misunderstanding of small-sample or simulated data.
- **Recommended Improvements**: Add visible data-source attribution + methodology/privacy footer, self-host `Inter` font, and never mix `:simulated` data into public production views.

### 17. Documentation & Maintainability — **Priority: Medium**
- **Existing Implementation**: `README.md` (mostly accurate, minor uncommitted whitespace edit) and `SkillDrift_instr.md` (severely outdated).
- **Missing Requirements**:
  - Archive or remove stale `SkillDrift_instr.md` (contradicts current `solr:9.8`, `pyspark==3.5.5`, root `index.html`, and GitHub Actions schedule).
  - Document canonical local setup (without requiring manual `.tools/java17`), production deployment runbook, Neon migration commands, and incident troubleshooting (Solr down, stale snapshot, RemoteOK rate-limited).
  - Remove unused `DEMO_SLOPES` entries (`jquery`, `php`) or align with `SKILLS`.
- **Technical Risks**: New developers or AI agents following `SkillDrift_instr.md` or `run_pipeline.ps1` will follow broken steps or inject simulated rows into production.
- **Recommended Improvements**: Keep `README.md` as the concise onboarding entry point pointing to `docs/ARCHITECTURE.md` and `docs/DEVELOPMENT_ROADMAP.md`, remove/archive `SkillDrift_instr.md`, and guard `simulate_history.py` against running when `ENVIRONMENT=production`.

---

## Consolidated Launch Risk Matrix

| Risk | Likelihood | Impact | Severity | Mitigation Milestone |
|---|---|---|---|---|
| Unauthenticated Railway Solr wiped or poisoned | High | Critical | **P0** | M0 / M3 |
| Per-request DB engine leak exhausts Neon connections | High | Critical | **P0** | M0 |
| `golang` 30% false positive & N=100 feed destroy product credibility | Certain | Critical | **P0** | M1 |
| Vercel deployment silently serves fake demo data due to missing rewrites | Certain | High | **P0** | M0 |
| `javascript:` URI XSS via ingested `source_url` | Medium | Critical | **P0** | M0 / M3 |
| Daily pipeline or Solr fails silently with `/health` reporting `"ok"` | High | High | **P1** | M0 / M7 |
| Duplicate Solr search results across 7+ snapshots degrade search UX | Certain | High | **P1** | M2 |
| `run_pipeline.ps1` injects `:simulated` rows into Neon production DB | Medium | High | **P1** | M0 |
| RemoteOK blocks scraper / violates attribution ToS | Medium | High | **P1** | M1 / M4 |
| PySpark OOMs on full `pd.read_sql` as history grows | Medium | Medium | **P2** | M2 |
