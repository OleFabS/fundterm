from datetime import date

import pytest

from fundterm.services.company_ratios import ratio_rows, reporting_periods
from fundterm.services.valuation import FiledFundamentals, Valuation


def test_realized_forward_uses_four_later_reported_quarters():
    annual_end = "2024-12-31"
    quarters = [
        ("2025-03-31", "2025-04-25"),
        ("2025-06-30", "2025-07-26"),
        ("2025-09-30", "2025-10-26"),
        ("2025-12-31", "2026-01-30"),
    ]
    source = FiledFundamentals({}, "1231")
    source.currency = "USD"
    source.rows = [
        {
            "period": "quarter",
            "metric": metric,
            "end": end,
            "filed": filed,
            "value": value,
            "unit": unit,
            "source": "SEC",
        }
        for index, (end, filed) in enumerate(quarters)
        for metric, value, unit in (
            ("eps_diluted", index + 1, "USD/shares"),
            ("revenue", 100, "USD"),
        )
    ]
    market = {
        "currency": "USD",
        "points": [
            {"time": day, "value": 80}
            for day in (
                annual_end,
                "2025-01-02",
                "2025-04-01",
                "2026-02-02",
            )
        ],
    }
    val = Valuation(source, market, {}, as_of=date(2026, 2, 2))
    periods = reporting_periods(val, "2026-02-02")
    rows = {r["key"]: r for r in ratio_rows(periods, val, "annual", [annual_end, quarters[-1][0]])}
    pe = rows["forward_pe_realized"]["cells"]
    assert pe[0]["value"] == pytest.approx(8)
    eps = next(fact for fact in pe[0]["inputs"] if fact["key"] == "realized_eps")
    assert [fact["value"] for fact in eps["components"]] == [1, 2, 3, 4]
    assert pe[1]["value"] is None
    assert "four" in pe[1]["reason"]
    assert [point["end"] for point in val.series("forward_pe_realized")] == [
        annual_end,
        "2025-01-02",
    ]
    source.rows[-2]["filed"] = "2026-02-03"
    earlier = Valuation(source, market, {}, as_of=date(2026, 2, 2))
    assert earlier.series("forward_pe_realized") == []


def test_quarter_eps_reads_only_the_requested_quarter_in_a_release():
    from fundterm.services.realized_ratios import reported_quarter_eps

    html = """
    <table>
      <tr><td></td><td colspan="3">Three Months Ended December 31,</td>
          <td colspan="3">Twelve Months Ended December 31,</td></tr>
      <tr><td></td><td colspan="3">2025</td><td colspan="3">2025</td></tr>
      <tr><td>Diluted earnings per share</td><td>$</td><td>4.5</td><td></td>
          <td>$</td><td>11.5</td><td></td></tr>
    </table>"""
    assert reported_quarter_eps(html, "2025-12-31") == 4.5
    assert reported_quarter_eps(html, "2025-09-30") is None
