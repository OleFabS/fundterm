import asyncio

import pytest

from fundterm.db.cache import SingleFlight


def test_singleflight_collapses_simultaneous_requests():
    async def scenario():
        flight = SingleFlight()
        count = 0

        async def load():
            nonlocal count
            count += 1
            await asyncio.sleep(0.01)
            return {"ticker": "NFLX"}

        results = await asyncio.gather(*(flight.run("NFLX", load) for _ in range(20)))
        assert count == 1
        assert all(row["ticker"] == "NFLX" for row in results)

    asyncio.run(scenario())


def test_persistence_migration_and_cache(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository

    path = tmp_path / "test.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE schema_version (version INTEGER)")
    conn.execute("INSERT INTO schema_version VALUES (0)")
    conn.close()
    repo = Repository(path)
    repo.put("companies", "NFLX", {"name": "Netflix"}, "SEC", now=100)
    assert repo.get("companies", "NFLX", ttl=20, now=110).fresh
    assert not repo.get("companies", "NFLX", ttl=20, now=121).fresh
    repo.set_watchlist("NFLX", True)
    repo.close()
    repo = Repository(path)
    assert repo.get("companies", "NFLX").value["name"] == "Netflix"
    assert repo.watchlist() == ["NFLX"]
    assert repo.version == 3
    repo.close()


def test_upgrade_from_v1_keeps_populated_data(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository

    path = tmp_path / "upgrade.duckdb"
    repo = Repository(path)
    repo.put("companies", "NFLX", {"name": "Netflix"}, "SEC", now=100)
    repo.set_watchlist("NFLX", True)
    repo.close()
    conn = duckdb.connect(str(path))
    conn.execute("DROP TABLE kpi_values")
    conn.execute("DROP TABLE consensus_snapshots")
    conn.execute("UPDATE schema_version SET version = 1")
    conn.close()
    repo = Repository(path)
    assert repo.version == 3
    assert repo.get("companies", "NFLX").value["name"] == "Netflix"
    assert repo.watchlist() == ["NFLX"]
    repo.close()
