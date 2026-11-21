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
