"""Audit SEC segment blocks using a scratch copy of the fundterm database."""

import argparse
import asyncio
import json
import sys
from collections import Counter
from datetime import date
from itertools import combinations
from pathlib import Path

from fundterm.config import Config
from fundterm.db.repo import Repository
from fundterm.providers.sec.client import SecClient, SecError
from fundterm.services.company import CompanyService
from fundterm.services.segments import company_segments

DEVELOPMENT = "NFLX UBER NVDA".split()
COMPARISON = (
    "AAPL MSFT AMZN GOOGL META TSLA AVGO AMD INTC QCOM ADBE CSCO COST PEP JPM CAT PFE DIS ASML TSM"
).split()

HOLDOUT = "ORCL CRM KO MCD HD UNH XOM BA NKE SAP".split()


def cell(value):
    return value["unit"], value["period"], value["end"]


def differs(actual, expected):
    return abs(actual - expected) > abs(expected) * 0.005


def row_relationship(row, value):
    return (
        value.get("parent", row["parent"]),
        value.get("excluded_from_total", row.get("excluded_from_total", False)),
    )


def visible_cells(values):
    # Match the table's precedence for candidates for the same cell.
    selected = {}
    for value in values:
        key = cell(value)
        previous = selected.get(key)
        rank = (not value.get("derived"), value.get("filed") or "")
        if previous is None or rank > (not previous.get("derived"), previous.get("filed") or ""):
            selected[key] = value
    return selected


def inspect_block(block, consolidated=()):
    findings = []

    def report(kind, key=None, difference=None, **details):
        findings.append(dict(kind=kind, period=key, difference=difference, **details))

    for fact in block.get("rejected_facts", ()):
        if not fact["explained"]:
            report(
                "rejected_fact",
                cell(fact),
                reason=fact["reason"],
                count=fact["count"],
                example=fact["example"],
            )

    if block["warning"]:
        if block["mismatches"]:
            for value in block["mismatches"]:
                report("warning", cell(value), value["difference"])
        else:
            report("warning")
    rows = {row["member"]: visible_cells(row["values"]) for row in block["rows"]}
    row_defaults = {row["member"]: row_relationship(row, {}) for row in block["rows"]}
    relationships = {
        row["member"]: {
            key: row_relationship(row, value) for key, value in rows[row["member"]].items()
        }
        for row in block["rows"]
    }
    totals = visible_cells(block["total"]["values"])
    company = {cell(value): value for value in consolidated}
    periods = totals.keys() | {key for values in rows.values() for key in values}
    for key in sorted(periods):
        present = {member: values[key] for member, values in rows.items() if key in values}
        value = totals.get(key)
        if value and not present:
            report("total_only", key, value["value"])
        roots = {
            member: fact
            for member, fact in present.items()
            if relationships[member][key] == (None, False)
        }
        end = date.fromisoformat(key[2])
        distance = {"annual": 370, "quarter": 105, "ltm": 0}.get(key[1], 0)
        missing_roots = {
            member
            for member, roles in relationships.items()
            if member not in present
            and any(
                role == (None, False)
                and unit == key[0]
                and cadence == key[1]
                and abs((date.fromisoformat(other_end) - end).days) <= distance
                for (unit, cadence, other_end), role in roles.items()
            )
        }
        if value and roots and not missing_roots:
            actual = sum(fact["value"] for fact in roots.values())
            if differs(actual, value["value"]):
                report("total_difference", key, actual - value["value"])
        for member, fact in present.items():
            children = {
                name
                for name, roles in relationships.items()
                if roles.get(key, row_defaults[name]) == (member, False)
            }
            if children and children <= present.keys():
                actual = sum(present[name]["value"] for name in children)
                if actual != fact["value"]:
                    report("parent_difference", key, actual - fact["value"], member=member)
        # A redundant subtotal at root level exposes overlapping layouts even without a total.
        amounts = [part["value"] for part in roots.values()]
        target = value["value"] if value else 0
        if (
            target
            and 4 <= len(amounts) <= 14
            and not differs(sum(amounts), 2 * target)
            and any(
                not differs(sum(partition), target)
                and not differs(sum(amounts) - sum(partition), target)
                for size in range(2, len(amounts) - 1)
                for partition in combinations(amounts, size)
            )
        ):
            report("mixed_layout", key, sum(amounts) - target)
            continue
        for member, fact in roots.items():
            others = {
                name: part
                for name, part in roots.items()
                if name != member and not set(part["accessions"]) & set(fact["accessions"])
            }
            if (
                fact["value"]
                and 2 <= len(others) <= 14
                and any(
                    sum(part["value"] for part in subset) == fact["value"]
                    for size in range(2, len(others) + 1)
                    for subset in combinations(others.values(), size)
                )
            ):
                report("mixed_layout", key, 0, member=member)
                break
        if (
            value
            and block["fixed_member"]
            and value.get("member") is None
            and key in company
            and value["value"] == company[key]["value"]
        ):
            report("fixed_total_equals_consolidated", key, 0)
    return findings


async def measure(database, identity_dir, tickers, capture_dir=None):
    sec = SecClient(Config(identity_dir).read)
    service = CompanyService(Repository(database), sec)
    results = {}
    try:
        for ticker in tickers:
            print(f"Prüfe {ticker}", file=sys.stderr, flush=True)
            audit = {}
            try:
                payload = await company_segments(service, ticker, audit=audit)
            except (SecError, LookupError) as error:
                results[ticker] = {
                    "error": type(error).__name__,
                    "status": getattr(error, "status", None),
                }
                continue
            blocks = payload["blocks"]
            if capture_dir is not None:
                (capture_dir / f"{ticker}.json").write_text(json.dumps(blocks, ensure_ascii=False))
            totals = audit.get("consolidated", {})
            checked = []
            for block in blocks:
                metrics = {value["metric"] for row in block["rows"] for value in row["values"]}
                consolidated = [value for metric in metrics for value in totals.get(metric, [])]
                findings = inspect_block(block, consolidated)
                checked.append(
                    {
                        "title": block["title"],
                        "warning": bool(block["warning"]),
                        "findings": findings,
                        "unexplained_rejected_facts": sum(
                            finding["count"]
                            for finding in findings
                            if finding["kind"] == "rejected_fact"
                        ),
                    }
                )
            results[ticker] = {
                **count_blocks(checked),
                "tagged_segment_axis": audit.get("tagged_segment_axis", False),
                "failed_filings": audit.get("failed_filings", []),
                "blocks": checked,
            }
    finally:
        await service.close()
    return results


def count_blocks(blocks):
    clean = sum(not block["warning"] and not block["findings"] for block in blocks)
    with_warning = sum(block["warning"] for block in blocks)
    total = len(blocks)
    return {
        "clean": clean,
        "with_warning": with_warning,
        "silently_wrong": total - clean - with_warning,
        "total": total,
        "clean_ratio": clean / total if total else None,
    }


def summarize(results):
    counts = count_blocks(
        [block for result in results.values() for block in result.get("blocks", [])]
    )
    return {
        **counts,
        "without_block": [ticker for ticker, result in results.items() if result.get("total") == 0],
        "tagged_without_block": [
            ticker
            for ticker, result in results.items()
            if result.get("tagged_segment_axis") and result.get("total", 0) == 0
        ],
        "findings": dict(
            Counter(
                finding["kind"]
                for result in results.values()
                for block in result.get("blocks", [])
                for finding in block["findings"]
            )
        ),
        "companies": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-copy", required=True, type=Path)
    parser.add_argument(
        "--identity-dir", type=Path, default=Path.home() / "Library/Application Support/fundterm"
    )
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--capture-dir", type=Path)
    args = parser.parse_args()
    if args.capture_dir is not None:
        args.capture_dir.mkdir(parents=True, exist_ok=True)
    if not args.db_copy.is_file():
        parser.error("--db-copy must point to an existing scratch copy")
    groups = (
        (("holdout", HOLDOUT),)
        if args.holdout
        else (
            ("development", DEVELOPMENT),
            ("comparison", COMPARISON),
        )
    )
    tickers = [ticker for _, group in groups for ticker in group]
    results = asyncio.run(measure(args.db_copy, args.identity_dir, tickers, args.capture_dir))
    print(
        json.dumps(
            {
                group: summarize({ticker: results[ticker] for ticker in tickers})
                for group, tickers in groups
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
