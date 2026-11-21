"""Industry KPI templates.

Each template is a starting point the user edits. It is deliberately short: a
long list invites the model to hunt for KPIs the company never reports, which
only produces "not reported" cells.
"""

import re

TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "streaming": [
        ("Revenue", "USD"),
        ("Operating Income", "USD"),
        ("Operating Margin", "%"),
        ("Paid Memberships", "Anzahl"),
        ("ARPU", "USD"),
    ],
    "mobility": [
        ("Gross Bookings", "USD"),
        ("Trips", "Anzahl"),
        ("MAPCs", "Anzahl"),
        ("Revenue", "USD"),
        ("Adjusted EBITDA", "USD"),
    ],
    "semiconductors": [
        ("Revenue", "USD"),
        ("Gross Margin", "%"),
        ("Data Center Revenue", "USD"),
        ("Net Income", "USD"),
        ("Diluted Earnings Per Share", "USD"),
    ],
    "semiconductor equipment": [
        ("Total net sales", "EUR"),
        ("Gross margin", "%"),
        ("Net income", "EUR"),
        ("Bookings", "EUR"),
    ],
    "cloud": [
        ("Revenues", "USD"),
        ("Adjusted EBITDA", "USD"),
        ("Revenue", "USD"),
    ],
    "default": [
        ("Revenue", "USD"),
        ("Net Income", "USD"),
        ("Diluted Earnings Per Share", "USD"),
    ],
}
# Order matters: "semiconductor equipment" must win over "semiconductors".
KEYWORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("semiconductor equipment", re.compile(r"lithograph|semiconductor equipment", re.I)),
    ("streaming", re.compile(r"streaming|entertainment", re.I)),
    ("mobility", re.compile(r"mobility|ride.hailing|transportation network", re.I)),
    ("semiconductors", re.compile(r"semiconductor|gpu|chip", re.I)),
    ("cloud", re.compile(r"cloud|data center|artificial intelligence|ai ", re.I)),
)


def industry_for(sic_description: str | None, company: str = "") -> str:
    text = f"{sic_description or ''} {company}"
    for key, pattern in KEYWORDS:
        if pattern.search(text):
            return key
    return "default"


def template_for(sic_description: str | None = None, company: str = "") -> list[tuple[str, str]]:
    return TEMPLATES[industry_for(sic_description, company)]
