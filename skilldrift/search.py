from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

import requests
from sqlalchemy import and_, case, desc, func, or_, select
from sqlalchemy.engine import Engine

from skilldrift.config import Settings, get_settings
from skilldrift.db import get_jobs_engine, job_snapshots
from skilldrift.text import repair_text, sanitize_http_url

logger = logging.getLogger(__name__)
_CIRCUIT_LOCK = threading.Lock()
_CIRCUIT_OPEN_UNTIL: dict[str, float] = {}

WORLDWIDE_KEYS = {"worldwide", "anywhere", "global", "everywhere", "remote"}
WORLDWIDE_SUBSTRINGS = (
    "worldwide",
    "anywhere",
    "global",
    "everywhere",
    "remote only",
    "remote job",
    "100% remote",
)

# Canonical country/region expansions safe for substring matching (ILIKE '%term%').
LOCATION_SUBSTRING_ALIASES: dict[str, tuple[str, ...]] = {
    "india": (
        "india",
        "bengaluru",
        "bangalore",
        "mumbai",
        "delhi",
        "hyderabad",
        "pune",
        "chennai",
        "kolkata",
        "noida",
        "gurugram",
        "gurgaon",
        "apac",
        "asia",
    ),
    "united states": (
        "united states",
        "usa",
        "u.s.",
        "us only",
        "us-only",
        "north america",
        "americas",
        "san francisco",
        "new york",
        "seattle",
        "austin",
        "boston",
        "chicago",
        "los angeles",
        "california",
        "texas",
    ),
    "united kingdom": (
        "united kingdom",
        "u.k.",
        "uk only",
        "uk-only",
        "england",
        "london",
        "manchester",
        "edinburgh",
        "bristol",
        "scotland",
        "britain",
        "emea",
    ),
    "germany": (
        "germany",
        "deutschland",
        "berlin",
        "munich",
        "münchen",
        "bavaria",
        "bayern",
        "hamburg",
        "frankfurt",
        "cologne",
        "köln",
        "stuttgart",
        "düsseldorf",
        "leipzig",
        "dach",
    ),
    "canada": (
        "canada",
        "toronto",
        "vancouver",
        "montreal",
        "ottawa",
        "calgary",
        "waterloo",
        "north america",
    ),
    "australia": (
        "australia",
        "sydney",
        "melbourne",
        "brisbane",
        "perth",
        "adelaide",
        "apac",
        "anz",
    ),
    "europe": (
        "europe",
        "eu only",
        "eu-only",
        "emea",
        "germany",
        "united kingdom",
        "france",
        "netherlands",
        "spain",
        "poland",
        "portugal",
        "ireland",
        "sweden",
        "switzerland",
        "austria",
        "belgium",
        "italy",
        "berlin",
        "london",
        "amsterdam",
        "paris",
    ),
    "france": ("france", "paris", "lyon", "marseille", "toulouse", "bordeaux", "europe"),
    "netherlands": (
        "netherlands",
        "nederland",
        "holland",
        "amsterdam",
        "rotterdam",
        "utrecht",
        "eindhoven",
        "europe",
    ),
    "spain": ("spain", "madrid", "barcelona", "valencia", "seville", "europe"),
    "singapore": ("singapore", "apac", "southeast asia"),
    "brazil": ("brazil", "brasil", "são paulo", "sao paulo", "rio de janeiro", "latam"),
    "japan": ("japan", "tokyo", "osaka", "apac"),
    "ireland": ("ireland", "dublin", "cork", "europe"),
    "poland": ("poland", "warsaw", "krakow", "kraków", "wroclaw", "europe"),
    "switzerland": ("switzerland", "zurich", "zürich", "geneva", "basel", "dach"),
    "sweden": ("sweden", "stockholm", "gothenburg", "europe"),
    "bengaluru": ("bengaluru", "bangalore"),
    "bangalore": ("bangalore", "bengaluru"),
}

LOCATION_SHORTCUTS: dict[str, str] = {
    "us": "united states",
    "usa": "united states",
    "u.s.": "united states",
    "u.s.a.": "united states",
    "america": "united states",
    "uk": "united kingdom",
    "u.k.": "united kingdom",
    "britain": "united kingdom",
    "great britain": "united kingdom",
    "in": "india",
    "de": "germany",
    "deutschland": "germany",
    "ca": "canada",
    "au": "australia",
    "eu": "europe",
    "fr": "france",
    "nl": "netherlands",
    "es": "spain",
    "sg": "singapore",
    "br": "brazil",
    "jp": "japan",
    "ie": "ireland",
    "pl": "poland",
    "ch": "switzerland",
    "se": "sweden",
}

# Exact-token codes matched safely at token boundaries rather than raw substrings.
EXACT_CODE_BY_CANONICAL: dict[str, tuple[str, ...]] = {
    "united states": ("us",),
    "united kingdom": ("uk",),
    "europe": ("eu",),
    "germany": ("de",),
    "canada": ("ca",),
    "australia": ("au",),
    "india": ("in",),
}


def expand_location_terms(location: str | None) -> tuple[list[str], tuple[str, ...], bool]:
    """Return (substring_terms, exact_codes, is_worldwide_request) for a location string."""
    cleaned = (location or "").strip().lower()
    if not cleaned:
        return [], (), False
    if cleaned in WORLDWIDE_KEYS:
        return list(WORLDWIDE_SUBSTRINGS), (), True

    canonical = LOCATION_SHORTCUTS.get(cleaned, cleaned)
    substrings = list(LOCATION_SUBSTRING_ALIASES.get(canonical, (canonical,)))
    if cleaned not in substrings and len(cleaned) >= 3:
        substrings.insert(0, cleaned)
    exact_codes = EXACT_CODE_BY_CANONICAL.get(canonical, ())
    return substrings, exact_codes, False


def _token_code_clause(column: Any, code: str) -> Any:
    return or_(
        func.lower(func.trim(func.coalesce(column, ""))) == code,
        column.ilike(f"{code},%"),
        column.ilike(f"%, {code}"),
        column.ilike(f"%,{code}"),
        column.ilike(f"%({code})%"),
        column.ilike(f"{code} %"),
        column.ilike(f"% {code}"),
    )


def _worldwide_clause() -> Any:
    loc_col = job_snapshots.c.location
    return and_(
        job_snapshots.c.is_remote.is_(True),
        or_(
            *(loc_col.ilike(f"%{term}%") for term in WORLDWIDE_SUBSTRINGS),
            func.lower(func.trim(func.coalesce(loc_col, ""))) == "remote",
            func.trim(func.coalesce(loc_col, "")) == "",
        ),
    )


def _escape_solr_phrase(value: str) -> str:
    return re.sub(r'(["\\])', r"\\\1", value)


def reset_solr_circuit() -> None:
    with _CIRCUIT_LOCK:
        _CIRCUIT_OPEN_UNTIL.clear()


class SearchUnavailable(RuntimeError):
    pass


def _normalize_solr_document(document: dict[str, Any]) -> dict[str, Any]:
    item = dict(document)
    for field in (
        "title",
        "company",
        "tags",
        "description",
        "location",
        "snapshot_date",
        "first_seen_date",
        "last_seen_date",
        "source",
        "source_url",
    ):
        value = item.get(field)
        if isinstance(value, list):
            value = value[0] if value else None
        if field in {"title", "company", "tags", "description", "location"}:
            value = repair_text(value)
        elif field == "source_url":
            value = sanitize_http_url(value)
        item[field] = value
    raw_remote = item.get("is_remote", True)
    if isinstance(raw_remote, list):
        raw_remote = raw_remote[0] if raw_remote else True
    item["is_remote"] = bool(raw_remote)
    return item


class SolrSearch:
    def __init__(
        self,
        settings: Settings | None = None,
        jobs_engine: Engine | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.jobs_engine = jobs_engine
        self._owns_session = session is None
        self.session = session or requests.Session()

    def _auth(self) -> tuple[str, str] | None:
        if self.settings.solr_username and self.settings.solr_password:
            password = self.settings.solr_password.get_secret_value()
            if password:
                return (self.settings.solr_username, password)
        return None

    def _jobs_engine(self) -> Engine:
        return self.jobs_engine or get_jobs_engine(self.settings)

    def close(self) -> None:
        if self._owns_session:
            self.session.close()

    def ping(self) -> bool:
        """Check Apache Solr availability directly without masking outages via DB fallback."""
        try:
            response = self.session.get(
                f"{self.settings.solr_url}/admin/ping",
                auth=self._auth(),
                timeout=self.settings.solr_timeout_seconds,
            )
            if response.ok:
                with _CIRCUIT_LOCK:
                    _CIRCUIT_OPEN_UNTIL.pop(self.settings.solr_url, None)
                return True
            return False
        except requests.RequestException:
            return False

    def database_fallback_available(self) -> bool:
        try:
            with self._jobs_engine().connect() as connection:
                connection.execute(select(1))
            return True
        except Exception:
            return False

    def _database_search(
        self,
        query: str,
        limit: int,
        offset: int = 0,
        location: str | None = None,
        include_remote: bool = True,
    ) -> dict[str, Any]:
        engine = self._jobs_engine()
        latest_snapshot = select(func.max(job_snapshots.c.snapshot_date)).scalar_subquery()
        fields = (
            job_snapshots.c.id,
            job_snapshots.c.title,
            job_snapshots.c.company,
            job_snapshots.c.tags,
            job_snapshots.c.description,
            job_snapshots.c.location,
            job_snapshots.c.is_remote,
            job_snapshots.c.snapshot_date,
            job_snapshots.c.source,
            job_snapshots.c.source_url,
        )

        cleaned_query = query.strip()
        filters: list[Any] = [job_snapshots.c.snapshot_date == latest_snapshot]
        order_clauses: list[Any] = []

        # Location filtering & local-first ranking
        substrings, exact_codes, is_worldwide = expand_location_terms(location)
        if is_worldwide:
            filters.append(_worldwide_clause())
        elif substrings or exact_codes:
            loc_col = job_snapshots.c.location
            local_parts = [loc_col.ilike(f"%{term}%") for term in substrings]
            local_parts.extend(_token_code_clause(loc_col, code) for code in exact_codes)
            local_match = or_(*local_parts)
            if include_remote:
                filters.append(or_(local_match, _worldwide_clause()))
                # Always rank local matches ahead of worldwide remote listings.
                order_clauses.append(case((local_match, 0), else_=1))
            else:
                filters.append(local_match)

        # Text query filtering
        if cleaned_query:
            if engine.dialect.name == "postgresql":
                search_vector = func.to_tsvector(
                    "english",
                    func.concat_ws(
                        " ",
                        func.coalesce(job_snapshots.c.title, ""),
                        func.coalesce(job_snapshots.c.company, ""),
                        func.coalesce(job_snapshots.c.tags, ""),
                        func.coalesce(job_snapshots.c.description, ""),
                    ),
                )
                ts_query = func.websearch_to_tsquery("english", cleaned_query)
                filters.append(search_vector.op("@@")(ts_query))
                order_clauses.append(desc(func.ts_rank_cd(search_vector, ts_query)))
            else:
                terms = [term for term in cleaned_query.lower().split() if term]
                searchable_columns = (
                    job_snapshots.c.title,
                    job_snapshots.c.company,
                    job_snapshots.c.tags,
                    job_snapshots.c.description,
                )
                for term in terms:
                    filters.append(
                        or_(*(column.ilike(f"%{term}%") for column in searchable_columns))
                    )
        else:
            # Prefer engineering/tech listings first for pure location browsing.
            order_clauses.append(case((job_snapshots.c.is_tech_role.is_(True), 0), else_=1))

        order_clauses.append(job_snapshots.c.title)
        where_clause = and_(*filters)

        with engine.connect() as connection:
            total = connection.execute(
                select(func.count()).select_from(job_snapshots).where(where_clause)
            ).scalar_one()
            rows = (
                connection.execute(
                    select(*fields)
                    .where(where_clause)
                    .order_by(*order_clauses)
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )

        items = []
        for row in rows:
            item = dict(row)
            for field in ("title", "company", "tags", "description", "location"):
                item[field] = repair_text(item.get(field))
            item["is_remote"] = bool(item.get("is_remote", True))
            item["source_url"] = sanitize_http_url(item.get("source_url"))
            items.append(item)

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "engine": "database_fallback",
            "items": items,
        }

    def _is_circuit_open(self) -> bool:
        with _CIRCUIT_LOCK:
            until = _CIRCUIT_OPEN_UNTIL.get(self.settings.solr_url, 0.0)
        return time.monotonic() < until

    def _trip_circuit(self) -> None:
        cooldown = max(float(self.settings.solr_circuit_cooldown_seconds), 0.0)
        if cooldown <= 0:
            return
        with _CIRCUIT_LOCK:
            _CIRCUIT_OPEN_UNTIL[self.settings.solr_url] = time.monotonic() + cooldown

    def _build_solr_location_params(
        self, location: str | None, include_remote: bool
    ) -> dict[str, Any]:
        substrings, exact_codes, is_worldwide = expand_location_terms(location)
        if not substrings and not exact_codes and not is_worldwide:
            return {}

        worldwide_q = "(" + " OR ".join(
            f'location:"{_escape_solr_phrase(term)}"' for term in (*WORLDWIDE_SUBSTRINGS, "remote")
        ) + ")"
        if is_worldwide:
            return {"fq": f"(is_remote:true AND {worldwide_q})"}

        local_terms = [
            f'location:"{_escape_solr_phrase(term)}"'
            for term in (*substrings, *exact_codes)
        ]
        local_q = "(" + " OR ".join(local_terms) + ")"
        if include_remote:
            return {
                "fq": f"({local_q} OR (is_remote:true AND {worldwide_q}))",
                "bq": f"{local_q}^5",
            }
        return {"fq": local_q}

    def search(
        self,
        query: str = "",
        limit: int = 20,
        offset: int = 0,
        location: str | None = None,
        include_remote: bool = True,
    ) -> dict[str, Any]:
        if self._is_circuit_open():
            try:
                return self._database_search(
                    query, limit, offset, location=location, include_remote=include_remote
                )
            except Exception as fallback_exc:
                logger.exception("Database search fallback failed (circuit open)")
                raise SearchUnavailable(
                    "Search service is temporarily unavailable"
                ) from fallback_exc

        cleaned_query = query.strip()
        params: dict[str, Any] = {
            "q": cleaned_query or "*:*",
            "q.op": "AND",
            "defType": "edismax",
            "qf": "title^4 company^3 tags^2 description",
            "rows": limit,
            "start": offset,
            "wt": "json",
            "fl": (
                "id,title,company,tags,description,location,is_remote,snapshot_date,"
                "first_seen_date,last_seen_date,source,source_url,score"
            ),
        }
        params.update(self._build_solr_location_params(location, include_remote))

        try:
            response = self.session.get(
                f"{self.settings.solr_url}/select",
                params=params,
                auth=self._auth(),
                timeout=self.settings.solr_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()["response"]
            return {
                "total": payload["numFound"],
                "limit": limit,
                "offset": offset,
                "engine": "solr",
                "items": [_normalize_solr_document(doc) for doc in payload["docs"]],
            }
        except (requests.RequestException, KeyError, ValueError) as exc:
            self._trip_circuit()
            logger.warning("Solr search failed; circuit tripped & using database fallback: %s", exc)
            try:
                return self._database_search(
                    query, limit, offset, location=location, include_remote=include_remote
                )
            except Exception as fallback_exc:
                logger.exception("Database search fallback failed")
                raise SearchUnavailable(
                    "Search service is temporarily unavailable"
                ) from fallback_exc
