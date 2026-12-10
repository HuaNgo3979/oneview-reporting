"""Unit tests for oneview.pipeline.transform on tiny invented fixtures (stdlib only)."""
import contextlib
import csv
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview.pipeline import transform  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "pipeline"
OUTPUTS = ["comms_events.csv", "placement_events.csv", "redemption_events.csv",
           "reporting_long.csv", "_transform_report.txt"]


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def long_value(rows, campaign, channel, metric, period):
    hits = [r for r in rows if (r["campaign"], r["channel"], r["metric"], r["period"])
            == (campaign, channel, metric, period)]
    return hits[0] if len(hits) == 1 else None


class TransformTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oneview-transform-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def copy_fixtures(self, name="data"):
        dst = self.tmp / name
        shutil.copytree(FIXTURES, dst)
        return dst / "exports", dst / "ref"

    def run_quiet(self, *args, **kwargs):
        return transform.run(*args, **kwargs)

    # ----- counts and metrics -----
    def test_row_counts(self):
        res = self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", self.tmp / "out")
        self.assertEqual(res["counts"], {"comms_events": 7, "placement_events": 4,
                                         "redemption_events": 3, "reporting_long": 38})
        self.assertEqual(res["issues"], [])
        self.assertEqual(res["written"], OUTPUTS)
        self.assertEqual(len(read_rows(self.tmp / "out" / "comms_events.csv")), 7)
        self.assertEqual(len(read_rows(self.tmp / "out" / "reporting_long.csv")), 38)

    def test_metrics(self):
        self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", self.tmp / "out")
        rows = read_rows(self.tmp / "out" / "reporting_long.csv")
        # email: two days in one ISO week are summed; rates from the sums
        self.assertEqual(long_value(rows, "Fixture welcome series", "email", "delivered", "2026-W33")["value"], "2000")
        self.assertEqual(long_value(rows, "Fixture welcome series", "email", "open_rate", "2026-W33")["value"], "20")
        self.assertEqual(long_value(rows, "Fixture welcome series", "email", "ctr", "2026-W33")["value"], "20")
        # a canvas with two cities is reported as ANZ (multi); rates rounded to 4 dp
        r = long_value(rows, "Fixture winback ≤ 30d", "email", "open_rate", "2026-W32")
        self.assertEqual((r["market"], r["value"], r["unit"]), ("ANZ (multi)", "33.3333", "%"))
        # a canvas missing from the lookup keeps its id, market ANZ, and gets no rates (zero denominators)
        self.assertEqual(long_value(rows, "canvas_990004", "email", "delivered", "2026-W32")["market"], "ANZ")
        self.assertIsNone(long_value(rows, "canvas_990004", "email", "open_rate", "2026-W32"))
        self.assertIsNone(long_value(rows, "canvas_990004", "email", "ctr", "2026-W32"))
        # push: "1,200" is read as 1200
        self.assertEqual(long_value(rows, "Fixture 机场 airport promo", "push", "delivered", "2026-W33")["value"], "1700")
        self.assertEqual(long_value(rows, "Fixture 机场 airport promo", "push", "open_rate", "2026-W33")["value"], "58.8235")
        # sms: delivered = arrived, opens = arrived with link
        self.assertEqual(long_value(rows, "Fixture welcome series", "sms", "open_rate", "2026-W32")["value"], "97.4359")
        # in-app: placement mapping, ctr = clicks / impressions, a blank campaign falls back to in_app
        self.assertEqual(long_value(rows, "Fixture spring sale", "promo_zone", "ctr", "2026-W33")["value"], "2")
        self.assertEqual(long_value(rows, "Fixture ride pop-up", "popup", "ctr", "2026-W33")["value"], "0.5")
        self.assertEqual(long_value(rows, "in_app", "in_app_other", "ctr", "2026-W33")["value"], "0")
        # promo codes
        self.assertEqual(long_value(rows, "FIXTURE10", "promo", "redemptions", "2026-W33")["value"], "20")
        self.assertEqual(long_value(rows, "FIXTURE10", "promo", "usage", "2026-W33")["value"], "24")
        # pending sources are listed, not hidden
        pending = [r for r in rows if r["status"] == "pending"]
        self.assertEqual([r["channel"] for r in pending], ["paid_media", "h5_pages"])

    def test_base_table_values(self):
        self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", self.tmp / "out")
        comms = read_rows(self.tmp / "out" / "comms_events.csv")
        first = comms[0]
        self.assertEqual((first["channel"], first["campaign"], first["market"], first["period"], first["date"]),
                         ("email", "Fixture welcome series", "Testville", "2026-W33", "2026-08-10"))
        self.assertEqual((first["delivered"], first["opens"], first["clicks"]), ("1000", "250", "50"))
        self.assertEqual(sorted({r["channel"] for r in comms}), ["email", "push", "sms"])
        placement = read_rows(self.tmp / "out" / "placement_events.csv")
        self.assertEqual(placement[0]["impressions_uv"], "1000")

    def test_hourly_file_is_ignored(self):
        exports, ref = self.copy_fixtures()
        (exports / "pope_push_hourly_export.csv").unlink()
        a = self.run_quiet(exports, ref, self.tmp / "a")
        b = self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", self.tmp / "b")
        self.assertEqual(a["counts"], b["counts"])
        self.assertEqual(a["issues"], [])

    # ----- validation / quarantine -----
    def test_quarantine_on_missing_header(self):
        exports, ref = self.copy_fixtures()
        p = exports / "pope_communications_export.csv"
        p.write_bytes(p.read_bytes().replace(b"mail_arriver_cnt", b"mail_delivered", 1))
        res = self.run_quiet(exports, ref, self.tmp / "out")
        self.assertEqual(res["issues"], ["POPE email: header 'mail_arriver_cnt' missing -> quarantined"])
        self.assertEqual(res["counts"]["comms_events"], 3)          # push + sms still published
        self.assertEqual(res["counts"]["placement_events"], 4)
        channels = {r["channel"] for r in read_rows(self.tmp / "out" / "comms_events.csv")}
        self.assertEqual(channels, {"push", "sms"})
        report = (self.tmp / "out" / "_transform_report.txt").read_text(encoding="utf-8")
        self.assertIn("issues/quarantine: POPE email: header 'mail_arriver_cnt' missing -> quarantined", report)
        with contextlib.redirect_stdout(io.StringIO()):
            code = transform.main(["--exports", str(exports), "--ref", str(ref), "--out", str(self.tmp / "o2")])
        self.assertEqual(code, 1)

    def test_missing_file_and_missing_ref(self):
        exports, ref = self.copy_fixtures()
        (exports / "promocode_redemptions_export.csv").unlink()
        (ref / "canvas_lookup.csv").unlink()
        res = self.run_quiet(exports, ref, self.tmp / "out")
        self.assertIn("Promo-code: no file", res["issues"])
        self.assertIn("ref canvas_lookup.csv: no file", res["issues"])
        rows = read_rows(self.tmp / "out" / "comms_events.csv")
        self.assertEqual(rows[0]["campaign"], "canvas_990001")         # no lookup -> canvas id
        self.assertEqual(rows[0]["market"], "Testville")               # cities still used
        self.assertEqual(read_rows(self.tmp / "out" / "redemption_events.csv"), [])   # header-only file

    def test_not_utf8_is_quarantined(self):
        exports, ref = self.copy_fixtures()
        p = exports / "pope_sms_export.csv"
        p.write_bytes(p.read_bytes().replace("date(天)".encode("utf-8"), b"date(\xe9)"))
        res = self.run_quiet(exports, ref, self.tmp / "out")
        self.assertEqual(res["issues"], ["POPE sms: pope_sms_export.csv is not UTF-8 -> quarantined"])

    def test_bad_values_are_noted(self):
        exports, ref = self.copy_fixtures()
        p = exports / "promocode_redemptions_export.csv"
        p.write_bytes(p.read_bytes().replace(b",12,15", b",twelve,15").replace(b"2026-08-03 00:00:00", b"someday"))
        res = self.run_quiet(exports, ref, self.tmp / "out")
        self.assertEqual(res["issues"], [])
        self.assertIn("Promo-code: 1 non-numeric value(s) read as 0", res["notes"])
        self.assertIn("Promo-code: 1 row(s) with an unreadable date", res["notes"])

    # ----- encodings and file picking -----
    def test_bom_input_gives_identical_output(self):
        clean_exports, clean_ref = self.copy_fixtures("clean")
        bom_exports, bom_ref = self.copy_fixtures("bom")
        for p in list(bom_exports.glob("*.csv")) + list(bom_ref.glob("*.csv")):
            p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
        self.run_quiet(clean_exports, clean_ref, self.tmp / "out_clean")
        res = self.run_quiet(bom_exports, bom_ref, self.tmp / "out_bom")
        self.assertEqual(res["issues"], [])
        for name in OUTPUTS:
            self.assertEqual((self.tmp / "out_clean" / name).read_bytes(),
                             (self.tmp / "out_bom" / name).read_bytes(), name)
        rows = read_rows(self.tmp / "out_bom" / "comms_events.csv")
        self.assertEqual(rows[0]["campaign"], "Fixture welcome series")

    def test_exact_name_first_then_sorted_fallback(self):
        exports, ref = self.copy_fixtures()
        decoy = exports / "pope_push_export (1).csv"
        decoy.write_text("canvas_id,date\r\n1,2026-01-01\r\n", encoding="utf-8")
        res = self.run_quiet(exports, ref, self.tmp / "a")
        self.assertEqual(res["issues"], [])                  # exact pope_push_export.csv was used
        self.assertEqual(res["counts"]["comms_events"], 7)
        # without the exact file, the sorted keyword match picks the "(1)" copy, never the hourly file
        good = exports / "pope_push_export.csv"
        decoy.write_bytes(good.read_bytes())
        good.unlink()
        res = self.run_quiet(exports, ref, self.tmp / "b")
        self.assertEqual(res["issues"], [])
        self.assertIn("POPE push: read pope_push_export (1).csv (expected pope_push_export.csv)", res["notes"])
        decoy.unlink()
        res = self.run_quiet(exports, ref, self.tmp / "c")
        self.assertEqual(res["issues"], ["POPE push: no file"])

    def test_missing_exports_folder(self):
        with self.assertRaises(FileNotFoundError):
            transform.run(self.tmp / "nope", FIXTURES / "ref", self.tmp / "out")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = transform.main(["--exports", str(self.tmp / "nope"), "--ref", str(FIXTURES / "ref"),
                                   "--out", str(self.tmp / "out")])
        self.assertEqual(code, 2)
        self.assertFalse((self.tmp / "out").exists())

    # ----- check mode, determinism, output format -----
    def test_check_writes_nothing(self):
        out = self.tmp / "out"
        res = self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", out, check=True)
        self.assertFalse(out.exists())
        self.assertEqual(res["written"], [])
        self.assertEqual(res["counts"]["reporting_long"], 38)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = transform.main(["--exports", str(FIXTURES / "exports"), "--ref", str(FIXTURES / "ref"),
                                   "--out", str(out), "--check"])
        self.assertEqual(code, 0)
        self.assertFalse(out.exists())
        self.assertIn("VALIDATED (test run, nothing written)", buf.getvalue())
        self.assertTrue(buf.getvalue().isascii())

    def test_deterministic_and_portable_output(self):
        a, b = self.tmp / "a", self.tmp / "b"
        self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", a)
        self.run_quiet(FIXTURES / "exports", FIXTURES / "ref", b)
        for name in OUTPUTS:
            data = (a / name).read_bytes()
            self.assertEqual(data, (b / name).read_bytes(), name)
            self.assertNotIn(b"\r\n", data, name)                        # LF line endings
        report = (a / "_transform_report.txt").read_text(encoding="utf-8")
        self.assertNotIn(str(ROOT), report)                               # no absolute paths
        self.assertNotIn(str(self.tmp), report)
        self.assertIn("exports: tests/fixtures/pipeline/exports", report)
        self.assertNotRegex(report, r"\d{2}:\d{2}:\d{2}")                # no wall-clock timestamp

    def test_header_normalisation(self):
        self.assertEqual(transform.normalise_header("\ufeffdate(天) "), "date")
        self.assertEqual(transform.normalise_header(" canvas_id"), "canvas_id")
        self.assertEqual(transform.iso_week("2026-08-13 00:00:00"), ("2026-W33", "2026-08-13"))
        self.assertEqual(transform.iso_week("13/08/2026"), ("2026-W33", "2026-08-13"))
        self.assertEqual(transform.iso_week(""), ("unknown", ""))
        self.assertEqual(transform.fmt_num(827.0), "827")
        self.assertEqual(transform.fmt_num(1 / 3 * 100, 4), "33.3333")


if __name__ == "__main__":
    unittest.main()
