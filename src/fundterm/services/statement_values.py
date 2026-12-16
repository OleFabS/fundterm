"""Shared financial statement values used by tables and point-in-time ratios."""

from collections.abc import Callable
from math import isclose
from typing import Any

from fundterm import text
from fundterm.services.statement_templates import REMAINDERS, StatementRow

Fact = dict[str, Any]
Inputs = dict[str, Fact]


class NotApplicable(ValueError):
    pass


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


def derive_statement_values(values: Inputs) -> Inputs:
    combine(
        values,
        "gross_profit",
        ("revenue", "cost_of_revenue"),
        lambda a, b: a - b,
        text.REVENUE_MINUS_COST_OF_REVENUES,
    )
    combine(
        values,
        "net_fee_income",
        ("fee_income", "fee_expense"),
        lambda a, b: a - b,
        text.FEE_INCOME_MINUS_FEE_EXPENSE,
    )
    combine(
        values,
        "operating_expenses",
        ("gross_profit", "operating_income"),
        lambda a, b: a - b,
        text.GROSS_PROFIT_MINUS_OPERATING_PROFIT,
    )
    capex = values.get("capital_expenditure", {})
    yahoo_capex = capex.get("source") == "Yahoo"
    combine(
        values,
        "fcf",
        ("operating_cash_flow", "capital_expenditure"),
        lambda a, b: a - (abs(b) if yahoo_capex else b),
        text.OPERATING_CASH_FLOW_MINUS_ABSOLUTE_CAPITAL_EXPENDITURES
        if yahoo_capex and capex["value"] < 0
        else text.OPERATING_CASH_FLOW_MINUS_CAPITAL_EXPENDITURES,
    )
    combine(
        values,
        "ebitda",
        ("operating_income", "depreciation"),
        lambda a, b: a + b,
        text.OPERATING_PROFIT_PLUS_DEPRECIATION_AND_AMORTIZATION,
    )
    combine(
        values,
        "revenue",
        ("net_interest_income", "noninterest_income"),
        lambda a, b: a + b,
        text.NET_INTEREST_INCOME_PLUS_NONINTEREST_INCOME,
    )
    if "debt" not in values:
        long_term = values.get("noncurrent_debt")
        if long_term and "ifrs_noncurrent_bonds" in values:
            bond = values["ifrs_noncurrent_bonds"]
            values["noncurrent_debt"] = derived(
                long_term["value"] + bond["value"],
                [long_term, bond],
                text.LONG_TERM_LOANS_PLUS_LONG_TERM_BONDS,
            )
        if "term_debt" in values:
            if "short_borrowings" in values:
                combine(
                    values,
                    "debt",
                    ("term_debt", "short_borrowings"),
                    lambda a, b: a + b,
                    text.LONG_TERM_DEBT_PLUS_SHORT_TERM_BORROWINGS,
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
                    text.CURRENT_PORTION_PLUS_SHORT_TERM_BORROWINGS,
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
                text.SHORT_TERM_PLUS_LONG_TERM_DEBT,
            )
    combine(
        values,
        "short_investments",
        ("ifrs_cash_assets_pnl", "ifrs_cash_assets_oci", "ifrs_cash_assets_ac"),
        lambda a, b, c: a + b + c,
        text.SHORT_TERM_INVESTMENTS_BY_IFRS_MEASUREMENT_CATEGORY,
    )
    combine(
        values,
        "cash_and_investments",
        ("cash", "short_investments"),
        lambda a, b: a + b,
        text.CASH_PLUS_SHORT_TERM_INVESTMENTS,
    )
    if "cash_and_investments" not in values and "short_investments" not in values:
        cash = values.get("cash")
        total = values.get("current_assets")
        others = [
            values[key]
            for key in ("receivables", "inventory", "other_current_assets")
            if key in values
        ]
        if cash and total and others:
            parts = [cash, total, *others]
            if (
                total.get("end")
                and all(fact.get("end") == total["end"] for fact in parts)
                and len({fact["unit"] for fact in parts}) == 1
                and not any(fact.get("derived") for fact in parts)
                and all(fact["value"] >= 0 for fact in parts)
                and isclose(
                    sum(fact["value"] for fact in [cash, *others]),
                    total["value"],
                    rel_tol=1e-12,
                    abs_tol=0.01,
                )
            ):
                names = {
                    "receivables": "receivables",
                    "inventory": "inventory",
                    "other_current_assets": "other current assets",
                }
                labels = ", ".join(
                    names[key]
                    for key in ("receivables", "inventory", "other_current_assets")
                    if key in values
                )
                values["cash_and_investments"] = derived(
                    cash["value"],
                    parts,
                    f"Cash only; reported current assets reconcile to cash, {labels}",
                )
    combine(
        values,
        "lease_liabilities",
        ("current_operating_lease", "noncurrent_operating_lease"),
        lambda current, noncurrent: current + noncurrent,
        "Current plus noncurrent operating lease liabilities",
    )
    if "liabilities" not in values and "liabilities_and_equity" in values and "equity" in values:
        nci = values.get("noncontrolling_interest")
        equity_tag = values["equity"].get("tag") or ""
        equity_with_nci = (
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
        )
        if nci is not None and equity_tag not in {equity_with_nci, "Equity"}:
            combine(
                values,
                "liabilities",
                ("liabilities_and_equity", "equity", "noncontrolling_interest"),
                lambda total, eq, minor: total - eq - minor,
                "Total liabilities and equity minus shareholders' equity "
                "and noncontrolling interests",
            )
        else:
            combine(
                values,
                "liabilities",
                ("liabilities_and_equity", "equity"),
                lambda total, eq: total - eq,
                "Total liabilities and equity minus shareholders' equity",
            )
    if "debt" not in values and "total_current_debt" not in values:
        long_term = values.get("noncurrent_debt")
        current = values.get("current_liabilities")
        parts = [
            values[key]
            for key in (
                "payables",
                "accrued_current_liabilities",
                "current_operating_lease",
                "deferred_revenue",
                "other_current_liabilities",
            )
            if key in values
        ]
        if (
            long_term
            and current
            and parts
            and current.get("end")
            and current.get("unit")
            and all(
                fact.get("end") == current["end"]
                and fact.get("unit") == current["unit"]
                and not fact.get("derived")
                for fact in (long_term, current, *parts)
            )
            and isclose(
                sum(fact["value"] for fact in parts),
                current["value"],
                rel_tol=1e-12,
                abs_tol=0.01,
            )
        ):
            values["debt"] = derived(
                long_term["value"],
                [long_term, current, *parts],
                "Long-term debt only; reported current liabilities reconcile "
                "without short-term debt",
            )
    if (
        "debt" not in values
        and not values.keys() & {"short_borrowings", "current_debt", "term_debt", "noncurrent_debt"}
        and (liabilities := values.get("liabilities"))
        and (current := values.get("current_liabilities"))
        and (other := values.get("other_noncurrent_liabilities"))
    ):
        identified = [current, other]
        if noncurrent_lease := values.get("noncurrent_operating_lease"):
            identified.append(noncurrent_lease)
        if all(fact["end"] == liabilities["end"] for fact in identified) and isclose(
            sum(fact["value"] for fact in identified),
            liabilities["value"],
            abs_tol=0.01,
        ):
            values["debt"] = derived(
                0,
                [liabilities, *identified],
                "No separately reported debt; reported liabilities reconcile to the total",
            )
    debt = values.get("debt")
    lease = values.get("lease_liabilities")
    # IFRS borrowings can already include leases; only add separately tagged US GAAP
    # operating leases, which do not overlap with finance leases in the debt tags.
    if debt and lease and lease.get("tag") != "LeaseLiabilities":
        combine(
            values,
            "total_debt",
            ("debt", "lease_liabilities"),
            lambda a, b: a + b,
            "Financial debt plus separately reported operating lease liabilities",
        )
    elif debt:
        values["total_debt"] = debt
    combine(
        values,
        "net_debt",
        ("total_debt", "cash_and_investments"),
        lambda a, b: a - b,
        "Total debt minus cash and short-term investments",
    )
    return values


def reconcile_statement(values: Inputs, template: tuple[StatementRow, ...]) -> None:
    for total, (other, adjustment) in REMAINDERS.items():
        if total not in values or not any(row.metric == total for row in template):
            continue
        target = adjustment if other in values else other
        if target is None:
            continue
        parents = {row.metric: row.parent for row in template}
        children = []
        for row in template:
            if row.metric not in values or row.metric == target:
                continue
            parent = row.parent
            while parent and parent not in values:
                parent = parents[parent]
            if parent == total:
                children.append(row)
        if not children:
            continue
        parts = [values[row.metric] for row in children]
        balance = values[total]["value"]
        signs = [
            1
            if fact.get("source") == "Yahoo" and row.sign == -1 and fact["value"] < 0
            else row.sign
            for row, fact in zip(children, parts, strict=True)
        ]
        subtotal = sum(fact["value"] * sign for fact, sign in zip(parts, signs, strict=True))
        if not isclose(balance, subtotal, rel_tol=1e-12, abs_tol=0.01):
            labels = " − ".join(
                f"({row.name})" if sign == 1 else f"(−{row.name})"
                for row, sign in zip(children, signs, strict=True)
            )
            name = next(row.name for row in template if row.metric == total)
            values[target] = derived(
                balance - subtotal, [values[total], *parts], f"{name} − {labels}"
            )


def complete_statement_rows(
    rows: list[Fact], templates: dict[str, tuple[StatementRow, ...]]
) -> list[Fact]:
    """Derive within one period and unit, preserving source and filing lineage."""
    grouped: dict[tuple[str, str, str], Inputs] = {}
    for row in rows:
        period_key = (row["period"], row["end"], row["unit"])
        group = grouped.setdefault(period_key, {})
        old = group.get(row["metric"])
        if old is None or (not row["derived"], row.get("filed") or "") > (
            not old["derived"],
            old.get("filed") or "",
        ):
            group[row["metric"]] = row

    statements = {row.metric: key for key, template in templates.items() for row in template}
    output: list[Fact] = []
    for group in grouped.values():
        values = derive_statement_values(dict(group))
        for template in templates.values():
            reconcile_statement(values, template)
        for key in values.keys() - group.keys():
            if key not in statements:
                continue
            value = values[key]
            parts = value.get("components") or [value]
            anchor = parts[0]
            while anchor.get("components"):
                anchor = anchor["components"][0]
            output.append(
                {
                    **value,
                    "metric": key,
                    "statement": statements[key],
                    "period": anchor["period"],
                    "start": anchor.get("start"),
                    "tag": None,
                    "namespace": None,
                    "fiscal_year": anchor.get("fiscal_year"),
                    "fiscal_quarter": anchor.get("fiscal_quarter"),
                    "fiscal_year_end": anchor.get("fiscal_year_end"),
                    "accessions": statement_accessions(parts),
                    "derivation": {
                        "operation": "formula",
                        "formula": value.get("formula"),
                    },
                }
            )
    return sorted(
        [*rows, *output], key=lambda row: (row["end"], row["metric"], row["period"], row["unit"])
    )


def statement_accessions(parts: list[Fact]) -> list[str]:
    return list(
        dict.fromkeys(
            accession
            for part in parts
            for accession in (
                statement_accessions(part["components"])
                if part.get("components")
                else part.get("accessions", [])
            )
            if accession
        )
    )
