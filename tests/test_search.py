from datetime import date
from unittest.mock import MagicMock

import pytest
import requests
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import indexer
from skilldrift.config import Settings
from skilldrift.db import job_snapshots
from skilldrift.search import (
    SearchUnavailable,
    SolrSearch,
    expand_location_terms,
    reset_solr_circuit,
)


def _memory_engine():
    reset_solr_circuit()
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_solr_ping_does_not_mask_outage_via_database():
    engine = _memory_engine()
    job_snapshots.create(engine)
    session = MagicMock()
    session.get.side_effect = requests.ConnectionError("Solr unreachable")

    search = SolrSearch(
        settings=Settings(solr_url="http://localhost:8983/solr/jobs_core"),
        jobs_engine=engine,
        session=session,
    )
    assert search.ping() is False
    assert search.database_fallback_available() is True


def test_solr_search_uses_basic_auth_pagination_and_sanitizes():
    reset_solr_circuit()
    session = MagicMock()
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = {
        "response": {
            "numFound": 42,
            "docs": [
                {
                    "id": "job-1",
                    "title": ["Python Engineer â€” Remote"],
                    "company": ["Acme"],
                    "tags": ["python"],
                    "description": ["FastAPI APIs"],
                    "source": ["remoteok"],
                    "source_url": ["javascript:alert(1)"],
                }
            ],
        }
    }
    session.get.return_value = resp

    cfg = Settings(
        solr_url="http://solr.internal:8983/solr/jobs_core",
        solr_username="skilldrift_query",
        solr_password=SecretStr("secret-pass"),
    )
    search = SolrSearch(settings=cfg, session=session)
    result = search.search("python", limit=10, offset=20)

    assert result["engine"] == "solr"
    assert result["total"] == 42
    assert result["offset"] == 20
    assert result["items"][0]["title"] == "Python Engineer — Remote"
    assert result["items"][0]["source_url"] is None
    _, call_kwargs = session.get.call_args
    assert call_kwargs["auth"] == ("skilldrift_query", "secret-pass")
    assert call_kwargs["params"]["start"] == 20


def test_database_fallback_search_and_pagination():
    engine = _memory_engine()
    job_snapshots.create(engine)
    with engine.begin() as conn:
        conn.execute(
            job_snapshots.insert(),
            [
                {
                    "id": f"job-{idx}",
                    "title": f"Python Engineer {idx}",
                    "company": "Acme",
                    "tags": "python",
                    "description": "FastAPI backend",
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remoteok",
                    "source_url": "https://example.com/ok",
                    "is_tech_role": True,
                }
                for idx in range(5)
            ],
        )

    session = MagicMock()
    session.get.side_effect = requests.Timeout("Solr timeout")
    search = SolrSearch(settings=Settings(), jobs_engine=engine, session=session)
    result = search.search("python", limit=2, offset=2)

    assert result["engine"] == "database_fallback"
    assert result["total"] == 5
    assert len(result["items"]) == 2
    assert result["offset"] == 2


def test_location_filtering_local_first_and_remote_toggle():
    subs, codes, is_ww = expand_location_terms("India")
    assert "bengaluru" in subs
    assert "in" in codes
    assert is_ww is False

    _, _, is_ww_true = expand_location_terms("Worldwide")
    assert is_ww_true is True

    engine = _memory_engine()
    job_snapshots.create(engine)
    with engine.begin() as conn:
        conn.execute(
            job_snapshots.insert(),
            [
                {
                    "id": "j-ww",
                    "title": "Alpha Python Remote",
                    "company": "GlobalCo",
                    "tags": "python",
                    "description": "Worldwide remote role",
                    "location": "Worldwide",
                    "is_remote": True,
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remoteok",
                    "source_url": "https://example.com/ww",
                    "is_tech_role": True,
                },
                {
                    "id": "j-in",
                    "title": "Zeta Python India",
                    "company": "IndiaCo",
                    "tags": "python",
                    "description": "Bengaluru backend role",
                    "location": "Bengaluru, India",
                    "is_remote": True,
                    "snapshot_date": date(2026, 6, 19),
                    "source": "himalayas",
                    "source_url": "https://example.com/in",
                    "is_tech_role": True,
                },
                {
                    "id": "j-us",
                    "title": "Beta Python US Only",
                    "company": "USCo",
                    "tags": "python",
                    "description": "US remote only",
                    "location": "USA Only",
                    "is_remote": True,
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remotive",
                    "source_url": "https://example.com/us",
                    "is_tech_role": True,
                },
                {
                    "id": "j-de",
                    "title": "Gamma Python Berlin",
                    "company": "DECo",
                    "tags": "python",
                    "description": "Berlin on-site",
                    "location": "Berlin, Germany",
                    "is_remote": False,
                    "snapshot_date": date(2026, 6, 19),
                    "source": "arbeitnow",
                    "source_url": "https://example.com/de",
                    "is_tech_role": True,
                },
            ],
        )

    session = MagicMock()
    session.get.side_effect = requests.Timeout("Solr down")
    search = SolrSearch(settings=Settings(), jobs_engine=engine, session=session)

    # Local India match must rank BEFORE Worldwide remote even though 'Alpha' < 'Zeta',
    # and USA Only / Berlin must be excluded!
    res_in = search.search("python", limit=10, location="India", include_remote=True)
    assert [item["id"] for item in res_in["items"]] == ["j-in", "j-ww"]

    # Local-only Germany (include_remote=False) excludes Worldwide remote
    res_de = search.search("python", limit=10, location="Germany", include_remote=False)
    assert [item["id"] for item in res_de["items"]] == ["j-de"]

    # Location-only browsing (empty query) works
    res_loc_only = search.search("", limit=10, location="Germany", include_remote=False)
    assert [item["id"] for item in res_loc_only["items"]] == ["j-de"]


def test_search_raises_when_solr_and_db_both_fail():
    reset_solr_circuit()
    session = MagicMock()
    session.get.side_effect = requests.ConnectionError("Solr down")
    bad_engine = MagicMock()
    bad_engine.dialect.name = "sqlite"
    bad_engine.connect.side_effect = RuntimeError("DB down")

    search = SolrSearch(settings=Settings(), jobs_engine=bad_engine, session=session)
    with pytest.raises(SearchUnavailable):
        search.search("python", limit=10)


def test_indexer_deduplicates_snapshots_and_prunes():
    engine = _memory_engine()
    job_snapshots.create(engine)
    with engine.begin() as conn:
        conn.execute(
            job_snapshots.insert(),
            [
                {
                    "id": "job-1",
                    "title": "Python Dev v1",
                    "company": "Acme",
                    "tags": "python",
                    "description": "Old text",
                    "snapshot_date": date(2026, 6, 17),
                    "source": "remoteok",
                    "source_url": "https://example.com/1",
                    "is_tech_role": True,
                },
                {
                    "id": "job-1",
                    "title": "Python Dev v2",
                    "company": "Acme",
                    "tags": "python",
                    "description": "Latest text",
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remoteok",
                    "source_url": "https://example.com/1",
                    "is_tech_role": True,
                },
            ],
        )

    fake_solr = MagicMock()
    count = indexer.index_jobs(
        batch_size=10,
        retention_days=30,
        settings=Settings(),
        engine=engine,
        solr_client=fake_solr,
    )
    assert count == 1
    added_docs = fake_solr.add.call_args[0][0]
    assert len(added_docs) == 1
    assert added_docs[0]["id"] == "job-1"
    assert added_docs[0]["title"] == "Python Dev v2"
    assert added_docs[0]["first_seen_date"] == "2026-06-17"
    assert added_docs[0]["last_seen_date"] == "2026-06-19"
    fake_solr.delete.assert_called_once()
    fake_solr.commit.assert_called_once()
