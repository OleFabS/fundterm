import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "eval"))
from ratios_check import coverage  # noqa: E402


def test_coverage_counts_banks_and_missing_years_in_separate_windows():
    row = {
        "key": "roic",
        "name": "ROIC",
        "cells": [
            {"value": None, "reason": "für Banken nicht anwendbar"},
            {"value": None, "reason": "Fehlender Eingangswert: Eigenkapital"},
        ],
    }
    assert coverage(row, 8) == {
        "filled": 0,
        "total": 8,
        "coverage": 0.0,
        "reasons": {
            "für Banken nicht anwendbar": 1,
            "Fehlender Eingangswert: Eigenkapital": 1,
            "Kein Abschluss in diesem Zeitraum": 6,
        },
    }
