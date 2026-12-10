"""Transform: validate the raw exports and map them to one long-form table.

Reads the CSV exports the RPA bot saved (an explicit folder, for example
``out/intake/<run-id>/``) and the reference files (canvas id -> campaign name
and city), maps every source to a common schema and writes:

  comms_events.csv       email / push / sms rows, one per source row
  placement_events.csv   in-app placement rows
  redemption_events.csv  promo-code rows
  reporting_long.csv     one row per campaign x market x channel x metric x period
  _transform_report.txt  counts and issues (no timestamps, no absolute paths)

A source whose file is missing, unreadable or lacks an expected header is
quarantined: it is skipped and listed under issues, and the other sources are
still published. The hourly push export is not mapped here (build-data reads it).

Output format: UTF-8, LF line endings, whole-number counts written without
".0", rates rounded to 4 decimals. Same input gives identical bytes.

Run:  python3 -m oneview.pipeline.transform --exports out/intake/<run-id> --ref data/sample/ref
      add --check for a test run that validates and writes nothing.
Exit code: 0 = clean, 1 = issues recorded, 2 = input folder not found.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import functools
import math
import os
import sys
from pathlib import Path

from .. import paths
from . import safe_stdout

# ---------- source definitions ----------
# key -> (channel, delivered column, shown/opened column, click column)
COMMS = {
    "email": ("email", "mail_arriver_cnt", "mail_open_cnt", "mail_click_cnt"),
    "push": ("push", "ipush_opush_arrive_cnt", "ipush_opush_show_cnt", "ipush_opush_click_cnt"),
    "sms": ("sms", "sms_arriver_cnt", "sms_arrive_contains_link_cnt", "sms_link_click_cnt"),
}
LABELS = {"email": "POPE email", "push": "POPE push", "sms": "POPE sms",
          "inapp": "In-app Ads", "promo": "Promo-code"}
# Fallback name keywords, used only when the exact export file name is absent
# (for example a browser saved "pope_push_export (1).csv").
KEYWORDS = {"email": ("communications",), "push": ("push",), "sms": ("sms",),
            "inapp": ("inapp",), "promo": ("promocode",)}
NOT_A_SOURCE = ("hourly",)   # never pick the hourly push file as the daily push export

REQUIRED = {
    "email": ("canvas_id", "date") + COMMS["email"][1:],
    "push": ("canvas_id", "date") + COMMS["push"][1:],
    "sms": ("canvas_id", "date") + COMMS["sms"][1:],
    "inapp": ("pt", "show_pv", "click_pv"),
    "promo": ("date", "redemption_count", "usage_count"),
}

PLACEMENT = {"homepage promotion zone": "promo_zone", "ride app pop-up": "popup",
             "passenger ride wholetrip xpanel": "in_trip", "welfare": "welfare"}

FIELDS = {
    "comms_events.csv": ["source", "channel", "campaign", "market", "period", "date",
                         "delivered", "opens", "clicks"],
    "placement_events.csv": ["source", "channel", "campaign", "market", "period", "date",
                             "impressions", "impressions_uv", "clicks", "clicks_uv"],
    "redemption_events.csv": ["source", "channel", "campaign", "market", "period", "date",
                              "redemptions", "usage"],
    "reporting_long.csv": ["campaign", "market", "channel", "metric", "period", "value",
                           "unit", "status"],
}
REPORT = "_transform_report.txt"
PENDING_CHANNELS = ("paid_media", "h5_pages")   # schema-ready sources with no data supplied


# ---------- helpers ----------
def normalise_header(name: str) -> str:
    """Strip a BOM and whitespace; map any 'date(...)' header (e.g. date(天)) to 'date'."""
    h = str(name).replace("\ufeff", "").strip()
    return "date" if h.lower().startswith("date(") else h


def read_csv(path: Path):
    """Return (header list, list of row dicts). Accepts UTF-8 with or without a BOM."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header is None:
            return None, []
        names = [normalise_header(h) for h in header]
        rows = [dict(zip(names, row)) for row in reader if row]
    return names, rows


def col(row: dict, *names) -> str:
    for n in names:
        v = row.get(n)
        if v is not None and str(v).strip() != "":
            return v
    return ""


class _Counter:
    """Counts cells that could not be read (bad numbers, bad dates) for the notes."""

    def __init__(self):
        self.bad_numbers = 0
        self.bad_dates = 0


def num(v, counter: _Counter | None = None) -> float:
    s = "" if v is None else str(v).strip().replace(",", "")
    if s == "":
        return 0.0
    try:
        x = float(s)
    except ValueError:
        x = math.nan
    if not math.isfinite(x):
        if counter is not None:
            counter.bad_numbers += 1
        return 0.0
    return x


_DATE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%Y%m%d")


@functools.lru_cache(maxsize=4096)
def _parse_date(datestr: str):
    s = str(datestr).strip()
    for fmt in _DATE_FORMATS:
        try:
            d = datetime.datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
        y, w, _ = d.isocalendar()
        return f"{y}-W{w:02d}", d.date().isoformat(), True
    return s or "unknown", s, False


def iso_week(datestr: str):
    """'2026-08-13 00:00:00' -> ('2026-W33', '2026-08-13'); unreadable text is kept as is."""
    wk, day, _ = _parse_date(str(datestr))
    return wk, day


def fmt_num(v, digits=None) -> str:
    """Whole numbers without '.0'; others rounded to `digits` (if given)."""
    if v == "" or v is None:
        return ""
    x = float(v)
    if digits is not None:
        x = round(x, digits)
    if x == int(x):
        return str(int(x))
    return repr(x)


def find_input(exports_dir: Path, key: str):
    """The exact export file name first, then a sorted keyword match (same pick on every OS)."""
    exact = exports_dir / paths.EXPORT_FILES[key]
    if exact.is_file():
        return exact
    for f in sorted(exports_dir.glob("*.csv")):
        n = f.name.lower()
        if all(k in n for k in KEYWORDS[key]) and not any(x in n for x in NOT_A_SOURCE):
            return f
    return None


def shown_path(p: Path) -> str:
    """Repo-relative path, or just the folder name when outside the repo (never absolute)."""
    s = paths.rel(p)
    return s if not Path(s).is_absolute() else Path(p).name


def placement_channel(resource: str) -> str:
    r = str(resource).lower()
    for k, v in PLACEMENT.items():
        if k in r:
            return v
    return "in_app_other"


# ---------- main step ----------
def run(exports_dir, ref_dir, out_dir, check: bool = False) -> dict:
    """Validate and map the exports; write the outputs unless check=True.

    Returns a dict with counts, issues (quarantined sources, missing files),
    notes (non-fatal data remarks) and the list of files written.
    Raises FileNotFoundError if exports_dir does not exist.
    """
    exports_dir, ref_dir, out_dir = Path(exports_dir), Path(ref_dir), Path(out_dir)
    if not exports_dir.is_dir():
        raise FileNotFoundError(f"exports folder not found: {paths.rel(exports_dir)}")

    issues, notes = [], []

    # ----- reference dimensions (canvas_id -> campaign / market) -----
    camp, city = {}, {}
    for fname, need in (("canvas_lookup.csv", ("canvas_id", "canvas_name")),
                        ("canvasid_cities.csv", ("canvas_id", "city_name"))):
        p = ref_dir / fname
        if not p.is_file():
            issues.append(f"ref {fname}: no file")
            continue
        try:
            names, rows = read_csv(p)
        except UnicodeDecodeError:
            issues.append(f"ref {fname}: not UTF-8 -> ignored")
            continue
        missing = [h for h in need if h not in (names or [])]
        if missing:
            issues.append(f"ref {fname}: header '{missing[0]}' missing -> ignored")
            continue
        for r in rows:
            if fname == "canvas_lookup.csv":
                if r.get("canvas_name"):
                    camp[str(r["canvas_id"])] = r["canvas_name"]
            else:
                city.setdefault(str(r.get("canvas_id", "")), set()).add(r.get("city_name", ""))

    def market_for_canvas(cid):
        s = city.get(str(cid))
        if not s:
            return "ANZ"
        return next(iter(s)) if len(s) == 1 else "ANZ (multi)"

    def campaign_for_canvas(cid):
        return camp.get(str(cid)) or f"canvas_{cid}"

    def load(key):
        """Read one source; returns rows or None when quarantined."""
        label = LABELS[key]
        f = find_input(exports_dir, key)
        if f is None:
            issues.append(f"{label}: no file")
            return None
        try:
            names, rows = read_csv(f)
        except UnicodeDecodeError:
            issues.append(f"{label}: {f.name} is not UTF-8 -> quarantined")
            return None
        if names is None:
            issues.append(f"{label}: {f.name} is empty -> quarantined")
            return None
        missing = [h for h in REQUIRED[key] if h not in names]
        if missing:
            issues.append(f"{label}: header '{missing[0]}' missing -> quarantined")
            return None
        if f.name != paths.EXPORT_FILES[key]:
            notes.append(f"{label}: read {f.name} (expected {paths.EXPORT_FILES[key]})")
        return rows

    def remark(label, c: _Counter):
        if c.bad_numbers:
            notes.append(f"{label}: {c.bad_numbers} non-numeric value(s) read as 0")
        if c.bad_dates:
            notes.append(f"{label}: {c.bad_dates} row(s) with an unreadable date")

    def period(value, c: _Counter):
        wk, day, ok = _parse_date(str(value))
        if not ok:
            c.bad_dates += 1
        return wk, day

    comms, placement, redemption = [], [], []

    # ----- POPE communications (email / push / sms) -----
    for key, (channel, c_delivered, c_shown, c_click) in COMMS.items():
        rows = load(key)
        if rows is None:
            continue
        c = _Counter()
        for r in rows:
            cid = col(r, "canvas_id")
            wk, day = period(col(r, "date"), c)
            comms.append({
                "source": "POPE", "channel": channel,
                "campaign": campaign_for_canvas(cid), "market": market_for_canvas(cid),
                "period": wk, "date": day,
                "delivered": num(r.get(c_delivered), c), "opens": num(r.get(c_shown), c),
                "clicks": num(r.get(c_click), c),
            })
        remark(LABELS[key], c)

    # ----- In-app placements -----
    rows = load("inapp")
    if rows is not None:
        c = _Counter()
        for r in rows:
            wk, day = period(col(r, "pt", "date"), c)
            placement.append({
                "source": "In-app Ads", "channel": placement_channel(col(r, "resource_name")),
                "campaign": col(r, "campaign_name") or "in_app", "market": col(r, "city_name") or "ANZ",
                "period": wk, "date": day,
                "impressions": num(r.get("show_pv"), c), "impressions_uv": num(r.get("show_uv"), c),
                "clicks": num(r.get("click_pv"), c), "clicks_uv": num(r.get("click_uv"), c),
            })
        remark(LABELS["inapp"], c)

    # ----- Promo-code redemptions -----
    rows = load("promo")
    if rows is not None:
        c = _Counter()
        for r in rows:
            wk, day = period(col(r, "date"), c)
            redemption.append({
                "source": "Promo-code", "channel": "promo",
                "campaign": col(r, "promocode") or "promo", "market": col(r, "city_name") or "ANZ",
                "period": wk, "date": day,
                "redemptions": num(r.get("redemption_count"), c), "usage": num(r.get("usage_count"), c),
            })
        remark(LABELS["promo"], c)

    # ----- long form: one row per campaign x market x channel x metric x period -----
    long_rows = []

    def emit(campaign, market, channel, per, metric, value, unit):
        long_rows.append({"campaign": campaign, "market": market, "channel": channel,
                          "metric": metric, "period": per, "value": fmt_num(value, 4),
                          "unit": unit, "status": "actual"})

    def agg(rows_, keys):
        out = {}
        for r in rows_:
            k = (r["campaign"], r["market"], r["channel"], r["period"])
            d = out.setdefault(k, {x: 0.0 for x in keys})
            for x in keys:
                d[x] += r[x]
        return out

    for (cp, m, ch, p), v in agg(comms, ["delivered", "opens", "clicks"]).items():
        emit(cp, m, ch, p, "delivered", v["delivered"], "count")
        emit(cp, m, ch, p, "opens", v["opens"], "count")
        emit(cp, m, ch, p, "clicks", v["clicks"], "count")
        if v["delivered"]:
            emit(cp, m, ch, p, "open_rate", 100 * v["opens"] / v["delivered"], "%")
        if v["opens"]:
            emit(cp, m, ch, p, "ctr", 100 * v["clicks"] / v["opens"], "%")

    for (cp, m, ch, p), v in agg(placement, ["impressions", "clicks"]).items():
        emit(cp, m, ch, p, "impressions", v["impressions"], "count")
        emit(cp, m, ch, p, "clicks", v["clicks"], "count")
        if v["impressions"]:
            emit(cp, m, ch, p, "ctr", 100 * v["clicks"] / v["impressions"], "%")

    for (cp, m, ch, p), v in agg(redemption, ["redemptions", "usage"]).items():
        emit(cp, m, ch, p, "redemptions", v["redemptions"], "count")
        emit(cp, m, ch, p, "usage", v["usage"], "count")

    # pending sources (schema-ready, no data supplied): marked, not hidden
    for ch in PENDING_CHANNELS:
        long_rows.append({"campaign": "(pending source)", "market": "ANZ", "channel": ch,
                          "metric": "n/a", "period": "-", "value": "", "unit": "", "status": "pending"})

    tables = {
        "comms_events.csv": comms,
        "placement_events.csv": placement,
        "redemption_events.csv": redemption,
        "reporting_long.csv": long_rows,
    }
    counts = {name[:-4]: len(rows_) for name, rows_ in tables.items()}
    result = {
        "exports_dir": shown_path(exports_dir),
        "ref_dir": shown_path(ref_dir),
        "out_dir": shown_path(out_dir),
        "check": bool(check),
        "counts": counts,
        "issues": issues,
        "notes": notes,
        "written": [],
    }
    if check:
        return result

    # ----- publish (each file written to a temp name, then moved into place) -----
    out_dir.mkdir(parents=True, exist_ok=True)

    def cell(v):
        return fmt_num(v) if isinstance(v, float) else v

    for name, rows_ in tables.items():
        tmp = out_dir / (name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=FIELDS[name], lineterminator="\n")
            w.writeheader()
            for r in rows_:
                w.writerow({k: cell(v) for k, v in r.items()})
        os.replace(tmp, out_dir / name)
        result["written"].append(name)

    report = (
        "transform report\n"
        f"exports: {result['exports_dir']}\n"
        f"ref: {result['ref_dir']}\n"
        + "  ".join(f"{k}={v}" for k, v in counts.items()) + "\n"
        + "issues/quarantine: " + ("; ".join(issues) if issues else "none") + "\n"
        + "notes: " + ("; ".join(notes) if notes else "none") + "\n"
    )
    tmp = out_dir / (REPORT + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(report)
    os.replace(tmp, out_dir / REPORT)
    result["written"].append(REPORT)
    return result


def print_summary(result: dict) -> None:
    c = result["counts"]
    if result["check"]:
        print(f"transform VALIDATED (test run, nothing written)  input: {result['exports_dir']}/", flush=True)
    else:
        print(f"transform done  input: {result['exports_dir']}/", flush=True)
    print(f"  base tables: comms={c['comms_events']}  placement={c['placement_events']}  "
          f"redemption={c['redemption_events']}", flush=True)
    if result["check"]:
        print(f"  long-form  : {c['reporting_long']} rows would be written to "
              f"{result['out_dir']}/reporting_long.csv (skipped, test run)", flush=True)
    else:
        print(f"  long-form  : {result['out_dir']}/reporting_long.csv ({c['reporting_long']} rows), "
              "the long-form serving table", flush=True)
    print("  issues     : " + ("; ".join(result["issues"]) if result["issues"] else "none"), flush=True)
    if result["notes"]:
        print("  notes      : " + "; ".join(result["notes"]), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m oneview.pipeline.transform",
        description="Validate the exports and write the long-form reporting table.")
    ap.add_argument("--exports", required=True,
                    help="folder with the export CSVs, e.g. out/intake/<run-id> or data/sample/exports")
    ap.add_argument("--ref", required=True, help="folder with canvas_lookup.csv and canvasid_cities.csv")
    ap.add_argument("--out", default=str(paths.TRANSFORM_OUT), help="output folder (default: out/transform)")
    ap.add_argument("--check", "--test", dest="check", action="store_true",
                    help="test run: validate every source, write nothing")
    args = ap.parse_args(argv)
    safe_stdout()
    try:
        result = run(args.exports, args.ref, args.out, check=args.check)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr, flush=True)
        return 2
    print_summary(result)
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
