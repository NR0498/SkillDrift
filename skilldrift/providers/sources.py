from __future__ import annotations

import hashlib
import logging
from typing import Any, Protocol

import requests

from skilldrift.config import Settings
from skilldrift.skills import is_tech_role
from skilldrift.text import sanitize_http_url, strip_html

logger = logging.getLogger(__name__)


class JobProvider(Protocol):
    name: str

    def fetch(self, session: requests.Session, settings: Settings) -> list[dict[str, Any]]: ...


def _normalize_location(raw_location: Any, default: str = "Worldwide") -> str:
    if isinstance(raw_location, list):
        parts = [strip_html(str(item), 120) for item in raw_location if item]
        cleaned = ", ".join(part for part in parts if part)
    else:
        cleaned = strip_html(str(raw_location or ""), 200)
    return cleaned or default


def _make_job_record(
    *,
    source: str,
    source_id: str,
    title: str,
    company: str,
    tags: str,
    description: str,
    source_url: Any,
    location: Any = "Worldwide",
    is_remote: bool = True,
) -> dict[str, Any]:
    clean_title = strip_html(title, 500)
    clean_company = strip_html(company, 500)
    clean_tags = strip_html(tags, 1000)
    clean_description = strip_html(description, 10_000)
    clean_location = _normalize_location(location, default="Worldwide" if is_remote else "")
    return {
        "id": hashlib.sha256(f"{source}:{source_id}".encode()).hexdigest(),
        "title": clean_title,
        "company": clean_company,
        "tags": clean_tags,
        "description": clean_description,
        "source": source,
        "source_url": sanitize_http_url(source_url),
        "location": clean_location,
        "is_remote": bool(is_remote),
        "is_tech_role": is_tech_role(clean_title, clean_tags, clean_description),
    }


class RemoteOKProvider:
    name = "remoteok"

    def fetch(self, session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
        logger.info("Fetching RemoteOK jobs")
        response = session.get(
            settings.remoteok_url,
            headers={"User-Agent": settings.remoteok_user_agent, "Accept": "application/json"},
            timeout=(5, 30),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("RemoteOK response was not a JSON list")

        jobs: list[dict[str, Any]] = []
        for raw in payload:
            if not isinstance(raw, dict) or not raw.get("position"):
                continue
            source_id = str(raw.get("id") or raw.get("url") or raw["position"])
            tags = ", ".join(str(tag) for tag in raw.get("tags", []) if tag)
            jobs.append(
                _make_job_record(
                    source=self.name,
                    source_id=source_id,
                    title=str(raw.get("position", "")),
                    company=str(raw.get("company", "")),
                    tags=tags,
                    description=str(raw.get("description", "")),
                    source_url=raw.get("url"),
                    location=raw.get("location") or "Worldwide",
                    is_remote=True,
                )
            )
        logger.info("Fetched %s jobs from RemoteOK", len(jobs))
        return jobs


class RemotiveProvider:
    name = "remotive"

    def fetch(self, session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
        logger.info("Fetching Remotive jobs")
        response = session.get(
            settings.remotive_url,
            headers={"User-Agent": settings.remoteok_user_agent, "Accept": "application/json"},
            timeout=(5, 30),
        )
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(raw_jobs, list):
            raise ValueError("Remotive response missing 'jobs' list")

        jobs: list[dict[str, Any]] = []
        for raw in raw_jobs:
            if not isinstance(raw, dict) or not raw.get("title"):
                continue
            source_id = str(raw.get("id") or raw.get("url") or raw["title"])
            tags = ", ".join(str(tag) for tag in raw.get("tags", []) if tag)
            jobs.append(
                _make_job_record(
                    source=self.name,
                    source_id=source_id,
                    title=str(raw.get("title", "")),
                    company=str(raw.get("company_name", "")),
                    tags=tags,
                    description=str(raw.get("description", "")),
                    source_url=raw.get("url"),
                    location=raw.get("candidate_required_location") or "Worldwide",
                    is_remote=True,
                )
            )
        logger.info("Fetched %s jobs from Remotive", len(jobs))
        return jobs


class ArbeitnowProvider:
    name = "arbeitnow"

    def fetch(self, session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
        logger.info("Fetching Arbeitnow jobs")
        response = session.get(
            settings.arbeitnow_url,
            headers={"User-Agent": settings.remoteok_user_agent, "Accept": "application/json"},
            timeout=(5, 30),
        )
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_jobs, list):
            raise ValueError("Arbeitnow response missing 'data' list")

        jobs: list[dict[str, Any]] = []
        for raw in raw_jobs:
            if not isinstance(raw, dict) or not raw.get("title"):
                continue
            source_id = str(raw.get("slug") or raw.get("url") or raw["title"])
            tags = ", ".join(str(tag) for tag in raw.get("tags", []) if tag)
            is_remote = bool(raw.get("remote", False))
            loc = raw.get("location") or ("Worldwide" if is_remote else "Germany")
            jobs.append(
                _make_job_record(
                    source=self.name,
                    source_id=source_id,
                    title=str(raw.get("title", "")),
                    company=str(raw.get("company_name", "")),
                    tags=tags,
                    description=str(raw.get("description", "")),
                    source_url=raw.get("url"),
                    location=loc,
                    is_remote=is_remote,
                )
            )
        logger.info("Fetched %s jobs from Arbeitnow", len(jobs))
        return jobs


class HimalayasProvider:
    name = "himalayas"

    def fetch(self, session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
        logger.info("Fetching Himalayas jobs")
        response = session.get(
            settings.himalayas_url,
            headers={"User-Agent": settings.remoteok_user_agent, "Accept": "application/json"},
            timeout=(5, 30),
        )
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(raw_jobs, list):
            raise ValueError("Himalayas response missing 'jobs' list")

        jobs: list[dict[str, Any]] = []
        for raw in raw_jobs:
            if not isinstance(raw, dict) or not raw.get("title"):
                continue
            source_id = str(raw.get("guid") or raw.get("applicationLink") or raw["title"])
            categories = raw.get("categories") or []
            tags = ", ".join(str(tag) for tag in categories if tag)
            restrictions = raw.get("locationRestrictions") or []
            loc = restrictions if restrictions else "Worldwide"
            jobs.append(
                _make_job_record(
                    source=self.name,
                    source_id=source_id,
                    title=str(raw.get("title", "")),
                    company=str(raw.get("companyName", "")),
                    tags=tags,
                    description=str(raw.get("description") or raw.get("excerpt") or ""),
                    source_url=raw.get("applicationLink") or raw.get("guid"),
                    location=loc,
                    is_remote=True,
                )
            )
        logger.info("Fetched %s jobs from Himalayas", len(jobs))
        return jobs


class JobicyProvider:
    name = "jobicy"

    def fetch(self, session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
        logger.info("Fetching Jobicy jobs")
        response = session.get(
            settings.jobicy_url,
            headers={"User-Agent": settings.remoteok_user_agent, "Accept": "application/json"},
            timeout=(5, 30),
        )
        response.raise_for_status()
        payload = response.json()
        raw_jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(raw_jobs, list):
            raise ValueError("Jobicy response missing 'jobs' list")

        jobs: list[dict[str, Any]] = []
        for raw in raw_jobs:
            if not isinstance(raw, dict) or not raw.get("jobTitle"):
                continue
            source_id = str(raw.get("id") or raw.get("url") or raw["jobTitle"])
            industry = raw.get("jobIndustry") or []
            tags = (
                ", ".join(str(x) for x in industry if x)
                if isinstance(industry, list)
                else str(industry)
            )
            jobs.append(
                _make_job_record(
                    source=self.name,
                    source_id=source_id,
                    title=str(raw.get("jobTitle", "")),
                    company=str(raw.get("companyName", "")),
                    tags=tags,
                    description=str(raw.get("jobDescription") or raw.get("jobExcerpt") or ""),
                    source_url=raw.get("url"),
                    location=raw.get("jobGeo") or "Worldwide",
                    is_remote=True,
                )
            )
        logger.info("Fetched %s jobs from Jobicy", len(jobs))
        return jobs


PROVIDER_REGISTRY: dict[str, type[JobProvider]] = {
    "remoteok": RemoteOKProvider,
    "remotive": RemotiveProvider,
    "arbeitnow": ArbeitnowProvider,
    "himalayas": HimalayasProvider,
    "jobicy": JobicyProvider,
}


def build_providers(names: list[str] | None = None) -> list[JobProvider]:
    selected = names if names is not None else list(PROVIDER_REGISTRY.keys())
    providers: list[JobProvider] = []
    for name in selected:
        cls = PROVIDER_REGISTRY.get(name.strip().lower())
        if cls is None:
            logger.warning("Ignoring unknown job provider '%s'", name)
            continue
        providers.append(cls())
    return providers
