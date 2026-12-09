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


def test_annual_only_series_and_empty_kpi_keep_their_points():
    annual = [
        {**financial("revenue", "2024-12-31", 100), "period": "annual"},
        {**financial("revenue", "2025-12-31", 120), "period": "annual"},
    ]
    catalog = build_catalog(
        {"ticker": "META"},
        {"values": annual},
        {"blocks": []},
        [],
        {},
        kpi_entries=[{"name": "Bookings"}],
    )
    revenue, kpi = catalog["series"]
    points = revenue["points"]["annual"]
    assert points[1]["conversions"]["growth"]["value"] == 20
    assert points[1]["conversions"]["quarter_growth"]["value"] is None
    assert kpi["unit"] == ""
    assert all(not points for points in kpi["points"].values())
    assert not catalog.get("warnings")


def test_a_failed_conversion_does_not_remove_reported_values_or_other_conversions(monkeypatch):
    from fundterm.services import chart_conversions

    original = chart_conversions.growth

    def growth(current, prior):
        if current == 120:
            raise RuntimeError("internal detail")
        return original(current, prior)

    monkeypatch.setattr(chart_conversions, "growth", growth)
    previous, current = "2024-03-31", "2025-03-31"
    rows = [
        financial("revenue", previous, 100),
        financial("revenue", current, 120),
        financial("gross_profit", previous, 30),
        financial("gross_profit", current, 60),
    ]
    catalog = build_catalog({"ticker": "META"}, {"values": rows}, {"blocks": []}, [], {})
    revenue, profit = catalog["series"]
    failed = revenue["points"]["quarter"][1]
    assert failed["value"] == 120
    assert failed["conversions"]["growth"]["value"] is None
    assert failed["conversions"]["margin"]["value"] == 100
    assert profit["points"]["quarter"][1]["conversions"]["growth"]["value"] == 100
    assert len(catalog["warnings"]) == 1
    assert "Total Revenues" in catalog["warnings"][0]
    assert "internal detail" not in catalog["warnings"][0]


def test_conversion_setup_failure_keeps_raw_points_and_other_series(monkeypatch):
    from datetime import date

    from fundterm.services import chart_conversions

    original = chart_conversions._prior

    def lookup(days, end, months=12):
        if end == date(2025, 6, 30):
            raise RuntimeError("comparison lookup failed")
        return original(days, end, months)

    monkeypatch.setattr(chart_conversions, "_prior", lookup)
    rows = [
        financial("revenue", "2025-06-30", 120),
        financial("gross_profit", "2025-03-31", 60),
    ]
    catalog = build_catalog({"ticker": "META"}, {"values": rows}, {"blocks": []}, [], {})
    revenue, profit = catalog["series"]
    assert revenue["points"]["quarter"][0]["value"] == 120
    assert revenue["points"]["quarter"][0]["conversions"] == {}
    assert profit["points"]["quarter"][0]["conversions"]["growth"]["value"] is None
    assert len(catalog["warnings"]) == 1


def test_ltm_per_share_series_require_four_contiguous_quarters_and_use_current_share_count():
    periods = [
        ("2025-10-01", "2025-12-31"),
        ("2026-01-01", "2026-03-31"),
        ("2026-04-01", "2026-06-30"),
        ("2026-07-01", "2026-09-30"),
    ]
    rows = []
    for metric, unit, values in [
        ("eps_basic", "USD/shares", [1.25, 2.5, 3.75, 4]),
        ("eps_diluted", "USD/shares", [1, None, 3, 4]),
        ("dividend_per_share", "USD/shares", [0.25, 0.25, 0, 0.5]),
        ("basic_shares", "shares", [100, 110, 120, 130]),
        ("diluted_shares", "shares", [101, 111, 121, None]),
    ]:
        rows.extend(
            {
                **financial(metric, end, value, unit=unit),
                "start": start,
                "accessions": [f"accession-{i}"],
            }
            for i, ((start, end), value) in enumerate(zip(periods, values, strict=True))
            if value is not None
        )
    catalog = build_catalog(
        {"ticker": "META"},
        {"values": rows, "ltm": {"end": periods[-1][1], "values": []}},
        {"blocks": []},
        [],
        {},
    )
    ltm = {row["metric"]: row["points"]["ltm"][0] for row in catalog["series"]}
    assert ltm["eps_basic"]["value"] == 11.5
    assert ltm["eps_basic"]["derived"]
    assert ltm["eps_basic"]["derivation"]["periods"] == [list(period) for period in periods]
    assert len(ltm["eps_basic"]["accessions"]) == 4
    assert ltm["dividend_per_share"]["value"] == 1
    assert ltm["basic_shares"]["value"] == 130
    assert ltm["basic_shares"]["accessions"] == ["accession-3"]
    for metric in ("eps_diluted", "diluted_shares"):
        assert ltm[metric]["value"] is None
        assert ltm[metric]["reason"]
