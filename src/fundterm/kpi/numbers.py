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

OIL_THOUSANDS = re.compile(r"\b(?:koebd|thousand oil-equivalent barrels per day)\b", re.IGNORECASE)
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
ATTACHED_SCALE = re.compile(r"(bn|mn)\b", re.IGNORECASE)
# A short scale ("m", "k", "bn", "mn") needs a unit prefix in a heading such as
# "in m" or "$ m". Bare tokens would match "Form 6-K" and "5:00 p.m." and then
# scale the next table by a factor of 1000.
SCALE_PATTERN = re.compile(
    r"\b(?P<long>trillions?|billions?|millions?|thousands?)\b"
    r"|(?:in|us\$|[$€£])\s*(?P<short>bn|mn|m|k)\b",
    re.IGNORECASE,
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
PROSE_AFTER = re.compile(r"[^\W\d_]")


@dataclass(frozen=True)
class Number:
    value: float
    unit: str
    start: int
    end: int
    scale: float = 1.0
    # The place of the last printed digit, in printed units: "11,510" gives 1,
    # "11.7" gives 0.1. A claim is compared at the precision of the quote.
    place: float = 1.0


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


def scale_from(text: str, start: int = 0, *, heading_start: int = 0) -> float:
    """The scale for a number: its own suffix, else the nearest heading.

    "€11.7 billion" carries its scale in the same sentence, which beats any
    heading further up. Otherwise the nearest preceding heading wins, because a
    later table's unit line replaces an earlier one.
    """
    match = SCALE_AFTER.search(text, start)
    if match and match.start() - start <= 3:
        word = match.group(1).lower().removesuffix("s")
        return next(value for name, value in SCALES if name == word)
    window = text[max(heading_start, start - 600) : start]
    return heading_scale(window) or 1.0


def heading_scale(text: str) -> float | None:
    headings = list(SCALE_PATTERN.finditer(text))
    if not headings:
        return None
    word = (headings[-1].group("long") or headings[-1].group("short")).lower().removesuffix("s")
    return next(value for name, value in SCALES if name == word)


def numbers(
    text: str,
    *,
    start: int = 0,
    end: int | None = None,
    heading_start: int = 0,
    table_scale: float | None = None,
) -> list[Number]:
    """Every number in `text`, with its scale from the nearest heading.

    `start` and `end` bound the scan, which lets a caller read a quote from the
    document itself. The scale heading ("in millions") usually sits above the
    quote, so scanning a quote in isolation would lose it.
    """
    found = []
    for match in NUMBER.finditer(text, start, len(text) if end is None else end):
        body = match.group("body")
        aside = False
        if match.group("open") and not match.group("close"):
            # "(17% on a neutral basis)" opens a prose aside, so the figure is
            # positive. A table splits "(1,234" from its ")" cell; any other
            # unclosed figure stays unread rather than lose its sign.
            if match.group("percent") != "%" or not PROSE_AFTER.match(text, match.end()):
                continue
            aside = True
        spelled_scale = SCALE_AFTER.match(text, match.end())
        attached_scale = ATTACHED_SCALE.match(text, match.end("body"))
        # A decimal before a spelled-out scale can have three fractional digits.
        # Keep the existing separator rules for unscaled figures and table cells.
        scaled_decimal = bool(
            (spelled_scale or attached_scale) and re.fullmatch(r"\d{1,3}\.\d{3}", body)
        )
        value = float(body) if scaled_decimal else parse_body(body)
        if match.group("sign"):
            value = -value
        elif match.group("open") and not aside:
            value = -value
        unit = ""
        marker = match.group("percent")
        if marker:
            unit = UNIT_WORDS.get(marker.lower(), "%")
            if unit == "%":
                value = value / 100
            elif match.group("sign"):
                value = abs(value)
        scale = table_scale
        if attached_scale:
            scale = dict(SCALES)[attached_scale[1].lower()]
        elif scale is None or spelled_scale:
            scale = scale_from(text, match.end(), heading_start=heading_start)
        place = 0.001 if scaled_decimal and not unit else printed_place(body, unit)
        found.append(
            Number(
                value=value,
                unit=unit,
                start=match.start("body"),
                end=match.end(),
                scale=scale,
                place=place * (scale if unit not in {"%", "bps"} else 1.0),
            )
        )
    return found


def printed_place(body: str, unit: str = "") -> float:
    """The place of the last printed digit, in the figure's own printed units.

    "11,510" gives 1, "11.7" gives 0.1, "57.5%" gives 0.001 (the value is stored
    as a fraction). This is the precision the filing actually shows.
    """
    style = decimal_style(body)
    separator = {"us": ".", "european": ","}.get(style)
    decimals = body.rindex(separator) if separator else -1
    decimals = len(body) - decimals - 1 if decimals != -1 else 0
    place = 10.0**-decimals
    if unit == "%":
        return place / 100
    return place


def as_base(number: Number) -> float:
    """The value in base units, with the heading's scale applied.

    A percentage or basis-point figure is already absolute and is not scaled.
    """
    if number.unit in {"%", "bps"}:
        return number.value
    return number.value * number.scale


def matches(claimed: float, found: Number) -> bool:
    """Is the claimed value the same figure as the one in the text?

    The comparison uses the precision the text itself shows: "11,510" under an
    "in millions" heading matches only 11_510_000_000 exactly, while a rounded
    quote ("$11.7 billion") stands for anything within half a unit of its own
    last digit. A blanket percentage window would accept a table figure that
    differs by up to 0.5 %, which is a different number.
    """
    actual = as_base(found)
    if actual == claimed:
        return True
    return abs(actual - claimed) <= 0.5 * found.place


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text)
