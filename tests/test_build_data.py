"""Unit tests for oneview/build_data.py on a tiny invented fixture (tests/fixtures/build/mini).

The fixture's ids, names and codes are invented. Expected values below were worked
out by hand from the fixture rows.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import build_data  # noqa: E402

MINI = ROOT / "tests" / "fixtures" / "build" / "mini"


def build_mini(config=None, exports=None, ref=None):
    return build_data.build(exports or MINI / "exports", ref or MINI / "ref", config)


class MiniCopy:
    """A writable temporary copy of the mini fixture (for edge-case variants)."""

    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix="oneview-build-")
        self.root = Path(self.tmp) / "mini"
        shutil.copytree(MINI, self.root)
        return self.root

    def __exit__(self, *exc):
        shutil.rmtree(self.tmp, ignore_errors=True)


def header_only(path: Path) -> None:
    first = path.read_bytes().split(b"\r\n", 1)[0]
    path.write_bytes(first + b"\r\n")


class TestCampaignDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = build_mini()["CAMPAIGN_DB"]

    def test_window_and_key_order(self):
        db = self.db
        self.assertEqual(list(db), ["day0", "ndays", "cities", "res", "c", "h", "hx", "p", "i", "r", "ic"])
        self.assertEqual(db["day0"], "2026-03-02")   # earliest date across the five exports
        self.assertEqual(db["ndays"], 14)            # to 2026-03-15, which only the promo file reaches

    def test_cities_and_masks(self):
        # canvas-mapped cities A-Z, then the fixed tail from build_config.json
        self.assertEqual(self.db["cities"],
                         ["Alpha Bay", "Beta Ridge", "Gamma Point", "RoANZ", "Wellington", "Christchurch"])
        masks = {e[0]: e[4] for e in self.db["c"]}
        self.assertEqual(masks["900000000001"], 0b11)   # Alpha Bay + Beta Ridge
        self.assertEqual(masks["900000000002"], 0b100)  # Gamma Point
        self.assertEqual(masks["900000000003"], 0)      # no row in canvasid_cities

    def test_c_entry_encoding(self):
        c = {e[0]: e for e in self.db["c"]}
        # two step rows on the same day are summed; a missing day is null; a real 0 row stays 0
        self.assertEqual(c["900000000001"],
                         ["900000000001", "Fixture Alpha - Launch", "20260301", "20260331", 3,
                          [1, [150, None, 0], [50, None, 0], [3, None, 0]], 0, 0])
        # email series [d0, delivered, opens, clicks]; push [d0, arrive, show, click]; no sms -> 0
        self.assertEqual(c["900000000002"],
                         ["900000000002", "Fixture Beta - Reminder", "20260302", "20260320", 4,
                          [2, [80], [30], [1]],
                          [0, [1000] + [None] * 6 + [500], [300] + [None] * 6 + [100], [10] + [None] * 6 + [5]],
                          0])
        # sms series is [d0, arrive, contains-link, link clicks]
        self.assertEqual(c["900000000003"][5:], [0, 0, [8, [200, 0], [180, 0], [9, 0]]])
        self.assertTrue(all(len(e) == 8 for e in self.db["c"]))

    def test_c_order_and_tie_break(self):
        # total delivered desc; the 150/150 tie goes by int(id) % 4096 (2048 before 2049)
        self.assertEqual([e[0] for e in self.db["c"]],
                         ["900000000002", "900000000003", "900000004096", "900000000001", "900000000005"])

    def test_c_tie_break_without_modulus(self):
        db = build_mini({"c_tiebreak_modulus": None})["CAMPAIGN_DB"]
        self.assertEqual([e[0] for e in db["c"]][2:4], ["900000000001", "900000004096"])

    def test_hourly_h_and_hx(self):
        # keys are indexes into c, in order of first appearance in the hourly file
        self.assertEqual(list(self.db["h"]), ["3", "0"])
        # Tue 09:00 and Tue 10:00 share bucket 1*6 + 2 = 8; hour buckets are 100 + hour
        self.assertEqual(self.db["h"]["3"], [[8, 30, 3], [109, 10, 1], [110, 20, 2]])
        self.assertEqual(self.db["h"]["0"], [[36, 4, 1], [100, 4, 1]])
        self.assertEqual(self.db["hx"], [[[17, 5, 0], [122, 5, 0]]])  # campaign not in c

    def test_inapp_blocks(self):
        db = self.db
        self.assertEqual(db["res"], ["Zone B", "Zone A"])  # by impressions desc; 'null' left out
        plan_two, plan_one = db["i"]                        # ordered by total impressions desc
        self.assertEqual(plan_two, ["Fixture Plan Two", "Fixture Campaign Two",
                                    [[-1, 300, 200, 3], [0, 2000, 1500, 20]], 2, [2300], [23], 1700, 21,
                                    [[1, 2000], [5, 300]]])   # 'Christchurch City' -> Christchurch (5)
        # two plan_ids with the same (plan_name, campaign_name) are one entity
        self.assertEqual(plan_one, ["Fixture Plan One", "Fixture Campaign One",
                                    [[1, 1100, 890, 11], [0, 500, 400, 5]], 0, [1500, None, None, 100],
                                    [15, None, None, 1], 1290, 15, [[0, 1100], [4, 500]]])
        self.assertEqual([x[0] for x in db["r"]], [-1, 0, 1])
        self.assertEqual(db["r"][1], [0, 0, [500, None, 2000], [5, None, 20], [[1, 2000], [4, 500]]])
        self.assertEqual(db["ic"], [[0, 0, [1000, None, None, 100], [10, None, None, 1]], [1, 2, [2000], [20]],
                                    [4, 0, [500], [5]], [5, 2, [300], [3]]])

    def test_promo_block(self):
        # by total redemptions desc; the FIXTUREB / FIXTUREC tie keeps file order
        self.assertEqual(self.db["p"], [["FIXTUREA", 0, [10, None, 6], [5, None, 2], [[0, 10], [1, 6]]],
                                        ["FIXTUREB", 1, [4], [6], [[3, 4]]],
                                        ["FIXTUREC", 13, [4], [4], [[0, 4]]]])


class TestData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.D = build_mini()["DATA"]

    def test_range_raw_serving(self):
        D = self.D
        self.assertEqual(D["range"], "2 Mar 2026 \u2013 15 Mar 2026")
        self.assertEqual(D["raw"], {"email": 3, "push": 5, "sms": 2, "inapp": 5, "promo": 4, "total": 19})
        self.assertEqual(D["serving"], {"comms_events": 10, "placement_events": 5, "redemption_events": 4,
                                        "reporting_long": 57, "dup": 1204})

    def test_comms(self):
        e, p, s = (self.D["comms"][k] for k in ("email", "push", "sms"))
        self.assertEqual((e["delivered"], e["opened"], e["openRate"], e["clicks"], e["ctrDel"]),
                         (1650, 415, 25.15, 16, 0.97))
        self.assertEqual(e["dow"]["Mon"], 1500)
        self.assertEqual((p["delivered"], p["shown"], p["showRate"], p["clicks"], p["ctr"]), (290, 125, 43.1, 5, 4.0))
        self.assertEqual(p["au"], {"delivered": 230, "clicks": 4})   # the unmapped canvas is not AU
        self.assertEqual((s["containsLink"], s["linkClicks"], s["linkCtr"]), (180, 9, 5.0))
        self.assertEqual(s["au"], {"delivered": 0, "clicks": 0})

    def test_au_excludes_nz_mapped_canvases(self):
        D = build_mini({"nz_cities": ["Gamma Point", "Wellington", "Christchurch City"]})["DATA"]
        self.assertEqual(D["comms"]["email"]["au"], {"delivered": 150, "clicks": 1})

    def test_inapp(self):
        a = self.D["inapp"]
        self.assertEqual((a["show_pv"], a["ctr"], a["noResPv"], a["noResPct"]), (3900, 1.0, 300, 7.7))
        self.assertEqual((a["au"], a["nz"]), ({"show_pv": 3100}, {"show_pv": 800}))
        self.assertEqual(a["byResource"], [["Zone B", 2500, 1900, 25, 1.0], ["Zone A", 1100, 890, 11, 1.0]])
        self.assertEqual(a["byCity"], [["Beta Ridge", 2000], ["Alpha Bay", 1100], ["Wellington", 500],
                                       ["Christchurch", 300]])

    def test_inapp_by_city_keeps_top_au_plus_nz(self):
        D = build_mini({"inapp_by_city_top_au": 1})["DATA"]
        self.assertEqual([c for c, _ in D["inapp"]["byCity"]], ["Beta Ridge", "Wellington", "Christchurch"])

    def test_promo(self):
        p = self.D["promo"]
        self.assertEqual((p["redemptions"], p["usage"], p["usageRate"], p["distinctCodes"]), (24, 17, 70.8, 3))
        self.assertEqual(p["byCity"], [["Alpha Bay", 14], ["Beta Ridge", 6], ["Other AU markets", 4]])
        self.assertEqual(p["topCodes"], [["FIXTUREA", 16, 7, 43.8], ["FIXTUREB", 4, 6, 150.0],
                                         ["FIXTUREC", 4, 4, 100.0]])
        self.assertEqual(p["anomalies"], [["FIXTUREB", 4, 6, 150.0]])   # usage > redemptions

    def test_push_leader(self):
        # the second canvas named 'Fixture Alpha - Launch' is skipped; flag 'star' at ctr >= 3.5
        self.assertEqual(self.D["pushLeader"], [["Fixture Alpha - Launch", 50, 6.0, "star"],
                                                ["Fixture Beta - Reminder", 30, 3.33, "under"]])
        D = build_mini({"push_aliases": {"Fixture Beta - Reminder": "Beta reminder"}})["DATA"]
        self.assertEqual(D["pushLeader"][1][0], "Beta reminder")

    def test_hour_heat(self):
        heat = dict(self.D["hourHeat"])
        self.assertEqual(list(heat), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
        self.assertEqual(heat["Tue"], [0.0, 0.0, 10.0, 0.0, 0.0, 0.0])   # 3 clicks / 30 shown, 08-11
        self.assertEqual(heat["Sun"][0], 25.0)

    def test_trends(self):
        T = self.D["trends"]
        self.assertEqual(T["wLabels"], ["19 Jan", "26 Jan", "2 Feb", "9 Feb", "16 Feb", "23 Feb", "2 Mar", "9 Mar"])
        self.assertEqual(T["mLabels"], ["Mar '26"])
        self.assertEqual(T["email"]["w"]["bar"][-2:], [1150, 500])
        self.assertEqual(T["email"]["w"]["rate"][-2:], [27.39, 20.0])   # open rate
        # weekly sms bar on delivered, monthly on contains-link (as published)
        self.assertEqual((T["sms"]["w"]["bar"][-1], T["sms"]["m"]["bar"]), (200, [180]))
        D = build_mini({"sms_week_bar_basis": "link"})["DATA"]
        self.assertEqual(D["trends"]["sms"]["w"]["bar"][-1], 180)
        self.assertEqual((len(T["dLabels"]), T["dLabels"][0], T["dDates"][-1]), (14, "2 Mar", "2026-03-15"))

    def test_daily_full_nulls(self):
        F = self.D["dailyFull"]
        self.assertEqual(F["conversions"], [10, 4, 6] + [0] * 10 + [4])
        self.assertEqual(F["push"]["vol"][:5], [None, 50, 30, 0, 45])
        self.assertEqual(F["push"]["ctr"][:5], [None, 6.0, 3.3333, 0.0, 2.2222])   # real 0 row -> 0.0
        self.assertEqual(F["sms"]["vol"][8:10], [180, 0])
        self.assertEqual(F["sms"]["ctr"][8:10], [5.0, None])   # sms: no contains-link -> null
        self.assertEqual(sum(v or 0 for v in F["email"]["vol"]), self.D["comms"]["email"]["delivered"])

    def test_exact_duplicate_count_when_no_demo_constant(self):
        with MiniCopy() as root:
            p = root / "exports" / "promocode_redemptions_export.csv"
            p.write_bytes(p.read_bytes() + p.read_bytes().split(b"\r\n")[1] + b"\r\n")
            D = build_mini({"serving_dup_demo_constant": None}, root / "exports", root / "ref")["DATA"]
        self.assertEqual(D["serving"]["dup"], 1)


class TestEdgeCases(unittest.TestCase):
    def test_empty_channel_and_missing_hourly(self):
        with MiniCopy() as root:
            header_only(root / "exports" / "pope_sms_export.csv")
            (root / "exports" / "pope_push_hourly_export.csv").unlink()
            obj = build_mini(None, root / "exports", root / "ref")
        db, D = obj["CAMPAIGN_DB"], obj["DATA"]
        self.assertNotIn("900000000003", [e[0] for e in db["c"]])
        self.assertTrue(all(e[7] == 0 for e in db["c"]))
        self.assertEqual((db["h"], db["hx"]), ({}, []))
        self.assertTrue(all(v == 0.0 for _, row in D["hourHeat"] for v in row))
        self.assertEqual(D["comms"]["sms"]["delivered"], 0)
        self.assertEqual(D["comms"]["sms"]["linkCtr"], 0.0)
        self.assertTrue(all(v is None for v in D["dailyFull"]["sms"]["vol"]))
        self.assertEqual(sum(D["trends"]["sms"]["m"]["bar"]), 0)

    def test_no_city_reference(self):
        with MiniCopy() as root:
            (root / "ref" / "canvasid_cities.csv").unlink()
            db = build_mini(None, root / "exports", root / "ref")["CAMPAIGN_DB"]
        # tail first, then in-app/promo cities that are not listed yet, A-Z
        self.assertEqual(db["cities"], ["RoANZ", "Wellington", "Christchurch", "Alpha Bay", "Beta Ridge"])
        self.assertTrue(all(e[4] == 0 for e in db["c"]))

    def test_no_dated_rows_raises(self):
        with MiniCopy() as root:
            for f in (root / "exports").glob("*.csv"):
                header_only(f)
            with self.assertRaises(ValueError):
                build_mini(None, root / "exports", root / "ref")


class TestWrite(unittest.TestCase):
    def test_write_is_stable_and_round_trips(self):
        obj = build_mini()
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
            build_data.write(obj, a)
            build_data.write(build_mini(), b)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            text = a.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("}\n"))
            self.assertEqual(build_data.load(a), obj)
            self.assertEqual(json.loads(text), obj)
            # one record per line for the per-entity lists
            self.assertIn('\n    "c": [\n      ["900000000002",', text)

    def test_config_notes_are_ignored(self):
        cfg = build_data.load_config()
        self.assertFalse(any(k.startswith("_") for k in cfg))
        self.assertEqual(cfg["serving_dup_demo_constant"], 1204)


if __name__ == "__main__":
    unittest.main()
