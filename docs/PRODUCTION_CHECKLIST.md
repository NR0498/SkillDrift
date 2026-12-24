# SkillDrift — Production Launch Checklist

> **Usage**: Verified items (`[x]`) have been implemented and confirmed by automated tests or static/runtime audits. Unchecked items (`[ ]`) are live-environment operational steps that require your production Neon, Railway, Vercel, and GitHub secrets during final rollout. Each item maps to [`docs/DEVELOPMENT_ROADMAP.md`](./DEVELOPMENT_ROADMAP.md).

---

## 1. Frontend & UI/UX
- [x] **No Demo Mode by default in production** — `vercel.json` rewrites `/health`, `/stats`, `/skills/:path*`, and `/search` to `/api/index` (`M0-3`).
- [x] **Skill Detail & Time-Series Chart working** — Clicking `"View trend chart"` calls `GET /skills/{skill_name}` and displays an accessible SVG trend chart + daily data table (`M1-3`, Playwright verified).
- [x] **All tracked skills browsable & filterable** — Direction tabs (`All`, `Rising`, `Declining`, `Stable`), sorting, 2-skill comparison (`?compare=`), and full skill list (`limit=100`) work cleanly (`M1-3`, `M4-2`, Playwright verified).
- [x] **URL deep-linking** — `?q=`, `?direction=`, `?sort=`, `?skill=`, and `?compare=` sync with the URL bar and restore state cleanly on refresh (`M1-3`, Playwright verified).
- [x] **Verified frontend bugs resolved**:
  - [x] Settings dialog `×` button closes without saving (`M0-4`, Playwright verified).
  - [x] Zero counts (`0` rising/declining/records) render as `"0"`, not `"--"` (`M0-4`, Node verified).
  - [x] `#health-pill` visibly styles `positive`, `warning`, and `error` tones (`M0-4`).
- [x] **Loading, Empty & Error States** — Skeleton placeholders (`aria-busy`) replace `"--"` flashes; offline/demo banner includes an actionable `"Retry live data"` button (`M4-2`).
- [x] **Search ergonomics** — Search results show `snapshot_date`, `source`, deduplicated jobs, and working pagination (`M2-3`, `M4-2`, Playwright verified).
- [x] **Self-hosted fonts & modular JS** — 6 `IBM Plex Sans` & `IBM Plex Mono` WOFF2 files served locally (0 external Google Fonts calls); JS modularized into 7 native ES modules under `static/js/` (`M4-1`, Playwright verified).
- [x] **Mobile responsiveness verified** — Zero horizontal overflow verified across Desktop (`1440×900`) and Mobile (`375×812`); interactive tap targets `>= 44px` (`M5-2`, `M6-2`, Playwright verified).
- [x] **Accessibility (WCAG 2.1 AA)** — Skip link, global `:focus-visible` ring, semantic `<h3>` headings, `aria-labelledby`, `prefers-reduced-motion`, AA/AAA dark surface contrast, `0` critical/serious `axe-core` violations, and `0` `impeccable` findings (`M5-2`, Playwright + `impeccable` verified).
- [x] **SEO & social cards** — `favicon.svg`, `og-card.svg`, Open Graph, Twitter Card, canonical URL, `WebApplication` JSON-LD, `site.webmanifest`, `robots.txt`, `sitemap.xml`, and dynamic `<title>` (`M5-3`, pytest + Playwright verified).

---

## 2. Backend & API
- [x] **Connection & HTTP session pooling fixed** — Singleton/lifespan-managed SQLAlchemy engines (`NullPool` on Vercel + Neon PgBouncer) and shared HTTP client disposed on shutdown (`M0-1`, pytest verified).
- [x] **Truthful `/health` endpoint** — Separately checks DB and Solr without masking Solr outages; returns HTTP `503` when DB is unavailable and `status="degraded"` on DB fallback (`M0-2`, pytest verified).
- [x] **Typed API contracts** — `GET /stats` validated via `DatasetStatsResponse`; `/skills/trending` and `/skills/{name}` include `computed_at`, `slope_per_day`, `sample_size`, `contains_simulated`, and `low_sample_warning` (`M2-2`, pytest verified).
- [x] **Search API complete** — Supports `offset` pagination, reports `engine` (`"solr"` vs `"database_fallback"`), and uses PostgreSQL FTS (`tsvector` + GIN) on fallback (`M2-3`, pytest verified).
- [x] **HTTP caching & compression enabled** — `Cache-Control`, weak `ETag` (`304 Not Modified`), `Cache-Control: no-store` on `/health`, immutable font caching, and `GZipMiddleware` (`M5-1`, pytest verified).

---

## 3. Data Pipeline & Database
- [x] **Skill extraction accuracy verified** — `golang` false positives reduced from `30/100 → 0/100` on real snapshot, `java`/`javascript`/`typescript` boundaries fixed, `is_tech_role()` added (`M1-1`, pytest + real DB verified).
- [x] **UTF-8 / mojibake cleaned** — Write-time text normalization (`repair_text` / `strip_html`) active in ingestion and migration (`M1-1`, pytest verified).
- [x] **Multi-source tech job ingestion implemented** — Pluggable `RemoteOK`, `Remotive`, and `Arbeitnow` providers with partial-failure isolation (`M1-2`, pytest verified).
- [x] **Alembic migrations created & tested** — Composite `PRIMARY KEY (id, snapshot_date)`, `snapshot_date` & `source` indexes, Postgres FTS GIN index, `skill_daily_metrics`, and `pipeline_runs` (`M2-1`, pytest verified).
- [x] **Scalable & statistically sound PySpark job** — Bounded 30-day rolling window, excludes `:simulated` by default, Arrow chunked loading, OLS `slope_per_day` + sample confidence (`M2-2`, PySpark pytest verified).
- [x] **Solr index deduplicated & pruned** — One document per unique job `id` (`first_seen_date`, `last_seen_date`) with retention pruning (`M2-3`, pytest verified).
- [x] **S3 run summaries & 180-day Parquet archival implemented** — Production workflow enables S3 uploads when `S3_BUCKET` is set and runs weekly retention archival (`M2-4`, `M7-2`, pytest verified).
- [ ] **Live Neon production rollout (`M8-1`)** — Run `alembic upgrade head`, apply `deploy/neon/roles.sql`, run `python scripts/purge_simulated.py --confirm` against Neon, and accumulate **7 consecutive days of real snapshots**.

---

## 4. Security & Compliance
- [x] **Apache Solr BasicAuth + RBAC container built** — `deploy/solr/entrypoint.sh` enforces `SOLR_REQUIRE_AUTH=true` with separate `admin` and read-only `query` roles (`M3-1`).
- [ ] **Live Railway Solr redeployed with auth secrets (`M3-1`)** — Redeploy `deploy/solr/` with `SOLR_ADMIN_PASSWORD` and `SOLR_QUERY_PASSWORD` (or Railway Private Networking) and verify unauthenticated `/update` returns `401`.
- [x] **Least-privilege DB role script prepared** — `deploy/neon/roles.sql` defines `skilldrift_api_ro` (read-only for FastAPI) and `skilldrift_pipeline_rw` (`M3-1`).
- [x] **XSS / URL scheme sanitization** — `source_url` strictly validated to `https://`/`http://` in ingestion, search, and frontend (`M0-4`, `M1-1`, pytest + Playwright verified).
- [x] **Security headers enforced** — Strict self-hosted `Content-Security-Policy` (no `'unsafe-inline'` scripts, `font-src 'self'`), HSTS, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy` (`M3-2`, pytest verified).
- [x] **Rate limiting active** — Per-IP sliding-window limits returning `429` + `Retry-After` (`M3-2`, pytest verified).
- [x] **Production API locked down** — `ENVIRONMENT=production` disables `/docs`, `/redoc`, `/openapi.json` and removes `"test"` AWS defaults (`M3-2`, `M2-4`, pytest verified).
- [x] **Containers hardened** — `Dockerfile.api` and `Dockerfile.pipeline` run as non-root `USER skilldrift` (`M3-2`).
- [x] **Dependency CVE scan clean** — `pip-audit -r requirements.txt` reports `No known vulnerabilities found` (`M3-3`).
- [ ] **Untrack legacy local SQLite DBs in Git (`M0-5`)** — Run `git rm --cached data/jobs.db data/trends.db` once before committing (`.gitignore` already ignores them).
- [x] **Legal attribution & privacy notice** — Visible footer attributing RemoteOK, Remotive, and Arbeitnow with methodology and privacy disclosures (`M4-2`).

---

## 5. Testing & Quality Assurance
- [x] **Linting passes cleanly** — `ruff check .` exits `0` (`M6-1`).
- [x] **Backend test suite passes with `>= 80%` coverage** — 37 pytest tests passing at `85.7%` coverage (`M6-1`).
- [x] **Frontend Playwright E2E + responsive + `axe-core` + CWV suite passes** — 14/14 passing across Desktop & Mobile (`LCP < 2500ms`, `CLS < 0.1`, `0` serious/critical `axe-core` issues) (`M6-2`, `M8-2`).
- [x] **Load smoke & launch audit tooling verified locally** — `scripts/load_smoke.py` and `scripts/launch_audit.py` verified (`M8-2`).
- [ ] **Live production verification (`M8-2`)** — Run `.github/workflows/launch-verify.yml` (or `scripts/launch_audit.py` + `scripts/load_smoke.py`) against the deployed production URL after 7 real snapshot days.

---

## 6. Infrastructure, CI/CD & Operations
- [x] **Single canonical deploy config** — Duplicate root Solr configs removed; `vercel.json` routing & caching headers configured (`M0-3`, `M0-5`).
- [x] **Structured JSON logging & request IDs** — `ENVIRONMENT=production` emits JSON logs with `request_id`, `method`, `path`, `status_code`, and `duration_ms` (`M7-1`, pytest verified).
- [x] **Error tracking & pipeline alerting wired** — Optional Sentry SDK hook (`SENTRY_DSN`), `concurrency` lock, `timeout-minutes: 25`, and automatic GitHub Issue creation on pipeline failure (`M7-1`, `M7-2`).
- [x] **Post-deploy & retention automation ready** — `scripts/smoke_check.py`, `archive_snapshots.py`, and `.github/workflows/launch-verify.yml` wired (`M7-2`, `M8-2`).
- [ ] **External uptime monitor configured (`M7-2`)** — Point Better Stack / UptimeRobot / Checkly at `https://<prod-domain>/health` (5-min interval).
- [ ] **Production launch sign-off tagged (`M8-2`)** — Tag `v1.0.0-prod` once all live checks pass.
