"""Convert DiDi's xlsx extract into the CSV layout the rest of OneView reads.

The extract arrives as one workbook per table. The mock export console and the
builders read CSV files in the shape below (the same shape as ``data/sample``):

    <out>/exports/pope_communications_export.csv   <- daily_email_data.xlsx
    <out>/exports/pope_push_export.csv             <- daily_push_data.xlsx
    <out>/exports/pope_sms_export.csv              <- daily_sms_data.xlsx
    <out>/exports/inapp_ads_promozone_export.csv   <- daily_in_app_ad_perf.xlsx
    <out>/exports/promocode_redemptions_export.csv <- promocode_perf.xlsx
    <out>/exports/pope_push_hourly_export.csv      <- sample_hourly_push_data.xlsx (optional)
    <out>/ref/canvas_lookup.csv                    <- canvas_lookup.xlsx
    <out>/ref/canvasid_cities.csv                  <- canvasid_cities.xlsx

Byte format (matches the CSVs the 2026 prototype ran on, byte for byte):
UTF-8 without BOM, CRLF line endings, minimal quoting, the header row copied
from the workbook unchanged (including ``date(天)``), dates and datetimes written
as ``YYYY-MM-DD HH:MM:SS``, integers as plain digits, empty cells as empty text.

This is the only module that needs a third-party package (openpyxl, see
requirements-extract.txt). The output folder is meant to be ``data/raw``, which
is gitignored: DiDi's extract is confidential and is never committed.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
from pathlib import Path

# workbook file name -> output path relative to out_dir
TABLES = {
    "daily_email_data.xlsx": "exports/pope_communications_export.csv",
    "daily_push_data.xlsx": "exports/pope_push_export.csv",
    "daily_sms_data.xlsx": "exports/pope_sms_export.csv",
    "daily_in_app_ad_perf.xlsx": "exports/inapp_ads_promozone_export.csv",
    "promocode_perf.xlsx": "exports/promocode_redemptions_export.csv",
    "sample_hourly_push_data.xlsx": "exports/pope_push_hourly_export.csv",
    "canvas_lookup.xlsx": "ref/canvas_lookup.csv",
    "canvasid_cities.xlsx": "ref/canvasid_cities.csv",
}
# The hourly sample only feeds the weekday x hour heat map; everything else is required.
OPTIONAL = {"sample_hourly_push_data.xlsx"}


def cell_text(value) -> str:
    """Render one workbook cell the way the prototype's CSV files spell it."""
    if value is None:
        return ""
    if isinstance(value, bool):  # bool is a subclass of int, so test it first
        return "TRUE" if value else "FALSE"
    if isinstance(value, _dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, _dt.date):
        return value.strftime("%Y-%m-%d 00:00:00")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def convert_workbook(xlsx_path: Path, csv_path: Path) -> int:
    """Write the first sheet of ``xlsx_path`` to ``csv_path``; return the data-row count."""
    try:
        import openpyxl  # third-party; only needed for this one-off import
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise SystemExit("import-xlsx needs openpyxl: pip install -r requirements-extract.txt") from exc
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        rows = wb.worksheets[0].iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            raise ValueError(f"{xlsx_path.name}: the first sheet is empty")
        width = len(header)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        n = 0
        with open(csv_path, "w", encoding="utf-8", newline="") as fp:
            w = csv.writer(fp, lineterminator="\r\n")
            w.writerow([cell_text(h) for h in header])
            for row in rows:
                cells = list(row[:width]) + [None] * (width - len(row))
                if all(c is None for c in cells):  # trailing blank rows some tools leave behind
                    continue
                w.writerow([cell_text(c) for c in cells])
                n += 1
    finally:
        wb.close()
    return n


def convert(xlsx_dir: Path, out_dir: Path) -> dict:
    """Convert every known workbook in ``xlsx_dir`` into ``out_dir``.

    Returns ``{relative_csv_path: {"source": xlsx name, "rows": n, "sha256": hex}}``
    in a fixed order. Raises FileNotFoundError when a required workbook is missing.
    """
    xlsx_dir, out_dir = Path(xlsx_dir), Path(out_dir)
    missing = [n for n in TABLES if n not in OPTIONAL and not (xlsx_dir / n).is_file()]
    if missing:
        raise FileNotFoundError(f"missing workbook(s) in {xlsx_dir}: {', '.join(missing)}")
    report = {}
    for name, rel in TABLES.items():
        src = xlsx_dir / name
        dst = out_dir / rel
        if not src.is_file():          # optional workbook absent: drop an older CSV of it
            dst.unlink(missing_ok=True)
            continue
        rows = convert_workbook(src, dst)
        report[rel] = {"source": name, "rows": rows, "sha256": _sha256(dst)}
    return report


def main(argv=None) -> int:  # handy when run as ``python3 -m oneview.import_xlsx``
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx_dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/raw"))
    a = ap.parse_args(argv)
    for rel, info in convert(a.xlsx_dir, a.out).items():
        print(f"{rel:<45} {info['rows']:>7} rows  sha256 {info['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
