from fundterm.providers.sec.normalize import normalize


def payload(tags, namespace="us-gaap", unit="USD"):
    return {"facts": {namespace: {tag: {"units": {unit: facts}} for tag, facts in tags.items()}}}


def fact(start, end, value, filed="2025-02-01", accession="a"):
    result = {"end": end, "val": value, "filed": filed, "accn": accession, "fy": 2099, "fp": "FY"}
    if start:
        result["start"] = start
    return result


def test_restatements_and_tag_switch():
    data = payload(
        {
            "Revenues": [fact("2022-01-01", "2022-12-31", 90)],
            "RevenueFromContractWithCustomerExcludingAssessedTax": [
                fact("2023-01-01", "2023-12-31", 100),
                fact("2023-01-01", "2023-12-31", 110, "2025-03-01", "b"),
            ],
        }
    )
    rows = [row for row in normalize(data) if row["metric"] == "revenue"]
    assert [row["value"] for row in rows] == [90, 110]
    assert rows[-1]["accessions"] == ["b"]


def test_cashflow_ytd_and_q4_revenue():
    cumulative = [
        fact("2023-01-01", "2023-03-31", 10, accession="q1"),
        fact("2023-01-01", "2023-06-30", 25, accession="q2"),
        fact("2023-01-01", "2023-09-30", 45, accession="q3"),
        fact("2023-01-01", "2023-12-31", 70, accession="fy"),
    ]
    data = payload(
        {
            "NetCashProvidedByUsedInOperatingActivities": cumulative,
            "Revenues": cumulative,
            "EarningsPerShareDiluted": cumulative,
            "Assets": [fact(None, "2023-12-31", 200)],
        }
    )
    rows = normalize(data)
    quarters = [
        row for row in rows if row["metric"] == "operating_cash_flow" and row["period"] == "quarter"
    ]
    assert [row["value"] for row in quarters] == [10, 15, 20, 25]
    assert [row["derived"] for row in quarters] == [False, True, True, True]
    assert [row["accessions"] for row in quarters] == [
        ["q1"],
        ["q2", "q1"],
        ["q3", "q2"],
        ["fy", "q3"],
    ]
    assert [
        row["value"]
        for row in rows
        if row["metric"] == "revenue" and row["period"] == "quarter" and row["end"] == "2023-12-31"
    ] == [25]
    assert not any(row["derived"] for row in rows if row["metric"] in {"assets", "eps_diluted"})
    assert any(
        row["metric"] == "revenue" and row["fiscal_quarter"] == 4 and row["value"] == 25
        for row in rows
    )


def test_apple_fiscal_year_and_53_week_period():
    data = payload(
        {"Revenues": [fact("2022-09-25", "2022-12-31", 20), fact("2022-09-25", "2023-09-30", 100)]}
    )
    rows = normalize(data)
    assert rows[0]["period"] == "quarter"
    assert rows[0]["fiscal_year"] == 2023
    assert rows[0]["fiscal_quarter"] == 1
    assert rows[-1]["period"] == "annual"


def test_ifrs_currency_and_instant_balance():
    rows = normalize(
        payload(
            {
                "Revenue": [fact("2023-01-01", "2023-12-31", 90)],
                "Assets": [fact(None, "2023-12-31", 40)],
            },
            "ifrs-full",
            "EUR",
        )
    )
    revenue = next(row for row in rows if row["metric"] == "revenue")
    assert revenue["unit"] == "EUR"
    assert revenue["source"] == "SEC"
    assert revenue["namespace"] == "ifrs-full"
    assert next(row for row in rows if row["metric"] == "assets")["period"] == "instant"


def test_balance_sheet_instants_carry_fiscal_quarter():
    rows = normalize(
        payload(
            {
                "Revenues": [fact("2023-01-01", "2023-12-31", 90)],
                "Assets": [
                    fact(None, "2023-03-31", 1),
                    fact(None, "2023-06-30", 2),
                    fact(None, "2023-09-30", 3),
                    fact(None, "2023-12-31", 4),
                ],
            }
        )
    )
    balances = [row for row in rows if row["metric"] == "assets"]
    assert [(row["end"], row["fiscal_quarter"]) for row in balances] == [
        ("2023-03-31", 1),
        ("2023-06-30", 2),
        ("2023-09-30", 3),
        ("2023-12-31", 4),
    ]


def test_quarter_derivation_requires_same_tag_and_unit():
    first_quarter = fact("2023-01-01", "2023-03-31", 10, accession="q1")
    first_half = fact("2023-01-01", "2023-06-30", 25, accession="q2")
    different_tag = payload(
        {
            "Revenues": [first_quarter],
            "RevenueFromContractWithCustomerExcludingAssessedTax": [first_half],
        }
    )
    different_unit = payload({"Revenues": [first_quarter]})
    different_unit["facts"]["us-gaap"]["Revenues"]["units"]["EUR"] = [first_half]

    for data in (different_tag, different_unit):
        assert not any(row["derived"] for row in normalize(data))
