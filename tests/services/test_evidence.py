from pathlib import Path

import pytest

from fundterm.services.evidence import locate_evidence


def test_locates_and_highlights_ixbrl_fact_with_scale_and_strips_scripts() -> None:
    html = """
    <html>
      <head><script>alert('xss')</script></head>
      <body>
        <p>Introductory paragraph.</p>
        <table>
          <tr><th>Metric</th><th>2025</th><th>2024</th></tr>
          <tr>
            <td>Revenue</td>
            <td onclick="evil()">
              <ix:nonFraction name="us-gaap:Revenues" scale="6">39,001</ix:nonFraction>
            </td>
            <td><ix:nonFraction name="us-gaap:Revenues" scale="6">33,723</ix:nonFraction></td>
          </tr>
        </table>
      </body>
    </html>
    """
    result = locate_evidence(html, tag="us-gaap:Revenues", value=39_001_000_000, label="Revenue")

    assert result.matched is True
    assert result.match_kind == "ixbrl_tag"
    assert "fundterm-highlight" in result.excerpt_html
    assert "39,001" in result.excerpt_html
    assert "<script" not in result.excerpt_html.lower()
    assert "onclick" not in result.excerpt_html.lower()
    assert "alert(" not in result.excerpt_html


def test_locates_and_highlights_kpi_quote_in_original_table_and_prose() -> None:
    html = """
    <html><body>
      <p>Summary of third quarter results.</p>
      <p>Paid memberships grew to 282.7 million in Q3 2026.</p>
      <table>
        <tr><td>Trips (in millions)</td><td>2,868</td></tr>
      </table>
    </body></html>
    """
    prose = locate_evidence(html, quote="Paid memberships grew to 282.7 million in Q3 2026.")
    assert prose.matched is True
    assert prose.match_kind == "quote"
    assert "fundterm-highlight" in prose.excerpt_html
    assert "282.7 million" in prose.excerpt_html

    table_hit = locate_evidence(html, quote="Trips (in millions) 2,868")
    assert table_hit.matched is True
    assert table_hit.match_kind == "quote"
    assert "fundterm-highlight" in table_hit.excerpt_html
    assert "2,868" in table_hit.excerpt_html


def test_falls_back_to_cell_match_when_not_ixbrl() -> None:
    html = """
    <html><body>
      <table>
        <tr><th>Line item</th><th>Q3 2026</th></tr>
        <tr><td>Operating income</td><td>14,250</td></tr>
        <tr><td>Net income</td><td>11,800</td></tr>
      </table>
    </body></html>
    """
    result = locate_evidence(html, value=14_250_000_000, label="Operating income")
    assert result.matched is True
    assert result.match_kind == "cell"
    assert "fundterm-highlight" in result.excerpt_html
    assert "14,250" in result.excerpt_html


def test_returns_unmatched_sanitized_preview_when_not_found() -> None:
    html = '<html><body><p><a href="javascript:alert(1)">Safe text</a></p></body></html>'
    result = locate_evidence(html, quote="Nonexistent sentence 999")
    assert result.matched is False
    assert result.match_kind == "none"
    assert "javascript:" not in result.excerpt_html.lower()
    assert "Safe text" in result.excerpt_html


@pytest.mark.anyio
async def test_evidence_endpoint_fetches_caches_and_highlights_filing(tmp_path: Path) -> None:
    import httpx

    from fundterm.app import create_app
    from fundterm.config import Identity
    from fundterm.db.repo import Repository
    from fundterm.services.company import CompanyService

    app = create_app(tmp_path)
    app.state.config.save(Identity(name="Test User", email="test@example.com"))
    repo = Repository(tmp_path / "fundterm.duckdb")
    filing_url = (
        "https://www.sec.gov/Archives/edgar/data/1065280/000106528026000010/nflx-20251231.htm"
    )
    repo.put(
        "company",
        "0001065280",
        {
            "ticker": "NFLX",
            "name": "Netflix, Inc.",
            "cik": "0001065280",
            "exchange": "Nasdaq",
            "foreign_issuer": False,
            "filings": [
                {
                    "accessionNumber": "0001065280-26-000010",
                    "form": "10-K",
                    "filingDate": "2026-01-25",
                    "url": filing_url,
                }
            ],
            "financials": {"values": [], "source": "SEC"},
        },
        "SEC",
    )

    fetches = 0

    class FakeSec:
        async def get(self, url: str) -> httpx.Response:
            nonlocal fetches
            fetches += 1
            assert url == filing_url
            return httpx.Response(
                200,
                text=(
                    "<html><body><table><tr><td>Revenues</td>"
                    '<td><ix:nonFraction name="us-gaap:Revenues" scale="6">'
                    "45,183</ix:nonFraction></td>"
                    "</tr></table></body></html>"
                ),
            )

        async def close(self) -> None:
            return None

    class FakeCompanyService(CompanyService):
        async def company(self, ticker: str) -> dict:
            cached = self.repo.get("company", "0001065280")
            assert cached is not None
            return {**cached.value, "stale": False, "fetched_at": cached.fetched_at}

    app.state.company_service = FakeCompanyService(repo, FakeSec())  # type: ignore[arg-type]

    transport = httpx.ASGITransport(app=app)
    headers = {"host": "127.0.0.1:8000"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        first = await client.get(
            "/api/company/NFLX/evidence",
            params={
                "accession": "0001065280-26-000010",
                "tag": "us-gaap:Revenues",
                "value": 45_183_000_000,
                "label": "Revenue",
            },
            headers=headers,
        )
        assert first.status_code == 200
        body = first.json()
        assert body["matched"] is True
        assert body["match_kind"] == "ixbrl_tag"
        assert "fundterm-highlight" in body["excerpt_html"]
        assert body["url"] == filing_url
        assert fetches == 1

        # Second call hits DuckDB filing_html cache without calling SEC again.
        second = await client.get(
            "/api/company/NFLX/evidence",
            params={"accession": "0001065280-26-000010", "tag": "us-gaap:Revenues"},
            headers=headers,
        )
        assert second.status_code == 200
        assert fetches == 1

        missing = await client.get(
            "/api/company/NFLX/evidence",
            params={"accession": "0001065280-99-999999"},
            headers=headers,
        )
        assert missing.status_code == 404
    repo.close()
