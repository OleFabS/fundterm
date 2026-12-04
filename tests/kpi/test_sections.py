from fundterm.kpi.sections import operating_sections
from fundterm.kpi.text import parse


def test_annual_mda_and_operating_table_exclude_statements_and_risks():
    document = parse("""
        <p>Item 7. Management's Discussion and Analysis ... 10</p>
        <p>Item 1. Business</p>
        <p>Key operating metrics</p>
        <table><tr><td>Operating locations</td><td>42</td></tr></table>
        <p>Item 1A. Risk Factors</p>
        <p>Operating statistics for our risks</p>
        <table><tr><td>Not an operating metric</td><td>9</td></tr></table>
        <p>Item 7. Management's Discussion and Analysis</p>
        <p>Operating cash flow</p>
        <p>Item 7A. Quantitative and Qualitative Disclosures About Market Risk</p>
        <p>Exchange risk</p>
        <p>Item 8. Financial Statements and Supplementary Data</p>
        <p>Key performance indicators</p>
        <table><tr><td>Operating net assets</td><td>12</td></tr></table>
        <p>Signatures</p>
        """)
    sent = "\n".join(document.text[a:b] for a, b in operating_sections(document, "10-K"))
    assert sent.lstrip().startswith("Key operating metrics")
    assert "Operating locations | 42" in sent
    assert "Operating cash flow" in sent
    assert "Risk Factors" not in sent
    assert "Exchange risk" not in sent
    assert "Operating net assets" not in sent
    assert "Signatures" not in sent
