from fastapi.testclient import TestClient

from fundterm import text
from fundterm.app import create_app
from fundterm.services.charts import build_catalog
from fundterm.services.ratios import NotApplicable, quotient
from fundterm.services.statement_templates import INCOME


def test_company_api_explains_required_setup_in_english(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        response = client.get("/api/company/META")
    assert response.status_code == 428
    assert response.json()["detail"] == "Set up SEC access first."


def test_statement_label_and_empty_ratio_reason_are_in_english():
    assert INCOME[0].name == "Total Revenues"
    try:
        quotient(1, 0)
    except NotApplicable as error:
        assert str(error) == "Denominator is zero or negative."
    else:
        raise AssertionError("A zero denominator must have an empty-cell reason")


def test_cached_segment_labels_are_english_without_changing_chart_ids():
    end = "2026-09-30"
    block = {
        "title": "Umsatz nach Region · Streaming",
        "total": {
            "label": "Streaming gesamt",
            "values": [{"unit": "USD", "end": end, "period": "quarter", "value": 20}],
        },
        "rows": [],
    }
    catalog = build_catalog({"ticker": "NFLX"}, {"values": []}, {"blocks": [block]}, [], {})
    row = catalog["series"][0]
    displayed = text.display_payload({"blocks": [block]}, segments=True)["blocks"][0]
    assert displayed["group_key"] == row["group_key"]
    assert row["name"] == "Streaming Total"
    assert row["group"] == "Revenue by Geography · Streaming"
    assert (
        row["id"] == '["segment","Umsatz nach Region · Streaming","Streaming gesamt","USD","total"]'
    )
