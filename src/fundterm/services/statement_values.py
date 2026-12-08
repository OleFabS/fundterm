"""Shared financial statement values used by tables and point-in-time ratios."""

from collections.abc import Callable
from math import isclose
from typing import Any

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
        "Umsatz minus Umsatzkosten",
    )
    combine(
        values,
        "net_fee_income",
        ("fee_income", "fee_expense"),
        lambda a, b: a - b,
        "Provisionserträge minus Provisionsaufwand",
    )
    combine(
        values,
        "operating_expenses",
        ("gross_profit", "operating_income"),
        lambda a, b: a - b,
        "Bruttoergebnis minus Betriebsergebnis",
    )
    capex = values.get("capital_expenditure", {})
    yahoo_capex = capex.get("source") == "Yahoo"
    combine(
        values,
        "fcf",
        ("operating_cash_flow", "capital_expenditure"),
        lambda a, b: a - (abs(b) if yahoo_capex else b),
        "Operativer Cashflow minus Investitionsausgaben (Betrag)"
        if yahoo_capex and capex["value"] < 0
        else "Operativer Cashflow minus Investitionsausgaben",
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
