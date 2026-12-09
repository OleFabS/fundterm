from fastapi.testclient import TestClient

from fundterm.app import create_app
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
