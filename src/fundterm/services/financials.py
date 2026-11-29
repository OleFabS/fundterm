from fundterm.providers.sec.normalize import fiscal_period, normalize


def financials(payload: dict, foreign: bool, fiscal_year_end: str = "") -> dict:
    rows = normalize(payload, fiscal_year_end)
    if foreign:
        annual_ends = {row["end"] for row in rows if row["period"] == "annual"}
        rows = [
            row
            for row in rows
            if row["period"] == "annual"
            or (row["period"] == "instant" and row["end"] in annual_ends)
        ]
    return {
        "values": rows,
        "source": "SEC",
        "foreign_issuer": foreign,
        "quarterly_note": "Quartalswerte aus Yahoo bzw. 6-K folgen in einem späteren Meilenstein."
        if foreign
        else None,
        "hint": None if rows else "Keine auswertbaren XBRL-Finanzdaten bei der SEC.",
    }


def with_quarterly(sec: dict, yahoo: dict, fiscal_year_end: str = "") -> dict:
    anchors = sorted(
        {
            (row["start"], row["end"])
            for row in sec["values"]
            if row["period"] == "annual" and row.get("start")
        }
    )
    quarterly = []
    for row in yahoo["values"]:
        year, quarter, year_end = fiscal_period(row, anchors, fiscal_year_end)
        quarterly.append(
            {
                **row,
                "fiscal_year": year,
                "fiscal_quarter": quarter,
                "fiscal_year_end": year_end,
            }
        )
    return {
        **sec,
        "values": sorted(
            [*sec["values"], *quarterly],
            key=lambda row: (row["end"], row["metric"], row["period"], row["unit"]),
        ),
        "hint": None if quarterly else sec["hint"],
        "quarterly_note": None if quarterly else "Keine Quartalswerte bei Yahoo verfügbar.",
        "quarterly_stale": yahoo["stale"],
    }
