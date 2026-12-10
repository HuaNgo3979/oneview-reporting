"""Build the single-file dashboard from oneview_data.json and dashboard/template.html (stdlib only).

The template is the published dashboard with its two data blocks replaced by
placeholders. Built from data/processed/oneview_data.json it reproduces
site/OneView_Dashboard_Prototype.html byte for byte.

Placeholder grammar
-------------------
``{{PATH}}`` or ``{{PATH | FORMAT}}``, where PATH is a dotted path from the root of
oneview_data.json (``CAMPAIGN_DB``, ``DATA.comms.email.openRate``, ...). FORMAT:

    (none)                 one JS value: integers as digits, floats in shortest form,
                           strings JSON-quoted (non-ASCII kept), None as null
    fixed N                floats with N decimals (integers stay plain digits)
    json                   compact JSON (separators ',' ':', non-ASCII kept)
    list [spaced] [fixed N]
                           [a,b,c] ; ``spaced`` gives [a, b, c]
    obj [padded]           {Mon:1,Tue:2} with bare keys ; ``padded`` gives { Mon:1,Tue:2 }
    rows [G1 G2 ...] [fixed N]
                           a list of rows written as [ row,row,<newline + indent>row ]: line k
                           holds Gk rows (the last size repeats; no sizes = one line) and
                           continuation lines are indented to line up with the first row

A line holding only ``{{# note }}`` is a template comment and is dropped from the output.

``build(data_json, template, out, banner=None)`` writes the dashboard. ``banner`` (used
for synthetic sample data) adds a fixed notice bar right after ``<body>``.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][\w.]*)\s*(?:\|\s*([^{}]*?))?\s*\}\}")
COMMENT_LINE = re.compile(r"^[ \t]*\{\{#[^\n]*?\}\}[ \t]*\n", re.M)
BARE_KEY = re.compile(r"[A-Za-z_$][\w$]*\Z")
SAMPLE_BANNER = ("Synthetic sample data: charts and tables are built from invented numbers. Fixed "
                 "text such as captions, highlights, the curated campaign register and the header "
                 "row count comes from the published DiDi dashboard.")
# Fixed to the bottom of the window, so the notice stays visible on every page without
# covering the dashboard's own sticky header.
BANNER_STYLE = ("background:#fff4d6;color:#4d3800;border-top:1px solid #e8c766;"
                "font:600 13px/1.45 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;"
                "padding:8px 16px;text-align:center;position:fixed;left:0;right:0;bottom:0;"
                "z-index:2147483000;box-shadow:0 -2px 8px rgba(0,0,0,.12)")


# ----------------------------------------------------------------------------- value formatting
def js_scalar(v, dp: int | None = None) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError("NaN/Infinity cannot be written as a JS literal")
        return f"{v:.{dp}f}" if dp is not None else repr(v)
    if isinstance(v, str):
        return _script_safe(json.dumps(v, ensure_ascii=False))
    raise TypeError(f"not a scalar: {type(v).__name__}")


def _script_safe(js: str) -> str:
    """Keep a '</script>' or '<!--' inside a string from breaking the page's <script> element.
    ('<\\/' and '\\u003c' are the same strings in JSON and JS; the DiDi extract contains neither.)"""
    return js.replace("</", "<\\/").replace("<!--", "\\u003c!--")


def js_compact(v, dp: int | None = None) -> str:
    """Compact JS literal for nested lists/dicts; floats use ``dp`` decimals when given."""
    if isinstance(v, list):
        return "[" + ",".join(js_compact(x, dp) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join(f"{_key(k)}:{js_compact(x, dp)}" for k, x in v.items()) + "}"
    return js_scalar(v, dp)


def _key(k: str) -> str:
    return k if BARE_KEY.match(k) else json.dumps(k, ensure_ascii=False)


def _parse_format(spec: str | None) -> dict:
    words = (spec or "").split()
    f = {"kind": "scalar", "dp": None, "spaced": False, "padded": False, "groups": []}
    i = 0
    while i < len(words):
        w = words[i]
        if w in ("json", "list", "obj", "rows"):
            f["kind"] = w
        elif w == "fixed":
            i += 1
            f["dp"] = int(words[i])
        elif w == "spaced":
            f["spaced"] = True
        elif w == "padded":
            f["padded"] = True
        elif w.isdigit() and f["kind"] == "rows":
            f["groups"].append(int(w))
        else:
            raise ValueError(f"unknown placeholder format word {w!r} in {spec!r}")
        i += 1
    return f


def format_value(value, spec: str | None, column: int = 0) -> str:
    """Render ``value`` per a placeholder FORMAT; ``column`` is where the output starts."""
    f = _parse_format(spec)
    kind, dp = f["kind"], f["dp"]
    if kind == "json":
        return _script_safe(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    if kind == "scalar":
        return js_scalar(value, dp)
    if kind == "list":
        return "[" + (", " if f["spaced"] else ",").join(js_compact(x, dp) for x in value) + "]"
    if kind == "obj":
        body = ",".join(f"{_key(k)}:{js_compact(x, dp)}" for k, x in value.items())
        return "{ " + body + " }" if f["padded"] else "{" + body + "}"
    # rows
    if not value:
        return "[]"
    rows = [js_compact(r, dp) for r in value]
    groups = f["groups"] or [len(rows)]
    lines, i, g = [], 0, 0
    while i < len(rows):
        size = groups[min(g, len(groups) - 1)]
        lines.append(",".join(rows[i:i + size]))
        i += size
        g += 1
    return "[ " + (",\n" + " " * (column + 2)).join(lines) + " ]"


def _lookup(obj, path: str):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError(f"placeholder path not in data: {path}")
        cur = cur[part]
    return cur


# ----------------------------------------------------------------------------- rendering
def render(data: dict, template_text: str, banner: str | None = None) -> str:
    """Fill every placeholder of ``template_text`` from ``data``; optionally add the banner."""
    text = COMMENT_LINE.sub("", template_text)
    out, pos, column = [], 0, 0

    def emit(piece: str) -> None:
        nonlocal column
        out.append(piece)
        nl = piece.rfind("\n")
        column = column + len(piece) if nl < 0 else len(piece) - nl - 1

    for m in PLACEHOLDER.finditer(text):
        literal = text[pos:m.start()]
        if "{{" in literal:
            raise ValueError(f"malformed placeholder near: {literal[literal.index('{{'):][:60]!r}")
        emit(literal)
        emit(format_value(_lookup(data, m.group(1)), m.group(2), column))
        pos = m.end()
    if "{{" in text[pos:]:
        raise ValueError("malformed placeholder after the last data block")
    emit(text[pos:])
    result = "".join(out)
    return inject_banner(result, banner) if banner else result


def inject_banner(page: str, banner: str) -> str:
    """Insert a fixed notice bar right after the opening <body> tag."""
    m = re.search(r"<body\b[^>]*>", page)
    if not m:
        raise ValueError("no <body> tag in the template")
    bar = (f'\n<div id="ov-sample-banner" role="note" style="{BANNER_STYLE}">'
           f"{html.escape(banner, quote=False)}</div>")
    return page[:m.end()] + bar + page[m.end():]


def build(data_json: Path, template: Path, out: Path, banner: str | None = None) -> Path:
    """Write the dashboard built from ``data_json`` + ``template`` to ``out``; return ``out``."""
    with open(data_json, encoding="utf-8") as fp:
        data = json.load(fp)
    with open(template, encoding="utf-8", newline="") as fp:
        text = fp.read()
    page = render(data, text, banner)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as fp:
        fp.write(page)
    return out


# ----------------------------------------------------------------------------- reading a built page
class _JSReader:
    """Parser for the JS object-literal subset the dashboard's data blocks use:
    objects with bare or quoted keys, arrays, double-quoted strings, numbers, null,
    true/false, and /* */ or // comments."""

    NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")

    def __init__(self, text: str):
        self.s, self.i = text, 0

    def ws(self):
        s = self.s
        while self.i < len(s):
            if s[self.i].isspace():
                self.i += 1
            elif s.startswith("/*", self.i):
                self.i = s.index("*/", self.i) + 2
            elif s.startswith("//", self.i):
                j = s.find("\n", self.i)
                self.i = len(s) if j < 0 else j + 1
            else:
                break

    def value(self):
        self.ws()
        c = self.s[self.i]
        if c == "{":
            return self.obj()
        if c == "[":
            return self.arr()
        if c == '"':
            v, end = json.JSONDecoder().raw_decode(self.s, self.i)
            self.i = end
            return v
        for word, v in (("null", None), ("true", True), ("false", False)):
            if self.s.startswith(word, self.i):
                self.i += len(word)
                return v
        m = self.NUM.match(self.s, self.i)
        if not m:
            raise ValueError(f"unexpected {self.s[self.i:self.i + 20]!r} at {self.i}")
        self.i = m.end()
        t = m.group(0)
        return float(t) if any(ch in t for ch in ".eE") else int(t)

    def arr(self):
        self.i += 1
        out = []
        while True:
            self.ws()
            if self.s[self.i] == "]":
                self.i += 1
                return out
            out.append(self.value())
            self.ws()
            if self.s[self.i] == ",":
                self.i += 1

    def obj(self):
        self.i += 1
        out = {}
        while True:
            self.ws()
            if self.s[self.i] == "}":
                self.i += 1
                return out
            if self.s[self.i] == '"':
                k = self.value()
            else:
                m = re.compile(r"[A-Za-z_$][\w$]*").match(self.s, self.i)
                k = m.group(0)
                self.i = m.end()
            self.ws()
            assert self.s[self.i] == ":", f"expected ':' at {self.i}"
            self.i += 1
            out[k] = self.value()
            self.ws()
            if self.s[self.i] == ",":
                self.i += 1


def parse_js_literal(text: str):
    """Parse one JS object/array literal (the subset described in _JSReader)."""
    r = _JSReader(text)
    v = r.value()
    r.ws()
    return v


def read_embedded(page: str) -> dict:
    """Return {"CAMPAIGN_DB": ..., "DATA": ...} parsed from a built dashboard page."""
    start = page.index("var CAMPAIGN_DB=") + len("var CAMPAIGN_DB=")
    campaign_db, _ = json.JSONDecoder().raw_decode(page, start)   # this block is plain JSON
    r = _JSReader(page)
    r.i = page.index("var DATA = ") + len("var DATA = ")
    return {"CAMPAIGN_DB": campaign_db, "DATA": r.value()}
