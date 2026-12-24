-- SkillDrift Least-Privilege Neon PostgreSQL Roles (M3-1)
-- Run once as the Neon database owner/admin before launching production.
-- Replace placeholder passwords with strong randomly generated secrets.

-- 1. Read-only role for the public FastAPI web service (Vercel / API container)
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'skilldrift_api_ro') THEN
    CREATE ROLE skilldrift_api_ro LOGIN PASSWORD 'REPLACE_WITH_STRONG_RO_PASSWORD';
  END IF;
END
$$;

GRANT CONNECT ON DATABASE neondb TO skilldrift_api_ro;
GRANT USAGE ON SCHEMA public TO skilldrift_api_ro;
GRANT SELECT ON TABLE job_snapshots, skill_trends, skill_daily_metrics TO skilldrift_api_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO skilldrift_api_ro;

-- 2. Read-write role for the scheduled daily pipeline (GitHub Actions / worker)
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'skilldrift_pipeline_rw') THEN
    CREATE ROLE skilldrift_pipeline_rw LOGIN PASSWORD 'REPLACE_WITH_STRONG_RW_PASSWORD';
  END IF;
END
$$;

GRANT CONNECT ON DATABASE neondb TO skilldrift_pipeline_rw;
GRANT USAGE ON SCHEMA public TO skilldrift_pipeline_rw;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE job_snapshots, skill_trends, skill_daily_metrics, pipeline_runs TO skilldrift_pipeline_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO skilldrift_pipeline_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO skilldrift_pipeline_rw;
