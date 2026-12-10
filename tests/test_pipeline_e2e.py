"""End-to-end: the RPA bot drives the mock POPE console in a real (headless) browser.

Skipped when Playwright or its Chromium build is not installed:
    pip install -r requirements.txt && python3 -m playwright install chromium
"""
import contextlib
import io
import json
import shutil
import socket
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import cli, paths  # noqa: E402
from oneview.pipeline import mock_pope, rpa_bot  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "pipeline"

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depends on the machine
    sync_playwright = None


def _chromium_problem():
    if sync_playwright is None:
        return "playwright is not installed"
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
    except Exception as e:  # noqa: BLE001 - any launch failure means "skip"
        return f"chromium cannot start: {str(e).splitlines()[0] if str(e) else type(e).__name__}"
    return None


PROBLEM = _chromium_problem()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipIf(PROBLEM, PROBLEM or "")
class BotEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oneview-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        shutil.copytree(FIXTURES, self.data)
        self.intake = self.tmp / "intake"
        self.logs = self.tmp / "logs"

    def run_bot(self, run_id, port=0, **kw):
        srv, base = mock_pope.start_in_thread(self.data, port)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                return rpa_bot.run(base, self.intake, run_id, log_dir=self.logs, **kw), srv.server_address[1]
        finally:
            srv.shutdown()
            srv.server_close()

    def test_downloads_all_six_back_to_back(self):
        run_dir, port = self.run_bot("2026-08-13")
        self.assertEqual(run_dir, self.intake / "2026-08-13")
        for fname in paths.EXPORT_FILES.values():
            self.assertEqual((run_dir / fname).read_bytes(), (self.data / "exports" / fname).read_bytes(), fname)
        log = (self.logs / "rpa_2026-08-13.log").read_text(encoding="utf-8")
        self.assertIn("6 source(s) collected", log)
        # second run at once on the same port (no "address already in use")
        run_dir2, _ = self.run_bot("2026-08-14", port=port)
        self.assertEqual(len(list(run_dir2.glob("*.csv"))), 6)

    def test_one_missing_export_does_not_stop_the_others(self):
        (self.data / "exports" / "pope_sms_export.csv").unlink()
        t0 = time.monotonic()
        with self.assertRaises(rpa_bot.ExportError) as cm:
            self.run_bot("r-missing", timeout_ms=10000)
        self.assertLess(time.monotonic() - t0, 30)          # fails fast on the 404, no long timeout
        self.assertEqual(len(cm.exception.failed), 1)
        self.assertIn("POPE - SMS", cm.exception.failed[0])
        got = sorted(p.name for p in (self.intake / "r-missing").glob("*.csv"))
        self.assertEqual(len(got), 5)
        self.assertIn("promocode_redemptions_export.csv", got)   # sources after the failure still ran

    def test_missing_hourly_is_optional(self):
        (self.data / "exports" / "pope_push_hourly_export.csv").unlink()
        run_dir, _ = self.run_bot("r-hourly")
        self.assertEqual(len(list(run_dir.glob("*.csv"))), 5)

    def test_cli_pipeline_with_the_bot(self):
        """mock POPE -> bot -> transform -> (stand-in) build steps via the CLI."""
        sample = self.tmp / "sample"
        shutil.copytree(FIXTURES, sample)
        calls = []
        bd = types.ModuleType("oneview.build_data")
        bd.build = lambda e, r, c=None: calls.append(("build_data", Path(e))) or {"ok": 1}
        bd.write = lambda obj, p: (Path(p).parent.mkdir(parents=True, exist_ok=True),
                                   Path(p).write_text(json.dumps(obj), encoding="utf-8"))
        dash = types.ModuleType("oneview.build_dashboard")

        def build(data_json, template, out, banner=None):
            calls.append(("build_dashboard", banner))
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text("ok", encoding="utf-8")
            return Path(out)

        dash.build = build
        patches = [mock.patch.object(paths, k, v) for k, v in {
            "INTAKE": self.intake, "LOGS": self.logs, "TRANSFORM_OUT": self.tmp / "transform",
            "PIPELINE_DATA_JSON": self.tmp / "oneview_data.json", "DATA_SAMPLE": sample,
            "DIST_DASHBOARD": self.tmp / "dist" / "dash.html",
            "DEMO_DASHBOARD": self.tmp / "dist" / "demo.html"}.items()]
        patches.append(mock.patch.dict(sys.modules, {"oneview.build_data": bd, "oneview.build_dashboard": dash}))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["pipeline", "--run-id", "e2e", "--port", str(free_port())])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(len(list((self.intake / "e2e").glob("*.csv"))), 6)
        self.assertTrue((self.tmp / "transform" / "reporting_long.csv").is_file())
        self.assertEqual(calls, [("build_data", self.intake / "e2e"), ("build_dashboard", cli.SAMPLE_BANNER)])


if __name__ == "__main__":
    unittest.main()
