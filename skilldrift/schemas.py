from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class TrendPoint(BaseModel):
    date: str
    pct: float
    mentions: int | None = None
    total_jobs: int | None = None


class SkillSummary(BaseModel):
    skill: str
    drift: float
    slope_per_day: float = 0.0
    current_pct: float
    snapshots: int
    sample_size: int = 0
    window_days: int = 30
    contains_simulated: bool = False
    low_sample_warning: bool = False
    status: str
    computed_at: datetime | str | None = None


class SkillDetail(SkillSummary):
    trend: list[TrendPoint]


class JobResult(BaseModel):
    id: str
    title: str = ""
    company: str = ""
    tags: str | list[str] = ""
    description: str = ""
    location: str = ""
    is_remote: bool = True
    snapshot_date: str | date | None = None
    first_seen_date: str | date | None = None
    last_seen_date: str | date | None = None
    source: str = ""
    source_url: str | None = None
    score: float | None = None


class SearchResponse(BaseModel):
    query: str = ""
    location: str | None = None
    include_remote: bool = True
    total: int
    limit: int = 20
    offset: int = 0
    engine: Literal["solr", "database_fallback"] = "solr"
    items: list[JobResult]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "unhealthy"]
    database: Literal["ok", "unavailable"]
    solr: Literal["ok", "unavailable"]
    search: Literal["ok", "degraded", "unavailable"]
    search_mode: Literal["solr", "database_fallback", "unavailable"]


class DatasetStatsResponse(BaseModel):
    total_records: int
    distinct_jobs: int
    tech_records: int = 0
    snapshot_count: int
    real_records: int
    simulated_records: int
    tracked_skills: int
    rising_skills: int
    stable_skills: int
    declining_skills: int
    latest_snapshot: date | str | None = None
    computed_at: datetime | str | None = None
    sources: list[str] = []
    top_locations: list[str] = []
