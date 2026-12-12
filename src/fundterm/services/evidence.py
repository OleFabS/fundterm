"""Locate and highlight a reported value or quote inside an original SEC HTML filing.

The output HTML is sanitized (no scripts, iframes, forms, event handlers, or
unsafe URLs) and intended to render inside a sandboxed iframe (`sandbox=""`)
centered on the matched table or passage.
"""

import html
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Literal

MatchKind = Literal["ixbrl_tag", "quote", "cell", "none"]

_STRIP_CONTENT_TAGS = frozenset({"script", "style", "iframe", "object", "embed", "noscript"})
_DROP_TAGS = frozenset({"form", "input", "button", "select", "textarea", "link", "meta", "base"})
_ALLOWED_ATTRS = frozenset({"colspan", "rowspan", "align", "valign", "name", "scale", "sign"})
_VOID_TAGS = frozenset({"br", "hr", "col", "colgroup", "img", "wbr"})
_BLOCK_TAGS = frozenset(
    {"table", "tr", "td", "th", "p", "div", "section", "article", "li", "h1", "h2", "h3", "h4"}
)

_NUMBER_RE = re.compile(r"\(?\s*[$€£¥]?\s*\d[\d,]*(?:\.\d+)?\s*\)?")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

_EXCERPT_STYLE = """
<style>
  :root { color-scheme: light dark; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 13px;
    line-height: 1.5;
    margin: 12px 16px;
    color: #1f2937;
    background: #ffffff;
  }
  table {
    border-collapse: collapse;
    width: 100%;
    margin: 10px 0;
    font-variant-numeric: tabular-nums;
  }
  th, td {
    border-bottom: 1px solid #e5e7eb;
    padding: 4px 8px;
    text-align: left;
    vertical-align: top;
  }
  th { font-weight: 600; background: #f8fafc; }
  .fundterm-highlight, mark.fundterm-highlight {
    background: #fef08a !important;
    color: #111827 !important;
    outline: 2px solid #eab308;
    border-radius: 2px;
    padding: 1px 3px;
  }
</style>
""".strip()


@dataclass(frozen=True)
class EvidenceResult:
    matched: bool
    match_kind: MatchKind
    excerpt_html: str


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["_Node | str"] = field(default_factory=list)
    parent: "_Node | None" = None
    highlighted: bool = False

    def plain_text(self) -> str:
        parts: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                text = child.plain_text()
                if text:
                    parts.append(text)
        return _norm_ws(" ".join(parts))

    def render(self) -> str:
        inner = "".join(
            html.escape(child) if isinstance(child, str) else child.render()
            for child in self.children
        )
        if self.tag == "root":
            return inner
        safe_tag = "span" if ":" in self.tag else self.tag
        attrs: list[str] = []
        for key, val in self.attrs.items():
            if key in {"colspan", "rowspan", "align", "valign"}:
                attrs.append(f'{key}="{html.escape(val, quote=True)}"')
        if self.highlighted:
            attrs.append('id="fundterm-evidence"')
            attrs.append('class="fundterm-highlight"')
        attr_str = (" " + " ".join(attrs)) if attrs else ""
        if safe_tag in _VOID_TAGS:
            return f"<{safe_tag}{attr_str}>"
        if self.highlighted and safe_tag in {"span", "p", "div", "li"}:
            marked = f'<mark class="fundterm-highlight">{inner}</mark>'
            return f"<{safe_tag}{attr_str}>{marked}</{safe_tag}>"
        return f"<{safe_tag}{attr_str}>{inner}</{safe_tag}>"


class _SanitizingTreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self._stack: list[_Node] = [self.root]
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in _STRIP_CONTENT_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or lower in _DROP_TAGS or lower in {"html", "head", "body"}:
            return
        clean_attrs: dict[str, str] = {}
        for key, value in attrs:
            if not key or value is None:
                continue
            k = key.lower()
            if k.startswith("on"):
                continue
            if k in _ALLOWED_ATTRS:
                clean_attrs[k] = value
        node = _Node(lower, clean_attrs, parent=self._stack[-1])
        self._stack[-1].children.append(node)
        if lower not in _VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in _STRIP_CONTENT_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if data:
            self._stack[-1].children.append(data)


def _norm_ws(text: str) -> str:
    cleaned = unicodedata.normalize("NFKC", text).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_number(raw: str, *, scale: int = 0, negative: bool = False) -> float | None:
    text = raw.strip()
    if not text:
        return None
    is_neg = negative or (text.startswith("(") and text.endswith(")")) or text.startswith("-")
    digits = re.sub(r"[^0-9.]", "", text)
    if not digits or digits.count(".") > 1:
        return None
    try:
        val = float(digits) * (10**scale)
    except ValueError:
        return None
    return -val if is_neg else val


def _numbers_match(candidate: float | None, target: float) -> bool:
    if candidate is None:
        return False
    if target == 0:
        return abs(candidate) < 1e-6
    if abs(candidate - target) / max(abs(target), 1e-9) <= 0.005:
        return True
    # Allow scale mismatches (e.g., table in thousands or millions without iXBRL scale).
    for power in (3, 6, 9, -3, -6):
        scaled = candidate * (10**power)
        if abs(scaled - target) / max(abs(target), 1e-9) <= 0.005:
            return True
    return False


def _walk(node: _Node) -> list[_Node]:
    nodes: list[_Node] = [node]
    for child in node.children:
        if isinstance(child, _Node):
            nodes.extend(_walk(child))
    return nodes


def _find_ixbrl_match(nodes: list[_Node], tag: str, value: float | None) -> _Node | None:
    target_full = tag.lower().strip()
    target_local = target_full.split(":")[-1]
    candidates: list[_Node] = []
    for node in nodes:
        if node.tag != "ix:nonfraction":
            continue
        name = node.attrs.get("name", "").lower().strip()
        if not name:
            continue
        if name == target_full or name.split(":")[-1] == target_local:
            candidates.append(node)
    if not candidates:
        return None
    if value is None:
        return candidates[0]
    for node in candidates:
        scale_raw = node.attrs.get("scale", "0")
        try:
            scale = int(scale_raw)
        except ValueError:
            scale = 0
        negative = node.attrs.get("sign", "").strip() == "-"
        parsed = _parse_number(node.plain_text(), scale=scale, negative=negative)
        if _numbers_match(parsed, value):
            return node
    return candidates[0]


def _find_quote_match(nodes: list[_Node], quote: str) -> _Node | None:
    needle = _norm_ws(quote).lower()
    if len(needle) < 3:
        return None
    # Prefer the deepest block/table-row/cell node containing the exact quote.
    exact_hits: list[_Node] = []
    for node in nodes:
        if node.tag not in _BLOCK_TAGS:
            continue
        haystack = node.plain_text().lower()
        if needle in haystack:
            exact_hits.append(node)
    if exact_hits:
        return min(exact_hits, key=lambda n: len(n.plain_text()))

    # Token-overlap fallback for quotes spanning adjacent cells or minor punctuation diffs.
    needle_tokens = set(_TOKEN_RE.findall(needle))
    if len(needle_tokens) < 2:
        return None
    best_node: _Node | None = None
    best_score = 0.0
    for node in nodes:
        if node.tag not in {"tr", "p", "li", "td", "th", "div"}:
            continue
        text = node.plain_text().lower()
        if not text or len(text) > max(len(needle) * 6, 600):
            continue
        tokens = set(_TOKEN_RE.findall(text))
        overlap = len(needle_tokens & tokens) / len(needle_tokens)
        if overlap >= 0.75 and overlap > best_score:
            best_score = overlap
            best_node = node
    return best_node


def _find_cell_match(nodes: list[_Node], value: float | None, label: str | None) -> _Node | None:
    if value is None:
        return None
    label_tokens = set(_TOKEN_RE.findall((label or "").lower()))
    best_cell: _Node | None = None
    best_score = -1.0
    for node in nodes:
        if node.tag != "tr":
            continue
        row_text = node.plain_text().lower()
        row_tokens = set(_TOKEN_RE.findall(row_text))
        label_score = len(label_tokens & row_tokens) / len(label_tokens) if label_tokens else 0.0
        if label_tokens and label_score < 0.5:
            continue
        for child in node.children:
            if not isinstance(child, _Node) or child.tag not in {"td", "th"}:
                continue
            cell_text = child.plain_text()
            for match in _NUMBER_RE.finditer(cell_text):
                parsed = _parse_number(match.group(0))
                if _numbers_match(parsed, value) and label_score > best_score:
                    best_score = label_score
                    best_cell = child
    return best_cell


def _context_container(target: _Node) -> _Node:
    """Return the enclosing table (if inside one) or the top-level block containing target."""
    current: _Node | None = target
    while current is not None and current.parent is not None:
        if current.tag == "table":
            return current
        if current.parent.tag == "root":
            return current
        current = current.parent
    return target


def _wrap_html(body_html: str) -> str:
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f"{_EXCERPT_STYLE}</head><body>{body_html}</body></html>"
    )


def _render_excerpt(root: _Node, target: _Node | None) -> str:
    if target is None:
        preview = [
            child.render() if isinstance(child, _Node) else html.escape(child)
            for child in root.children[:8]
        ]
        return _wrap_html("".join(preview))

    container = _context_container(target)
    if container.parent is root:
        try:
            idx = root.children.index(container)
        except ValueError:
            return _wrap_html(container.render())
        start = max(0, idx - 1)
        end = min(len(root.children), idx + 2)
        window = [
            child.render() if isinstance(child, _Node) else html.escape(child)
            for child in root.children[start:end]
        ]
        return _wrap_html("".join(window))
    return _wrap_html(container.render())


def locate_evidence(
    raw_html: str,
    *,
    quote: str | None = None,
    tag: str | None = None,
    value: float | None = None,
    label: str | None = None,
) -> EvidenceResult:
    """Sanitize filing HTML, highlight the matched fact/quote, and return a focused excerpt."""
    builder = _SanitizingTreeBuilder()
    builder.feed(raw_html)
    builder.close()
    nodes = _walk(builder.root)

    target: _Node | None = None
    match_kind: MatchKind = "none"

    if tag:
        target = _find_ixbrl_match(nodes, tag, value)
        if target is not None:
            match_kind = "ixbrl_tag"

    if target is None and quote:
        target = _find_quote_match(nodes, quote)
        if target is not None:
            match_kind = "quote"

    if target is None and value is not None:
        target = _find_cell_match(nodes, value, label)
        if target is not None:
            match_kind = "cell"

    if target is not None:
        target.highlighted = True

    return EvidenceResult(
        matched=target is not None,
        match_kind=match_kind,
        excerpt_html=_render_excerpt(builder.root, target),
    )
