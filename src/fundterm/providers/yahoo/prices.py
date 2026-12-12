import math
from typing import Any


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def prices(stock: Any) -> dict:
    frame = stock.history(period="max", auto_adjust=False, raise_errors=True)
    points = []
    for date, row in frame.iterrows():
        close = number(row.get("Close"))
        if close is not None:
            points.append({"time": date.date().isoformat(), "value": close})
    points.sort(key=lambda point: point["time"])
    return {"points": points, "current_price": points[-1]["value"] if points else None}


def valuation_market(stock: Any) -> dict:
    frame = stock.history(period="max", auto_adjust=False, actions=True, raise_errors=True)
    metadata = stock.get_history_metadata()
    output: dict[str, Any] = {
        "currency": metadata.get("currency"),
        "symbol": stock.ticker,
        "points": [],
        "dividends": [],
        "splits": [],
    }
    for day, row in frame.iterrows():
        for key, column in (
            ("points", "Close"),
            ("dividends", "Dividends"),
            ("splits", "Stock Splits"),
        ):
            value = number(row.get(column))
            if value is not None and value > 0:
                output[key].append({"time": day.date().isoformat(), "value": value})
    return output
