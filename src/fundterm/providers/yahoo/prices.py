import math
from typing import Any


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def prices(stock: Any) -> dict:
    frame = stock.history(period="1y", auto_adjust=False, raise_errors=True)
    points = []
    for date, row in frame.iterrows():
        close = number(row.get("Close"))
        if close is not None:
            points.append({"time": date.date().isoformat(), "value": close})
    points.sort(key=lambda point: point["time"])
    return {"points": points, "current_price": points[-1]["value"] if points else None}
