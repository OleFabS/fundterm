"""Render an evaluation JSON file, or compare two runs.

    uv run python eval/report.py eval/last.json
    uv run python eval/report.py --compare eval/run-a.json eval/run-b.json

`--compare` is how two prompt versions are told apart: a change that does not
move the counts has not earned its prompt revision.
"""

import argparse
import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def table(report: dict) -> str:
    counts = report["counts"]
    total = sum(counts.values())
    lines = [
        f"Modell: {report['model']} · Prompt {report['prompt_version']}",
        f"Sollwerte: {report['reference_status']}",
        "",
        f"Treffer: {counts['treffer']} von {total}",
        f"Falsch bestätigt: {counts['falsch bestaetigt']}",
        f"Unbestätigt: {counts['unbestaetigt']}",
        f"Fehlgeschlagen: {counts.get('fehlgeschlagen', 0)}",
        f"Fehlend: {counts['fehlend']}",
        "",
        f"Genauigkeit: {report['accuracy']:.1%}",
        "Release-Bedingung: " + ("erfüllt" if report["passes_release_gate"] else "nicht erfüllt"),
    ]
    return "\n".join(lines)


def compare(first: dict, second: dict) -> str:
    keys = ("treffer", "falsch bestaetigt", "unbestaetigt", "fehlgeschlagen", "fehlend")
    lines = [
        f"{first['prompt_version']} -> {second['prompt_version']}",
        f"{'':22} {'vorher':>8} {'nachher':>8} {'Delta':>8}",
    ]
    for key in keys:
        before, after = first["counts"].get(key, 0), second["counts"].get(key, 0)
        lines.append(f"{key:22} {before:>8} {after:>8} {after - before:>+8}")
    lines.append(
        f"Genauigkeit {'':11} {first['accuracy']:>7.1%} {second['accuracy']:>7.1%} "
        f"{second['accuracy'] - first['accuracy']:>+7.1%}"
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Testset-Bericht anzeigen")
    parser.add_argument("report", nargs="?", type=Path)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("ALT", "NEU"))
    args = parser.parse_args()
    if args.compare:
        print(compare(*(load(path) for path in args.compare)))
        return
    if args.report is None:
        parser.error("Berichtsdatei oder --compare angeben")
    print(table(load(args.report)))
    with_rows = load(args.report).get("rows", [])
    wrong = [row for row in with_rows if row.get("outcome") == "falsch bestaetigt"]
    if wrong:
        print("\nFalsch bestätigt:")
        for row in wrong:
            print(f"  {row['ticker']} · {row['name']}: {row['value']} statt {row['expected']}")
    sys.exit(0)


if __name__ == "__main__":
    main()
