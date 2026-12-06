"""Point-in-time valuation based on SEC filing dates and Yahoo closes."""

import asyncio
import re
from bisect import bisect_left, bisect_right
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from html.parser import HTMLParser
from math import prod
from typing import TYPE_CHECKING

from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.concepts import Concept
from fundterm.providers.sec.filings import archive_dir
from fundterm.providers.sec.instances import merge_instance
from fundterm.providers.sec.normalize import normalize
from fundterm.services.market import PRICE_TTL
from fundterm.services.ratios import (
    BANK_REASON,
    METRIC_NAMES,
    RATIO_BASE_CONCEPTS,
    RATIO_CONCEPTS,
    Fact,
    Inputs,
    NotApplicable,
    Ratio,
    RatioPeriods,
    bank_issuer,
    calculate,
    combine,
    derived,
    enrich,
    percentage,
    quotient,
    report_currency,
)

if TYPE_CHECKING:
    from fundterm.services.company import CompanyService

SHARES = Concept(
    "shares_outstanding",
    "balance",
    "instant",
    ("CommonStockSharesOutstanding",),
    ("NumberOfSharesOutstanding", "NumberOfOrdinarySharesOutstanding"),
)
FUNDAMENTAL_CONCEPTS = (*RATIO_BASE_CONCEPTS, *RATIO_CONCEPTS, SHARES)
METRIC_NAMES.update(
    {
        "share_price": "Kurs je Stammaktie in Berichtswährung",
        "market_cap": "Marktkapitalisierung",
        "enterprise_value": "Enterprise Value",
        "shares_outstanding": "Ausstehende Stammaktien",
        "dividends_per_quote": "Dividenden je Kurseinheit (LTM)",
        "yahoo_close": "Yahoo-Schlusskurs",
        "fx": "Wechselkurs",
        "security_ratio": "Stammaktien je Kurseinheit",
        "trading_close": "Schlusskurs in Kurswährung",
        "split_factor": "Seitherige Splits",
    }
)


def earnings_multiple(price: float, earnings: float) -> float:
    if earnings < 0:
        raise NotApplicable("negativer Gewinn")
    return quotient(price, earnings)


VALUATION_CATALOG = (
    Ratio(
        "pe",
        "Bewertung",
        "KGV",
        "Kurs je Stammaktie geteilt durch veröffentlichtes verwässertes LTM-EPS",
        "×",
        ("share_price", "eps_diluted"),
        earnings_multiple,
    ),
    Ratio(
        "ev_ebitda",
        "Bewertung",
        "EV/EBITDA",
        "Enterprise Value geteilt durch veröffentlichtes LTM-EBITDA",
        "×",
        ("enterprise_value", "ebitda"),
        quotient,
        False,
    ),
    Ratio(
        "ev_sales",
        "Bewertung",
        "EV/Umsatz",
        "Enterprise Value geteilt durch veröffentlichten LTM-Umsatz",
        "×",
        ("enterprise_value", "revenue"),
        quotient,
        False,
    ),
    Ratio(
        "price_sales",
        "Bewertung",
        "KUV",
        "Marktkapitalisierung geteilt durch veröffentlichten LTM-Umsatz",
        "×",
        ("market_cap", "revenue"),
        quotient,
        False,
    ),
    Ratio(
        "price_book",
        "Bewertung",
        "KBV",
        "Marktkapitalisierung geteilt durch zuletzt veröffentlichtes Eigenkapital",
        "×",
        ("market_cap", "equity"),
        quotient,
    ),
    Ratio(
        "fcf_yield",
        "Bewertung",
        "FCF-Rendite",
        "Veröffentlichter LTM-Free-Cashflow geteilt durch Marktkapitalisierung",
        "%",
        ("fcf", "market_cap"),
        percentage,
        False,
    ),
    Ratio(
        "dividend_yield",
        "Bewertung",
        "Dividendenrendite",
        "Yahoo-Dividenden je Kurseinheit der letzten zwölf Monate geteilt durch Schlusskurs",
        "%",
        ("dividends_per_quote", "yahoo_close"),
        percentage,
    ),
)
VALUATIONS = {ratio.key: ratio for ratio in VALUATION_CATALOG}


class FiledFundamentals:
    """Keep the original versions so later restatements never leak into an earlier close."""

    def __init__(self, payload: dict, fiscal_year_end: str) -> None:
        self.fiscal_year_end = fiscal_year_end
        relevant = {
            "us-gaap": {tag for concept in FUNDAMENTAL_CONCEPTS for tag in concept.gaap},
            "ifrs-full": {tag for concept in FUNDAMENTAL_CONCEPTS for tag in concept.ifrs},
            "dei": {"EntityCommonStockSharesOutstanding"},
        }
        self.facts: dict[str, dict] = {}
        self.dates: list[str] = []
        dates: set[str] = set()
        for namespace, tags in relevant.items():
            concepts = payload.get("facts", {}).get(namespace, {})
            self.facts[namespace] = {tag: value for tag, value in concepts.items() if tag in tags}
            dates.update(
                fact["filed"]
                for value in self.facts[namespace].values()
                for facts in value.get("units", {}).values()
                for fact in facts
                if fact.get("filed")
            )
        self.dates = sorted(dates)
        self.rows = self.normalized(self.dates[-1]) if self.dates else []
        self.currency = report_currency(self.rows)
        self._snapshots: dict[str, Inputs] = {}

    def normalized(self, day: str) -> list[Fact]:
        facts = {
            namespace: {
                tag: {
                    "units": {
                        unit: [fact for fact in rows if fact.get("filed") and fact["filed"] <= day]
                        for unit, rows in concept.get("units", {}).items()
                    }
                }
                for tag, concept in concepts.items()
            }
            for namespace, concepts in self.facts.items()
        }
        rows = normalize(
            {"facts": facts}, self.fiscal_year_end, include_ytd=True, concepts=FUNDAMENTAL_CONCEPTS
        )
        tag = "EntityCommonStockSharesOutstanding"
        rows.extend(
            {
                "metric": "shares_outstanding",
                "period": "instant",
                "unit": "shares",
                "end": fact["end"],
                "filed": fact["filed"],
                "value": fact["val"],
                "source": "SEC",
                "tag": tag,
                "accessions": [fact.get("accn")],
            }
            for fact in facts["dei"].get(tag, {}).get("units", {}).get("shares", [])
        )
        return rows

    def snapshot(self, day: str) -> Inputs:
        index = bisect_right(self.dates, day) - 1
        if index < 0:
            return {}
        filed = self.dates[index]
        if filed not in self._snapshots:
            rows = self.rows if index == len(self.dates) - 1 else self.normalized(filed)
            periods = RatioPeriods(rows, report_currency(rows))
            flows: Inputs = {}
            for end in periods.ends("ltm"):
                flows.update(enrich(periods.ltm(end)))
            balances = [
                end
                for kind, end in periods.index
                if kind == "instant" and periods.at(kind, end).keys() - {"shares_outstanding"}
            ]
            balance = periods.at("instant", max(balances, default=""))
            shares = [
                row for row in rows if row["metric"] == "shares_outstanding" and row["end"] <= filed
            ]
            outstanding = max(shares, key=lambda row: (row["end"], row["filed"]), default=None)
            values = enrich({**flows, **balance})
            if outstanding is not None:
                values["shares_outstanding"] = outstanding
            self._snapshots[filed] = values
        return self._snapshots[filed]


@dataclass(frozen=True)
class SecurityRatio:
    filed: str
    shares: float
    source: str


class FilingText(HTMLParser):
    HIDDEN = {"ix:header", "ix:hidden", "script", "style"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.HIDDEN:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self.HIDDEN and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


NUMBERS = {
    word: value
    for value, word in enumerate(
        ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
    )
}
QUANTITY = r"(?:\d+(?:\.\d+)?|" + "|".join(NUMBERS) + ")"
ADS_RATIO = re.compile(
    rf"(?:each|one)\s+(?:American\s+depositary\s+share|ADS)\s+"
    rf"(?:represents|representing|is equivalent to)\s+({QUANTITY})"
    r"(?:\s*\(\s*(\d+(?:\.\d+)?)\s*\))?\s+(?:ordinary|common)\s+shares?\b",
    re.IGNORECASE,
)


def security_ratio(html: str, ticker: str) -> float | None:
    parser = FilingText()
    parser.feed(html)
    text = " ".join(" ".join(parser.parts).split())
    # The registration table establishes whether a ticker trades as ordinary shares.
    direct = re.search(
        rf"\b(?:registered\s+)?ordinary shares?\s+(?:\([^)]{{1,100}}\)\s+)?"
        rf"{re.escape(ticker)}\s+(?:the\s+)?(?:Nasdaq|New York Stock Exchange)\b",
        text[:16000],
        re.IGNORECASE,
    )
    if direct:
        return 1.0
    values = set()
    for word, numeric in ADS_RATIO.findall(text):
        value = float(NUMBERS[word.lower()]) if word.lower() in NUMBERS else float(word)
        if value <= 0 or (numeric and float(numeric) != value):
            return None
        values.add(value)
    return values.pop() if len(values) == 1 else None


class Observations:
    def __init__(self, points: list[dict]) -> None:
        self.rows = {point["time"]: point["value"] for point in points}
        self.days = sorted(self.rows)

    def at(self, day: str, max_age: int = 7) -> tuple[str, float] | None:
        index = bisect_right(self.days, day) - 1
        if index < 0:
            return None
        seen = self.days[index]
        return (
            (seen, self.rows[seen])
            if (date.fromisoformat(day) - date.fromisoformat(seen)).days <= max_age
            else None
        )


class Valuation:
    def __init__(
        self,
        fundamentals: FiledFundamentals,
        market: dict,
        fx: dict,
        security: list[SecurityRatio] | None = None,
        *,
        foreign: bool = False,
        bank: bool = False,
    ) -> None:
        self.fundamentals = fundamentals
        self.market = market
        self.prices = Observations(market.get("points", []))
        self.fx = Observations(fx.get("points", []))
        self.fx_symbol = fx.get("symbol")
        self.security = sorted(security or [], key=lambda info: info.filed)
        self.foreign = foreign
        self.bank = bank

    def quote(self, day: str) -> Inputs:
        quote = self.prices.at(day)
        if quote is None:
            return {}
        seen, value = quote
        currency = self.market.get("currency")
        if not currency:
            return {}
        close = {"value": value, "unit": currency, "source": "Yahoo", "end": seen}
        factor = prod(
            item["value"] for item in self.market.get("splits", []) if item["time"] > seen
        )
        original = (
            derived(
                value * factor,
                [
                    close,
                    {
                        "value": factor,
                        "unit": "×",
                        "source": "Yahoo · Splits",
                    },
                ],
                "Yahoo-Schlusskurs mal nachfolgende Splits",
            )
            if factor != 1
            else close
        )
        values = {"yahoo_close": close, "trading_close": {**original, "end": seen}}
        previous = (date.fromisoformat(seen) - timedelta(days=365)).isoformat()
        dividends = [
            item for item in self.market.get("dividends", []) if previous < item["time"] <= seen
        ]
        if dividends or (self.prices.days[0] <= previous and "dividends" in self.market):
            values["dividends_per_quote"] = {
                "value": sum(item["value"] for item in dividends),
                "unit": currency,
                "source": "Yahoo · Dividenden",
                "end": seen,
                "derived": True,
                "components": [
                    {**item, "end": item["time"], "unit": currency, "source": "Yahoo"}
                    for item in dividends
                ],
            }
        return values

    def _reported_basis(self, fact: Fact, quote_day: str, *, shares: bool = False) -> Fact:
        if not shares and (underlying := fact.get("components")):
            components = [self._reported_basis(item, quote_day) for item in underlying]
            if all(a is b for a, b in zip(components, underlying, strict=True)):
                return fact
            terms = [item["value"] for item in components]
            if len(terms) == 3:
                terms[-1] *= -1
            return derived(sum(terms), components, fact["formula"])
        filed = fact.get("filed")
        if not filed:
            return fact
        factor = prod(
            item["value"]
            for item in self.market.get("splits", [])
            if filed < item["time"] <= quote_day
        )
        if factor == 1:
            return fact
        split = {
            "value": factor,
            "unit": "×",
            "source": "Yahoo · Splits",
            "start": filed,
            "end": quote_day,
        }
        value = fact["value"] * factor if shares else fact["value"] / factor
        return derived(value, [fact, split], "Umrechnung auf Aktienbasis des Stichtags")

    def inputs(self, day: str) -> tuple[Inputs, str | None]:
        values = {**self.fundamentals.snapshot(day), **self.quote(day)}
        close = values.get("trading_close")
        if close is None:
            return values, "Historischer Schlusskurs fehlt"
        security = next((item for item in reversed(self.security) if item.filed <= day), None)
        if self.foreign and security is None:
            return values, "ADR-Verhältnis nicht belegt"
        reporting_currency = (values.get("revenue") or values.get("equity") or {}).get(
            "unit", self.fundamentals.currency
        )
        if not reporting_currency:
            return values, "Berichtswährung fehlt"
        currency = close["unit"]
        fx = (close["end"], 1.0) if currency == reporting_currency else self.fx.at(close["end"])
        if fx is None or fx[1] <= 0:
            return values, f"Wechselkurs {currency}/{reporting_currency} fehlt"
        rate = {
            "value": fx[1],
            "unit": f"{reporting_currency}/{currency}",
            "source": f"Yahoo · {self.fx_symbol}"
            if currency != reporting_currency
            else "Gleiche Währung",
            "end": fx[0],
        }
        share_ratio = {
            "value": security.shares if security else 1.0,
            "unit": "Aktien",
            "source": security.source if security else "Stammaktie",
            "filed": security.filed if security else None,
        }
        values["share_price"] = derived(
            close["value"] * rate["value"] / share_ratio["value"],
            [close, rate, share_ratio],
            "Kurs mal Wechselkurs geteilt durch Stammaktien je Kurseinheit",
            reporting_currency,
        )
        if eps := values.get("eps_diluted"):
            values["eps_diluted"] = self._reported_basis(eps, close["end"])
        if shares := values.get("shares_outstanding"):
            shares = self._reported_basis(shares, close["end"], shares=True)
            values["market_cap"] = derived(
                values["share_price"]["value"] * shares["value"],
                [values["share_price"], shares],
                "Kurs je Stammaktie mal ausstehende Stammaktien",
                reporting_currency,
            )
        combine(
            values,
            "enterprise_value",
            ("market_cap", "debt", "cash_and_investments"),
            lambda cap, debt, liquid: cap + debt - liquid,
            "Marktkapitalisierung plus Finanzschulden minus "
            "Zahlungsmittel und kurzfristige Anlagen",
        )
        return values, None

    def cell(
        self,
        key: str,
        day: str,
        *,
        prepared: tuple[Inputs, str | None] | None = None,
    ) -> dict:
        values, issue = prepared if prepared is not None else self.inputs(day)
        ratio = VALUATIONS[key]
        result = calculate(ratio, values, self.bank)
        if issue and key != "dividend_yield" and result["reason"] != BANK_REASON:
            result["reason"] = issue
        return {"end": day, **result}

    def series(self, key: str, start: str = "") -> list[dict]:
        return [
            self.cell(key, day) for day in self.prices.days[bisect_left(self.prices.days, start) :]
        ]


async def load_market(service: "CompanyService", symbol: str, kind: str) -> dict:
    try:
        return await service.market.load(
            kind,
            symbol,
            "Yahoo",
            PRICE_TTL,
            lambda: service.prices.valuation_market(symbol),
        )
    except ProviderError:
        return {}


async def security_history(service: "CompanyService", company: dict) -> list[SecurityRatio]:
    if not company["foreign_issuer"]:
        return []
    cutoff = service.today().year - 12
    annuals = [
        filing
        for filing in company["filings"]
        if filing["form"] in {"20-F", "40-F", "20-F/A", "40-F/A"}
        and int(filing["filingDate"][:4]) >= cutoff
    ]

    async def read(filing: dict) -> SecurityRatio | None:
        url = (
            f"{archive_dir(company['cik'], filing['accessionNumber'])}/{filing['primaryDocument']}"
        )
        try:
            document = await service._filing_document("adr_cover", url)
        except SecError:
            return None
        shares = await asyncio.to_thread(security_ratio, document or "", company["ticker"])
        return (
            SecurityRatio(filing["filingDate"], shares, f"SEC · {filing['form']} · {url}")
            if shares
            else None
        )

    return [
        result
        for result in await asyncio.gather(*(read(filing) for filing in annuals))
        if result is not None
    ]


async def company_valuation(service: "CompanyService", company: dict) -> Valuation:
    cached = await asyncio.to_thread(service.repo.get, "companyfacts", company["cik"])
    ticker = company["ticker"]
    raw = cached.value if cached else {}
    annuals = {
        row["end"]
        for row in normalize(raw)
        if row["metric"] == "revenue" and row["period"] == "annual"
    }

    async def recover(filing: dict) -> dict:
        try:
            return await service._instance(company["cik"], filing)
        except SecError:
            return {}

    missing = [
        filing
        for filing in company["filings"]
        if company["foreign_issuer"]
        and filing["form"] in {"20-F", "40-F"}
        and filing.get("isXBRL")
        and filing.get("reportDate") not in annuals
        and filing.get("reportDate", "") >= str(service.today().year - 12)
    ]
    quotes, security, recovered = await asyncio.gather(
        load_market(service, ticker, "valuation_market"),
        security_history(service, company),
        asyncio.gather(*(recover(filing) for filing in missing)),
    )
    if any(recovered):
        raw = deepcopy(raw)
        for instance in recovered:
            merge_instance(raw, instance)
    fundamentals = await asyncio.to_thread(
        FiledFundamentals,
        raw,
        company.get("fiscal_year_end") or "",
    )
    currency = quotes.get("currency")
    reporting = fundamentals.currency
    fx = {}
    if currency and reporting and currency != reporting:
        fx = await load_market(service, f"{currency}{reporting}=X", "valuation_fx")
    return Valuation(
        fundamentals,
        quotes,
        fx,
        security,
        foreign=company["foreign_issuer"],
        bank=bank_issuer(company.get("sic")),
    )
