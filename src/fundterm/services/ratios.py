"""Financial ratios and their auditable inputs."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from math import isfinite
from typing import Any

from fundterm.providers.sec.concepts import CONCEPTS, Concept

Fact = dict[str, Any]
Inputs = dict[str, Fact]
BANK_REASON = "für Banken nicht anwendbar"

# Keep the additional tags local to ratios so the Financials tab keeps its existing rows.
RATIO_CONCEPTS = (
    Concept(
        "depreciation",
        "cashflow",
        "flow",
        (
            "DepreciationDepletionAndAmortization",
            "DepreciationAndAmortization",
            "DepreciationDepletionAndAmortizationPropertyPlantAndEquipment",
            "Depreciation",
        ),
        (
            "DepreciationAndAmortisationExpense",
            "AdjustmentsForDepreciationExpense",
            "DepreciationExpense",
        ),
    ),
    Concept(
        "interest_expense",
        "income",
        "flow",
        ("InterestExpense", "InterestAndDebtExpense", "InterestExpenseDebt"),
        ("InterestExpense", "InterestExpenseOnBorrowings"),
    ),
    Concept(
        "pretax_income",
        "income",
        "flow",
        (
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ),
        ("ProfitLossBeforeTax",),
    ),
    Concept(
        "income_tax",
        "income",
        "flow",
        ("IncomeTaxExpenseBenefit",),
        ("IncomeTaxExpenseContinuingOperations",),
    ),
    Concept("debt", "balance", "instant", ("DebtCurrentAndNoncurrent",), ("Borrowings",)),
    Concept(
        "current_debt",
        "balance",
        "instant",
        (
            "DebtCurrent",
            "LongTermDebtCurrent",
            "OtherLongTermDebtCurrent",
            "LongTermDebtAndCapitalLeaseObligationsCurrent",
        ),
        ("CurrentBorrowings", "CurrentPortionOfLongtermBorrowings"),
    ),
    Concept(
        "noncurrent_debt",
        "balance",
        "instant",
        ("LongTermDebtNoncurrent", "LongTermDebtAndFinanceLeaseObligationsNoncurrent"),
        ("NoncurrentBorrowings", "LongtermBorrowings"),
    ),
    Concept("term_debt", "balance", "instant", ("LongTermDebt",), ()),
    Concept(
        "short_borrowings",
        "balance",
        "instant",
        ("ShortTermBorrowings", "OtherShortTermBorrowings", "CommercialPaper"),
        ("ShorttermBorrowings",),
    ),
    Concept("net_interest_income", "income", "flow", ("InterestIncomeExpenseNet",), ()),
    Concept("noninterest_income", "income", "flow", ("NoninterestIncome",), ()),
    Concept(
        "short_investments",
        "balance",
        "instant",
        (
            "ShortTermInvestments",
            "MarketableSecuritiesCurrent",
            "AvailableForSaleSecuritiesCurrent",
            "DebtSecuritiesCurrent",
        ),
        ("ShorttermInvestments",),
    ),
    Concept(
        "cash_and_investments",
        "balance",
        "instant",
        ("CashCashEquivalentsAndShortTermInvestments",),
        (),
    ),
    Concept(
        "ifrs_cash_assets_pnl",
        "balance",
        "instant",
        (),
        ("CurrentFinancialAssetsAtFairValueThroughProfitOrLoss",),
    ),
    Concept(
        "ifrs_cash_assets_oci",
        "balance",
        "instant",
        (),
        ("CurrentFinancialAssetsAtFairValueThroughOtherComprehensiveIncome",),
    ),
    Concept(
        "ifrs_cash_assets_ac", "balance", "instant", (), ("CurrentFinancialAssetsAtAmortisedCost",)
    ),
    Concept(
        "ifrs_noncurrent_bonds",
        "balance",
        "instant",
        (),
        ("NoncurrentPortionOfNoncurrentBondsIssued",),
    ),
    Concept(
        "receivables",
        "balance",
        "instant",
        ("AccountsReceivableNetCurrent",),
        ("CurrentTradeReceivables", "TradeAndOtherCurrentReceivables"),
    ),
    Concept("inventory", "balance", "instant", ("InventoryNet",), ("Inventories",)),
    Concept(
        "payables",
        "balance",
        "instant",
        ("AccountsPayableCurrent",),
        ("CurrentTradePayables", "TradeAndOtherCurrentPayables"),
    ),
    Concept(
        "diluted_shares",
        "income",
        "average",
        ("WeightedAverageNumberOfDilutedSharesOutstanding",),
        ("DilutedWeightedAverageShares", "WeightedAverageNumberOfOrdinarySharesOutstandingDiluted"),
    ),
    Concept(
        "dividends_paid",
        "cashflow",
        "flow",
        ("PaymentsOfDividendsCommonStock", "PaymentsOfDividends"),
        ("DividendsPaid",),
    ),
    Concept(
        "repurchases",
        "cashflow",
        "flow",
        ("PaymentsForRepurchaseOfCommonStock",),
        ("PaymentsToAcquireOrRedeemEntitysShares",),
    ),
)
RATIO_BASE_CONCEPTS = tuple(
    replace(
        concept,
        gaap=(*concept.gaap, "PaymentsToAcquireProductiveAssets"),
        ifrs=(*concept.ifrs, "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"),
    )
    if concept.metric == "capital_expenditure"
    else concept
    for concept in CONCEPTS
)
METRIC_NAMES = {
    "revenue": "Umsatz",
    "cost_of_revenue": "Umsatzkosten",
    "gross_profit": "Bruttoergebnis",
    "operating_income": "Operatives Ergebnis",
    "net_income": "Nettogewinn",
    "eps_diluted": "Verwässertes EPS",
    "depreciation": "Abschreibungen",
    "operating_cash_flow": "Operativer Cashflow",
    "capital_expenditure": "Investitionsausgaben",
    "interest_expense": "Zinsaufwand",
    "pretax_income": "Vorsteuergewinn",
    "income_tax": "Steuern",
    "debt": "Finanzschulden",
    "cash": "Zahlungsmittel",
    "short_investments": "Kurzfristige Anlagen",
    "cash_and_investments": "Zahlungsmittel und kurzfristige Anlagen",
    "equity": "Eigenkapital",
    "assets": "Bilanzsumme",
    "current_assets": "Umlaufvermögen",
    "current_liabilities": "Kurzfristige Verbindlichkeiten",
    "receivables": "Forderungen",
    "inventory": "Vorräte",
    "payables": "Lieferantenverbindlichkeiten",
    "diluted_shares": "Verwässerte Aktien",
    "dividends_paid": "Gezahlte Dividenden",
    "repurchases": "Aktienrückkäufe",
    "fcf": "Free Cashflow",
    "ebitda": "EBITDA",
    "net_debt": "Nettoverschuldung",
    "term_debt": "Langfristige Finanzschulden einschließlich laufender Anteile",
    "short_borrowings": "Kurzfristige Kreditaufnahme",
    "net_interest_income": "Nettozinsertrag",
    "noninterest_income": "Zinsunabhängiger Ertrag",
    "invested_capital": "Investiertes Kapital",
    "tax_rate": "Effektiver Steuersatz",
}
FLOW_KINDS = {
    item.metric: item.kind for item in (*CONCEPTS, *RATIO_CONCEPTS) if item.kind != "instant"
}


class NotApplicable(ValueError):
    pass


def quotient(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        raise NotApplicable("Nenner ist null oder negativ")
    return numerator / denominator


def percentage(numerator: float, denominator: float) -> float:
    return quotient(numerator, denominator) * 100


def growth(current: float, prior: float) -> float:
    return percentage(current - prior, prior)


def cagr(current: float, prior: float) -> float:
    if current < 0:
        raise NotApplicable("Endwert ist negativ")
    return (quotient(current, prior) ** (1 / 3) - 1) * 100


@dataclass(frozen=True)
class Ratio:
    key: str
    group: str
    name: str
    formula: str
    unit: str
    inputs: tuple[str, ...]
    compute: Callable[..., float]
    bank: bool = True


CATALOG = (
    Ratio(
        "gross_margin",
        "Rentabilität",
        "Bruttomarge",
        "Bruttoergebnis geteilt durch Umsatz",
        "%",
        ("gross_profit", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "operating_margin",
        "Rentabilität",
        "Operative Marge",
        "Operatives Ergebnis geteilt durch Umsatz",
        "%",
        ("operating_income", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "ebitda_margin",
        "Rentabilität",
        "EBITDA-Marge",
        "EBITDA geteilt durch Umsatz",
        "%",
        ("ebitda", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "net_margin",
        "Rentabilität",
        "Nettomarge",
        "Nettogewinn geteilt durch Umsatz",
        "%",
        ("net_income", "revenue"),
        percentage,
    ),
    Ratio(
        "fcf_margin",
        "Rentabilität",
        "FCF-Marge",
        "Free Cashflow geteilt durch Umsatz",
        "%",
        ("fcf", "revenue"),
        percentage,
        False,
    ),
    *(
        Ratio(
            f"{key}_{term}",
            "Wachstum",
            f"{name} · {label}",
            formula,
            "%",
            (metric, f"{metric}_{years}y"),
            compute,
            bank,
        )
        for key, name, metric, bank in (
            ("revenue", "Umsatz", "revenue", True),
            ("operating", "Operatives Ergebnis", "operating_income", False),
            ("eps", "EPS", "eps_diluted", True),
            ("fcf", "Free Cashflow", "fcf", False),
        )
        for term, years, label, formula, compute in (
            (
                "growth",
                1,
                "zum Vorjahr",
                "Aktueller Wert minus Vorjahreswert, geteilt durch Vorjahreswert",
                growth,
            ),
            (
                "cagr",
                3,
                "3-Jahres-CAGR",
                "Kubikwurzel aus aktuellem Wert geteilt durch Wert vor drei Jahren, minus eins",
                cagr,
            ),
        )
    ),
    Ratio(
        "roe",
        "Kapitalrendite",
        "ROE",
        "Nettogewinn geteilt durch Eigenkapital am Stichtag",
        "%",
        ("net_income_run", "equity"),
        percentage,
    ),
    Ratio(
        "roa",
        "Kapitalrendite",
        "ROA",
        "Nettogewinn geteilt durch Bilanzsumme am Stichtag",
        "%",
        ("net_income_run", "assets"),
        percentage,
    ),
    Ratio(
        "roic",
        "Kapitalrendite",
        "ROIC",
        "Operatives Ergebnis nach effektivem Steuersatz geteilt durch "
        "investiertes Kapital am Stichtag",
        "%",
        ("operating_income_run", "tax_rate_run", "invested_capital"),
        lambda operating, tax, capital: percentage(operating * (1 - tax), capital),
        False,
    ),
    Ratio(
        "net_debt_ebitda",
        "Verschuldung und Liquidität",
        "Nettoverschuldung/EBITDA",
        "Nettoverschuldung geteilt durch EBITDA",
        "×",
        ("net_debt", "ebitda_run"),
        quotient,
        False,
    ),
    Ratio(
        "debt_equity",
        "Verschuldung und Liquidität",
        "Verschuldungsgrad",
        "Finanzschulden geteilt durch Eigenkapital",
        "×",
        ("debt", "equity"),
        quotient,
        False,
    ),
    Ratio(
        "interest_coverage",
        "Verschuldung und Liquidität",
        "Zinsdeckung",
        "Operatives Ergebnis geteilt durch Zinsaufwand",
        "×",
        ("operating_income", "interest_expense"),
        quotient,
        False,
    ),
    Ratio(
        "current_ratio",
        "Verschuldung und Liquidität",
        "Current Ratio",
        "Umlaufvermögen geteilt durch kurzfristige Verbindlichkeiten",
        "×",
        ("current_assets", "current_liabilities"),
        quotient,
        False,
    ),
    Ratio(
        "asset_turnover",
        "Effizienz",
        "Kapitalumschlag",
        "Umsatz geteilt durch Bilanzsumme am Stichtag",
        "×",
        ("revenue_run", "assets"),
        quotient,
        False,
    ),
    Ratio(
        "dso",
        "Effizienz",
        "DSO",
        "Forderungen mal 365 geteilt durch Umsatz",
        "Tage",
        ("receivables", "revenue_run"),
        lambda stock, flow: quotient(stock * 365, flow),
        False,
    ),
    Ratio(
        "dio",
        "Effizienz",
        "DIO",
        "Vorräte mal 365 geteilt durch Umsatzkosten",
        "Tage",
        ("inventory", "cost_of_revenue_run"),
        lambda stock, flow: quotient(stock * 365, flow),
        False,
    ),
    Ratio(
        "dpo",
        "Effizienz",
        "DPO",
        "Lieferantenverbindlichkeiten mal 365 geteilt durch Umsatzkosten",
        "Tage",
        ("payables", "cost_of_revenue_run"),
        lambda stock, flow: quotient(stock * 365, flow),
        False,
    ),
    Ratio(
        "diluted_shares",
        "Aktionäre",
        "Verwässerte Aktienanzahl",
        "Gewichtete durchschnittliche verwässerte Aktienanzahl",
        "Aktien",
        ("diluted_shares",),
        float,
    ),
    Ratio(
        "share_growth",
        "Aktionäre",
        "Verwässerte Aktien · zum Vorjahr",
        "Aktuelle Aktienanzahl minus Vorjahreswert, geteilt durch Vorjahreswert",
        "%",
        ("diluted_shares", "diluted_shares_1y"),
        growth,
    ),
    Ratio(
        "payout_ratio",
        "Aktionäre",
        "Ausschüttungsquote",
        "Gezahlte Dividenden geteilt durch Nettogewinn",
        "%",
        ("dividends_paid", "net_income"),
        percentage,
    ),
    Ratio(
        "repurchases",
        "Aktionäre",
        "Aktienrückkäufe",
        "Zahlungen für Aktienrückkäufe in der Berichtswährung",
        "Währung",
        ("repurchases",),
        float,
    ),
)


def input_name(key: str) -> str:
    metric, _, suffix = key.rpartition("_")
    if suffix in {"run", "1y", "3y"}:
        suffix = {"run": "", "1y": " (Vorjahr)", "3y": " (vor drei Jahren)"}[suffix]
        return METRIC_NAMES.get(metric, metric) + suffix
    return METRIC_NAMES.get(key, key)


def calculate(ratio: Ratio, inputs: Inputs, bank: bool = False) -> dict[str, Any]:
    used = [
        {"key": key, "name": input_name(key), **inputs[key]}
        for key in ratio.inputs
        if key in inputs
    ]
    reason = None
    value = None
    if bank and not ratio.bank:
        reason = BANK_REASON
    elif missing := next((key for key in ratio.inputs if key not in inputs), None):
        reason = f"Fehlender Eingangswert: {input_name(missing)}"
    else:
        try:
            value = ratio.compute(*(fact["value"] for fact in used))
            if not isfinite(value):
                raise NotApplicable("Ergebnis ist nicht endlich")
        except NotApplicable as error:
            reason, value = str(error), None
    return {
        "value": value,
        "reason": reason,
        "inputs": used,
        "derived": any(fact.get("derived", False) for fact in used),
    }


def derived(value: float, components: list[Fact], formula: str, unit: str | None = None) -> Fact:
    return {
        "value": value,
        "unit": unit or components[0]["unit"],
        "derived": True,
        "formula": formula,
        "components": components,
        "source": " + ".join(
            dict.fromkeys(
                source
                for fact in components
                for source in (
                    label.partition(" · ")[0] for label in fact.get("source", "SEC").split(" + ")
                )
            )
        ),
        "end": max((fact.get("end") or "" for fact in components), default="") or None,
        "filed": max((fact.get("filed") or "" for fact in components), default="") or None,
    }


def combine(
    values: Inputs,
    key: str,
    keys: tuple[str, ...],
    operation: Callable[..., float],
    formula: str,
    unit: str | None = None,
) -> None:
    if key in values or not all(item in values for item in keys):
        return
    components = [values[item] for item in keys]
    if len({item["unit"] for item in components}) != 1:
        return
    try:
        values[key] = derived(
            operation(*(item["value"] for item in components)), components, formula, unit
        )
    except NotApplicable:
        pass


def enrich(values: Inputs) -> Inputs:
    combine(
        values,
        "gross_profit",
        ("revenue", "cost_of_revenue"),
        lambda a, b: a - b,
        "Umsatz minus Umsatzkosten",
    )
    combine(
        values,
        "fcf",
        ("operating_cash_flow", "capital_expenditure"),
        lambda a, b: a - b,
        "Operativer Cashflow minus Investitionsausgaben",
    )
    combine(
        values,
        "ebitda",
        ("operating_income", "depreciation"),
        lambda a, b: a + b,
        "Operatives Ergebnis plus Abschreibungen",
    )
    combine(
        values,
        "revenue",
        ("net_interest_income", "noninterest_income"),
        lambda a, b: a + b,
        "Nettozinsertrag plus zinsunabhängiger Ertrag",
    )
    if "debt" not in values:
        long_term = values.get("noncurrent_debt")
        if long_term and "ifrs_noncurrent_bonds" in values:
            bond = values["ifrs_noncurrent_bonds"]
            values["noncurrent_debt"] = derived(
                long_term["value"] + bond["value"],
                [long_term, bond],
                "Langfristige Kredite plus langfristige Anleihen",
            )
        if "term_debt" in values:
            if "short_borrowings" in values:
                combine(
                    values,
                    "debt",
                    ("term_debt", "short_borrowings"),
                    lambda a, b: a + b,
                    "Langfristige Finanzschulden plus kurzfristige Kreditaufnahme",
                )
            else:
                values["debt"] = values["term_debt"]
        else:
            current = values.get("current_debt")
            if current and current.get("tag") != "DebtCurrent" and "short_borrowings" in values:
                combine(
                    values,
                    "total_current_debt",
                    ("current_debt", "short_borrowings"),
                    lambda a, b: a + b,
                    "Laufende Anteile plus kurzfristige Kreditaufnahme",
                )
            else:
                total_current = current or values.get("short_borrowings")
                if total_current:
                    values["total_current_debt"] = total_current
            combine(
                values,
                "debt",
                ("total_current_debt", "noncurrent_debt"),
                lambda a, b: a + b,
                "Kurzfristige plus langfristige Finanzschulden",
            )
    combine(
        values,
        "short_investments",
        ("ifrs_cash_assets_pnl", "ifrs_cash_assets_oci", "ifrs_cash_assets_ac"),
        lambda a, b, c: a + b + c,
        "Kurzfristige Finanzanlagen nach IFRS-Bewertungskategorien",
    )
    combine(
        values,
        "cash_and_investments",
        ("cash", "short_investments"),
        lambda a, b: a + b,
        "Zahlungsmittel plus kurzfristige Anlagen",
    )
    combine(
        values,
        "net_debt",
        ("debt", "cash_and_investments"),
        lambda a, b: a - b,
        "Finanzschulden minus Zahlungsmittel und kurzfristige Anlagen",
    )
    combine(
        values,
        "invested_capital",
        ("equity", "net_debt"),
        lambda a, b: a + b,
        "Eigenkapital plus Nettoverschuldung",
    )
    combine(
        values,
        "tax_rate",
        ("income_tax", "pretax_income"),
        quotient,
        "Steuern geteilt durch Vorsteuergewinn",
        "Anteil",
    )
    return values


def report_currency(rows: list[Fact]) -> str:
    annual = [
        row
        for row in rows
        if row["metric"] in {"revenue", "net_interest_income"} and row["period"] == "annual"
    ]
    return (
        str(max(annual, key=lambda row: (row["end"], row.get("filed") or ""))["unit"])
        if annual
        else ""
    )


def bank_issuer(sic: str | None) -> bool:
    return bool(sic and (sic.startswith("60") or sic == "6712"))


class RatioPeriods:
    def __init__(self, rows: list[Fact], currency: str | None = None) -> None:
        self.currency = currency or report_currency(rows)
        self.index: dict[tuple[str, str], Inputs] = {}
        for row in rows:
            unit = row["unit"]
            if self.currency and unit not in {
                self.currency,
                f"{self.currency}/shares",
                "shares",
                "pure",
            }:
                continue
            period = self.index.setdefault((row["period"], row["end"]), {})
            old = period.get(row["metric"])
            if (
                old is None
                or (row.get("source") == "SEC" and old.get("source") != "SEC")
                or (
                    old.get("source") == row.get("source")
                    and (row.get("filed") or "") > (old.get("filed") or "")
                )
            ):
                period[row["metric"]] = row

    def ends(self, mode: str) -> list[str]:
        periods = {"annual"} if mode == "annual" else {"quarter"}
        if mode == "ltm":
            periods |= {"annual", "half", "nine_months"}
        return sorted({end for (period, end) in self.index if period in periods})

    def at(self, period: str, end: str) -> Inputs:
        return self.index.get((period, end), {})

    def prior_end(self, mode: str, end: str, years: int) -> str:
        ref = date.fromisoformat(end)
        target = ref.toordinal() - round(365.25 * years)
        choices = [
            (abs(date.fromisoformat(item).toordinal() - target), item) for item in self.ends(mode)
        ]
        distance, match = min(choices, default=(999, ""))
        return match if distance <= 14 else ""

    def ltm(self, end: str) -> Inputs:
        if annual := self.at("annual", end):
            return dict(annual)
        trailing = [item for item in self.ends("quarter") if item <= end][-4:]
        flows = {}
        if (
            len(trailing) == 4
            and trailing[-1] == end
            and all(
                70 <= (date.fromisoformat(b) - date.fromisoformat(a)).days <= 110
                for a, b in zip(trailing, trailing[1:], strict=False)
            )
        ):
            quarters = [self.at("quarter", item) for item in trailing]
            for metric, kind in FLOW_KINDS.items():
                if all(metric in quarter for quarter in quarters):
                    facts = [quarter[metric] for quarter in quarters]
                    if kind == "average":
                        days = [
                            (
                                date.fromisoformat(fact["end"]) - date.fromisoformat(fact["start"])
                            ).days
                            + 1
                            if fact.get("start")
                            else 91
                            for fact in facts
                        ]
                        value = sum(
                            fact["value"] * count for fact, count in zip(facts, days, strict=True)
                        )
                        flows[metric] = derived(
                            value / sum(days), facts, "Nach Quartalstagen gewichteter Durchschnitt"
                        )
                    else:
                        flows[metric] = derived(
                            sum(fact["value"] for fact in facts), facts, "Summe aus vier Quartalen"
                        )
        # A reported year bridged with current and comparative year-to-date flows.
        latest = max((item for item in self.ends("annual") if item < end), default="")
        if not latest or (date.fromisoformat(end) - date.fromisoformat(latest)).days > 300:
            return flows
        annual = self.at("annual", latest)
        prior_year = self.prior_end("ltm", end, 1)
        for period in ("quarter", "half", "nine_months"):
            current = self.at(period, end)
            previous = self.at(period, prior_year)
            for metric, kind in FLOW_KINDS.items():
                if (
                    kind != "average"
                    and metric in annual
                    and metric in current
                    and metric in previous
                ):
                    base, new, old = annual[metric], current[metric], previous[metric]
                    if (
                        new.get("start")
                        and (date.fromisoformat(new["start"]) - date.fromisoformat(latest)).days
                        == 1
                    ):
                        flows[metric] = derived(
                            base["value"] + new["value"] - old["value"],
                            [base, new, old],
                            "Geschäftsjahr plus laufendes minus vergleichbares Vorjahres-YTD",
                        )
        return flows

    def inputs(self, mode: str, end: str) -> Inputs:
        if mode == "ltm":
            current = self.ltm(end)
        else:
            current = dict(self.at(mode, end))
        values = enrich({**current, **self.at("instant", end)})
        run = enrich(self.ltm(end)) if mode == "quarter" else values
        values = {**values, **{f"{key}_run": fact for key, fact in run.items()}}
        for years in (1, 3):
            previous_end = self.prior_end(mode, end, years)
            previous = (
                self.ltm(previous_end) if mode == "ltm" else dict(self.at(mode, previous_end))
            )
            values.update({f"{key}_{years}y": fact for key, fact in enrich(previous).items()})
        return values
