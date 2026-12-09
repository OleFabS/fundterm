from fundterm import text
from fundterm.services.charts import build_catalog


def test_ltm_per_share_rows_use_the_valuation_inputs_when_q4_is_unreported():
    end = "2026-09-30"
    annual = [
        {
            "metric": metric,
            "statement": "income",
            "period": "annual",
            "end": "2025-12-31",
            "unit": "USD/shares",
            "value": amount,
            "source": "SEC",
        }
        for metric, amount in (("eps_basic", 24), ("eps_diluted", 23), ("dividend_per_share", 2))
    ]
    finance = {"values": annual, "ltm": {"end": end, "values": []}}
    ratios = {
        "ltm": {
            end: {
                metric: {
                    "end": end,
                    "value": amount,
                    "unit": "USD/shares",
                    "source": "SEC",
                    "formula": text.FISCAL_YEAR_PLUS_CURRENT_YEAR_TO_DATE_MINUS_COMPARABLE_PRIOR,
                    "components": [{**row, "accessions": ["filing"]}],
                    "derived": True,
                }
                for row, (metric, amount) in zip(
                    annual,
                    (("eps_basic", 26), ("eps_diluted", 25), ("dividend_per_share", 2.1)),
                    strict=True,
                )
            }
        }
    }
    catalog = build_catalog({"ticker": "META"}, finance, {}, [], {}, basis=ratios)
    rows = {row["id"]: row for row in catalog["series"]}
    for metric, amount in (("eps_basic", 26), ("eps_diluted", 25), ("dividend_per_share", 2.1)):
        cell = rows[f"financial:{metric}:USD/shares"]["points"]["ltm"][0]
        assert cell["value"] == amount
        assert cell["derived"] is True
        assert cell["accessions"] == ["filing"]
