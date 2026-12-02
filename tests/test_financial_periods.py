from fundterm.services.financials import financials


def test_ltm_ending_in_q1_has_no_quarter_label() -> None:
    revenues = [
        ("2019-01-01", "2019-12-31", 10_000),
        ("2019-01-01", "2019-03-31", 2_000),
        ("2020-01-01", "2020-03-31", 2_686),
    ]
    payload = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {"start": start, "end": end, "val": value}
                            for start, end, value in revenues
                        ]
                    }
                }
            }
        }
    }
    result = financials(payload, foreign=False, fiscal_year_end="1231")
    latest = next(row for row in result["values"] if row["end"] == "2020-03-31")
    assert latest["fiscal_quarter"] == 1
    assert not latest["derived"]
    trailing = result["ltm"]["values"][0]
    assert trailing["value"] == 10_686
    assert trailing["fiscal_quarter"] is None
