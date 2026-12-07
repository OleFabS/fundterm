"""Check the MELI references against the local exhibit cache and write a review list."""

import argparse
from math import isclose
from pathlib import Path

from harness import COMPANIES, load_references

from fundterm.kpi.numbers import as_base, heading_scale, numbers
from fundterm.kpi.text import parse

CACHE = COMPANIES.parent / "cache"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_list", type=Path, help="Pfad zur Markdown-Prüfliste")
    args = parser.parse_args()

    references = [reference for reference in load_references() if reference.ticker == "MELI"]
    if not references:
        parser.error("Keine MELI-Sollwerte gefunden.")

    lines = ["# MELI · Prüfliste der Sollwerte", ""]
    for reference in references:
        path = CACHE / reference.ticker / reference.accession / reference.document
        document = parse(path.read_text(encoding="utf-8"))
        lines.extend([f"## {reference.period}", "", f"[SEC Exhibit 99.1]({reference.source})", ""])
        for target in reference.targets:
            name = target["name"]
            if target.get("status") == "nicht_berichtet":
                lines.append(f"- {name} · {target['reason']}")
                continue
            unit, expected, evidence = target["unit"], target["value"], target["evidence"]
            context = f"{reference.period} · {name}"
            if document.text.count(evidence) != 1:
                raise ValueError(f"{context} · Beleg fehlt oder ist mehrdeutig.")
            start = document.text.index(evidence)
            if unit == "%":
                scale = 1.0
                heading = ""
            else:
                preceding = document.text[max(0, start - 600) : start]
                scale = heading_scale(preceding)
                if scale is None:
                    raise ValueError(f"{context} · Tabellenüberschrift ohne Skalierung.")
                heading = f" · Tabellenfaktor ×{scale:,.0f}"

            figures = [
                as_base(figure)
                for figure in numbers(evidence, table_scale=scale)
                if (figure.unit == "%") == (unit == "%")
            ]
            if not any(isclose(figure, expected, rel_tol=0, abs_tol=1e-12) for figure in figures):
                raise ValueError(f"{context} · {expected} {unit} fehlt im Beleg.")

            if unit == "%":
                shown = f"{expected * 100:.4f}".rstrip("0").rstrip(".") + " %"
            else:
                shown = f"{expected:,} {unit}"
            lines.append(f"- {name} · {shown}{heading}\n  `{evidence}`")
        lines.append("")
    args.review_list.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
