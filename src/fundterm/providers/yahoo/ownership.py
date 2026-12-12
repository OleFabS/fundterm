"""Extract institutional holders (13F) and upcoming earnings/dividend events from Yahoo."""

import asyncio
from datetime import date, datetime
from typing import Any

from fundterm.providers.base import ProviderError
from fundterm.providers.yahoo.prices import number


def _iso_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "date") and callable(value.date):
        try:
            return value.date().isoformat()
        except Exception:
            return None
    if isinstance(value, str) and value.strip():
        return value.strip()[:10]
    return None


def _pct(value: Any) -> float | None:
    num = number(value)
    if num is None:
        return None
    return round(num * 100.0, 2)


def _institutional_holders(frame: Any) -> list[dict[str, Any]]:
    if frame is None or not hasattr(frame, "iterrows"):
        return []
    rows: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        holder = row.get("Holder")
        if not isinstance(holder, str) or not holder.strip():
            continue
        rows.append(
            {
                "holder": holder.strip(),
                "shares": number(row.get("Shares")),
                "date_reported": _iso_date(row.get("Date Reported")),
                "pct_held": _pct(row.get("pctHeld") if "pctHeld" in row else row.get("% Out")),
                "value": number(row.get("Value")),
                "pct_change": _pct(row.get("pctChange")),
            }
        )
    return rows


def _major_holders(frame: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "insiders_pct": None,
        "institutions_pct": None,
        "institutions_float_pct": None,
        "institutions_count": None,
    }
    if frame is None or not hasattr(frame, "iterrows"):
        return out
    for idx, row in frame.iterrows():
        key = str(idx).strip()
        raw_val = row.iloc[0] if len(row) > 0 else None
        if key == "insidersPercentHeld":
            out["insiders_pct"] = _pct(raw_val)
        elif key == "institutionsPercentHeld":
            out["institutions_pct"] = _pct(raw_val)
        elif key == "institutionsFloatPercentHeld":
            out["institutions_float_pct"] = _pct(raw_val)
        elif key == "institutionsCount":
            count = number(raw_val)
            out["institutions_count"] = int(count) if count is not None else None
    return out


def _events(calendar: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "earnings_dates": [],
        "eps_estimate": None,
        "revenue_estimate": None,
        "ex_dividend_date": None,
        "dividend_date": None,
    }
    if not isinstance(calendar, dict):
        return out
    raw_dates = calendar.get("Earnings Date")
    if isinstance(raw_dates, list | tuple):
        dates = [d for item in raw_dates if (d := _iso_date(item))]
    else:
        single = _iso_date(raw_dates)
        dates = [single] if single else []
    out["earnings_dates"] = dates
    out["eps_estimate"] = number(calendar.get("Earnings Average"))
    out["revenue_estimate"] = number(calendar.get("Revenue Average"))
    out["ex_dividend_date"] = _iso_date(calendar.get("Ex-Dividend Date"))
    out["dividend_date"] = _iso_date(calendar.get("Dividend Date"))
    return out


def extract_ownership_and_events(stock: Any) -> dict[str, Any]:
    return {
        "institutions": _institutional_holders(getattr(stock, "institutional_holders", None)),
        "major_holders": _major_holders(getattr(stock, "major_holders", None)),
        "events": _events(getattr(stock, "calendar", None)),
    }


async def fetch_yahoo_ownership(ticker: str) -> dict[str, Any]:
    def load() -> dict[str, Any]:
        import yfinance as yf

        try:
            return extract_ownership_and_events(yf.Ticker(ticker))
        except Exception as error:
            raise ProviderError(f"Yahoo ownership data unavailable: {error}") from error

    return await asyncio.to_thread(load)
