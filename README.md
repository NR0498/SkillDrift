# SkillDrift

**See which technology skills are gaining or losing hiring demand — measured daily from real job postings, not months-old surveys.**

SkillDrift collects daily snapshots from five pre-connected public job boards, filters out non-technical noise, computes rolling demand trends with PySpark, and serves a fast, dependency-free web dashboard with location-aware job search.

[Features](#key-features) · [Website Walkthrough](#how-the-website-works) · [Architecture](#architecture--workflow) · [Quick Start](#prerequisites--installation) · [Usage](#usage) · [Testing](#testing--validation)

---

### Product Walkthrough Video

*Click the preview below to open the full 1280×720 HD walkthrough video ([`static/media/skilldrift-intro.webm`](static/media/skilldrift-intro.webm)) featured on the SkillDrift landing page — covering the five live job boards, 30-day PySpark skill drift, two-skill comparisons, and location-aware job search.*

[![SkillDrift product walkthrough video — click to open HD WebM](docs/assets/skilldrift-intro.gif)](static/media/skilldrift-intro.webm)

---

## Key Features

- **Five pre-connected job boards**: Ingests and deduplicates daily postings from RemoteOK, Remotive, Arbeitnow, Himalayas, and Jobicy with per-provider failure isolation and normalized location/remote metadata.
- **Tech-role filtering & accurate skill matching**: Excludes non-engineering postings from demand denominators and matches 26 tracked skills using word-boundary and context-aware patterns (ignoring noisy upstream auto-tags such as generic `"go"` tags).
- **PySpark rolling-window trend analytics**: Computes daily demand share (`%` of tech roles), window drift in percentage points (`pp`), ordinary-least-squares daily slope (`pp/day`), sample-size confidence warnings, and `rising` / `stable` / `declining` classifications (`±0.30 pp` threshold) across configurable windows (`7`, `14`, `30`, `90` days).
- **Location-aware job search with local-first ranking**: Queries deduplicated postings through Apache Solr 9.8 with automatic PostgreSQL (`tsvector` GIN) / SQLite full-text fallback, regional alias expansion, offline browser timezone/geolocation detection (zero third-party tracking requests), and a toggle for worldwide remote roles.
- **Accessible, zero-bundler web dashboard**: Built with semantic HTML5, CSS3, native ES modules (`static/js/`), self-hosted `Public Sans` fonts, interactive SVG charts, URL deep-linking, and verified WCAG 2.1 AA accessibility across desktop and mobile.
- **Production-ready operations**: Includes Alembic migrations, ETag/`304` and GZip caching, strict CSP/HSTS/rate-limiting headers, structured JSON logging with `X-Request-ID`, optional Sentry instrumentation, 180-day S3 Parquet snapshot archival, and GitHub Actions CI/CD workflows.

## Problem & Solution

**The problem:** Annual developer surveys lag real hiring markets by months. Raw job boards mix non-technical postings with engineering roles, repeat identical listings across days, and rely on inconsistent tags — making it hard to tell whether demand for a skill is actually rising or cooling.

**The solution:** Each day, SkillDrift stores immutable dated snapshots from five public job boards, filters to technical roles, and runs PySpark rolling-window analytics to measure every skill's real share of open engineering postings over time. On the website, job seekers, career changers, and hiring teams can inspect trend curves, compare two skills on one shared scale, and search live openings near their location with zero setup.

## How the Website Works

### 1. Landing Hero & Guided Product Walkthrough
Visitors open to a self-hosted 14-second animated walkthrough video alongside quick actions to jump straight to live trends or location-filtered search. Whenever synthetic local demo rows are present in a development database, a clear provenance banner displays the exact split between real and simulated records.

![SkillDrift landing overview with animated walkthrough video](docs/assets/00_landing_video_hero.png)

### 2. Pre-Connected Data Sources & Live System Status
Clicking the status pill or **Data sources** in the top navigation bar opens the live System Status drawer backed by `GET /health` and `GET /stats`. It surfaces database availability, Apache Solr status, active search engine mode (`solr` vs `Database fallback (FTS)`), tech-role coverage ratio, the last trend computation timestamp, and all active providers — with a one-click refresh button.

![Pre-connected data sources and system status drawer](docs/assets/02_system_status_drawer.png)

### 3. 26-Skill Trend Ledger, Filtering & Sorting
The core workspace ranks all 26 tracked technologies by hiring demand share (`%`), window drift (`pp`) with directional bar indicators, and daily OLS slope (`pp/day`). Users can filter by direction tabs (`All`, `Rising`, `Declining`, `Stable`), search by skill name, or sort by **Biggest change**, **Highest share**, **Fastest daily slope**, or **A–Z** — with every filter reflected in shareable URL parameters (`?direction=`, `?sort=`, `?q=`).

![26-skill trend ledger with direction tabs, sort controls, and location search sidebar](docs/assets/01_trend_ledger_dashboard.png)

### 4. Interactive Skill Detail Chart & Lookback Windows
Selecting **Open chart** on any row calls `GET /skills/{skill_name}?window_days=...` and opens an accessible modal displaying an SVG demand curve, switchable `7` / `14` / `30` / `90`-day lookback windows, sample-size confidence metadata, an expandable daily values table (`Snapshot date`, `Share`, `Mentions`, `Tech jobs`), and a direct **Search matching jobs** button.

![Python skill detail modal with SVG trend chart and daily values table](docs/assets/03_skill_detail_modal.png)

### 5. Side-by-Side Two-Skill Comparison
Clicking **Compare** on any skill row — or choosing quick presets (`Python and React`, `Docker and Kubernetes`, `AWS and SQL`) — plots two technologies together on a single vertical scale and shared date axis, paired with an expandable side-by-side daily comparison table and `?compare=` deep-linking.

![Side-by-side comparison chart of Python and React demand shares](docs/assets/04_skill_comparison.png)

### 6. Location-Aware Full-Text Job Search (Local-First Ranking)
The search panel queries `GET /search` across deduplicated job postings using Apache Solr 9.8 (`edismax` with field boosts on `title`, `company`, `tags`, and `description`) and transparently falls back to PostgreSQL `tsvector` FTS (or SQLite locally) with a 30-second circuit breaker if Solr is unavailable. Region detection runs completely offline in the browser using the IANA timezone (or optional GPS centroids), expands country/city aliases (e.g., `Germany` → Berlin, Munich, Bavaria, DACH), ranks local matches ahead of worldwide remote postings, and paginates results cleanly.

![Location-filtered live job search results for Python near Germany](docs/assets/05_search_results.png)

### 7. Responsive Mobile Layout
All grids, controls, drawers, and charts adapt cleanly down to `375px` viewports with zero horizontal overflow, `>= 44px` interactive tap targets, and automated WCAG 2.1 AA accessibility checks.

<img src="docs/assets/06_dashboard_mobile.png" alt="Responsive mobile view of SkillDrift landing hero and controls" width="360">

---

## Architecture & Workflow

SkillDrift separates its **daily batch data pipeline** (ingestion, Solr indexing, PySpark analytics, S3 archival) from its **lightweight online serving plane** (FastAPI + static web dashboard), so the web API deploys without requiring Java, Pandas, or PySpark.

```mermaid
flowchart LR
    Sources["5 Public Job APIs<br/>(RemoteOK, Remotive, Arbeitnow,<br/>Himalayas, Jobicy)"]
    Ingest["ingest.py<br/>(HTML strip, tech-role &amp;<br/>location normalization)"]
    DB[("SQLite (local) /<br/>Neon PostgreSQL (prod)<br/>job_snapshots, skill_trends,<br/>skill_daily_metrics, pipeline_runs")]
    Solr["indexer.py -> Apache Solr 9.8<br/>(Deduplicated full-text index)"]
    Spark["trend_engine.py -> PySpark 3.5<br/>(Arrow-accelerated rolling trends)"]
    S3[("AWS S3 / LocalStack<br/>Run summaries &amp;<br/>180-day Parquet archive")]
    API["FastAPI (api.py / api/index.py)<br/>(ETag, GZip, CSP, Rate Limit)"]
    UI["Web Dashboard<br/>(index.html + static/js/)"]

    Sources --> Ingest --> DB
    DB --> Solr --> API
    DB --> Spark --> DB
    Spark -. "optional S3 summary" .-> S3
    DB -. "archive_snapshots.py" .-> S3
    DB --> API --> UI
```

### Implementation Status

| Capability | Status | Notes |
| --- | --- | --- |
| 5-provider ingestion, Alembic migrations (`0001`–`0003`), PySpark rolling trends, FastAPI service, modular dashboard, walkthrough video, unit & Playwright E2E/a11y tests | **Implemented** | Verified locally and via `.github/workflows/ci.yml` |
| Apache Solr 9.8 full-text search (`deploy/solr/` BasicAuth container + Railway config) | **Optional / Env-dependent** | Automatically falls back to PostgreSQL/SQLite FTS when `SOLR_URL` is unreachable |
| AWS S3 / LocalStack summary uploads & 180-day Parquet archival (`archive_snapshots.py`) | **Optional / Env-dependent** | Activated when `S3_BUCKET` and AWS credentials are configured |
| Sentry error tracking & least-privilege Neon DB roles (`deploy/neon/roles.sql`) | **Optional / Env-dependent** | Activated by setting `SENTRY_DSN` and applying `deploy/neon/roles.sql` |
| Scheduled daily pipeline & launch verification workflows | **Configured (GitHub Actions)** | Runs via `.github/workflows/pipeline.yml` and `launch-verify.yml` once repository secrets are set |
| User accounts, saved watchlists, alerts, or salary benchmarking | **Planned / Not implemented** | Intentionally a public, read-only analytics dashboard in v1 |

## Technology Stack

- **Backend & API**: Python 3.11–3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings, Uvicorn, HTTPX, Requests
- **Batch Analytics**: PySpark 3.5.5, Pandas, PyArrow, Java 17 (Temurin)
- **Storage & Search**: SQLite (local dev), Neon PostgreSQL (`psycopg` v3 with `tsvector` GIN FTS), Apache Solr 9.8 (`pysolr`), AWS S3 / LocalStack (`boto3`)
- **Frontend**: Vanilla HTML5, CSS3, native ES Modules (`static/js/`), self-hosted variable font (`Public Sans`), self-hosted WebM walkthrough video
- **Testing & Quality**: `pytest`, `pytest-cov` (`>= 80%` coverage gate), `ruff`, `pip-audit`, Playwright, `@axe-core/playwright` (WCAG 2.1 AA)
- **Deployment & CI/CD**: Vercel Python Functions (`api/index.py`, `vercel.json`), Railway Solr (`deploy/solr/`), Docker / Docker Compose, GitHub Actions

## Prerequisites & Installation

### Prerequisites

- **Python 3.11 or 3.12** (`requires-python = ">=3.11,<3.13"` in [`pyproject.toml`](pyproject.toml))
- **Java 17** (required for PySpark in `trend_engine.py` and Spark tests)
- **Node.js 22+** *(optional)* — required only for Playwright E2E and WCAG accessibility tests
- **Docker & Docker Compose** *(optional)* — required only for running local Apache Solr 9.8 and LocalStack S3

### Local Setup

1. Clone the repository and create your local `.env` file:

   ```bash
   git clone https://github.com/NR0498/SkillDrift.git
   cd SkillDrift
   cp .env.example .env
   ```

2. Create a virtual environment and install dependencies:

   ```bash
   # Linux / macOS
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   ```

   ```powershell
   # Windows PowerShell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   ```

   > **Lightweight installs:** Use `pip install -r requirements.txt` for API-only environments (such as Vercel), or `pip install -r requirements-pipeline.txt` for pipeline runners without dev/test tools.

3. *(Optional)* Start local Apache Solr 9.8 and LocalStack S3:

   ```bash
   docker compose up -d
   ```

## Usage

### 1. Initialize the Database & Run the Pipeline

```bash
# Apply Alembic schema migrations
alembic upgrade head

# Ingest today's live postings from all 5 pre-connected job boards
python ingest.py

# (Optional, dev only) Generate deterministic demo history (blocked in production by default)
python simulate_history.py --days 6 --seed 42

# (Optional) Index deduplicated jobs into Apache Solr (skip if Solr is not running)
python indexer.py

# Compute 30-day rolling skill trends with PySpark
# Use --include-simulated --skip-s3 for local SQLite runs with demo history
python trend_engine.py --include-simulated --skip-s3
```

Convenience pipeline wrappers are provided for both shells:
- Linux / macOS: `./run_pipeline.sh` (or `./run_pipeline.sh --demo`)
- Windows PowerShell: `.\run_pipeline.ps1` (or `.\run_pipeline.ps1 -IncludeDemoHistory`)

### 2. Start the API & Web Dashboard

```bash
uvicorn api:app --reload --port 8000
```

Open `http://localhost:8000` in your browser. In development (`ENVIRONMENT=development`), interactive OpenAPI docs are available at `http://localhost:8000/docs` (automatically disabled in `production`).

### 3. Key API Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /health` | Database, Solr, and active `search_mode` readiness (`Cache-Control: no-store`; HTTP `503` when DB is unavailable) |
| `GET /stats` | Record counts, tech-role coverage, connected providers, and top locations (`ETag`/`304`) |
| `GET /skills/trending?direction=all&limit=100` | Tracked skills filtered by `all`, `rising`, or `declining` (`ETag`/`304`) |
| `GET /skills/{skill_name}?window_days=30` | Skill summary, daily slope, confidence flags, and daily time series (`ETag`/`304`) |
| `GET /search?q=python&location=Germany&include_remote=true` | Full-text and location-aware job search with local-first ranking and `limit`/`offset` pagination |

Example API check:

```bash
curl -s "http://localhost:8000/skills/trending?direction=rising&limit=5"
curl -s "http://localhost:8000/search?q=python&location=Germany&include_remote=true&limit=5"
```

### 4. Production Deployment & Post-Deploy Checks

1. Configure `DATABASE_URL` (Neon PostgreSQL) and apply migrations + live ingestion:

   ```bash
   alembic upgrade head
   python ingest.py
   python trend_engine.py
   ```

   *(If migrating existing local SQLite snapshots, use `python migrate_to_neon.py`. Before launching, remove any synthetic rows via `python scripts/purge_simulated.py --confirm`.)*

2. Deploy the web/API app on Vercel (`api/index.py`, `vercel.json`, `requirements.txt`) with production environment variables (`DATABASE_URL`, `ENVIRONMENT=production`, `CORS_ORIGINS`, and optionally `SOLR_URL`, `SOLR_USERNAME`, `SOLR_PASSWORD`, `SENTRY_DSN`). For secured Solr hosting on Railway, see [`deploy/solr/`](deploy/solr/).

3. Run post-deploy verification scripts against your live URL:

   ```bash
   python scripts/smoke_check.py --base-url https://<your-domain> --max-age-hours 36
   python scripts/launch_audit.py --base-url https://<your-domain> --min-snapshot-days 1
   python scripts/load_smoke.py --base-url https://<your-domain> --concurrency 20 --duration 15
   ```

## Project Directory Structure

```text
SkillDrift/
├── .github/workflows/       # CI (lint/tests/CVE/E2E), daily pipeline, and launch verification
├── alembic/                 # Alembic migration environment and versions (0001–0003)
├── api/                     # Vercel Python Function ASGI entrypoint (api/index.py)
├── data/                    # Local SQLite directory (DB files gitignored; tracks .gitkeep)
├── deploy/                  # Least-privilege Neon SQL roles & BasicAuth Solr Railway container
├── docs/                    # Architecture, roadmap, checklist, archived legacy docs & README assets
├── scripts/                 # Operational tools (smoke_check, launch_audit, load_smoke, purge_simulated, run_e2e)
├── skilldrift/              # Core Python package (api_app, config, db, ingestion, providers, search, trends, retention)
├── static/                  # Self-hosted Public Sans font, SVG icons, ES modules (js/), and intro WebM/poster media
├── tests/                   # Unit, API, migration, retention, Spark, and Playwright E2E/a11y tests
├── index.html               # Single-page landing hero + live analytics dashboard
├── styles.css               # Editorial design system and responsive styles
├── api.py                   # Local Uvicorn / Docker API entrypoint
├── ingest.py                # CLI entrypoint for 5-provider job ingestion
├── indexer.py               # CLI entrypoint for deduplicated Apache Solr indexing
├── trend_engine.py          # CLI entrypoint for PySpark rolling trend computation
├── archive_snapshots.py     # CLI entrypoint for 180-day S3 Parquet archival & pruning
├── simulate_history.py      # Dev-only deterministic historical snapshot generator
├── migrate_to_neon.py       # One-time SQLite-to-Neon PostgreSQL migration helper
├── docker-compose.yml       # Local Apache Solr 9.8 and LocalStack S3 services
├── Dockerfile.api           # Non-root API container image
├── Dockerfile.pipeline      # Non-root Java 17 + PySpark pipeline container image
└── vercel.json              # Vercel static caching and security headers configuration
```

Additional project documentation lives in [`docs/PRODUCTION_CHECKLIST.md`](docs/PRODUCTION_CHECKLIST.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/DEVELOPMENT_ROADMAP.md`](docs/DEVELOPMENT_ROADMAP.md), [`docs/PROJECT_AUDIT.md`](docs/PROJECT_AUDIT.md), and [`docs/PRODUCTION_GAP_ANALYSIS.md`](docs/PRODUCTION_GAP_ANALYSIS.md).

## Testing & Validation

```bash
# Lint Python code
ruff check .

# Run backend unit, API, search, migration, retention, and PySpark tests (80%+ coverage gate)
python -m pytest --cov=skilldrift --cov-report=term-missing --cov-fail-under=80

# Audit runtime Python dependencies for known CVEs
pip-audit -r requirements.txt --strict

# Install Playwright and run desktop + mobile E2E, WCAG 2.1 AA (axe-core), and CWV tests
npm ci
npx playwright install chromium
npm run test:e2e
```

## Author, License & Acknowledgements

- **Author**: Maintained by [NR0498](https://github.com/NR0498) ([`NR0498/SkillDrift`](https://github.com/NR0498/SkillDrift)).
- **License**: No root `LICENSE` file is currently present in this repository. The bundled `Public Sans` variable font in `static/fonts/` is distributed under the SIL Open Font License 1.1 (see [`static/fonts/OFL.txt`](static/fonts/OFL.txt)).
- **Data Sources**: Public job listing feeds provided by [RemoteOK](https://remoteok.com), [Remotive](https://remotive.com), [Arbeitnow](https://www.arbeitnow.com), [Himalayas](https://himalayas.app), and [Jobicy](https://jobicy.com).
- **Documentation Reference**: README structure guided by [banesullivan/README](https://github.com/banesullivan/README).
