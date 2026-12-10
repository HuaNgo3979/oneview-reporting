"""Tests for the live demo console: routing, Host/Origin checks, streaming, process cleanup."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview.pipeline import demo_console  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "pipeline"
RUN_ID = "2026-08-13"


class ConsoleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oneview-console-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        shutil.copytree(FIXTURES, self.data)
        self.intake = self.tmp / "intake"
        self.out = self.tmp / "transform"
        self.srv = demo_console.make_server(self.data, 0, pope_url="http://127.0.0.1:9", run_id=RUN_ID,
                                            intake_root=self.intake, transform_out=self.out)
        self.port = self.srv.server_address[1]
        import threading
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def request(self, method, path, headers=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.putrequest(method, path, skip_host=True)
            conn.putheader("Host", host or f"127.0.0.1:{self.port}")
            for k, v in (headers or {}).items():
                conn.putheader(k, v)
            conn.endheaders()
            resp = conn.getresponse()
            return resp.status, resp.read().decode("utf-8")
        finally:
            conn.close()

    def fill_intake(self):
        shutil.copytree(self.data / "exports", self.intake / RUN_ID)

    def test_page_and_files(self):
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Run transform", body)
        status, body = self.request("GET", "/api/files", host=f"localhost:{self.port}")
        self.assertEqual(status, 200)
        d = json.loads(body)
        self.assertEqual((d["run_id"], d["raw"], d["out"]), (RUN_ID, [], []))
        self.fill_intake()
        d = json.loads(self.request("GET", "/api/files")[1])
        self.assertEqual(len(d["raw"]), 6)

    def test_rejects_foreign_host_origin_and_paths(self):
        self.fill_intake()
        self.assertEqual(self.request("POST", "/api/testrun", {"Origin": "http://evil.example"})[0], 404)
        self.assertEqual(self.request("POST", "/api/testrun", host="attacker.example")[0], 404)
        self.assertEqual(self.request("GET", "/api/files", host=f"attacker.example:{self.port}")[0], 404)
        self.assertEqual(self.request("POST", "/not/an/api/testrun")[0], 404)
        self.assertEqual(self.request("POST", "/api/rm")[0], 404)
        self.assertEqual(self.request("GET", "/etc/passwd")[0], 404)
        self.assertFalse(self.out.exists())

    def test_testrun_then_transform(self):
        self.fill_intake()
        origin = {"Origin": f"http://127.0.0.1:{self.port}"}
        status, body = self.request("POST", "/api/testrun", origin)
        self.assertEqual(status, 200)
        self.assertIn("VALIDATED", body)
        self.assertIn("[process exit 0]", body)
        self.assertFalse(self.out.exists())                    # test run writes nothing
        status, body = self.request("POST", "/api/transform", origin)
        self.assertIn("[process exit 0]", body)
        self.assertTrue((self.out / "reporting_long.csv").is_file())
        d = json.loads(self.request("GET", "/api/files")[1])
        self.assertIn("reporting_long.csv", [f["name"] for f in d["out"]])

    def test_testrun_before_any_collection(self):
        status, body = self.request("POST", "/api/testrun")
        self.assertEqual(status, 200)
        self.assertIn("exports folder not found", body)
        self.assertIn("[process exit 2]", body)


@unittest.skipUnless(os.name == "posix", "process groups are POSIX-only")
class KillTreeTest(unittest.TestCase):
    def test_kill_tree_stops_grandchildren(self):
        code = ("import subprocess, sys, time\n"
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "print(p.pid, flush=True)\n"
                "time.sleep(60)\n")
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True,
                                start_new_session=True)
        grandchild = int(proc.stdout.readline())
        demo_console._kill_tree(proc)
        proc.stdout.close()
        self.assertIsNotNone(proc.poll())
        deadline = time.monotonic() + 5
        alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild, 0)
            except ProcessLookupError:
                alive = False
                break
            time.sleep(0.1)
        self.assertFalse(alive, "grandchild survived")


if __name__ == "__main__":
    unittest.main()
