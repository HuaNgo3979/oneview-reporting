"""Tests for the command line (argument parsing and pipeline orchestration).

The builders and the sample generator are replaced by small stand-ins here, so
these tests check only the wiring in oneview/cli.py (no browser, no real data).
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import cli, paths  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "pipeline"


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class ParserTest(unittest.TestCase):
    def parse(self, *argv):
        return cli.build_parser().parse_args(list(argv))

    def test_defaults(self):
        a = self.parse("sample")
        self.assertEqual((Path(a.out), a.seed), (paths.DATA_SAMPLE, 2026))
        a = self.parse("import-xlsx", "some/dir")
        self.assertEqual((a.xlsx_dir, Path(a.out)), ("some/dir", paths.DATA_RAW))
        a = self.parse("build-data")
        self.assertEqual((a.data, a.exports, a.ref, Path(a.out), a.force), (None, None, None, paths.PROCESSED, False))
        a = self.parse("build-dashboard")
        self.assertEqual((Path(a.data_json), Path(a.out), a.banner),
                         (paths.PROCESSED, paths.DIST / "OneView_Dashboard_Prototype.html", None))
        a = self.parse("pipeline")
        self.assertEqual((Path(a.data), a.run_id, a.headed, a.port, a.no_browser, a.banner),
                         (paths.DATA_SAMPLE, None, False, 8765, False, None))
        a = self.parse("console")
        self.assertEqual((Path(a.data), a.port, a.pope_port, a.run_id), (paths.DATA_SAMPLE, 8000, 8765, None))
        a = self.parse("demo")
        self.assertEqual((a.seed, a.run_id, a.headed, a.port, a.no_browser), (2026, None, False, 8765, False))
        self.assertFalse(hasattr(a, "data"))
        self.assertIs(self.parse("verify").func, cli.cmd_verify)

    def test_options(self):
        a = self.parse("pipeline", "--data", "x", "--run-id", "2026-08-13", "--headed", "--port", "9999",
                       "--no-browser", "--banner", "hello")
        self.assertEqual((a.data, a.run_id, a.headed, a.port, a.no_browser, a.banner),
                         ("x", "2026-08-13", True, 9999, True, "hello"))
        a = self.parse("build-data", "--exports", "e", "--ref", "r", "--out", "o.json")
        self.assertEqual((a.exports, a.ref, a.out), ("e", "r", "o.json"))

    def test_bad_usage_exits(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in ([], ["nope"], ["import-xlsx"], ["pipeline", "--port", "x"]):
                with self.assertRaises(SystemExit) as cm:
                    self.parse(*argv)
                self.assertEqual(cm.exception.code, 2, argv)

    def test_sample_banner_matches_the_builder(self):
        from oneview import build_dashboard
        self.assertEqual(cli.SAMPLE_BANNER, build_dashboard.SAMPLE_BANNER)

    def test_every_help_works_without_optional_modules(self):
        for cmd in ("sample", "import-xlsx", "build-data", "build-dashboard", "pipeline",
                    "console", "verify", "demo"):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
                self.parse(cmd, "--help")
            self.assertEqual(cm.exception.code, 0)


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oneview-cli-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # point every output folder at the temp dir
        self.sample = self.tmp / "data" / "sample"
        patches = {
            "OUT": self.tmp / "out", "DIST": self.tmp / "dist", "INTAKE": self.tmp / "out" / "intake",
            "LOGS": self.tmp / "out" / "logs", "TRANSFORM_OUT": self.tmp / "out" / "transform",
            "PIPELINE_DATA_JSON": self.tmp / "out" / "oneview_data.json",
            "DIST_DASHBOARD": self.tmp / "dist" / "OneView_Dashboard_Prototype.html",
            "DEMO_DASHBOARD": self.tmp / "dist" / "OneView_Dashboard_Demo.html",
            "DATA_SAMPLE": self.sample, "DATA_RAW": self.tmp / "data" / "raw",
            "PROCESSED": self.tmp / "data" / "processed" / "oneview_data.json",
            "TEMPLATE": self.tmp / "template.html",
            "SITE_DASHBOARD": self.tmp / "site" / "OneView_Dashboard_Prototype.html",
        }
        for name, value in patches.items():
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.calls = []
        self.fake_modules = {
            "oneview.build_data": self.fake_build_data(),
            "oneview.build_dashboard": self.fake_build_dashboard(),
            "oneview.sample_data": self.fake_sample_data(),
        }
        p = mock.patch.dict(sys.modules, self.fake_modules)
        p.start()
        self.addCleanup(p.stop)

    # ----- stand-ins for the modules other parts of the repo provide -----
    def fake_build_data(self):
        m = types.ModuleType("oneview.build_data")

        def build(exports_dir, ref_dir, config=None):
            self.calls.append(("build_data", Path(exports_dir), Path(ref_dir)))
            return {"files": sorted(p.name for p in Path(exports_dir).glob("*.csv"))}

        def write(obj, path):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(json.dumps(obj, sort_keys=True) + "\n", encoding="utf-8")

        m.build, m.write = build, write
        return m

    def fake_build_dashboard(self):
        m = types.ModuleType("oneview.build_dashboard")

        def build(data_json, template, out, banner=None):
            self.calls.append(("build_dashboard", Path(data_json), Path(out), banner))
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(f"<html>{banner or ''}{Path(data_json).read_text(encoding='utf-8')}</html>",
                                 encoding="utf-8")
            return Path(out)

        m.build = build
        return m

    def fake_sample_data(self):
        m = types.ModuleType("oneview.sample_data")

        def generate(out_dir, seed=2026):
            self.calls.append(("sample", Path(out_dir), seed))
            shutil.copytree(FIXTURES, out_dir, dirs_exist_ok=True)
            return {"files": 8, "seed": seed}

        m.generate = generate
        return m

    # ----- tests -----
    def test_pipeline_without_browser(self):
        shutil.copytree(FIXTURES, self.sample)
        code, out, err = run_cli(["pipeline", "--no-browser", "--run-id", "2026-08-13"])
        self.assertEqual(code, 0, err)
        run_dir = self.tmp / "out" / "intake" / "2026-08-13"
        for fname in paths.EXPORT_FILES.values():
            self.assertEqual((run_dir / fname).read_bytes(), (FIXTURES / "exports" / fname).read_bytes())
        self.assertTrue((self.tmp / "out" / "transform" / "reporting_long.csv").is_file())
        self.assertIn(("build_data", run_dir, self.sample / "ref"), self.calls)
        dash = [c for c in self.calls if c[0] == "build_dashboard"][0]
        self.assertEqual(dash[1:], (self.tmp / "out" / "oneview_data.json",
                                    self.tmp / "dist" / "OneView_Dashboard_Demo.html", cli.SAMPLE_BANNER))
        self.assertIn(">> done.", out)

    def test_pipeline_banner_only_for_sample(self):
        other = self.tmp / "other"
        shutil.copytree(FIXTURES, other)
        code, _, err = run_cli(["pipeline", "--no-browser", "--data", str(other), "--run-id", "r1"])
        self.assertEqual(code, 0, err)
        self.assertIsNone([c for c in self.calls if c[0] == "build_dashboard"][0][3])

    def test_pipeline_banner_for_marked_synthetic_folder(self):
        other = self.tmp / "seed7"
        shutil.copytree(FIXTURES, other)
        (other / cli.SAMPLE_MARKER).write_text("synthetic\n", encoding="utf-8")
        code, _, err = run_cli(["pipeline", "--no-browser", "--data", str(other), "--run-id", "r1"])
        self.assertEqual(code, 0, err)
        self.assertEqual([c for c in self.calls if c[0] == "build_dashboard"][0][3], cli.SAMPLE_BANNER)

    def test_rerun_drops_stale_exports(self):
        shutil.copytree(FIXTURES, self.sample)
        code, _, err = run_cli(["pipeline", "--no-browser", "--run-id", "same"])
        self.assertEqual(code, 0, err)
        hourly = paths.EXPORT_FILES["push_hourly"]
        run_dir = self.tmp / "out" / "intake" / "same"
        self.assertTrue((run_dir / hourly).is_file())
        (self.sample / "exports" / hourly).unlink()
        code, _, err = run_cli(["pipeline", "--no-browser", "--run-id", "same"])
        self.assertEqual(code, 0, err)
        self.assertFalse((run_dir / hourly).exists())

    def test_build_data_needs_both_ref_files(self):
        shutil.copytree(FIXTURES, self.sample)
        (self.sample / "ref" / "canvas_lookup.csv").unlink()
        code, _, err = run_cli(["build-data", "--data", str(self.sample), "--out", str(self.tmp / "x.json")])
        self.assertEqual(code, 2)
        self.assertIn("missing ref file(s)", err)

    def test_build_data_read_error_is_a_clean_message(self):
        shutil.copytree(FIXTURES, self.sample)

        def broken(exports_dir, ref_dir, config=None):
            raise ValueError("no dated rows in any export")

        self.fake_modules["oneview.build_data"].build = broken
        code, _, err = run_cli(["build-data", "--data", str(self.sample), "--out", str(self.tmp / "x.json")])
        self.assertEqual(code, 1)
        self.assertIn("build-data could not read the exports", err)
        self.assertNotIn("Traceback", err)

    def test_build_dashboard_sample_banner_flag(self):
        data = self.tmp / "d.json"
        data.write_text("{}", encoding="utf-8")
        self.tmp.joinpath("template.html").write_text("x", encoding="utf-8")
        code, _, err = run_cli(["build-dashboard", "--data-json", str(data), "--out", str(self.tmp / "s.html"),
                                "--sample-banner"])
        self.assertEqual(code, 0, err)
        self.assertEqual([c for c in self.calls if c[0] == "build_dashboard"][0][3], cli.SAMPLE_BANNER)
        code, _, err = run_cli(["build-dashboard", "--data-json", str(data), "--sample-banner", "--banner", "x"])
        self.assertEqual(code, 2)

    def test_pipeline_stops_on_transform_issues(self):
        shutil.copytree(FIXTURES, self.sample)
        p = self.sample / "exports" / "pope_sms_export.csv"
        p.write_bytes(p.read_bytes().replace(b"sms_arriver_cnt", b"sms_arrived", 1))
        code, _, err = run_cli(["pipeline", "--no-browser", "--run-id", "r2"])
        self.assertEqual(code, 1)
        self.assertIn("transform recorded issues", err)
        self.assertFalse([c for c in self.calls if c[0] == "build_data"])

    def test_pipeline_without_data_or_with_bad_run_id(self):
        code, _, err = run_cli(["pipeline", "--no-browser", "--run-id", "x"])
        self.assertEqual(code, 2)
        self.assertIn("python3 oneview.py sample", err)
        code, _, err = run_cli(["pipeline", "--no-browser", "--run-id", "../escape"])
        self.assertEqual(code, 2)
        self.assertIn("invalid run id", err)

    def test_demo(self):
        code, out, err = run_cli(["demo", "--no-browser", "--run-id", "demo1", "--seed", "7"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[0], ("sample", self.sample, 7))
        self.assertTrue((self.tmp / "dist" / "OneView_Dashboard_Demo.html").is_file())

    def test_sample(self):
        code, out, _ = run_cli(["sample", "--out", str(self.tmp / "s"), "--seed", "3"])
        self.assertEqual(code, 0)
        self.assertEqual(self.calls, [("sample", self.tmp / "s", 3)])
        self.assertIn("seed: 3", out)

    def test_build_data_guards_the_committed_json(self):
        code, _, err = run_cli(["build-data", "--exports", str(FIXTURES / "exports"), "--ref", str(FIXTURES / "ref")])
        self.assertEqual(code, 2)
        self.assertIn("refusing to overwrite", err)
        code, _, err = run_cli(["build-data", "--data", "x", "--exports", "y", "--ref", "z"])
        self.assertEqual(code, 2)
        code, _, err = run_cli(["build-data", "--exports", "y"])
        self.assertEqual(code, 2)
        out = self.tmp / "b.json"
        code, stdout, err = run_cli(["build-data", "--exports", str(FIXTURES / "exports"),
                                     "--ref", str(FIXTURES / "ref"), "--out", str(out)])
        self.assertEqual(code, 0, err)
        self.assertTrue(out.is_file())
        self.assertIn("sha256", stdout)

    def test_build_data_from_raw_by_default(self):
        code, _, err = run_cli(["build-data"])
        self.assertEqual(code, 2)
        self.assertIn("import-xlsx", err)
        shutil.copytree(FIXTURES, self.tmp / "data" / "raw")
        code, _, err = run_cli(["build-data"])
        self.assertEqual(code, 0, err)
        self.assertTrue((self.tmp / "data" / "processed" / "oneview_data.json").is_file())

    def test_build_dashboard(self):
        code, _, err = run_cli(["build-dashboard", "--data-json", str(self.tmp / "missing.json")])
        self.assertEqual(code, 2)
        data = self.tmp / "d.json"
        data.write_text("{}", encoding="utf-8")
        paths.TEMPLATE.write_text("t", encoding="utf-8")
        code, _, err = run_cli(["build-dashboard", "--data-json", str(data), "--out", str(self.tmp / "o.html"),
                                "--banner", "B"])
        self.assertEqual(code, 0, err)
        self.assertEqual((self.tmp / "o.html").read_text(encoding="utf-8"), "<html>B{}</html>")
        self.assertNotIn("warning", err)

    def test_build_dashboard_warns_when_data_is_too_small(self):
        paths.TEMPLATE.write_text("t", encoding="utf-8")
        row = ["Canvas", 1000, 1.0, "under"]
        for n, warned in ((cli.MIN_PUSH_LEADER - 1, True), (cli.MIN_PUSH_LEADER, False)):
            data = self.tmp / f"d{n}.json"
            data.write_text(json.dumps({"DATA": {"pushLeader": [row] * n}}), encoding="utf-8")
            code, _, err = run_cli(["build-dashboard", "--data-json", str(data), "--out", str(self.tmp / "o.html")])
            self.assertEqual(code, 0, err)
            self.assertEqual("warning:" in err, warned, err)

    def test_verify(self):
        paths.PROCESSED.parent.mkdir(parents=True)
        paths.PROCESSED.write_text("{}", encoding="utf-8")
        paths.TEMPLATE.write_text("t", encoding="utf-8")
        paths.SITE_DASHBOARD.parent.mkdir(parents=True)
        paths.SITE_DASHBOARD.write_text("<html>{}</html>", encoding="utf-8")
        code, out, _ = run_cli(["verify"])
        self.assertEqual(code, 0, out)
        self.assertIn("MATCH", out)
        self.assertIn("SKIP", out)                                   # no data/raw here
        paths.SITE_DASHBOARD.write_text("<html>changed</html>", encoding="utf-8")
        code, out, _ = run_cli(["verify"])
        self.assertEqual(code, 1)
        self.assertIn("DIFFER", out)

    def test_missing_module_is_reported(self):
        with mock.patch.dict(sys.modules, {"oneview.sample_data": None}):
            code, _, err = run_cli(["sample", "--out", str(self.tmp / "s")])
        self.assertEqual(code, 2)
        self.assertIn("oneview.sample_data", err)


if __name__ == "__main__":
    unittest.main()
