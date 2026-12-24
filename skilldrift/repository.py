from __future__ import annotations

import json
from datetime import date, timedelta

from sqlalchemy import asc, case, desc, func, select
from sqlalchemy.engine import Engine

from skilldrift.db import (
    get_jobs_engine,
    get_trends_engine,
    job_snapshots,
    skill_daily_metrics,
    skill_trends,
)


class TrendRepository:
    def __init__(
        self,
        engine: Engine | None = None,
        jobs_engine: Engine | None = None,
    ) -> None:
        self.engine = engine or get_trends_engine()
        self.jobs_engine = jobs_engine

    def _jobs_engine(self) -> Engine:
        return self.jobs_engine or get_jobs_engine()

    def list_trending(self, direction: str, limit: int) -> list[dict]:
        statement = select(
            skill_trends.c.skill,
            skill_trends.c.drift,
            skill_trends.c.slope_per_day,
            skill_trends.c.current_pct,
            skill_trends.c.snapshots,
            skill_trends.c.sample_size,
            skill_trends.c.window_days,
            skill_trends.c.contains_simulated,
            skill_trends.c.low_sample_warning,
            skill_trends.c.status,
            skill_trends.c.computed_at,
        )
        if direction != "all":
            statement = statement.where(skill_trends.c.status == direction)
        if direction == "declining":
            order = asc(skill_trends.c.drift)
        elif direction == "all":
            order = desc(func.abs(skill_trends.c.drift))
        else:
            order = desc(skill_trends.c.drift)
        with self.engine.connect() as connection:
            rows = connection.execute(statement.order_by(order).limit(limit)).mappings().all()
        return [dict(row) for row in rows]

    def get_skill(self, skill_name: str, window_days: int | None = None) -> dict | None:
        normalized = skill_name.strip().lower()
        statement = select(skill_trends).where(skill_trends.c.skill == normalized)
        with self.engine.connect() as connection:
            row = connection.execute(statement).mappings().first()
            if not row:
                return None
            result = dict(row)
            trend_points = json.loads(result.pop("trend_json"))

            if window_days is not None:
                try:
                    latest_metric_date = connection.execute(
                        select(func.max(skill_daily_metrics.c.snapshot_date)).where(
                            skill_daily_metrics.c.skill == normalized
                        )
                    ).scalar_one()
                    if latest_metric_date is not None:
                        if isinstance(latest_metric_date, str):
                            latest_metric_date = date.fromisoformat(latest_metric_date)
                        cutoff = latest_metric_date - timedelta(days=max(window_days - 1, 0))
                        metric_rows = (
                            connection.execute(
                                select(skill_daily_metrics)
                                .where(
                                    skill_daily_metrics.c.skill == normalized,
                                    skill_daily_metrics.c.snapshot_date >= cutoff,
                                )
                                .order_by(asc(skill_daily_metrics.c.snapshot_date))
                            )
                            .mappings()
                            .all()
                        )
                        if metric_rows:
                            trend_points = [
                                {
                                    "date": str(m["snapshot_date"]),
                                    "pct": float(m["demand_pct"]),
                                    "mentions": int(m["mention_count"]),
                                    "total_jobs": int(m["total_jobs"]),
                                }
                                for m in metric_rows
                            ]
                            result["window_days"] = window_days
                            result["snapshots"] = len(trend_points)
                except Exception:
                    pass

        result["trend"] = trend_points
        return result

    def ping(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(select(1))
            return True
        except Exception:
            return False

    def dataset_stats(self) -> dict:
        jobs_engine = self._jobs_engine()
        with jobs_engine.connect() as connection:
            agg = (
                connection.execute(
                    select(
                        func.count().label("total_records"),
                        func.count(func.distinct(job_snapshots.c.id)).label("distinct_jobs"),
                        func.coalesce(
                            func.sum(case((job_snapshots.c.is_tech_role.is_(True), 1), else_=0)),
                            0,
                        ).label("tech_records"),
                        func.count(func.distinct(job_snapshots.c.snapshot_date)).label(
                            "snapshot_count"
                        ),
                        func.max(job_snapshots.c.snapshot_date).label("latest_snapshot"),
                        func.coalesce(
                            func.sum(
                                case((~job_snapshots.c.source.like("%:simulated"), 1), else_=0)
                            ),
                            0,
                        ).label("real_records"),
                    ).select_from(job_snapshots)
                )
                .mappings()
                .one()
            )
            total_records = int(agg["total_records"] or 0)
            distinct_jobs = int(agg["distinct_jobs"] or 0)
            tech_records = int(agg["tech_records"] or 0)
            snapshot_count = int(agg["snapshot_count"] or 0)
            latest_snapshot = agg["latest_snapshot"]
            real_records = int(agg["real_records"] or 0)
            simulated_records = total_records - real_records
            raw_sources = (
                connection.execute(select(func.distinct(job_snapshots.c.source)))
                .scalars()
                .all()
            )
            top_locations: list[str] = []
            if latest_snapshot is not None:
                loc_rows = connection.execute(
                    select(
                        job_snapshots.c.location,
                        func.count().label("cnt"),
                    )
                    .where(
                        job_snapshots.c.snapshot_date == latest_snapshot,
                        job_snapshots.c.location.is_not(None),
                        func.trim(job_snapshots.c.location) != "",
                    )
                    .group_by(job_snapshots.c.location)
                    .order_by(desc("cnt"), asc(job_snapshots.c.location))
                    .limit(12)
                ).all()
                top_locations = [str(row[0]).strip() for row in loc_rows if row[0]]
            sources = sorted({str(s).removesuffix(":simulated") for s in raw_sources if s})

        with self.engine.connect() as connection:
            tracked_skills = connection.execute(
                select(func.count()).select_from(skill_trends)
            ).scalar_one()
            computed_at = connection.execute(select(func.max(skill_trends.c.computed_at))).scalar()
            status_counts = dict(
                connection.execute(
                    select(skill_trends.c.status, func.count()).group_by(skill_trends.c.status)
                ).all()
            )

        return {
            "total_records": total_records,
            "distinct_jobs": distinct_jobs,
            "tech_records": tech_records,
            "snapshot_count": snapshot_count,
            "real_records": real_records,
            "simulated_records": simulated_records,
            "tracked_skills": tracked_skills,
            "rising_skills": status_counts.get("rising", 0),
            "stable_skills": status_counts.get("stable", 0),
            "declining_skills": status_counts.get("declining", 0),
            "latest_snapshot": latest_snapshot,
            "computed_at": computed_at,
            "sources": sources,
            "top_locations": top_locations,
        }
