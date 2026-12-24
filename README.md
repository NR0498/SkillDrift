# SkillDrift

SkillDrift tracks which technology skills are gaining or losing hiring demand across daily snapshots of public job postings. It combines automated ingestion from five pre-connected job boards, PySpark rolling-window trend analytics, location-aware full-text job search, and a fast, dependency-free web dashboard.

![SkillDrift landing overview with animated walkthrough video](docs/assets/00_landing_video_hero.png)

## Key Features

- **Five pre-connected job data sources**: Collects and deduplicates postings from RemoteOK, Remotive, Arbeitnow, Himalayas, and Jobicy with per-provider failure isolation and normalized location/remote metadata.
- **Tech-role filtering & accurate skill matching**: Excludes non-engineering postings from denominators and matches 26 tracked skills using word-boundary rules and context-aware patterns to avoid false positives (such as noisy generic tags).
- **PySpark rolling-window analytics**: Computes daily demand share (`%` of tech roles), window drift (percentage points), ordinary-least-squares daily slope (`pp/day`), sample sizes, and `rising` / `stable` / `declining` classifications over configurable windows (`7`, `14`, `30`, `90` days).
- **Location-aware job search with local-first ranking**: Searches deduplicated postings via Apache Solr 9.8 with automatic PostgreSQL/SQLite full-text fallback, regional alias expansion, offline browser region detection (IANA timezone + optional geolocation), and a toggle for worldwide remote roles.
- **Interactive, accessible dashboard**: Opens with a self-hosted 14-second animated product walkthrough video, followed by a 26-skill trend ledger, interactive SVG skill charts with daily tables, side-by-side two-skill comparisons, and a live Data Sources & System Status drawer.
- **Production-ready operations**: Includes Alembic database migrations, ETag/`304` and GZip caching, strict CSP/HSTS/rate-limiting headers, structured JSON logging with `X-Request-ID`, optional Sentry instrumentation, 180-day S3 Parquet snapshot archival, and GitHub Actions CI/CD pipelines.

## Problem & Solution

**The problem:** Annual developer surveys lag real hiring markets by months, while raw job boards mix non-technical listings, repeat the same postings across days, and rely on inconsistent tags—making it difficult to see which engineering skills are actually growing or shrinking right now.

**How SkillDrift solves it:** Every day, SkillDrift captures immutable snapshots across five public job boards, filters to technical roles, and runs PySpark analytics to measure each skill's share of open engineering postings over time. On the frontend, job seekers and engineering teams can inspect demand drift, compare two skills on a shared scale, and filter live openings near their current location without manual API setup.

## Architecture & Workflow

```mermaid
flowchart LR
    Sources["5 Public Job APIs<br/>(RemoteOK, Remotive, Arbeitnow, Himalayas, Jobicy)"]
    Ingest["ingest.py<br/>(Normalize, tech-role &amp; location tagging)"]
    DB["SQLite (local) / Neon PostgreSQL (prod)<br/>(job_snapshots, skill_trends, skill_daily_metrics)"]
    Solr["indexer.py -> Apache Solr 9.8<br/>(Deduplicated full-text index)"]
    Spark["trend_engine.py -> PySpark 3.5<br/>(Arrow-accelerated rolling trends)"]
    S3["S3 / LocalStack<br/>(Summary JSON &amp; 180d Parquet archive)"]
    API["FastAPI (api.py / api/index.py)<br/>(ETag, GZip, CSP, Rate Limit)"]
    UI["Web Dashboard (index.html + static/js/)<br/>(Landing Video, Trends, Compare, Location Search)"]

    Sources --> Ingest --> DB
    DB --> Solr --> API
    DB --> Spark --> DB
    Spark --> S3
    DB -. "archive_snapshots.py" .-> S3
    DB --> API --> UI
```

### Implementation Status

| Capability | Status | Notes |
| --- | --- | --- |
| 5-provider ingestion, Alembic migrations, PySpark trends, FastAPI, dashboard, landing video, E2E & unit tests | **Implemented** | Verified locally and in GitHub Actions CI |
| Apache Solr full-text search & AWS S3 Parquet archival | **Optional / Env-dependent** | Automatically falls back to PostgreSQL/SQLite search when `SOLR_URL` is unreachable; S3 upload runs when `S3_BUCKET` is configured |
| Sentry error tracking & least-privilege Neon roles | **Optional / Env-dependent** | Activated by setting `SENTRY_DSN` and applying `deploy/neon/roles.sql` |
| Scheduled production ingestion & launch verification | **Configured (GitHub Actions)** | Requires repository secrets (`DATABASE_URL`, etc.) in `.github/workflows/pipeline.yml` |
| Custom user accounts, saved alerts, or salary benchmarking | **Planned / Not implemented** | Read-only public analytics dashboard by design |

## Technology Stack

- **Backend & API**: Python 3.11–3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings, Uvicorn
- **Data Processing**: PySpark 3.5.5 (with Pandas & PyArrow), Java 17 (Temurin)
- **Storage & Search**: SQLite (local dev), Neon PostgreSQL (`psycopg` v3 with `tsvector` GIN FTS), Apache Solr 9.8 (`pysolr`), AWS S3 / LocalStack (`boto3`)
- **Frontend**: Vanilla HTML5, CSS3, ES Modules (`static/js/`), self-hosted variable font (`Public Sans`), self-hosted WebM walkthrough video
- **Testing & Quality**: `pytest`, `pytest-cov` (`>= 80%` coverage gate), `ruff`, `pip-audit`, Playwright, `@axe-core/playwright` (WCAG 2.1 AA)
- **Deployment & CI/CD**: Vercel Python Functions (`api/index.py`, `vercel.json`), Docker / Docker Compose, GitHub Actions

## Prerequisites & Installation

### Prerequisites

- **Python 3.11 or 3.12** (`requires-python = ">=3.11,<3.13"`)
- **Java 17** (required for running PySpark in `trend_engine.py` and Spark tests)
- **Node.js 22+** (optional, required for running Playwright E2E and accessibility tests)
- **Docker & Docker Compose** (optional, for running local Apache Solr 9.8 and LocalStack S3)

### Local Setup

1. Clone the repository and create your environment file:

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

   > For API-only installs (such as Vercel), use `pip install -r requirements.txt`. For pipeline runners without dev tools, use `pip install -r requirements-pipeline.txt`.

3. *(Optional)* Start local Apache Solr and LocalStack S3:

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

# (Optional) Generate deterministic local demo history (blocked when ENVIRONMENT=production)
python simulate_history.py --days 6 --seed 42

# (Optional) Index deduplicated jobs into Apache Solr (skip if Solr is not running)
python indexer.py

# Compute 30-day rolling skill trends with PySpark
# Use --include-simulated --skip-s3 for local SQLite testing with demo history
python trend_engine.py --include-simulated --skip-s3
```

Convenience wrappers are also included in `run_pipeline.sh` (`./run_pipeline.sh --demo`) and `run_pipeline.ps1` (`.\run_pipeline.ps1 -IncludeDemoHistory`).

### 2. Start the API & Web Dashboard

```bash
uvicorn api:app --reload --port 8000
```

Open `http://localhost:8000` in your browser. When `ENVIRONMENT=development`, interactive OpenAPI docs are available at `http://localhost:8000/docs`.

### 3. Key API Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Database, Solr, and search-mode readiness (`no-store`; HTTP `503` when DB is unavailable) |
| `GET /stats` | Dataset counts, tech-role coverage, active providers, and top locations (`ETag`/`304`) |
| `GET /skills/trending?direction=all&limit=100` | Tracked skills filtered by `all`, `rising`, or `declining` (`ETag`/`304`) |
| `GET /skills/{skill_name}?window_days=30` | Skill summary, daily slope, and daily time series (`ETag`/`304`) |
| `GET /search?q=python&location=Germany&include_remote=true` | Full-text and location-aware job search with local-first ranking and pagination |

### 4. Preparing & Deploying on Vercel

The repository includes the Vercel ASGI entrypoint (`api/index.py`), security/cache headers and rewrites (`vercel.json`), minimal runtime dependencies (`requirements.txt`), and bundle exclusions (`.vercelignore`).

Before deploying to production on Vercel:

1. Point `DATABASE_URL` to your Neon PostgreSQL database and apply migrations + an initial pipeline run:

   ```bash
   alembic upgrade head
   python ingest.py
   python trend_engine.py
   ```

2. Ensure production environment variables are configured in Vercel (`DATABASE_URL`, `ENVIRONMENT=production`, `CORS_ORIGINS`, and optionally `SOLR_URL`, `SOLR_USERNAME`, `SOLR_PASSWORD`, `SENTRY_DSN`).
3. Deploy with the Vercel CLI (or push to `main` via Git integration):

   ```bash
   vercel --prod
   ```

4. Run the post-deploy verification scripts against your live URL:

   ```bash
   python scripts/smoke_check.py --base-url https://<your-vercel-domain> --max-age-hours 36
   python scripts/launch_audit.py --base-url https://<your-vercel-domain> --min-snapshot-days 1
   ```

## Project Directory Structure

```text
SkillDrift/
├── .github/workflows/       # CI (lint/tests/E2E), daily pipeline, and launch verification
├── alembic/                 # Alembic migration environment and versions (0001–0003)
├── api/                     # Vercel Python Function ASGI entrypoint (api/index.py)
├── data/                    # Local SQLite directory (databases gitignored; tracks .gitkeep)
├── deploy/                  # Neon least-privilege SQL roles & secured Solr container config
├── docs/                    # Architecture, audit, roadmap, checklist, and README assets
├── scripts/                 # Operational checks (smoke_check, launch_audit, load_smoke, run_e2e)
├── skilldrift/              # Core Python package (api_app, config, db, ingestion, providers, search, trends)
├── static/                  # Self-hosted fonts, SVG icons, modular JS, and intro WebM/poster media
├── tests/                   # Unit, API, migration, retention, Spark, and Playwright E2E tests
├── index.html               # Single-page landing hero + live analytics dashboard
├── styles.css               # Editorial design system and responsive layout styles
├── ingest.py                # CLI entrypoint for 5-provider job ingestion
├── indexer.py               # CLI entrypoint for deduplicated Apache Solr indexing
├── trend_engine.py          # CLI entrypoint for PySpark rolling trend computation
├── archive_snapshots.py     # CLI entrypoint for 180-day S3 Parquet archival & pruning
├── simulate_history.py      # Dev-only deterministic historical snapshot generator
├── migrate_to_neon.py       # One-time SQLite-to-Neon PostgreSQL migration helper
├── vercel.json              # Vercel rewrites, cache rules, CSP, HSTS, and Permissions-Policy
└── docker-compose.yml       # Local Apache Solr 9.8 and LocalStack S3 services
```

Additional technical documentation is available in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/PROJECT_AUDIT.md](docs/PROJECT_AUDIT.md), [docs/PRODUCTION_GAP_ANALYSIS.md](docs/PRODUCTION_GAP_ANALYSIS.md), [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md), and [docs/PRODUCTION_CHECKLIST.md](docs/PRODUCTION_CHECKLIST.md).

## Testing & Validation

```bash
# Lint Python code
ruff check .

# Run backend unit, API, search, migration, and PySpark tests (80%+ coverage gate)
python -m pytest --cov=skilldrift --cov-report=term-missing --cov-fail-under=80

# Audit runtime Python dependencies for known CVEs
pip-audit -r requirements.txt --strict

# Install Playwright and run desktop + mobile E2E, WCAG 2.1 AA (axe-core), and CWV tests
npm ci
npx playwright install chromium
npm run test:e2e
```

## Dashboard Demonstrations

### Pre-Connected Data Sources & System Status
![Pre-connected data sources and system status drawer](docs/assets/02_system_status_drawer.png)

### Skill Detail Chart & Rolling Lookback Windows
![Python skill detail modal with SVG trend chart and daily values table](docs/assets/03_skill_detail_modal.png)

### Two-Skill Side-by-Side Comparison
![Side-by-side comparison chart of Python and React demand shares](docs/assets/04_skill_comparison.png)

### Location-Aware Job Search (Local-First Ranking)
![Location-filtered live job search results for Python near Germany](docs/assets/05_search_results.png)

### Responsive Mobile Layout (375px)
![Responsive mobile view of SkillDrift landing hero and controls](docs/assets/06_dashboard_mobile.png)

## Author, License & Acknowledgements

- **Author**: Maintained by [NR0498](https://github.com/NR0498) (`NR0498/SkillDrift`).
- **License**: No root `LICENSE` file is currently present in this repository. The bundled `Public Sans` variable font in `static/fonts/` is distributed under the SIL Open Font License 1.1 (see [static/fonts/OFL.txt](static/fonts/OFL.txt)).
- **Data Sources**: Public job listing feeds provided by [RemoteOK](https://remoteok.com), [Remotive](https://remotive.com), [Arbeitnow](https://www.arbeitnow.com), [Himalayas](https://himalayas.app), and [Jobicy](https://jobicy.com).
- **Documentation Reference**: README structure informed by [banesullivan/README](https://github.com/banesullivan/README).
