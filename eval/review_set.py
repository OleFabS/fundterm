"""Write filing review checklists and optionally compare SEC XBRL quarter facts."""

import argparse
import asyncio
from pathlib import Path

from documents import sec_identity
from harness import Outcome, load_references

from fundterm.providers.sec.client import SecClient, SecError
from fundterm.providers.sec.normalize import filing_rank, normalize, period

METRICS = {
    "revenue": "revenue",
    "revenues": "revenue",
    "total net sales": "revenue",
    "operating income": "operating_income",
    "gross profit": "gross_profit",
    "net income": "net_income",
    "net interest income": "net_interest_income",
    "diluted eps": "eps_diluted",
    "diluted earnings per share": "eps_diluted",
}


async def compare_xbrl(references):
    facts = {}
    sec = SecClient(sec_identity)
    try:
        for reference in references:
            if reference.cik not in facts:
                payload = await sec.companyfacts(reference.cik)
                facts[reference.cik] = normalize(payload)
                if reference.ticker == "JPM":
                    units = (
                        payload.get("facts", {})
                        .get("us-gaap", {})
                        .get("InterestIncomeExpenseNet", {})
                        .get("units", {})
                    )
                    for unit, values in units.items():
                        latest = {}
                        for value in sorted(values, key=filing_rank):
                            if period(value) == "quarter":
                                latest[value["end"]] = value
                        facts[reference.cik].extend(
                            {
                                "metric": "net_interest_income",
                                "period": "quarter",
                                "end": end,
                                "unit": unit,
                                "value": value["val"],
                                "accessions": [value["accn"]],
                            }
                            for end, value in latest.items()
                        )
    finally:
        await sec.close()
    return facts


def xbrl_note(reference, target, facts):
    name = target["name"]
    metric = target.get("xbrl_metric", METRICS.get(name.lower()))
    if not metric or target.get("status") == "nicht_berichtet":
        return ""
    if facts is None:
        return " · XBRL-Abgleich ausstehend"
    matches = [
        row
        for row in facts[reference.cik]
        if row["metric"] == metric
        and row["period"] == "quarter"
        and row["end"] == reference.period_end
        and row["unit"].split("/")[0] == target["unit"]
    ]
    if not matches:
        return " · Kein entsprechender XBRL-Quartalswert"
    notes = []
    for fact in matches:
        result = Outcome(reference.ticker, name, fact["value"], target["value"])
        status = "innerhalb Rundung" if result.correct else "Abweichung"
        accession = ", ".join(fact["accessions"])
        notes.append(f"XBRL {fact['value']} {fact['unit']} ({status}, {accession})")
    return " · " + " · ".join(notes)


def shown(value, unit):
    """Percentages are stored as fractions but printed as points: 0.245 is 24.5 %."""
    if unit == "%":
        return f"{round(float(value) * 100, 6):g} %"
    return f"{value} {unit}".strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xbrl", action="store_true")
    args = parser.parse_args()
    references = load_references()
    try:
        facts = asyncio.run(compare_xbrl(references)) if args.xbrl else None
    except SecError as error:
        parser.exit(2, f"{error}\n")
    output = Path(__file__).with_name("review")
    output.mkdir(exist_ok=True)
    for ticker in sorted({item.ticker for item in references}):
        lines = [f"# {ticker}", ""]
        for reference in (item for item in references if item.ticker == ticker):
            lines.extend(
                [
                    f"## {reference.company} · {reference.period}",
                    "",
                    f"Status `{reference.status}` · Accession `{reference.accession}`",
                    "",
                ]
            )
            for target in reference.targets:
                value = (
                    shown(target["value"], target["unit"])
                    if "value" in target
                    else "nicht_berichtet"
                )
                evidence = target.get("evidence") or target.get("reason", "Fundstelle ausstehend")
                note = xbrl_note(reference, target, facts)
                lines.extend(
                    [
                        f"- [ ] **{target['name']} · {value}**{note}",
                        f"  > {evidence}",
                        f"  [Filing]({reference.source})",
                        "",
                    ]
                )
            for wrong in reference.must_not_confirm:
                evidence = wrong.get("evidence") or next(
                    (
                        target.get("evidence")
                        for target in reference.targets
                        if target["name"] == wrong["name"]
                    ),
                    None,
                )
                lines.extend(
                    [
                        f"- [ ] **{wrong['name']} · "
                        f"{shown(wrong['value'], wrong.get('unit', ''))} · {wrong['why']}**",
                        f"  > {evidence or 'Fundstelle ausstehend'}",
                        f"  [Filing]({wrong.get('source', reference.source)})",
                        "",
                    ]
                )
        (output / f"{ticker}.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
