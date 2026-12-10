"""Tests for oneview/sample_data.py (the synthetic sample data set).

The sample is generated once into a temporary folder. Expected headers are spelled
out below on purpose (not imported from the module), so a change to the module's
constants cannot silently change the contract with the rest of the pipeline.
"""
import csv
import datetime as dt
import io
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import sample_data  # noqa: E402

EMAIL = "exports/pope_communications_export.csv"
PUSH = "exports/pope_push_export.csv"
SMS = "exports/pope_sms_export.csv"
INAPP = "exports/inapp_ads_promozone_export.csv"
PROMO = "exports/promocode_redemptions_export.csv"
HOURLY = "exports/pope_push_hourly_export.csv"
LOOKUP = "ref/canvas_lookup.csv"
CITIES = "ref/canvasid_cities.csv"

EXPECTED_HEADERS = {
    EMAIL: "canvas_id,date(天),start date,end date,step id,step name,mail_arriver_cnt,mail_open_cnt,mail_click_cnt",
    PUSH: "canvas_id,date(天),start date,end date,step id,step name,ipush_opush_arrive_cnt,ipush_opush_show_cnt,"
          "ipush_opush_click_cnt",
    SMS: "canvas_id,date(天),start date,end date,step id,step name,sms_request_cnt,sms_arriver_cnt,"
         "sms_arrive_contains_link_cnt,sms_link_click_cnt",
    INAPP: "pt,city_name,resource_id,plan_id,plan_name,campaign_id,campaign_name,plan_start_time,plan_end_time,"
           "campaign_ver,show_pv,show_uv,click_pv,click_uv,resource_name,template_id",
    PROMO: "promocode,city_name,date,redemption_count,usage_count",
    HOURLY: "campaign_id,step_id,request_hour,is_show,is_click",
    LOOKUP: "canvas_id,canvas_name,source_files_present",
    CITIES: "canvas_id,city_name",
}
DATE_COL = {EMAIL: "date(天)", PUSH: "date(天)", SMS: "date(天)", INAPP: "pt", PROMO: "date"}
TS = re.compile(r"^\d{4}-\d{2}-\d{2} 00:00:00$")
HOUR = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}$")
AU = {"Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Gold Coast", "Newcastle", "Geelong"}
PLACEMENTS = {"Ride App Pop-up", "Passenger Ride WholeTrip XPanel", "Homepage welfare zone", "Homepage Promotion zone"}
MAX_BYTES = 6_000_000
MAX_SECONDS = 5.0


def read(root: Path, rel: str) -> list:
    return list(csv.DictReader(io.StringIO((root / rel).read_text(encoding="utf-8"), newline="")))


def total(rows, col) -> int:
    return sum(int(r[col]) for r in rows)


class SampleData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="oneview-sample-")
        cls.root = Path(cls._tmp.name) / "sample"
        t0 = time.perf_counter()
        cls.counts = sample_data.generate(cls.root, seed=2026)
        cls.seconds = time.perf_counter() - t0
        cls.rows = {rel: read(cls.root, rel) for rel in EXPECTED_HEADERS}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # ---------------- layout and byte format ----------------
    def test_returns_the_eight_files_with_row_counts(self):
        self.assertEqual(list(self.counts), list(EXPECTED_HEADERS))
        for rel, n in self.counts.items():
            self.assertEqual(n, len(self.rows[rel]), rel)
            self.assertGreater(n, 0, rel)

    def test_layout_matches_paths_module(self):
        try:
            from oneview import paths
        except ImportError:  # pragma: no cover - paths.py belongs to another part of the repo
            self.skipTest("oneview.paths not available")
        exports = getattr(paths, "EXPORT_FILES", {})
        for name in exports.values():
            self.assertIn("exports/" + name, self.counts)
        for name in getattr(paths, "REF_FILES", ()):
            self.assertIn("ref/" + name, self.counts)

    def test_headers_and_byte_format(self):
        for rel, header in EXPECTED_HEADERS.items():
            raw = (self.root / rel).read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), rel + ": no BOM")
            self.assertTrue(raw.startswith(header.encode("utf-8") + b"\r\n"), rel + ": header")
            self.assertTrue(raw.endswith(b"\r\n"), rel + ": last line ends with CRLF")
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), rel + ": CRLF only")
            raw.decode("utf-8")  # valid UTF-8
            width = len(header.split(","))
            lines = raw.decode("utf-8").split("\r\n")[:-1]
            for row in csv.reader(lines):
                self.assertEqual(len(row), width, rel)

    def test_text_formats(self):
        for rel, col in DATE_COL.items():
            for r in self.rows[rel]:
                self.assertRegex(r[col], TS)
        for rel in (EMAIL, PUSH, SMS):
            for r in self.rows[rel]:
                self.assertRegex(r["start date"], TS)
                self.assertRegex(r["end date"], TS)
                self.assertRegex(r["canvas_id"], r"^\d{12}$")
                self.assertRegex(r["step id"], r"^\d{12}$")
                self.assertRegex(r["step name"], r"^STEP-\d+$")
        for r in self.rows[INAPP]:
            self.assertRegex(r["plan_start_time"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            self.assertRegex(r["plan_end_time"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            self.assertRegex(r["plan_id"], r"^\d{9}$")
            self.assertRegex(r["campaign_id"], r"^\d{12}$")
        for r in self.rows[HOURLY]:
            self.assertRegex(r["request_hour"], HOUR)
        # names with a comma are quoted (CSV round-trip) and UTF-8 names survive
        raw = (self.root / INAPP).read_bytes()
        self.assertIn(b'"', raw)
        self.assertTrue(any(ord(ch) > 127 for r in self.rows[INAPP] for ch in r["plan_name"]))

    # ---------------- determinism ----------------
    def test_same_seed_gives_identical_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            again = sample_data.generate(Path(tmp), seed=2026)
            self.assertEqual(again, self.counts)
            for rel in EXPECTED_HEADERS:
                self.assertEqual((Path(tmp) / rel).read_bytes(), (self.root / rel).read_bytes(), rel)

    def test_other_seed_gives_other_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample_data.generate(Path(tmp), seed=7)
            self.assertNotEqual((Path(tmp) / PUSH).read_bytes(), (self.root / PUSH).read_bytes())

    # ---------------- window ----------------
    def test_date_window(self):
        span = {}
        for rel, col in DATE_COL.items():
            days = [r[col][:10] for r in self.rows[rel]]
            span[rel] = (min(days), max(days))
        self.assertEqual(span[EMAIL][0], "2025-07-01")
        self.assertEqual(span[PUSH][0], "2025-07-01")
        self.assertEqual(span[INAPP], ("2025-07-01", "2026-08-12"))
        self.assertEqual(span[PROMO], ("2025-07-01", "2026-08-13"))
        self.assertEqual(max(span[r][1] for r in (EMAIL, PUSH, SMS)), "2026-08-12")
        for rel in (EMAIL, PUSH, SMS):
            self.assertGreaterEqual(span[rel][0], "2025-07-01")
            self.assertLessEqual(span[rel][1], "2026-08-12")
        self.assertEqual(min(s[0] for s in span.values()), "2025-07-01")
        self.assertEqual(max(s[1] for s in span.values()), "2026-08-13")
        hours = sorted(r["request_hour"] for r in self.rows[HOURLY])
        self.assertGreaterEqual(hours[0][:10], "2026-05-01")
        self.assertLessEqual(hours[-1][:10], "2026-08-12")
        # rows fall inside their canvas window (a straggler may land one day after the end)
        for rel in (EMAIL, PUSH, SMS):
            for r in self.rows[rel]:
                day = dt.date.fromisoformat(r["date(天)"][:10])
                self.assertGreaterEqual(day, dt.date.fromisoformat(r["start date"][:10]))
                self.assertLessEqual(day, dt.date.fromisoformat(r["end date"][:10]) + dt.timedelta(days=1))

    def test_name_dates_fall_inside_the_window(self):
        # the dashboard reads a trailing yymmdd as a send date only when it lands in the extract window
        found = 0
        for r in self.rows[LOOKUP]:
            m = re.search(r"(?:^|\D)(\d{2})(\d{2})(\d{2})(?:\D|$)", r["canvas_name"])
            if not m:
                continue
            found += 1
            iso = "20%s-%s-%s" % m.groups()
            self.assertTrue("2025-07-01" <= iso <= "2026-08-13", r["canvas_name"])
            dt.date.fromisoformat(iso)
        self.assertGreater(found, 100)

    # ---------------- integrity ----------------
    def test_referential_integrity(self):
        lookup = {r["canvas_id"]: r for r in self.rows[LOOKUP]}
        ids = [r["canvas_id"] for r in self.rows[LOOKUP]]
        self.assertEqual(len(ids), len(set(ids)), "canvas_lookup ids are unique")
        self.assertEqual(ids, sorted(ids, key=int), "canvas_lookup is sorted by id")
        comms = {r["canvas_id"] for rel in (EMAIL, PUSH, SMS) for r in self.rows[rel]}
        for cid in comms:
            self.assertIn(cid, lookup)
            self.assertTrue(lookup[cid]["canvas_name"], cid + " has a name")
        city_ids = {r["canvas_id"] for r in self.rows[CITIES]}
        self.assertLessEqual(city_ids, set(lookup))
        self.assertGreaterEqual(len(comms & city_ids) / len(comms), 0.9, "most canvases have a city")
        self.assertLess(len(comms & city_ids), len(comms), "a few canvases have no city (as in the real extract)")
        self.assertLessEqual({r["campaign_id"] for r in self.rows[HOURLY]}, set(lookup))
        hourly_in_comms = {r["campaign_id"] for r in self.rows[HOURLY]} & comms
        self.assertGreater(len(hourly_in_comms), 15)
        # source_files_present agrees with where each id actually appears
        where = {"daily_email_data.xlsx": {r["canvas_id"] for r in self.rows[EMAIL]},
                 "daily_push_data.xlsx": {r["canvas_id"] for r in self.rows[PUSH]},
                 "daily_sms_data.xlsx": {r["canvas_id"] for r in self.rows[SMS]},
                 "canvasid_cities.xlsx": city_ids,
                 "sample_hourly_push_data.xlsx": {r["campaign_id"] for r in self.rows[HOURLY]},
                 "daily_in_app_ad_perf.xlsx": {r["campaign_id"] for r in self.rows[INAPP]}}
        for r in self.rows[LOOKUP]:
            listed = r["source_files_present"].split(", ")
            self.assertEqual(listed, sorted(listed))
            self.assertEqual(listed, [f for f in sorted(where) if r["canvas_id"] in where[f]], r["canvas_id"])
        # one step id belongs to one canvas and has one step name
        owner, names = {}, {}
        for rel in (EMAIL, PUSH, SMS):
            for r in self.rows[rel]:
                self.assertEqual(owner.setdefault(r["step id"], r["canvas_id"]), r["canvas_id"])
                self.assertEqual(names.setdefault(r["step id"], r["step name"]), r["step name"])
        # start/end dates are constant per canvas across all three files
        window = {}
        for rel in (EMAIL, PUSH, SMS):
            for r in self.rows[rel]:
                self.assertEqual(window.setdefault(r["canvas_id"], (r["start date"], r["end date"])),
                                 (r["start date"], r["end date"]))

    def test_counts_are_consistent_per_row(self):
        for r in self.rows[PUSH]:
            a, s, c = int(r["ipush_opush_arrive_cnt"]), int(r["ipush_opush_show_cnt"]), int(r["ipush_opush_click_cnt"])
            self.assertTrue(0 <= c <= s <= a and a > 0)
        for r in self.rows[EMAIL]:
            d, o, c = int(r["mail_arriver_cnt"]), int(r["mail_open_cnt"]), int(r["mail_click_cnt"])
            self.assertTrue(0 <= c <= o <= d)
        for r in self.rows[SMS]:
            q, a, l, c = (int(r[k]) for k in ("sms_request_cnt", "sms_arriver_cnt", "sms_arrive_contains_link_cnt",
                                              "sms_link_click_cnt"))
            self.assertTrue(0 <= c <= l <= a <= q)
        for r in self.rows[INAPP]:
            sp, su, cp, cu = (int(r[k]) for k in ("show_pv", "show_uv", "click_pv", "click_uv"))
            self.assertTrue(0 < su <= sp and 0 <= cu <= cp <= sp)
        for r in self.rows[PROMO]:
            self.assertGreater(int(r["redemption_count"]), 0)
            self.assertGreaterEqual(int(r["usage_count"]), 0)
        for r in self.rows[HOURLY]:
            self.assertTrue(0 <= int(r["is_click"]) <= int(r["is_show"]) and int(r["is_show"]) > 0)

    def test_vocabulary(self):
        inapp = self.rows[INAPP]
        self.assertEqual({r["resource_name"] for r in inapp}, PLACEMENTS | {"null"})
        for r in inapp:
            self.assertEqual(r["resource_name"] == "null", r["template_id"] == "null")
            if r["resource_name"] == "null":
                self.assertLess(r["pt"], "2025-11-01")
            else:
                self.assertGreaterEqual(r["pt"], "2025-11-01")
        self.assertEqual({r["city_name"] for r in inapp}, AU | {"Wellington", "Christchurch City"})
        self.assertEqual({r["city_name"] for r in self.rows[PROMO]},
                         {"Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "RoANZ"})
        self.assertEqual({r["city_name"] for r in self.rows[CITIES]}, AU)

    # ---------------- what the dashboard needs ----------------
    def test_enough_entities_for_the_dashboard(self):
        shown = {}
        for r in self.rows[PUSH]:
            shown[r["canvas_id"]] = shown.get(r["canvas_id"], 0) + int(r["ipush_opush_show_cnt"])
        self.assertGreaterEqual(sum(1 for v in shown.values() if v >= 1000), 15, "push leaderboard needs 15+ canvases")
        codes = {r["promocode"] for r in self.rows[PROMO]}
        self.assertGreaterEqual(len(codes), 25, "top codes and the promo quadrant need 25+ codes")
        usage = {}
        for r in self.rows[PROMO]:
            u = usage.setdefault(r["promocode"], [0, 0])
            u[0] += int(r["redemption_count"])
            u[1] += int(r["usage_count"])
        self.assertTrue(any(u > red for red, u in usage.values()), "a usage-above-redemption anomaly exists")
        names = [r["canvas_name"] for r in self.rows[LOOKUP] if r["canvas_name"]]
        self.assertGreater(sum(1 for n in names if re.match(r"^\[[^\]]+\]", n)) / len(names), 0.8)
        linked = [c for c in codes if len(c) >= 4 and any(
            re.search(r"(^|[^A-Za-z])%s($|[^A-Za-z])" % re.escape(c), n) for n in names)]
        self.assertGreaterEqual(len(linked), 10, "promo codes appear inside canvas names")
        for rel in (EMAIL, PUSH, SMS):
            per_day = {}
            for r in self.rows[rel]:
                k = (r["canvas_id"], r["date(天)"])
                per_day[k] = per_day.get(k, 0) + 1
            self.assertTrue(any(v > 1 for v in per_day.values()), rel + ": multi-step canvas-days")
        self.assertTrue(any(r["city_name"] in ("Wellington", "Christchurch City") for r in self.rows[INAPP]))
        heat = {(dt.date.fromisoformat(r["request_hour"][:10]).weekday(), int(r["request_hour"][11:13]) // 4)
                for r in self.rows[HOURLY]}
        self.assertEqual(len(heat), 42, "every weekday x 4-hour cell of the heat map has data")

    def test_rates_are_plausible(self):
        e, p, i, pr = self.rows[EMAIL], self.rows[PUSH], self.rows[INAPP], self.rows[PROMO]
        open_rate = total(e, "mail_open_cnt") / total(e, "mail_arriver_cnt") * 100
        push_ctr = total(p, "ipush_opush_click_cnt") / total(p, "ipush_opush_show_cnt") * 100
        inapp_ctr = total(i, "click_pv") / total(i, "show_pv") * 100
        usage = total(pr, "usage_count") / total(pr, "redemption_count") * 100
        self.assertTrue(25 <= open_rate <= 30, open_rate)
        self.assertTrue(3 <= push_ctr <= 6, push_ctr)
        self.assertLess(inapp_ctr, 1.0)
        self.assertTrue(40 <= usage <= 70, usage)

    def test_size_and_speed(self):
        size = sum((self.root / rel).stat().st_size for rel in EXPECTED_HEADERS)
        self.assertLess(size, MAX_BYTES)
        self.assertLess(self.seconds, MAX_SECONDS)


def _raw_root():
    try:
        from oneview import paths
        return Path(paths.DATA_RAW)
    except (ImportError, AttributeError):  # pragma: no cover
        return ROOT / "data" / "raw"


RAW = _raw_root()


@unittest.skipUnless((RAW / "exports").is_dir() and (RAW / "ref").is_dir(),
                     "data/raw is absent (DiDi's extract is never committed)")
class NoOverlapWithRealExtract(unittest.TestCase):
    """The sample must share no name, code or id with DiDi's real extract."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="oneview-sample-")
        cls.sample = Path(cls._tmp.name)
        sample_data.generate(cls.sample, seed=2026)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def values(self, root, rel, *cols, fold=False):
        path = root / rel
        if not path.is_file():
            return set()
        out = set()
        for r in read(root, rel):
            for c in cols:
                v = (r.get(c) or "").strip()
                if v:
                    out.add(v.casefold() if fold else v)
        return out

    def assertNoOverlap(self, label, mine, theirs):
        # report only a count: never print values from the real extract
        self.assertEqual(len(mine & theirs), 0, "%s: %d shared value(s)" % (label, len(mine & theirs)))

    def test_no_shared_names_or_codes(self):
        S, R = self.sample, RAW
        self.assertNoOverlap("canvas names", self.values(S, LOOKUP, "canvas_name", fold=True),
                             self.values(R, LOOKUP, "canvas_name", fold=True))
        self.assertNoOverlap("in-app plan/campaign names",
                             self.values(S, INAPP, "plan_name", "campaign_name", fold=True),
                             self.values(R, INAPP, "plan_name", "campaign_name", fold=True))
        self.assertNoOverlap("promo codes", self.values(S, PROMO, "promocode", fold=True),
                             self.values(R, PROMO, "promocode", fold=True))

    def test_no_shared_ids(self):
        S, R = self.sample, RAW

        def ids(root):
            return (self.values(root, LOOKUP, "canvas_id") | self.values(root, CITIES, "canvas_id")
                    | self.values(root, EMAIL, "canvas_id", "step id") | self.values(root, PUSH, "canvas_id", "step id")
                    | self.values(root, SMS, "canvas_id", "step id") | self.values(root, HOURLY, "campaign_id", "step_id")
                    | self.values(root, INAPP, "plan_id", "campaign_id", "resource_id"))

        self.assertNoOverlap("ids (canvas, step, plan, campaign, resource)", ids(S), ids(R))


class NoOverlapWithPublishedData(unittest.TestCase):
    """Runs everywhere: the sample shares no campaign id, name, plan or promo code with the
    serving data behind the published dashboard (data/processed/oneview_data.json), and
    its in-app resource ids are invented."""

    @classmethod
    def setUpClass(cls):
        import json
        cls._tmp = tempfile.TemporaryDirectory(prefix="oneview-sample-")
        cls.sample = Path(cls._tmp.name)
        sample_data.generate(cls.sample, seed=2026)
        db = json.loads((ROOT / "data" / "processed" / "oneview_data.json").read_text(encoding="utf-8"))["CAMPAIGN_DB"]
        cls.pub_ids = {str(r[0]) for r in db["c"]}
        cls.pub_names = {str(r[1]).casefold() for r in db["c"]}
        cls.pub_plans = {str(x).casefold() for r in db["i"] for x in r[:2]}
        cls.pub_codes = {str(r[0]).casefold() for r in db["p"]}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def col(self, rel, *cols, fold=False):
        return {(v.casefold() if fold else v) for r in read(self.sample, rel) for c in cols
                for v in [(r.get(c) or "").strip()] if v}

    def test_no_shared_values(self):
        checks = [
            ("canvas ids", self.col(LOOKUP, "canvas_id"), self.pub_ids),
            ("canvas names", self.col(LOOKUP, "canvas_name", fold=True), self.pub_names),
            ("in-app plan/campaign names", self.col(INAPP, "plan_name", "campaign_name", fold=True), self.pub_plans),
            ("promo codes", self.col(PROMO, "promocode", fold=True), self.pub_codes),
        ]
        for label, mine, theirs in checks:
            self.assertTrue(theirs, label)   # the published side is really loaded
            self.assertEqual(len(mine & theirs), 0, "%s: %d shared value(s)" % (label, len(mine & theirs)))

    def test_resource_ids_are_invented(self):
        ids = self.col(INAPP, "resource_id")
        self.assertTrue(ids)
        self.assertTrue(all(i.startswith("demo_res_") for i in ids), sorted(ids))

    def test_marker_file(self):
        self.assertTrue((self.sample / "SYNTHETIC.txt").is_file())


if __name__ == "__main__":
    unittest.main()
