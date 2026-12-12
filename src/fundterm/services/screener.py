"""Cross-company screener, watchlist overview, and peer comparison over locally cached firms.

All computations read strictly from DuckDB cache (company financials, cached
prices, cached analyst consensus) and never perform network or LLM calls.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from fundterm.db.repo import Repository
from fundterm.services.ratios import CATALOG, RatioPeriods, calculate

Scope = Literal["all", "watchlist", "peers"]
FilterOp = Literal["gt", "gte", "lt", "lte"]
SortDir = Literal["asc", "desc"]


@dataclass(frozen=True)
class ScreenerMetric:
    key: str
    name: str
    group: str
    unit: str


SCREENER_METRICS: tuple[ScreenerMetric, ...] = (
    ScreenerMetric("market_cap", "Market Cap", "Valuation", "currency"),
    ScreenerMetric("enterprise_value", "Enterprise Value", "Valuation", "currency"),
    ScreenerMetric("pe", "P/E", "Valuation", "x"),
    ScreenerMetric("forward_pe", "Forward P/E", "Valuation", "x"),
    ScreenerMetric("ev_ebitda", "EV/EBITDA", "Valuation", "x"),
    ScreenerMetric("ev_sales", "EV/Sales", "Valuation", "x"),
    ScreenerMetric("price_sales", "P/S", "Valuation", "x"),
    ScreenerMetric("price_fcf", "P/FCF", "Valuation", "x"),
    ScreenerMetric("fcf_yield", "FCF Yield", "Valuation", "%"),
    ScreenerMetric("price_book", "P/B", "Valuation", "x"),
    ScreenerMetric("revenue", "Revenue (LTM)", "Scale", "currency"),
    ScreenerMetric("net_income", "Net Income (LTM)", "Scale", "currency"),
    ScreenerMetric("free_cash_flow", "Free Cash Flow (LTM)", "Scale", "currency"),
    ScreenerMetric("gross_margin", "Gross Margin", "Profitability", "%"),
    ScreenerMetric("operating_margin", "Operating Margin", "Profitability", "%"),
    ScreenerMetric("ebitda_margin", "EBITDA Margin", "Profitability", "%"),
    ScreenerMetric("net_margin", "Net Margin", "Profitability", "%"),
    ScreenerMetric("fcf_margin", "FCF Margin", "Profitability", "%"),
    ScreenerMetric("roe", "ROE", "Capital Efficiency", "%"),
    ScreenerMetric("roa", "ROA", "Capital Efficiency", "%"),
    ScreenerMetric("roic", "ROIC", "Capital Efficiency", "%"),
    ScreenerMetric("revenue_growth", "Revenue Growth YoY", "Growth", "%"),
    ScreenerMetric("eps_growth", "EPS Growth YoY", "Growth", "%"),
    ScreenerMetric("fcf_growth", "FCF Growth YoY", "Growth", "%"),
    ScreenerMetric("net_debt_ebitda", "Net Debt / EBITDA", "Health", "x"),
    ScreenerMetric("current_ratio", "Current Ratio", "Health", "x"),
    ScreenerMetric("debt_equity", "Debt / Equity", "Health", "x"),
)

METRIC_KEYS = frozenset(item.key for item in SCREENER_METRICS)
DEFAULT_COLUMNS: tuple[str, ...] = (
    "market_cap",
    "pe",
    "forward_pe",
    "ev_ebitda",
    "ev_sales",
    "gross_margin",
    "operating_margin",
    "roic",
    "revenue_growth",
)


@dataclass(frozen=True)
class FilterRule:
    metric: str
    op: FilterOp
    value: float

    def matches(self, candidate: float | None) -> bool:
        if candidate is None:
            return False
        if self.op == "gt":
            return candidate > self.value
        if self.op == "gte":
            return candidate >= self.value
        if self.op == "lt":
            return candidate < self.value
        return candidate <= self.value


def parse_filter(raw: str) -> FilterRule:
    """Parse a query filter string `metric:op:value`, e.g. `pe:lte:25`."""
    parts = raw.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid filter format: {raw}")
    metric, op, num_str = parts
    if metric not in METRIC_KEYS:
        raise ValueError(f"Unknown screener metric: {metric}")
    if op not in {"gt", "gte", "lt", "lte"}:
        raise ValueError(f"Unknown filter operator: {op}")
    try:
        val = float(num_str)
    except ValueError as error:
        raise ValueError(f"Invalid filter value: {num_str}") from error
    return FilterRule(metric=metric, op=op, value=val)  # type: ignore[arg-type]


def _safe_div(num: float | None, den: float | None, *, percent: bool = False) -> float | None:
    if num is None or den is None or den == 0:
        return None
    out = num / den
    return round(out * 100.0, 2) if percent else round(out, 2)


def _latest_price(repo: Repository, ticker: str) -> float | None:
    cached = repo.get("prices", ticker)
    if cached is None or not isinstance(cached.value, dict):
        return None
    price = cached.value.get("current_price")
    if isinstance(price, int | float) and price > 0:
        return float(price)
    points = cached.value.get("points")
    if isinstance(points, list) and points:
        last = points[-1]
        if isinstance(last, dict) and isinstance(last.get("value"), int | float):
            return float(last["value"])
    return None


def _forward_eps(repo: Repository, ticker: str) -> float | None:
    cached = repo.get("analysts", ticker)
    if cached is None or not isinstance(cached.value, dict):
        return None
    consensus = cached.value.get("consensus")
    if not isinstance(consensus, dict):
        return None
    eps = consensus.get("eps")
    if not isinstance(eps, dict):
        return None
    for horizon in ("next_year", "current_year"):
        entry = eps.get(horizon)
        if isinstance(entry, dict) and isinstance(entry.get("average"), int | float):
            avg = float(entry["average"])
            if avg != 0:
                return avg
    return None


def _currency_of(rows: list[dict]) -> str:
    for row in rows:
        unit = row.get("unit")
        if isinstance(unit, str) and len(unit) == 3 and unit.isupper():
            return unit
    return "USD"


def _company_snapshot(repo: Repository, company: dict, watched: set[str]) -> dict:
    ticker = str(company.get("ticker", "")).upper()
    financials = company.get("financials") or {}
    rows = list(financials.get("values") or [])
    ltm_block = financials.get("ltm")
    if isinstance(ltm_block, dict) and isinstance(ltm_block.get("values"), list):
        rows.extend(ltm_block["values"])

    currency = _currency_of(rows)
    periods = RatioPeriods(rows, currency)
    ltm_ends = periods.ends("ltm")
    annual_ends = periods.ends("annual")
    if ltm_ends:
        cadence, end = "ltm", max(ltm_ends)
    elif annual_ends:
        cadence, end = "annual", max(annual_ends)
    else:
        cadence, end = "annual", ""

    metrics: dict[str, float | None] = {item.key: None for item in SCREENER_METRICS}
    if end:
        inputs = periods.inputs(cadence, end)
        for ratio in CATALOG:
            if ratio.key in metrics:
                cell = calculate(ratio, inputs)
                raw_val = cell.get("value")
                if isinstance(raw_val, int | float):
                    metrics[ratio.key] = round(float(raw_val), 2)

        def val(name: str) -> float | None:
            found = inputs.get(name)
            raw = found.get("value") if isinstance(found, dict) else None
            return float(raw) if isinstance(raw, int | float) else None

        revenue = val("revenue")
        net_income = val("net_income")
        ocf = val("operating_cash_flow")
        capex = val("capex")
        fcf = (ocf - capex) if (ocf is not None and capex is not None) else val("free_cash_flow")
        ebitda = val("ebitda")
        if ebitda is None:
            oi, da = val("operating_income"), val("depreciation_amortization")
            if oi is not None and da is not None:
                ebitda = oi + da
        eps = val("eps_diluted")
        equity = val("equity")
        cash = val("cash_and_short_term_investments")
        if cash is None:
            cash = val("cash")
        debt = val("debt")
        shares = val("shares_outstanding") or val("shares_diluted")

        metrics["revenue"] = revenue
        metrics["net_income"] = net_income
        metrics["free_cash_flow"] = fcf

        price = _latest_price(repo, ticker)
        if price is not None:
            market_cap = (price * shares) if (shares is not None and shares > 0) else None
            ev = (
                market_cap + (debt or 0.0) - (cash or 0.0)
                if market_cap is not None and (debt is not None or cash is not None)
                else market_cap
            )
            metrics["market_cap"] = round(market_cap, 2) if market_cap is not None else None
            metrics["enterprise_value"] = round(ev, 2) if ev is not None else None
            metrics["pe"] = _safe_div(price, eps)
            metrics["ev_ebitda"] = _safe_div(ev, ebitda)
            metrics["ev_sales"] = _safe_div(ev, revenue)
            metrics["price_sales"] = _safe_div(market_cap, revenue)
            metrics["price_fcf"] = _safe_div(market_cap, fcf)
            metrics["fcf_yield"] = _safe_div(fcf, market_cap, percent=True)
            metrics["price_book"] = _safe_div(market_cap, equity)
            fwd_eps = _forward_eps(repo, ticker)
            metrics["forward_pe"] = _safe_div(price, fwd_eps)

    return {
        "ticker": ticker,
        "name": company.get("name") or ticker,
        "cik": company.get("cik") or "",
        "sic_description": company.get("sic_description") or "",
        "currency": currency,
        "watched": ticker in watched,
        "metrics": metrics,
    }


def screen_companies(
    repo: Repository,
    *,
    scope: Scope = "all",
    tickers: Iterable[str] | None = None,
    query: str | None = None,
    filters: Iterable[FilterRule] | None = None,
    sort_by: str | None = None,
    sort_dir: SortDir = "desc",
) -> dict:
    """Screen, filter, and sort locally loaded companies."""
    loaded = repo.loaded_companies()
    watched = set(repo.watchlist())
    snapshots = [_company_snapshot(repo, comp, watched) for comp in loaded if comp.get("ticker")]
    total_loaded = len(snapshots)

    if scope == "watchlist":
        snapshots = [row for row in snapshots if row["watched"]]
    elif scope == "peers" and tickers is not None:
        wanted = [item.strip().upper() for item in tickers if item.strip()]
        order = {ticker: idx for idx, ticker in enumerate(wanted)}
        snapshots = [row for row in snapshots if row["ticker"] in order]
        snapshots.sort(key=lambda row: order[row["ticker"]])

    needle = (query or "").strip().lower()
    if needle:
        snapshots = [
            row
            for row in snapshots
            if needle in row["ticker"].lower()
            or needle in row["name"].lower()
            or needle in row["sic_description"].lower()
        ]

    rules = list(filters or [])
    if rules:
        snapshots = [
            row
            for row in snapshots
            if all(rule.matches(row["metrics"].get(rule.metric)) for rule in rules)
        ]

    if sort_by in {"ticker", "name"}:
        snapshots.sort(
            key=lambda row: str(row[sort_by]).lower(),
            reverse=(sort_dir == "desc"),
        )
    elif sort_by in METRIC_KEYS:
        present = [row for row in snapshots if row["metrics"].get(sort_by) is not None]
        missing = [row for row in snapshots if row["metrics"].get(sort_by) is None]
        present.sort(
            key=lambda row: float(row["metrics"][sort_by]),
            reverse=(sort_dir == "desc"),
        )
        snapshots = present + missing
    elif scope != "peers":
        snapshots.sort(
            key=lambda row: (
                row["metrics"].get("market_cap") is None,
                -(row["metrics"].get("market_cap") or 0.0),
                row["ticker"],
            )
        )

    return {
        "metrics": [
            {"key": m.key, "name": m.name, "group": m.group, "unit": m.unit}
            for m in SCREENER_METRICS
        ],
        "default_columns": list(DEFAULT_COLUMNS),
        "rows": snapshots,
        "total_loaded": total_loaded,
    }
