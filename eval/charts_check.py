"""Measure U22 chart coverage and print the points for its three verification charts."""

import argparse
import asyncio
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from fundterm.api.charts import load_catalog
from fundterm.config import Config
from fundterm.db.repo import Repository
from fundterm.providers.sec.client import SecClient
from fundterm.services.company import CompanyService

TICKERS = ("NFLX", "UBER", "NVDA", "AAPL", "MELI")
SCRATCH = Path(tempfile.gettempdir()) / "fundterm-eval"
DATA_DIR = Path.home() / "Library/Application Support/fundterm"


def available(row: dict, cadence: str = "quarter") -> list[dict]:
    return [point for point in row["points"][cadence] if point["value"] is not None]


def coverage(catalog: dict) -> None:
    for warning in catalog.get("warnings", []):
        print(f"  {catalog['ticker']} · {warning}")
    rows = catalog["series"]
    kinds = Counter(row["kind"] for row in rows)
    sources: Counter[str] = Counter()
    covered = 0
    for row in rows:
        points = available(row)
        covered += len({point["calendar_quarter"] for point in points}) >= 8
        source = {
            label.partition(" · ")[0]
            for cadence in row["points"]
            for point in available(row, cadence)
            for label in point["source"].split(" + ")
            if label
        }
        sources[" + ".join(sorted(source)) or "ohne Wert"] += 1
    percent = 100 * covered / len(rows) if rows else 0
    print(
        f"{catalog['ticker']} · {len(rows)} Reihen · mindestens 8 Quartale "
        f"{covered}/{len(rows)} ({percent:.1f} %)"
    )
    print("  Kategorien:", ", ".join(f"{key} {count}" for key, count in sorted(kinds.items())))
    print("  Quellen:", ", ".join(f"{key} {count}" for key, count in sorted(sources.items())))


def display(point: dict) -> str:
    flags = [
        label
        for condition, label in [
            (point["derived"], "abgeleitet"),
            (point["confirmed"] is False, "unbestätigt"),
            (point["confirmed"] is True, "bestätigt"),
        ]
        if condition
    ]
    suffix = f" ({', '.join(flags)})" if flags else ""
    return f"{point['value']:,.12g}{suffix}"


def regional_revenue(catalog: dict) -> None:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in catalog["series"]:
        group = row.get("group", "")
        if group.split(" · ", 1)[0] == "Umsatz nach Region":
            groups[group, row["unit"]].append(row)
    for (group, unit), rows in groups.items():
        values: dict[str, dict[str, dict]] = defaultdict(dict)
        total = {
            point["calendar_quarter"]: point["value"]
            for row in rows
            if row["total"]
            for point in available(row)
        }
        components = [
            row for row in rows if any(point["stack_component"] for point in available(row))
        ][:8]
        for row in components:
            for point in available(row):
                if point["stack_component"]:
                    values[point["calendar_quarter"]][row["name"]] = point
        print(f"  {group} · {unit} · {len(values)} Quartale")
        reconciled = compared = 0
        for period, points in sorted(values.items()):
            fields = ", ".join(f"{name} {display(point)}" for name, point in points.items())
            stack = sum(point["value"] for point in points.values())
            reference = total.get(period)
            suffix = ""
            if reference is not None:
                compared += 1
                reconciled += abs(stack - reference) <= 0.005 * abs(reference)
                suffix = f" · U20 {reference:,.0f}"
            print(f"  {period}: {fields} · Stapel {stack:,.0f}{suffix}")
        print(f"  Abgleich mit vorhandenen U20-Summen: {reconciled}/{compared} innerhalb 0,5 %.")
    if not groups:
        print("  Keine Segmentreihe vorhanden.")


def uber_kpis(catalog: dict) -> None:
    for label in ("Trips", "Gross Bookings"):
        rows = [
            row
            for row in catalog["series"]
            if row["kind"] == "kpi" and row["name"].casefold() == label.casefold()
        ]
        if not any(available(row) for row in rows):
            print(f"  {label}: keine gespeicherten Werte verfügbar.")
            continue
        for row in rows:
            for point in available(row):
                print(f"  {label} · {point['calendar_quarter']} · {display(point)} {row['unit']}")


def forward_pe(catalog: dict) -> None:
    rows = [row for row in catalog["series"] if row["id"] == "ratio:forward_pe"]
    points = [point for row in rows for point in available(row)]
    if not points:
        print(f"  {catalog['ticker']}: keine Forward-KGV-Beobachtung verfügbar.")
    for point in points:
        print(f"  {catalog['ticker']} · {point['end']} · {display(point)} ×")


async def run(database: Path, identity_dir: Path) -> int:
    service = CompanyService(Repository(database), SecClient(Config(identity_dir).read))
    catalogs = {}
    try:
        for ticker in (*TICKERS, "AMD"):
            try:
                catalogs[ticker] = await load_catalog(service, ticker)
            except Exception as error:
                status = getattr(error, "status", None)
                print(f"{ticker} · Reihenabruf fehlgeschlagen ({type(error).__name__}, {status})")
                continue
            if ticker in TICKERS:
                coverage(catalogs[ticker])
    finally:
        await service.close()

    print("\nNFLX · Umsatz nach Region · Quartale, gestapelt")
    if "NFLX" in catalogs:
        regional_revenue(catalogs["NFLX"])
    print("\nUBER · Trips und Gross Bookings · Quartale")
    if "UBER" in catalogs:
        uber_kpis(catalogs["UBER"])
    print("\nNVDA und AMD · Forward-KGV · Beobachtungstage")
    for ticker in ("NVDA", "AMD"):
        if ticker in catalogs:
            forward_pe(catalogs[ticker])
    return int(len(catalogs) != len(TICKERS) + 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="Arbeitsdatenbank im Scratch-Ordner")
    parser.add_argument("--identity-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if args.db:
        database = args.db.resolve()
        if not database.is_relative_to(SCRATCH.resolve()):
            parser.error("--db muss im Scratch-Ordner liegen")
        return asyncio.run(run(database, args.identity_dir))
    with tempfile.TemporaryDirectory(prefix="charts-", dir=SCRATCH) as path:
        database = Path(path) / "fundterm.duckdb"
        original = DATA_DIR / database.name
        if original.is_file():
            shutil.copyfile(original, database)
        return asyncio.run(run(database, args.identity_dir))


if __name__ == "__main__":
    raise SystemExit(main())
