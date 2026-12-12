from pathlib import Path

from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.config import Identity
from fundterm.db.repo import Repository
from fundterm.providers.sec.client import SecClient
from fundterm.services.company import COMPANY_TTL, CompanyService


def test_company_ttl_is_24_hours() -> None:
    assert COMPANY_TTL == 24 * 60 * 60


def test_refresh_endpoint_marks_company_records_stale_without_deleting(tmp_path: Path) -> None:
    now = 2_000_000.0
    repo = Repository(tmp_path / "fundterm.duckdb")
    identity = Identity(name="Test User", email="test@example.com")
    app = create_app(tmp_path)
    app.state.config.save(identity)
    app.state.company_service = CompanyService(
        repo,
        SecClient(lambda: identity),
        clock=lambda: now,
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        repo.put(
            "tickers",
            "all",
            [{"ticker": "NVDA", "cik": "0001045810", "name": "NVIDIA CORP", "exchange": "Nasdaq"}],
            "SEC",
            now=now,
        )
        repo.put(
            "company",
            "0001045810",
            {"cik": "0001045810", "name": "NVIDIA CORP"},
            "SEC",
            now=now,
        )
        repo.put("segments", "0001045810", {"blocks": []}, "SEC", now=now)
        repo.put("prices", "NVDA", {"current_price": 150.0, "points": []}, "Yahoo", now=now)

        response = client.post("/api/company/NVDA/refresh", json={})
        assert response.status_code == 200
        assert response.json() == {"ok": True}

        # Payloads are kept as stale fallbacks, but fetched_at is reset to 0.
        company_row = repo.get("company", "0001045810", ttl=COMPANY_TTL, now=now)
        segments_row = repo.get("segments", "0001045810", ttl=COMPANY_TTL, now=now)
        prices_row = repo.get("prices", "NVDA", ttl=900, now=now)
        assert company_row is not None and company_row.fresh is False
        assert segments_row is not None and segments_row.fresh is False
        assert prices_row is not None and prices_row.fresh is False
