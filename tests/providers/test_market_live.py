import asyncio

import pytest
from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.config import Identity
from fundterm.db.repo import Repository
from fundterm.providers.yahoo import YahooProvider
from fundterm.services.market import MarketCache
from fundterm.services.news import news, news_providers, title_key


@pytest.mark.live
def test_nvda_analyst_api(tmp_path):
    app = create_app(tmp_path)
    # The analyst endpoint needs a configured app but does not make SEC requests.
    app.state.config.save(Identity(name="Fixture", email="fixture@example.org"))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        result = client.get("/api/company/NVDA/analysts")
    assert result.status_code == 200, result.text
    data = result.json()
    targets = data["targets"]
    assert 0 < targets["low"] <= targets["mean"] <= targets["high"]
    assert data["banks"] and data["rating_history"]
    for estimates in data["consensus"].values():
        for period in ("current_year", "next_year"):
            row = estimates[period]
            assert row["low"] <= row["average"] <= row["high"]
            assert row["analysts"] > 0
    print("NVDA targets:", targets)


@pytest.mark.live
def test_uber_news_is_recent_and_unique(tmp_path):
    from datetime import UTC, datetime, timedelta

    repo = Repository(tmp_path / "live.duckdb")
    try:
        result = asyncio.run(
            news(MarketCache(repo), news_providers(YahooProvider()), "UBER", "Uber Technologies")
        )
    finally:
        repo.close()
    articles = result["articles"]
    assert articles
    keys = {title_key(article["title"]) for article in articles}
    assert len(keys) == len(articles)
    dates = [datetime.fromisoformat(article["published_at"]) for article in articles]
    assert dates == sorted(dates, reverse=True)
    assert dates[0] > datetime.now(UTC) - timedelta(days=7)
    print(
        "UBER:",
        len(articles),
        "articles; newest",
        dates[0],
        "unavailable",
        result["unavailable_sources"],
    )
