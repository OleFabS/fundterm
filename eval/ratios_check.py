"""Measure ratio coverage and print the provenance of current valuation and ROIC."""

import argparse
import asyncio
import json
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from fundterm.config import Config
from fundterm.db.repo import Repository
from fundterm.providers.sec.client import SecClient, SecError
from fundterm.services.company import CompanyService
from fundterm.services.company_ratios import (
    latest_cells,
    period_columns,
    ratio_rows,
    reporting_periods,
    valuation_for,
)
from fundterm.services.forward_ratios import FORWARD_CATALOG, company_consensus, forward_series
from fundterm.services.ratios import CATALOG, calculate

TICKERS = ("NFLX", "AAPL", "JPM", "TSM", "MELI", "NVDA")
SCRATCH = Path(tempfile.gettempdir()) / "fundterm-eval"
DATA_DIR = Path.home() / "Library/Application Support/fundterm"


def coverage(row: dict, total: int) -> dict:
    cells = row["cells"][:total]
    filled = sum(cell["value"] is not None for cell in cells)
    reasons = Counter(cell["reason"] for cell in cells if cell["value"] is None)
    if missing := total - len(cells):
        reasons["Kein Abschluss in diesem Zeitraum"] += missing
    return {
        "filled": filled,
        "total": total,
        "coverage": 100 * filled / total,
        "reasons": dict(reasons),
    }


def describe_input(item: dict, indent: int) -> None:
    name = item.get("name") or item.get("tag") or item.get("formula") or item["source"]
    value = f"{item['value']:,.6g} {item['unit']}"
    details = [
        item.get("source"),
        item.get("availability"),
        item.get("end"),
        f"Eingang {item['filed']}" if item.get("filed") else None,
        f"Gewicht {item['weight']:.2%}" if "weight" in item else None,
        f"{item['analysts']:.0f} Analysten" if item.get("analysts") is not None else None,
        *(accession for accession in item.get("accessions", []) if accession),
    ]
    print(f"{' ' * indent}{name} = {value} · {' · '.join(filter(None, details))}")
    for child in item.get("components", []):
        describe_input(child, indent + 2)


async def measure(service: CompanyService, ticker: str) -> dict:
    issuer = await service.company(ticker)
    valuation, snapshots = await asyncio.gather(
        valuation_for(service, issuer),
        company_consensus(service, issuer["ticker"]),
    )
    today = service.today().isoformat()
    periods = reporting_periods(valuation, today)
    result = {
        "ticker": ticker,
        "currency": periods.currency,
        "bank": valuation.bank,
        "as_of": today,
        "coverage": {},
        "current": {},
    }
    forward = forward_series(valuation, snapshots)
    result["forward_observations"] = {
        ratio.key: {"name": ratio.name, "dates": [cell["end"] for cell in forward[ratio.key]]}
        for ratio in FORWARD_CATALOG
    }
    for cadence, total in (("quarter", 8), ("annual", 10)):
        columns = period_columns(periods, cadence, today)[:total]
        rows = await asyncio.to_thread(ratio_rows, periods, valuation, cadence, columns)
        for ratio in FORWARD_CATALOG:
            points = {cell["end"]: cell for cell in forward[ratio.key]}
            rows.append(
                {
                    "key": ratio.key,
                    "name": ratio.name,
                    "cells": [
                        points.get(
                            day, {"value": None, "reason": "Kein Konsens-Schnappschuss am Stichtag"}
                        )
                        for day in columns
                    ],
                }
            )
        result["coverage"][cadence] = {
            row["key"]: {"name": row["name"], **coverage(row, total)} for row in rows
        }
    current = latest_cells(valuation, snapshots, today)
    roic = next(ratio for ratio in CATALOG if ratio.key == "roic")
    end = ""
    roic_cell = calculate(roic, {}, valuation.bank)
    for day in reversed(periods.ends("ltm")):
        if day > today:
            continue
        cell = calculate(roic, periods.inputs("ltm", day), valuation.bank)
        if not end or cell["value"] is not None:
            end, roic_cell = day, cell
        if valuation.bank or cell["value"] is not None:
            break
    result["current"] = {
        "pe": current["pe"],
        "ev_ebitda": current["ev_ebitda"],
        "roic": {"end": end, **roic_cell},
        "forward_pe": current["forward_pe"],
    }
    return result


def display(result: dict) -> None:
    print(f"\n{result['ticker']} · {result['currency'] or 'Währung fehlt'} · {result['as_of']}")
    quarters = result["coverage"]["quarter"]
    years = result["coverage"]["annual"]
    for key, row in quarters.items():
        annual = years[key]
        parts = [
            f"{item['filled']}/{item['total']} ({item['coverage']:.1f} %)" for item in (row, annual)
        ]
        print(f"  {row['name']} · Quartale {parts[0]} · Jahre {parts[1]}")
        for label, item in (("Quartale", row), ("Jahre", annual)):
            if item["reasons"]:
                reasons = ", ".join(
                    f"{reason} ({count})" for reason, count in item["reasons"].items()
                )
                print(f"    n. a. {label} · {reasons}")

    for history in result["forward_observations"].values():
        days = ", ".join(history["dates"]) or "keine"
        print(f"  {history['name']} · Beobachtungstage {days}")
    for key, title in (
        ("pe", "KGV"),
        ("ev_ebitda", "EV/EBITDA"),
        ("roic", "ROIC"),
        ("forward_pe", "Forward-KGV"),
    ):
        cell = result["current"][key]
        value = f"{cell['value']:.4f}" if cell["value"] is not None else f"n. a. · {cell['reason']}"
        basis = [cell.get("basis_start"), cell.get("basis_end")]
        suffix = f" · Nennerstand {' und '.join(day for day in basis if day)}" if any(basis) else ""
        print(f"  {title} ({cell['end']}) · {value}{suffix}")
        for item in cell["inputs"]:
            describe_input(item, 4)


async def run(
    database: Path, identity_dir: Path, tickers: tuple[str, ...]
) -> tuple[list[dict], int]:
    service = CompanyService(Repository(database), SecClient(Config(identity_dir).read))
    results = []
    errors = 0
    try:
        for ticker in tickers:
            try:
                result = await measure(service, ticker)
            except SecError as error:
                print(f"{ticker} · SEC-Abruf fehlgeschlagen (Status {error.status or 'unbekannt'})")
                errors += 1
                continue
            results.append(result)
            display(result)
    finally:
        await service.close()
    return results, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", type=Path, help="Vorhandene Kopie oder neuer Pfad im Scratch-Ordner"
    )
    parser.add_argument("--identity-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--json", type=Path, help="Optionaler maschinenlesbarer Bericht")
    parser.add_argument("--tickers", nargs="+", choices=TICKERS)
    args = parser.parse_args()
    tickers = tuple(args.tickers or TICKERS)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if args.db:
        database = args.db.resolve()
        if not database.is_relative_to(SCRATCH.resolve()):
            parser.error("--db muss im Scratch-Ordner liegen")
        results, errors = asyncio.run(run(database, args.identity_dir, tickers))
    else:
        with tempfile.TemporaryDirectory(prefix="ratios-", dir=SCRATCH) as scratch:
            database = Path(scratch) / "fundterm.duckdb"
            original = DATA_DIR / "fundterm.duckdb"
            if original.is_file():
                shutil.copyfile(original, database)
            results, errors = asyncio.run(run(database, args.identity_dir, tickers))
    if args.json:
        args.json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
