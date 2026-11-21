def parse_tickers(payload: dict) -> list[dict]:
    rows = [dict(zip(payload["fields"], values, strict=True)) for values in payload["data"]]
    return [
        {
            "cik": f"{int(row['cik']):010}",
            "name": row["name"],
            "ticker": row["ticker"].upper(),
            "exchange": row.get("exchange"),
        }
        for row in rows
        if row.get("ticker") and row.get("exchange")
    ]


def normalize_ticker(value: str) -> str:
    """SEC writes share classes with a dash (BRK-B); users often type a dot."""
    return value.strip().upper().replace(".", "-")


def search(rows: list[dict], query: str) -> list[dict]:
    query = query.strip().casefold()
    if not query:
        return []
    ticker_query = query.replace(".", "-")
    matches = [
        row
        for row in rows
        if ticker_query in row["ticker"].casefold() or query in row["name"].casefold()
    ]
    return sorted(
        matches,
        key=lambda row: (
            row["ticker"].casefold() != ticker_query,
            not row["ticker"].casefold().startswith(ticker_query),
            row["ticker"],
        ),
    )[:50]
