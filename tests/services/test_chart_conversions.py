from fundterm.services.charts import build_catalog


def financial(metric, end, value, *, unit="USD", derived=False):
    return {
        "metric": metric,
        "unit": unit,
        "end": end,
        "value": value,
        "period": "quarter",
        "derived": derived,
    }


def test_quarterly_yoy_matches_financial_table_and_never_uses_adjacent_quarter():
    rows = [
        financial("revenue", "2024-03-31", 100, derived=True),
        financial("revenue", "2024-12-31", 110),
        financial("revenue", "2025-03-31", 125),
        financial("revenue", "2026-03-31", 0),
    ]
    catalog = build_catalog({"ticker": "NFLX"}, {"values": rows}, {"blocks": []}, [], {})
    points = catalog["series"][0]["points"]["quarter"]
    assert points[1]["conversions"]["growth"]["value"] is None
    growth = points[2]["conversions"]["growth"]
    assert growth["value"] == 25
    assert growth["unit"] == "%"
    assert growth["derived"]
    assert points[3]["conversions"]["growth"]["value"] == -100


def test_conversion_requires_same_period_and_propagates_kpi_and_denominator_status():
    end = "2025-03-31"
    rows = [financial("revenue", end, 100, derived=True)]
    kpis = [
        {
            "name": "Bookings",
            "period": "2024-03-31",
            "unit": "USD",
            "value": 20,
            "status": "unbestaetigt",
            "document": "2024",
        },
        {
            "name": "Bookings",
            "period": end,
            "unit": "USD",
            "value": 30,
            "status": "bestaetigt",
            "document": "2025",
        },
        {
            "name": "Trips",
            "period": end,
            "unit": "count",
            "value": 10,
            "status": "bestaetigt",
            "document": "2025",
        },
    ]
    basis = {
        "quarter": {
            end: {"diluted_shares": {"value": 5, "unit": "shares", "source": "SEC"}},
        }
    }
    catalog = build_catalog(
        {"ticker": "UBER"},
        {"values": rows},
        {"blocks": []},
        kpis,
        {},
        basis=basis,
    )
    bookings = next(row for row in catalog["series"] if row["name"] == "Bookings")
    points = bookings["points"]["quarter"]
    assert points[0]["conversions"]["margin"]["reason"]
    assert points[0]["conversions"]["per_share"]["value"] is None
    conversions = points[1]["conversions"]
    assert conversions["growth"]["confirmed"] is False
    assert conversions["margin"]["value"] == 30
    assert conversions["margin"]["derived"]
    assert conversions["per_share"]["value"] == 6
    assert conversions["per_share"]["unit"] == "USD/shares"
    trips = next(row for row in catalog["series"] if row["name"] == "Trips")
    assert trips["points"]["quarter"][0]["conversions"]["margin"]["value"] is None


def test_kpi_percentages_use_percentage_points_and_keep_the_original_status():
    kpis = [
        {
            "name": "Take Rate",
            "period": "2025-Q1",
            "period_end": "2025-03-29",
            "unit": "%",
            "value": 0.215,
            "status": "unbestaetigt",
            "document": "accession",
        }
    ]
    chart = build_catalog({"ticker": "UBER"}, {"values": []}, {"blocks": []}, kpis, {})
    row = chart["series"][0]
    assert row["points"]["annual"] == row["points"]["ltm"] == []
    sample = row["points"]["quarter"][0]
    assert sample["end"] == "2025-03-29"
    assert sample["value"] == 21.5
    assert sample["confirmed"] is False


def test_common_size_balance_and_adjacent_quarter_use_the_same_catalog():
    end = "2025-03-31"
    rows = [
        financial("current_assets", "2024-12-31", 100),
        financial("current_assets", end, 150),
        financial("assets", end, 500, derived=True),
    ]
    for row in rows:
        row["statement"] = "balance"
    catalog = build_catalog({"ticker": "META"}, {"values": rows}, {"blocks": []}, [], {})
    current = catalog["series"][0]["points"]["quarter"][1]["conversions"]
    assert current["asset_share"]["value"] == 30
    assert current["asset_share"]["derived"]
    assert current["quarter_growth"]["value"] == 50
