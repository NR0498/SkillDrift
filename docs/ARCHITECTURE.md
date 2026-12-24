# SkillDrift — System Architecture

> **Document Purpose**: Documents the **actual, verified architecture** of SkillDrift as implemented in the repository today, including component boundaries, data flow, API contracts, database schema, external integrations, and known architectural discrepancies that must be resolved before production launch.

---

## 1. High-Level System Overview

SkillDrift is split into two primary execution planes:

1. **Batch Data & Analytics Plane** (CLI scripts / Docker / GitHub Actions): Fetches daily job postings from RemoteOK, stores dated snapshots in SQLite (local) or Neon PostgreSQL (production), indexes job documents into Apache Solr, computes per-skill demand percentages and drift via PySpark, and optionally writes JSON run summaries to S3/LocalStack.
2. **Online Serving Plane** (FastAPI + Static Web Dashboard): Serves read-only trend summaries, skill time-series, dataset stats, and job search results via REST JSON endpoints consumed by a vanilla HTML/CSS/JS frontend.

```mermaid
flowchart TD
    ROK["RemoteOK Public API<br/>(https://remoteok.com/api)"]
    ING["ingest.py<br/>skilldrift/ingestion.py"]
    SIM["simulate_history.py<br/>skilldrift/simulation.py<br/>(Dev/Demo Only)"]
    DB_JOBS[("job_snapshots<br/>Local: data/jobs.db<br/>Prod: Neon PostgreSQL")]
    IDX["indexer.py<br/>(pysolr batch indexer)"]
    SOLR[("Apache Solr 9.8<br/>Core: jobs_core<br/>Local Docker / Railway")]
    SPARK["trend_engine.py<br/>skilldrift/trends.py<br/>(PySpark 3.5.5 local[2])"]
    DB_TRENDS[("skill_trends<br/>Local: data/trends.db<br/>Prod: Neon PostgreSQL")]
    S3[("AWS S3 / LocalStack<br/>runs/YYYY/MM/DD/.../summary.json")]
    API["FastAPI Service<br/>skilldrift/api_app.py<br/>(uvicorn / api/index.py)"]
    UI["Static Dashboard<br/>index.html + styles.css + app.js<br/>(Vercel / http.server / FastAPI)"]
    USER["End User Browser"]

    ROK -->|HTTPS GET JSON| ING
    ING -->|Upsert id+snapshot_date| DB_JOBS
    SIM -.->|Optional synthetic backfill| DB_JOBS
    DB_JOBS -->|Stream rows| IDX
    IDX -->|Batch add + commit| SOLR
    DB_JOBS -->|pd.read_sql -> Spark DF| SPARK
    SPARK -->|Full replace + upsert| DB_TRENDS
    SPARK -->|JSON artifact unless --skip-s3| S3
    DB_TRENDS -->|SQLAlchemy SELECT| API
    DB_JOBS -->|Stats + Search fallback ILIKE| API
    SOLR -->|edismax /select| API
    API -->|REST JSON| UI
    UI --> USER
```

---

## 2. Component Relationships & Module Map

### 2.1 Backend Package (`skilldrift/`)

| Module | Responsibility | Direct Dependencies |
|---|---|---|
| `skilldrift/config.py` | Typed `Settings` (`pydantic-settings`), `@lru_cache get_settings()`, Postgres driver URL normalization (`postgresql+psycopg://`), Vercel path override. | `pydantic_settings`, `os`, `tempfile` |
| `skilldrift/db.py` | SQLAlchemy Core `MetaData` (`job_snapshots`, `skill_trends`), `create_db_engine()`, `get_jobs_engine()`, `get_trends_engine()`, `initialize_databases()`. | `sqlalchemy`, `skilldrift.config` |
| `skilldrift/skills.py` | Static `SKILLS` list (26 items), `SKILL_PATTERNS` regex overrides, `pattern_for(skill)`. | `re` |
| `skilldrift/ingestion.py` | HTTP session with `urllib3.Retry`, HTML tag stripping (`TAG_RE`), SHA-256 deterministic job IDs (`remoteok:{source_id}`), dialect-aware `ON CONFLICT DO NOTHING` upserts. | `requests`, `sqlalchemy`, `skilldrift.db` |
| `skilldrift/simulation.py` | Clones latest snapshot backward `1..90` days using deterministic SHA-256 RNG seeds and `DEMO_SLOPES`, tagging `source` with `:simulated`. | `sqlalchemy`, `skilldrift.db` |
| `skilldrift/trends.py` | Lazily imports `pandas` & `pyspark` so API runtime stays lightweight. Builds Spark `groupBy("snapshot_date")` regex aggregations, calculates `drift = latest - earliest`, writes `skill_trends`, calls `upload_run_summary()`. | `pandas`, `pyspark`, `sqlalchemy`, `skilldrift.skills`, `skilldrift.storage` |
| `skilldrift/storage.py` | Uploads timestamped JSON run summary to S3 or LocalStack via `boto3`, creating the bucket if `head_bucket` fails. | `boto3`, `skilldrift.config` |
| `skilldrift/repository.py` | Read-only queries (`list_trending`, `get_skill`, `ping`, `dataset_stats`). | `sqlalchemy`, `skilldrift.db` |
| `skilldrift/search.py` | Queries Solr `/select` (`edismax`), normalizes multi-valued Solr fields, repairs CP1252/UTF-8 mojibake (`_repair_text`), falls back to SQL `ILIKE` on latest snapshot if Solr fails. | `requests`, `sqlalchemy`, `skilldrift.db` |
| `skilldrift/schemas.py` | Pydantic v2 response models (`TrendPoint`, `SkillSummary`, `SkillDetail`, `JobResult`, `SearchResponse`, `HealthResponse`). | `pydantic` |
| `skilldrift/api_app.py` | FastAPI app with CORS middleware, lifespan DB init, static file routes, and JSON API routes. | `fastapi`, `skilldrift.*` |
| `skilldrift/logging.py` | Configures stdlib `logging.basicConfig`. | `logging` |

### 2.2 Entrypoints & Scripts

| Entrypoint | Target | Purpose |
|---|---|---|
| `api.py` | `skilldrift.api_app:app` | Local `uvicorn api:app --reload` & `Dockerfile.api`. |
| `api/index.py` & `api/__init__.py` | `skilldrift.api_app:app` | Intended Vercel Python serverless function entrypoint. |
| `ingest.py` | `fetch_jobs()` → `save_snapshot()` | Stage 1 daily ingestion CLI. |
| `simulate_history.py` | `simulate_history()` | Optional demo history CLI (`--days`, `--seed`, `--replace`). |
| `indexer.py` | `index_jobs()` | Stage 2 Solr batch indexer CLI (`pysolr`, batch size 500). |
| `trend_engine.py` | `run_trend_engine()` | Stage 3 PySpark analytics CLI (`--threshold`, `--skip-s3`); auto-detects `.tools/java17` on Windows. |
| `aws_uploader.py` | `upload_run_summary` | Thin compatibility re-export for S3 uploader. |
| `migrate_to_neon.py` | SQLite → Neon Postgres | One-off migration script (**warning**: executes on import). |

### 2.3 Frontend (`index.html`, `styles.css`, `app.js`)
- **Zero-dependency browser client** (no bundler, no framework, no npm packages; Google Fonts `Inter` loaded externally).
- **State management**: Module-level globals (`apiBase`, `latestTrends`, `latestHealth`) + `localStorage` (`skilldrift.apiBase`) + inline `window.SKILLDRIFT_DEMO` fallback object in `index.html`.
- **DOM rendering**: Direct `innerHTML` string templates escaped via `esc()` + click delegation on `document`.

---

## 3. Runtime Request & Data Flows

### 3.1 Dashboard Load & Search Fallback Sequence

```mermaid
sequenceDiagram
    actor Browser
    participant AppJS as app.js
    participant API as FastAPI (api_app.py)
    participant Repo as TrendRepository
    participant Search as SolrSearch
    participant DB as SQLite / Neon PG
    participant Solr as Apache Solr

    Browser->>AppJS: Load index.html
    AppJS->>API: GET /health
    AppJS->>API: GET /skills/trending?direction=all&limit=12
    AppJS->>API: GET /stats

    API->>Repo: ping() + list_trending() + dataset_stats()
    Repo->>DB: SQLAlchemy queries (creates new Engine per call!)
    DB-->>Repo: Rows / counts
    API->>Search: ping()
    Search->>Solr: GET /admin/ping
    alt Solr unreachable
        Search->>DB: Fallback SELECT 1 (masks Solr outage!)
    end
    API-->>AppJS: JSON responses (or error -> Demo mode)
    AppJS-->>Browser: Render KPI cards & 12 trend cards

    Browser->>AppJS: Submit search query "python"
    AppJS->>API: GET /search?q=python&limit=20
    API->>Search: search("python", 20)
    Search->>Solr: GET /select (edismax, qf boosts)
    alt Solr returns 200
        Solr-->>Search: numFound + docs (normalized & mojibake-repaired)
    else Solr fails (timeout / HTTP error)
        Search->>DB: SELECT ... WHERE snapshot_date = MAX AND ILIKE '%term%'
        DB-->>Search: Latest snapshot matching rows
    end
    Search-->>API: {total, items}
    API-->>AppJS: SearchResponse JSON
    AppJS-->>Browser: Render result cards (or Demo fallback)
```

### 3.2 Daily Batch Pipeline Flow
1. **Stage 1 (`ingest.py`)**: `GET https://remoteok.com/api` → skips metadata/invalid entries lacking `position` → strips HTML tags → computes `sha256("remoteok:{source_id}")` → inserts rows for `UTC today` into `job_snapshots` with `ON CONFLICT (id, snapshot_date) DO NOTHING`.
2. **Stage 2 (`indexer.py`)**: Streams **all** rows from `job_snapshots` → creates Solr docs with `id = "{job_id}_{snapshot_date}"` in batches of 500 → `solr.commit()`.
3. **Stage 3 (`trend_engine.py`)**: Reads full `job_snapshots` into Pandas DataFrame → converts to PySpark DataFrame (`local[2]`, 2 GB driver memory) → concatenates `title + tags + description` → evaluates `rlike(pattern_for(skill))` for all 26 skills grouped by `snapshot_date` → computes `pct = countDistinct(id) / count(*) * 100` per day and `drift = trend[-1].pct - trend[0].pct` → classifies `rising` (`> 0.3`), `declining` (`< -0.3`), or `stable` → replaces all rows in `skill_trends` → optionally uploads summary JSON to S3 (`runs/YYYY/MM/DD/HHMMSS-ffffff/summary.json`).

---

## 4. API Specification (Current State)

Base application: `FastAPI(title="SkillDrift API", version="1.0.0")` (`skilldrift/api_app.py`).
CORS: `allow_methods=["GET", "OPTIONS"]`, `allow_headers=["*"]`, `allow_origins` from `CORS_ORIGINS`.

| Method | Path | Query / Path Params | Response Model | Status Codes | Notes / Gaps |
|---|---|---|---|---|---|
| `GET` | `/` | — | `FileResponse` (`text/html`) | `200` | Serves `index.html`; hidden from OpenAPI. |
| `GET` | `/styles.css` | — | `FileResponse` (`text/css`) | `200` | Serves `styles.css`; no cache headers. |
| `GET` | `/app.js` | — | `FileResponse` (`application/javascript`) | `200` | Serves `app.js`; no cache headers. |
| `GET` | `/health` | — | `HealthResponse` (`status`, `database`, `search`) | `200` | Always returns `200` even if `status="degraded"`; `search` reports `"ok"` if DB is up even when Solr is down. |
| `GET` | `/stats` | — | Untyped `dict` | `200`, `503` | Missing Pydantic `response_model`; returns `total_records`, `distinct_jobs`, `snapshot_count`, `real_records`, `simulated_records`, `tracked_skills`, `rising_skills`, `stable_skills`, `declining_skills`, `latest_snapshot`. |
| `GET` | `/skills/trending` | `direction`: `rising \| declining \| all` (default `all`); `limit`: `1..100` (default `10`) | `list[SkillSummary]` | `200`, `422`, `503` | Orders by `drift DESC` (rising), `drift ASC` (declining), or `ABS(drift) DESC` (all). Missing `computed_at` & simulated flag. |
| `GET` | `/skills/{skill_name}` | `skill_name`: path string | `SkillDetail` (`SkillSummary` + `trend: list[TrendPoint]`) | `200`, `404`, `503` | Normalizes `skill_name.strip().lower()`. **Not called by frontend.** |
| `GET` | `/search` | `q`: `str` (`2..200` chars); `limit`: `1..100` (default `20`) | `SearchResponse` (`query`, `total`, `items: list[JobResult]`) | `200`, `422`, `503` | Uses Solr with silent SQL `ILIKE` fallback; no `offset`/pagination; no `engine` indicator (`solr` vs `database`). |
| `GET` | `/docs`, `/redoc`, `/openapi.json` | — | FastAPI defaults | `200` | Enabled unconditionally in all environments. |

---

## 5. Database Architecture

### 5.1 Storage Topology
- **Local Development (`DATABASE_URL` unset)**: Two separate SQLite files — `data/jobs.db` (`job_snapshots`) and `data/trends.db` (`skill_trends`).
- **Production (`DATABASE_URL` set)**: Single Neon PostgreSQL database hosting both `job_snapshots` and `skill_trends` via `psycopg` v3 (`postgresql+psycopg://`).

### 5.2 Entity-Relationship Schema (`skilldrift/db.py`)

```mermaid
erDiagram
    job_snapshots {
        varchar_64 id "NOT NULL, part of uq_job_snapshot (SHA-256 hex)"
        text title "NOT NULL"
        text company "NOT NULL"
        text tags "NOT NULL, default empty"
        text description "NOT NULL, default empty"
        date snapshot_date "NOT NULL, part of uq_job_snapshot"
        varchar_64 source "NOT NULL (e.g. remoteok, remoteok:simulated)"
        text source_url "NULLABLE"
        timestamptz created_at "NOT NULL, default now()"
    }

    skill_trends {
        varchar_100 skill PK "NOT NULL"
        float drift "NOT NULL (latest_pct - earliest_pct)"
        float current_pct "NOT NULL"
        int snapshots "NOT NULL"
        varchar_20 status "NOT NULL (rising|declining|stable)"
        text trend_json "NOT NULL (JSON array of {date, pct})"
        timestamptz computed_at "NOT NULL, default now()"
    }
```

### 5.3 Verified Schema & Integrity Gaps
1. **No Primary Key on `job_snapshots`**: Only `UniqueConstraint("id", "snapshot_date", name="uq_job_snapshot")` exists. PostgreSQL logical replication, admin GUIs, and many ORM patterns require an explicit composite `PRIMARY KEY (id, snapshot_date)`.
2. **Zero Secondary Indexes**: Queries in `repository.dataset_stats()` (`MAX(snapshot_date)`, `COUNT(DISTINCT snapshot_date)`, `source NOT LIKE '%:simulated'`) and `search._database_search()` (`WHERE snapshot_date = MAX AND title/company/tags/description ILIKE '%...%'`) perform full table scans.
3. **Unnormalized Time-Series Storage**: `skill_trends.trend_json` stores historical daily points as a JSON blob inside a `TEXT` column rather than JSONB or a normalized `skill_daily_metrics(skill, snapshot_date, mention_count, total_jobs, demand_pct)` table, limiting time-window queries (`7d`, `30d`, `90d`) and SQL analytics.
4. **No Schema Migration System**: `initialize_databases()` calls `Table.create(checkfirst=True)` on startup, which cannot apply `ALTER TABLE` or index additions to an existing Neon PostgreSQL database.
5. **No Pipeline Audit Table**: No `pipeline_runs` table exists to record run timestamps, ingestion counts, failures, data-source statuses, or whether simulated rows exist.

---

## 6. External Integrations & Deployment Topology

| Integration | Current Mechanism | Failure Mode Today | Security & Config Notes |
|---|---|---|---|
| **RemoteOK API** | `requests.Session` with 3 retries (`429, 5xx`), 5s connect / 30s read timeout (`skilldrift/ingestion.py`). | Fails Stage 1; daily pipeline aborts before indexing/trends (preserving previous data). | Must honor RemoteOK ToS/attribution; no pagination/multiple feeds; sends custom `REMOTEOK_USER_AGENT`. |
| **Neon PostgreSQL** | `DATABASE_URL` → `postgresql+psycopg://`, `pool_pre_ping=True`, `pool_recycle=300`, `connect_timeout=10`. | API returns `503` on `SQLAlchemyError`. | **Risk**: Uncached per-request `create_engine()` leaks connections against Neon's connection pool limits. |
| **Apache Solr 9.8** | Local Docker (`docker-compose.yml`) or Railway (`Dockerfile.solr`, `railway.json`), queried via HTTP `/select` & indexed via `pysolr`. | Search silently falls back to SQL `ILIKE`; `/health` falsely reports `"search": "ok"`. | **Critical Risk**: Railway Solr has no BasicAuth/IP allowlist; public write access possible. Duplicate files at root & `deploy/solr/`. |
| **AWS S3 / LocalStack** | `boto3.client("s3")` in `skilldrift/storage.py`. | Exception caught and logged; trend results still persisted to DB. | Disabled in `.github/workflows/pipeline.yml` (`--skip-s3`). Local defaults use `"test"`/`"test"` against `http://localhost:4566`. |
| **Vercel** | `vercel.json` + `api/index.py` + root `index.html`. | **Mismatch**: No API rewrites in `vercel.json`; static site falls back to hardcoded demo data unless user enters custom API URL. `.vercelignore` removes `data/` breaking `VERCEL` fallback. | Sets only `X-Content-Type-Options` and `Referrer-Policy`. |
| **GitHub Actions** | `ci.yml` (push/PR: Ruff + pytest) and `pipeline.yml` (`cron: "20 2 * * *"` + `workflow_dispatch`). | Pipeline failures are silent (no alerting/issue creation); no concurrency group. | Uses repo secrets (`DATABASE_URL`, `SOLR_URL`, AWS keys, `REMOTEOK_USER_AGENT`). |

### 6.1 Environment Variable Catalog (Values Redacted)

| Variable | Default (`config.py`) | Required in Prod? | Purpose |
|---|---|---|---|
| `ENVIRONMENT` | `development` | Recommended (`production`) | Environment flag (currently unused for security toggles like `/docs`). |
| `LOG_LEVEL` | `INFO` | Optional | Python logging threshold. |
| `DATABASE_URL` | `None` (uses SQLite) | **Yes** | Neon PostgreSQL pooled connection string (`sslmode=require`). |
| `JOBS_DB_PATH` | `data/jobs.db` | Local only | Local SQLite raw snapshot DB path. |
| `TRENDS_DB_PATH` | `data/trends.db` | Local only | Local SQLite trends DB path. |
| `REMOTEOK_URL` | `https://remoteok.com/api` | Optional | RemoteOK endpoint URL. |
| `REMOTEOK_USER_AGENT` | `SkillDrift/1.0` | Recommended | Contact/app identification header for RemoteOK. |
| `SOLR_URL` | `http://localhost:8983/solr/jobs_core` | **Yes** (if using Solr) | Solr core base URL. |
| `SOLR_TIMEOUT_SECONDS` | `10.0` | Optional | HTTP timeout for Solr ping/search requests. |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | **Yes** | Comma-separated allowed browser origins. |
| `S3_BUCKET` | `skilldrift-output` | If S3 enabled | Target S3 bucket for run summaries. |
| `AWS_ENDPOINT_URL` | `http://localhost:4566` | Clear in AWS prod | LocalStack override; must be empty for real AWS S3. |
| `AWS_REGION` | `us-east-1` | If S3 enabled | AWS region for S3 client. |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_SESSION_TOKEN` | `"test"` / `"test"` / `None` | If S3 enabled | AWS credentials (remove hardcoded `"test"` defaults in production). |
