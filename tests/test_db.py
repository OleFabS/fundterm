import asyncio
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from fundterm.db.cache import SingleFlight


def test_large_fact_history_insert_keeps_database_writable(tmp_path):
    pytest.importorskip("duckdb")
    script = dedent("""
        import sys
        from pathlib import Path

        import duckdb

        sys.path.insert(0, sys.argv[2])
        from fundterm.db.repo import Repository

        path = Path(sys.argv[1])
        facts = [
            {"accn": str(index), "end": "2026-09-30", "val": index}
            for index in range(5_000)
        ]
        repo = Repository(path)
        repo.save_facts("0000000000", {"facts": {"test": {"tag": {"units": {"USD": facts}}}}})
        payload = "x" * 1_000_000
        for index in range(20):
            repo.put("test", str(index), payload, "SEC")
        cached = repo.get("test", "19")
        assert cached is not None and cached.value == payload
        repo.close()

        with duckdb.connect(str(path), read_only=True) as connection:
            assert connection.execute("SELECT count(*) FROM fact_history").fetchone() == (5_000,)
    """)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(tmp_path / "facts.duckdb"),
            str(Path(__file__).resolve().parents[1] / "src"),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, f"Child exited with {result.returncode}: {result.stderr}"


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


def test_singleflight_cancels_task_when_last_waiter_cancels():
    async def scenario():
        flight = SingleFlight()
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def load():
            started.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        waiter = asyncio.create_task(flight.run("BRK-A", load))
        await started.wait()
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        await asyncio.wait_for(cancelled.wait(), timeout=1.0)
        assert not flight.is_running("BRK-A")

        # Subsequent call after cancellation starts cleanly.
        async def reload():
            return {"ticker": "BRK-A"}

        assert await flight.run("BRK-A", reload) == {"ticker": "BRK-A"}

    asyncio.run(scenario())


def test_singleflight_keeps_task_alive_while_other_waiter_remains():
    async def scenario():
        flight = SingleFlight()
        started = asyncio.Event()
        release = asyncio.Event()
        cancelled = False

        async def load():
            nonlocal cancelled
            started.set()
            try:
                await release.wait()
                return {"ticker": "BRK-A"}
            except asyncio.CancelledError:
                cancelled = True
                raise

        first = asyncio.create_task(flight.run("BRK-A", load))
        second = asyncio.create_task(flight.run("BRK-A", load))
        await started.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert flight.is_running("BRK-A")
        release.set()
        assert await second == {"ticker": "BRK-A"}
        assert not cancelled

    asyncio.run(scenario())


def test_company_valuation_bounds_cover_concurrency_and_stops_on_cancel(tmp_path):
    pytest.importorskip("duckdb")
    from datetime import date
    from unittest.mock import AsyncMock

    from fundterm.db.repo import Repository
    from fundterm.services.company import CompanyService
    from fundterm.services.company_ratios import valuation_for
    from fundterm.services.valuation import MAX_FILING_CONCURRENCY

    async def scenario():
        repo = Repository(tmp_path / "valuation.duckdb")
        try:
            service = CompanyService(repo, AsyncMock())
            service.today = lambda: date(2026, 12, 15)  # type: ignore[method-assign]
            service.prices.valuation_market = AsyncMock(  # type: ignore[method-assign]
                return_value={
                    "currency": "USD",
                    "symbol": "BRK-A",
                    "points": [],
                    "dividends": [],
                    "splits": [],
                }
            )
            cik = "0001067983"
            repo.put("companyfacts", cik, {"facts": {}}, "SEC", now=1000.0)
            filings = [
                {
                    "accessionNumber": f"0001067983-{year:02d}-000001",
                    "form": "10-Q",
                    "filingDate": f"20{year:02d}-05-01",
                    "reportDate": f"20{year:02d}-03-31",
                    "isXBRL": 1,
                    "primaryDocument": "brk.htm",
                }
                for year in range(16, 27)
            ]
            company = {
                "ticker": "BRK-A",
                "cik": cik,
                "fetched_at": 1000.0,
                "foreign_issuer": False,
                "fiscal_year_end": "1231",
                "filings": filings,
                "filing_accessions": [f["accessionNumber"] for f in filings],
            }

            active = 0
            peak = 0
            calls = 0
            first_wave = asyncio.Event()
            gate = asyncio.Event()

            async def slow_instance(_cik: str, _filing: dict) -> dict:
                nonlocal active, peak, calls
                active += 1
                calls += 1
                peak = max(peak, active)
                if active == MAX_FILING_CONCURRENCY:
                    first_wave.set()
                try:
                    await gate.wait()
                    return {}
                finally:
                    active -= 1

            service._instance = slow_instance  # type: ignore[method-assign]

            task = asyncio.create_task(valuation_for(service, company))
            await asyncio.wait_for(first_wave.wait(), timeout=2.0)
            await asyncio.sleep(0.02)
            assert peak == MAX_FILING_CONCURRENCY
            assert calls == MAX_FILING_CONCURRENCY

            # Simulate navigating away (request aborted): remaining filings are never started.
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.sleep(0.02)
            assert active == 0
            assert calls == MAX_FILING_CONCURRENCY
        finally:
            repo.close()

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


def test_record_cache_stays_consistent_with_database(tmp_path):
    pytest.importorskip("duckdb")
    from fundterm.db import repo as repo_module
    from fundterm.db.repo import Repository

    path = tmp_path / "cache.duckdb"
    repo = Repository(path)
    assert repo.get("company", "0001") is None
    assert not repo.exists("company", "0001")
    repo.put("company", "0001", {"name": "A"}, "SEC", now=100)
    assert repo.exists("company", "0001")
    first = repo.get("company", "0001")
    first.value["name"] = "mutated"
    assert repo.get("company", "0001").value == {"name": "A"}

    repo.put("company", "0001", {"name": "B"}, "SEC", now=200)
    assert repo.get("company", "0001").value == {"name": "B"}
    assert repo.get("company", "0001").fetched_at == 200

    repo.put("prices", "AAA", [1], "Yahoo", now=300)
    repo.put("news:Yahoo", "AAA", [], "Yahoo", now=300)
    repo.put("tickers", "all", [], "SEC", now=300)
    repo.invalidate_company("0001", "AAA")
    assert repo.get("company", "0001").fetched_at == 0
    assert repo.get("prices", "AAA").fetched_at == 0
    assert repo.get("news:Yahoo", "AAA").fetched_at == 0
    assert repo.get("tickers", "all").fetched_at == 300
    repo.close()

    repo = Repository(path)
    assert repo.get("company", "0001").value == {"name": "B"}
    assert repo.get("company", "0001").fetched_at == 0
    assert repo.get("tickers", "all").fetched_at == 300
    repo.close()

    original = repo_module.RECORD_CACHE_BUDGET
    repo_module.RECORD_CACHE_BUDGET = 100
    try:
        repo = Repository(path)
        for index in range(10):
            repo.put("bulk", str(index), "x" * 20, "SEC")
        assert repo._records_size <= 100
        assert all(repo.get("bulk", str(index)).value == "x" * 20 for index in range(10))
        repo.close()
    finally:
        repo_module.RECORD_CACHE_BUDGET = original
