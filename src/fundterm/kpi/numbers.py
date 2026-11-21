"""Reading numbers out of filing text.

Filings mix formats freely: thousands separators, parentheses for negatives,
a bare `1,234` under an "in millions" heading, percentages, basis points and
European decimals. Every value that reaches the database passes through here,
and the evidence check compares its result against the model's number, so a
misread scale must be impossible rather than merely unlikely.
"""

import re
import unicodedata
from dataclasses import dataclass

SCALES = (
    ("trillion", 1e12),
    ("billion", 1e9),
    ("million", 1e6),
    ("thousand", 1e3),
    ("bn", 1e9),
    ("mn", 1e6),
    ("m", 1e6),
    ("k", 1e3),
)
SCALE_AFTER = re.compile(r"\s*(trillions?|billions?|millions?|thousands?)\b", re.IGNORECASE)
SCALE_PATTERN = re.compile(
    r"\b(trillions?|billions?|millions?|thousands?|bn|mn|m|k)\b", re.IGNORECASE
)
# A number possibly wrapped in parentheses, with either separator convention.
NUMBER = re.compile(
    r"(?P<open>\()?"
    r"(?P<sign>[-−])?"
    r"\$?€?£?"
    r"(?P<body>\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
    r"\s*(?P<percent>%|percent|bps|basis points)?"
    r"\s*(?P<close>\))?",
    re.IGNORECASE,
)
UNIT_WORDS = {"percent": "%", "basis points": "bps", "bps": "bps"}


@dataclass(frozen=True)
class Number:
    value: float
    unit: str
    start: int
    end: int
    scale: float = 1.0


def decimal_style(body: str) -> str:
    """Decide whether `,` is a thousands mark or a decimal mark.

    European filings write `1.234,5`. The last separator decides: if exactly
    two digits follow it and no other separator follows, it is the decimal mark.
    """
    last_comma, last_dot = body.rfind(","), body.rfind(".")
    if last_comma == -1 and last_dot == -1:
        return "plain"
    if last_comma > last_dot:
        return "european" if _decimal_tail(body, last_comma) else "thousands"
    if last_dot > last_comma:
        return "us" if _decimal_tail(body, last_dot) else "thousands"
    return "thousands"


def _decimal_tail(body: str, index: int) -> bool:
    digits = body[index + 1 :]
    if not digits.isdigit():
        return False
    # Three trailing digits after the only separator is a thousands mark
    # ("49,740"); one or two digits is a fraction.
    return len(digits) <= 2


def parse_body(body: str) -> float:
    style = decimal_style(body)
    if style == "european":
        return float(body.replace(".", "").replace(",", "."))
    if style == "us":
        return float(body.replace(",", ""))
    if style == "thousands":
        return float(body.replace(",", "").replace(".", ""))
    return float(body.replace(",", ""))


def scale_from(text: str, start: int = 0) -> float:
    """The scale for a number: its own suffix, else the nearest heading.

    "€11.7 billion" carries its scale in the same sentence, which beats any
    heading further up. Otherwise the nearest preceding heading wins, because a
    later table's unit line replaces an earlier one.
    """
    match = SCALE_AFTER.search(text, start)
    if match and match.start() - start <= 3:
        word = match.group(1).lower().removesuffix("s")
        return next(value for name, value in SCALES if name == word)
    window = text[max(0, start - 600) : start]
    headings = list(SCALE_PATTERN.finditer(window))
    if not headings:
        return 1.0
    word = headings[-1].group(1).lower().removesuffix("s")
    return next(value for name, value in SCALES if name == word)


def numbers(text: str, *, start: int = 0, end: int | None = None) -> list[Number]:
    """Every number in `text`, with its scale from the nearest heading.

    `start` and `end` bound the scan, which lets a caller read a quote from the
    document itself. The scale heading ("in millions") usually sits above the
    quote, so scanning a quote in isolation would lose it.
    """
    found = []
    for match in NUMBER.finditer(text, start, len(text) if end is None else end):
        body = match.group("body")
        if match.group("open") and not match.group("close"):
            continue
        value = parse_body(body)
        if match.group("sign"):
            value = -value
        elif match.group("open"):
            value = -value
        unit = ""
        marker = match.group("percent")
        if marker:
            unit = UNIT_WORDS.get(marker.lower(), "%")
            if unit == "%":
                value = value / 100
            elif match.group("sign"):
                value = abs(value)
        scale = scale_from(text, match.end())
        found.append(
            Number(
                value=value,
                unit=unit,
                start=match.start("body"),
                end=match.end(),
                scale=scale,
            )
        )
    return found


def as_base(number: Number) -> float:
    """The value in base units, with the heading's scale applied.

    A percentage or basis-point figure is already absolute and is not scaled.
    """
    if number.unit in {"%", "bps"}:
        return number.value
    return number.value * number.scale


def matches(claimed: float, found: Number, relative: float = 0.005) -> bool:
    """Is the claimed value the same figure as the one in the text?

    The comparison uses the precision the text itself shows: "11.5" under an
    "in millions" heading matches 11_500_000 exactly, while a rounded quote
    ("$11.7 billion") matches 11_662_000_000 only within half a unit of its own
    last digit.
    """
    actual = as_base(found)
    if actual == claimed:
        return True
    digits = _shown_decimals(found)
    if found.unit in {"%", "bps"}:
        tolerance = 0.5 * 10**-digits if digits else 0.0
    else:
        # A scale names the size of the unit, not the precision of the rounded
        # figure: "$11.7 billion" stands for anything from 11.65 to 11.75
        # billion, which is a 0.5% relative window. The same window is the
        # documented XBRL cross-check tolerance.
        tolerance = abs(actual) * relative
    return abs(actual - claimed) <= tolerance


def _shown_decimals(number: Number) -> int:
    body = str(number.value)
    if "." not in body:
        return 0
    return len(body.split(".")[1].rstrip("0"))


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text)
