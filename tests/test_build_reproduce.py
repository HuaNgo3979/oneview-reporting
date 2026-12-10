"""Reproduction tests.

- Always: building the dashboard from data/processed/oneview_data.json and
  dashboard/template.html gives site/OneView_Dashboard_Prototype.html byte for byte.
- Only when data/raw exists (DiDi's extract, never committed): rebuilding
  oneview_data.json from data/raw gives the committed file byte for byte.
"""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import build_dashboard, build_data  # noqa: E402

PROCESSED = ROOT / "data" / "processed" / "oneview_data.json"
TEMPLATE = ROOT / "dashboard" / "template.html"
SITE = ROOT / "site" / "OneView_Dashboard_Prototype.html"
RAW = ROOT / "data" / "raw"
SITE_SHA256 = "3923952c4e718896c19b0adfba7cebd4aa8dc001381b9b31c520bf9c81e7ff1b"


class TestSiteDashboard(unittest.TestCase):
    def test_site_rebuilds_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_dashboard.build(PROCESSED, TEMPLATE, Path(tmp) / "dash.html")
            built = out.read_bytes()
        self.assertEqual(hashlib.sha256(built).hexdigest(), hashlib.sha256(SITE.read_bytes()).hexdigest())
        self.assertEqual(built, SITE.read_bytes())

    def test_site_is_the_published_version(self):
        self.assertEqual(hashlib.sha256(SITE.read_bytes()).hexdigest(), SITE_SHA256)

    def test_banner_only_adds_one_line(self):
        page = build_dashboard.render(build_data.load(PROCESSED), TEMPLATE.read_text(encoding="utf-8"), "Note")
        site = SITE.read_text(encoding="utf-8").split("\n")
        lines = page.split("\n")
        i = site.index("<body>") + 1
        self.assertTrue(lines[i].startswith('<div id="ov-sample-banner"'))
        self.assertEqual(lines[:i] + lines[i + 1:], site)

    def test_processed_matches_embedded_blocks(self):
        embedded = build_dashboard.read_embedded(SITE.read_text(encoding="utf-8"))
        self.assertEqual(embedded, build_data.load(PROCESSED))


@unittest.skipUnless((RAW / "exports").is_dir() and (RAW / "ref").is_dir(),
                     "data/raw is absent (DiDi's extract is never committed); run import-xlsx first")
class TestRawRebuild(unittest.TestCase):
    def test_processed_json_rebuilds_from_raw(self):
        obj = build_data.build(RAW / "exports", RAW / "ref")
        self.assertEqual(build_data.dumps(obj).encode("utf-8"), PROCESSED.read_bytes())

    def test_dashboard_rebuilds_from_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_json = Path(tmp) / "oneview_data.json"
            build_data.write(build_data.build(RAW / "exports", RAW / "ref"), data_json)
            out = build_dashboard.build(data_json, TEMPLATE, Path(tmp) / "dash.html")
            self.assertEqual(out.read_bytes(), SITE.read_bytes())


if __name__ == "__main__":
    unittest.main()
