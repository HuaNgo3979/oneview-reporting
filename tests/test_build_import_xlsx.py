"""Tests for oneview/import_xlsx.py. The workbook round trip needs openpyxl and is
skipped without it; the cell formatting rules are tested with plain values."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import import_xlsx  # noqa: E402

try:
    import openpyxl  # noqa: F401
    HAVE_OPENPYXL = True
except ImportError:
    HAVE_OPENPYXL = False


class TestCellText(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(import_xlsx.cell_text(None), "")
        self.assertEqual(import_xlsx.cell_text(dt.datetime(2026, 3, 2)), "2026-03-02 00:00:00")
        self.assertEqual(import_xlsx.cell_text(dt.datetime(2026, 3, 2, 23, 59, 59)), "2026-03-02 23:59:59")
        self.assertEqual(import_xlsx.cell_text(dt.date(2026, 3, 2)), "2026-03-02 00:00:00")
        self.assertEqual(import_xlsx.cell_text(900000000001), "900000000001")
        self.assertEqual(import_xlsx.cell_text(12.0), "12")
        self.assertEqual(import_xlsx.cell_text("2026-03-03 09"), "2026-03-03 09")

    def test_table_map_covers_the_data_layout(self):
        self.assertEqual(sorted(import_xlsx.TABLES.values()), sorted([
            "exports/pope_communications_export.csv", "exports/pope_push_export.csv",
            "exports/pope_sms_export.csv", "exports/inapp_ads_promozone_export.csv",
            "exports/promocode_redemptions_export.csv", "exports/pope_push_hourly_export.csv",
            "ref/canvas_lookup.csv", "ref/canvasid_cities.csv"]))


@unittest.skipUnless(HAVE_OPENPYXL, "openpyxl not installed (only needed to import DiDi's xlsx)")
class TestWorkbookConversion(unittest.TestCase):
    def write_book(self, path, rows):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "data"
        for r in rows:
            ws.append(r)
        wb.save(path)

    def test_convert_writes_prototype_byte_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "xlsx", Path(tmp) / "out"
            src.mkdir()
            for name in import_xlsx.TABLES:
                if name not in import_xlsx.OPTIONAL:
                    self.write_book(src / name, [["only_header"]])
            self.write_book(src / "canvas_lookup.xlsx", [
                ["canvas_id", "canvas_name", "source_files_present"],
                [900000000001, "Fixture, with comma", "daily_push_data.xlsx"],
                [900000000002, None, 'say "hi"'],
            ])
            self.write_book(src / "daily_push_data.xlsx", [
                ["canvas_id", "date(天)", "start date", "end date", "step id", "step name",
                 "ipush_opush_arrive_cnt", "ipush_opush_show_cnt", "ipush_opush_click_cnt"],
                [900000000001, dt.datetime(2026, 3, 3), dt.datetime(2026, 3, 1), dt.datetime(2026, 3, 31),
                 11, "step-1", 100, 40, 2],
            ])
            report = import_xlsx.convert(src, out)
            self.assertNotIn("exports/pope_push_hourly_export.csv", report)   # optional, absent
            self.assertEqual((out / "ref/canvas_lookup.csv").read_bytes(),
                             b"canvas_id,canvas_name,source_files_present\r\n"
                             b'900000000001,"Fixture, with comma",daily_push_data.xlsx\r\n'
                             b'900000000002,,"say ""hi"""\r\n')
            self.assertEqual((out / "exports/pope_push_export.csv").read_bytes().decode("utf-8"),
                             "canvas_id,date(天),start date,end date,step id,step name,"
                             "ipush_opush_arrive_cnt,ipush_opush_show_cnt,ipush_opush_click_cnt\r\n"
                             "900000000001,2026-03-03 00:00:00,2026-03-01 00:00:00,2026-03-31 00:00:00,"
                             "11,step-1,100,40,2\r\n")
            self.assertEqual(report["ref/canvas_lookup.csv"]["rows"], 2)

    def test_missing_required_workbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                import_xlsx.convert(Path(tmp), Path(tmp) / "out")


if __name__ == "__main__":
    unittest.main()
