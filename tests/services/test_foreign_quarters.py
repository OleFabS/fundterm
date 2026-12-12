import asyncio

import pytest

from fundterm.services.company_ratios import ratio_rows, reporting_periods
from fundterm.services.foreign_quarters import date_quarter_rows, extract_quarter_metrics
from fundterm.services.valuation import FiledFundamentals, SecurityRatio, Valuation


def release_html(
    *,
    title: str = "Third Quarter Results",
    quarter_heading: str = "3Q26<br/>Amount<sup>a</sup>",
    prior_heading: str = "3Q25<br/>Amount",
    unit_line: str = "(Unit: NT$ million, except for EPS)",
    revenue: str = "1,200,000",
    prior_revenue: str = "900,000",
    eps_label: str = "EPS (NT$)",
    eps: str = "25.50<sup>b</sup>",
    prior_eps: str = "18.10<sup>c</sup>",
    prose_eps: str = "diluted earnings per share of NT$25.50 (US$4.00 per ADR unit)",
    quarter_text: str = "third quarter ended September 30, 2026",
) -> str:
    return f"""
    <html><body>
      <p>Synthetic Corp Reports {title}</p>
      <p>Synthetic Corp announced consolidated revenue of NT$1,200.00 billion,
      net income of NT$600.00 billion, and {prose_eps} for the {quarter_text}.
      In US dollars, third quarter revenue was $37.50 billion.</p>
      <p>{unit_line}</p>
      <table>
        <tr>
          <td></td>
          <td>{quarter_heading}</td>
          <td>{prior_heading}</td>
          <td>YoY Inc. %</td>
        </tr>
        <tr>
          <td>Net sales</td>
          <td>{revenue}</td>
          <td>{prior_revenue}</td>
          <td>33.3</td>
        </tr>
        <tr>
          <td>Net income</td>
          <td>600,000</td>
          <td>450,000</td>
          <td>33.3</td>
        </tr>
        <tr>
          <td>{eps_label}</td>
          <td>{eps}</td>
          <td>{prior_eps}</td>
          <td>40.9</td>
        </tr>
      </table>
    </body></html>
    """


def test_extracts_reporting_currency_revenue_and_ordinary_eps_ignoring_adr_usd():
    metrics = extract_quarter_metrics(release_html(), "2026-09-30", "2026-Q3", "TWD")
    assert metrics == {
        "revenue": 1_200_000_000_000.0,
        "eps_diluted": 25.5,
    }


def test_rejects_mismatched_currency_adr_only_and_missing_scale():
    usd_table = release_html(
        unit_line="(Unit: US$ million, except for EPS)",
        eps_label="EPS (US$)",
        prose_eps="diluted earnings per share of US$4.00 per ADR unit",
    )
    assert extract_quarter_metrics(usd_table, "2026-09-30", "2026-Q3", "TWD") == {}

    adr_eps = release_html(eps_label="EPS per ADR (NT$)")
    assert extract_quarter_metrics(adr_eps, "2026-09-30", "2026-Q3", "TWD") == {
        "revenue": 1_200_000_000_000.0,
    }

    no_scale = release_html(unit_line="(Unit: NT$, except for EPS)")
    assert extract_quarter_metrics(no_scale, "2026-09-30", "2026-Q3", "TWD") == {
        "eps_diluted": 25.5,
    }

    non_diluted_only = release_html(
        eps_label="Basic EPS (NT$)",
        prose_eps="basic earnings per share of NT$25.50",
    )
    assert extract_quarter_metrics(non_diluted_only, "2026-09-30", "2026-Q3", "TWD") == {
        "revenue": 1_200_000_000_000.0,
    }


def test_date_quarter_rows_fills_only_missing_revenue_and_eps():
    html_q3 = release_html()
    html_q2 = release_html(
        title="Second Quarter Results",
        quarter_heading="2Q26<br/>Amount<sup>a</sup>",
        prior_heading="2Q25<br/>Amount",
        revenue="1,100,000",
        eps="22.00<sup>b</sup>",
        prose_eps="diluted earnings per share of NT$22.00 (US$3.50 per ADR unit)",
        quarter_text="second quarter ended June 30, 2026",
    )
    base = "https://www.sec.gov/Archives/edgar/data/1046179"
    q2_dir = f"{base}/000104617926000451"
    q3_dir = f"{base}/000104617926000726"
    q2_href = "/Archives/edgar/data/1046179/000104617926000451/q2.htm"
    q3_href = "/Archives/edgar/data/1046179/000104617926000726/q3.htm"
    docs = {
        f"{q2_dir}/0001046179-26-000451-index.html": (
            f'<table><tr><td>1</td><td>Ex</td><td><a href="{q2_href}">q2.htm</a></td>'
            "<td>EX-99.1</td></tr></table>"
        ),
        f"{q2_dir}/q2.htm": html_q2,
        f"{q3_dir}/0001046179-26-000726-index.html": (
            f'<table><tr><td>1</td><td>Ex</td><td><a href="{q3_href}">q3.htm</a></td>'
            "<td>EX-99.1</td></tr></table>"
        ),
        f"{q3_dir}/q3.htm": html_q3,
    }

    class FakeService:
        async def _filing_document(self, kind: str, url: str) -> str:
            return docs.get(url, "")

    company = {
        "cik": "0001046179",
        "fiscal_year_end": "1231",
        "filings": [
            {
                "form": "6-K",
                "accessionNumber": "0001046179-26-000451",
                "filingDate": "2026-07-16",
                "reportDate": "2026-07-16",
                "primaryDocument": "q2.htm",
            },
            {
                "form": "6-K",
                "accessionNumber": "0001046179-26-000726",
                "filingDate": "2026-10-15",
                "reportDate": "2026-10-15",
                "primaryDocument": "q3.htm",
            },
        ],
    }
    yahoo_rows = [
        {
            "metric": "net_income",
            "statement": "income",
            "period": "quarter",
            "end": "2026-06-30",
            "value": 500_000_000_000.0,
            "unit": "TWD",
            "source": "Yahoo",
        },
        {
            "metric": "revenue",
            "statement": "income",
            "period": "quarter",
            "end": "2026-06-30",
            "value": 1_095_000_000_000.0,
            "unit": "TWD",
            "source": "Yahoo",
        },
        {
            "metric": "net_income",
            "statement": "income",
            "period": "quarter",
            "end": "2026-09-30",
            "value": 600_000_000_000.0,
            "unit": "TWD",
            "source": "Yahoo",
        },
    ]

    dated = asyncio.run(date_quarter_rows(FakeService(), company, yahoo_rows, [], "TWD"))
    by_key = {(row["end"], row["metric"]): row for row in dated}

    # Existing Yahoo revenue on Q2 must not be overwritten.
    assert by_key[("2026-06-30", "revenue")]["value"] == 1_095_000_000_000.0
    assert by_key[("2026-06-30", "revenue")]["source"] == "Yahoo"
    # Missing Q2 EPS is filled from the matched 6-K.
    assert by_key[("2026-06-30", "eps_diluted")]["value"] == 22.0
    assert by_key[("2026-06-30", "eps_diluted")]["source"] == "SEC · Form 6-K"
    assert by_key[("2026-06-30", "eps_diluted")]["filed"] == "2026-07-16"
    assert by_key[("2026-06-30", "eps_diluted")]["unit"] == "TWD/shares"

    # Both missing Q3 revenue and EPS are filled from the matched 6-K.
    assert by_key[("2026-09-30", "revenue")]["value"] == 1_200_000_000_000.0
    assert by_key[("2026-09-30", "revenue")]["source"] == "SEC · Form 6-K"
    assert by_key[("2026-09-30", "revenue")]["filed"] == "2026-10-15"
    assert by_key[("2026-09-30", "revenue")]["unit"] == "TWD"
    assert by_key[("2026-09-30", "eps_diluted")]["value"] == 25.5
    assert by_key[("2026-09-30", "eps_diluted")]["accessions"] == ["0001046179-26-000726"]


def test_four_consecutive_6k_quarters_drive_ltm_and_as_of_valuation_in_twd():
    raw = {
        "facts": {
            "ifrs-full": {
                "Revenue": {
                    "units": {
                        "TWD": [
                            {
                                "start": "2025-01-01",
                                "end": "2025-12-31",
                                "val": 3_600_000_000_000.0,
                                "form": "20-F",
                                "filed": "2026-04-10",
                                "accn": "0001046179-26-000100",
                            }
                        ]
                    }
                },
                "DilutedEarningsLossPerShare": {
                    "units": {
                        "TWD/shares": [
                            {
                                "start": "2025-01-01",
                                "end": "2025-12-31",
                                "val": 60.0,
                                "form": "20-F",
                                "filed": "2026-04-10",
                                "accn": "0001046179-26-000100",
                            }
                        ]
                    }
                },
                "Equity": {
                    "units": {
                        "TWD": [
                            {
                                "end": "2025-12-31",
                                "val": 4_000_000_000_000.0,
                                "form": "20-F",
                                "filed": "2026-04-10",
                                "accn": "0001046179-26-000100",
                            }
                        ]
                    }
                },
                "CashAndCashEquivalents": {
                    "units": {
                        "TWD": [
                            {
                                "end": "2025-12-31",
                                "val": 1_500_000_000_000.0,
                                "form": "20-F",
                                "filed": "2026-04-10",
                                "accn": "0001046179-26-000100",
                            }
                        ]
                    }
                },
                "Borrowings": {
                    "units": {
                        "TWD": [
                            {
                                "end": "2025-12-31",
                                "val": 500_000_000_000.0,
                                "form": "20-F",
                                "filed": "2026-04-10",
                                "accn": "0001046179-26-000100",
                            }
                        ]
                    }
                },
            },
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            {
                                "end": "2025-12-31",
                                "val": 25_000_000_000.0,
                                "form": "20-F",
                                "filed": "2026-04-10",
                                "accn": "0001046179-26-000100",
                            }
                        ]
                    }
                }
            },
        }
    }
    quarters = [
        ("2025-12-31", "2026-01-15", 1_000_000_000_000.0, 20.0),
        ("2026-03-31", "2026-04-16", 1_100_000_000_000.0, 22.0),
        ("2026-06-30", "2026-07-16", 1_200_000_000_000.0, 24.0),
        ("2026-09-30", "2026-10-15", 1_300_000_000_000.0, 26.0),
    ]
    quarter_rows = []
    for end, filed, rev, eps in quarters:
        quarter_rows.extend(
            [
                {
                    "metric": "revenue",
                    "statement": "income",
                    "period": "quarter",
                    "end": end,
                    "filed": filed,
                    "value": rev,
                    "unit": "TWD",
                    "source": "SEC · Form 6-K",
                    "accessions": [f"acc-{end}"],
                },
                {
                    "metric": "eps_diluted",
                    "statement": "income",
                    "period": "quarter",
                    "end": end,
                    "filed": filed,
                    "value": eps,
                    "unit": "TWD/shares",
                    "source": "SEC · Form 6-K",
                    "accessions": [f"acc-{end}"],
                },
                {
                    "metric": "cash_and_investments",
                    "statement": "balance",
                    "period": "instant",
                    "end": end,
                    "filed": filed,
                    "value": 2_000_000_000_000.0,
                    "unit": "TWD",
                    "source": "Yahoo",
                },
                {
                    "metric": "debt",
                    "statement": "balance",
                    "period": "instant",
                    "end": end,
                    "filed": filed,
                    "value": 1_000_000_000_000.0,
                    "unit": "TWD",
                    "source": "Yahoo",
                },
                {
                    "metric": "shares_outstanding",
                    "statement": "balance",
                    "period": "instant",
                    "end": end,
                    "filed": filed,
                    "value": 25_000_000_000.0,
                    "unit": "shares",
                    "source": "Yahoo",
                },
            ]
        )

    # Price: 300 USD per ADR, FX: 30 TWD/USD, 5 ordinary shares per ADR -> 1,800 TWD/ordinary share.
    # Market cap = 1,800 * 25e9 = 45e12 TWD. Net debt = -1e12 TWD -> EV = 44e12 TWD.
    # LTM revenue (Q4 25..Q3 26) = 4.6e12 TWD. LTM EPS = 92.0 TWD/share.
    quotes = {
        "currency": "USD",
        "points": [
            {"time": "2026-09-30", "value": 300.0},
            {"time": "2026-10-14", "value": 300.0},
            {"time": "2026-10-15", "value": 300.0},
        ],
        "splits": [],
        "dividends": [],
    }
    fx = {
        "currency": "TWD",
        "points": [
            {"time": "2026-09-30", "value": 30.0},
            {"time": "2026-10-14", "value": 30.0},
            {"time": "2026-10-15", "value": 30.0},
        ],
    }
    security = [SecurityRatio(filed="2026-04-10", shares=5.0, source="SEC · 20-F")]
    val = Valuation(
        FiledFundamentals(raw, "1231"),
        quotes,
        fx,
        security,
        foreign=True,
        quarter_rows=quarter_rows,
    )

    # On Oct 14 (before Q3 6-K filed Oct 15), Q3 2026 is not yet available (no look-ahead).
    # Only 3 quarters are filed, so Q3 2026 cannot leak into LTM valuation early.
    assert val.cell("pe", "2026-10-14")["value"] is None

    # On Oct 15 (Q3 6-K filed), all 4 consecutive quarters sum to LTM.
    assert val.cell("pe", "2026-10-15")["value"] == pytest.approx(1800.0 / 92.0)
    assert val.cell("price_sales", "2026-10-15")["value"] == pytest.approx(45e12 / 4.6e12)
    assert val.cell("ev_sales", "2026-10-15")["value"] == pytest.approx(44e12 / 4.6e12)

    # Historical LTM column for 2026-09-30 matches as well.
    periods = reporting_periods(val, "2026-10-15")
    ltm = {row["key"]: row["cells"][0] for row in ratio_rows(periods, val, "ltm", ["2026-09-30"])}
    assert ltm["pe"]["value"] == pytest.approx(1800.0 / 92.0)
    assert ltm["price_sales"]["value"] == pytest.approx(45e12 / 4.6e12)
    assert ltm["ev_sales"]["value"] == pytest.approx(44e12 / 4.6e12)
