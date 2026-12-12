from typing import Any

from fundterm.providers.yahoo.prices import number


def bank_ratings(frame: Any) -> list[dict]:
    ratings: dict[str, dict] = {}
    if frame is None:
        return []
    for date, row in frame.sort_index(ascending=False, kind="stable").iterrows():
        firm = row.get("Firm")
        if not isinstance(firm, str) or not firm.strip():
            continue
        key = firm.strip().casefold()
        if key in ratings:
            if ratings[key]["previous_target"] is None:
                ratings[key]["previous_target"] = number(row.get("currentPriceTarget"))
            continue
        ratings[key] = {
            "firm": firm.strip(),
            "date": date.date().isoformat(),
            "rating": row.get("ToGrade") if isinstance(row.get("ToGrade"), str) else None,
            "action": row.get("Action") if isinstance(row.get("Action"), str) else None,
            "target": number(row.get("currentPriceTarget")),
            "previous_target": number(row.get("priorPriceTarget")),
        }
    for rating in ratings.values():
        target, previous = rating["target"], rating["previous_target"]
        rating["change"] = (
            target - previous if target is not None and previous is not None else None
        )
    return list(ratings.values())


def consensus(frame: Any) -> dict:
    if frame is None:
        return {}
    fields = {"avg": "average", "low": "low", "high": "high", "numberOfAnalysts": "analysts"}
    periods = {"0y": "current_year", "+1y": "next_year"}
    return {
        periods[period]: {output: number(row.get(field)) for field, output in fields.items()}
        for period, row in frame.iterrows()
        if period in periods
    }


def analysts(stock: Any) -> dict:
    targets = stock.analyst_price_targets or {}
    ratings = stock.recommendations
    history = stock.earnings_history
    return {
        "targets": {key: number(targets.get(key)) for key in ("current", "low", "mean", "high")},
        "banks": bank_ratings(stock.upgrades_downgrades),
        "ratings": [
            {
                "period": row.get("period"),
                **{
                    key: number(row.get(key))
                    for key in ("strongBuy", "buy", "hold", "sell", "strongSell")
                },
            }
            for _, row in ratings.iterrows()
            if isinstance(row.get("period"), str)
        ]
        if ratings is not None
        else [],
        "consensus": {
            "eps": consensus(stock.earnings_estimate),
            "revenue": consensus(stock.revenue_estimate),
        },
        "forward_consensus": forward_consensus(stock),
        "earnings_history": [
            {
                "date": date.date().isoformat(),
                **{
                    key: number(row.get(key))
                    for key in ("epsEstimate", "epsActual", "surprisePercent")
                },
            }
            for date, row in history.sort_index().iterrows()
        ]
        if history is not None
        else [],
    }


def forward_consensus(stock: Any) -> dict:
    fetch_trend = getattr(getattr(stock, "_analysis", None), "_fetch_earnings_trend", None)
    if fetch_trend is None:
        return {}
    # yfinance's public frames omit Yahoo's fiscal end dates and currencies.
    trend = fetch_trend(None)
    snapshot: dict[str, Any] = {
        "source": "Yahoo · earningsTrend",
        "eps": [],
        "revenue": [],
        "quarterly_eps": [],
        "quarterly_revenue": [],
        "eps_trend": {str(days): [] for days in (7, 30, 60, 90)},
    }
    for row in trend.get("trend", []):
        period = row.get("period")
        if period not in {"0y", "+1y", "0q", "+1q"} or not row.get("endDate"):
            continue
        is_quarter = period in {"0q", "+1q"}
        targets = (
            (
                ("quarterly_eps", "earningsEstimate", "earningsCurrency"),
                ("quarterly_revenue", "revenueEstimate", "revenueCurrency"),
            )
            if is_quarter
            else (
                ("eps", "earningsEstimate", "earningsCurrency"),
                ("revenue", "revenueEstimate", "revenueCurrency"),
            )
        )
        for key, field, currency_key in targets:
            estimate = row.get(field) or {}
            value = yahoo_number(estimate, "avg")
            unit = estimate.get(currency_key)
            if value is not None and unit:
                entry: dict[str, Any] = {
                    "value": value,
                    "unit": unit,
                    "end": row["endDate"],
                    "analysts": yahoo_number(estimate, "numberOfAnalysts"),
                }
                low = yahoo_number(estimate, "low")
                high = yahoo_number(estimate, "high")
                if low is not None:
                    entry["low"] = low
                if high is not None:
                    entry["high"] = high
                snapshot[key].append(entry)
        if not is_quarter:
            eps = row.get("epsTrend") or {}
            unit = eps.get("epsTrendCurrency")
            for days, entries in snapshot["eps_trend"].items():
                value = yahoo_number(eps, f"{days}daysAgo")
                if value is not None and unit:
                    entries.append({"value": value, "unit": unit, "end": row["endDate"]})
    return snapshot


def yahoo_number(entry: dict, key: str) -> float | None:
    raw = entry.get(key)
    return number(raw.get("raw") if isinstance(raw, dict) else raw)
