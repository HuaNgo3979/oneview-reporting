"""Tests for the mock POPE export console (stdlib only, no browser)."""
import http.client
import json
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import paths  # noqa: E402
from oneview.pipeline import mock_pope  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "pipeline"


class MockPopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oneview-pope-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        shutil.copytree(FIXTURES, self.data)
        self.srv, self.base = mock_pope.start_in_thread(self.data, 0)
        self.addCleanup(self.stop)
        self.port = self.srv.server_address[1]

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def login(self, user="analyst", password="didi2026"):
        body = urllib.parse.urlencode({"username": user, "password": password})
        return self.request("POST", "/login", body,
                            {"Content-Type": "application/x-www-form-urlencoded"})

    def cookie(self):
        status, headers, _ = self.login()
        self.assertEqual(status, 303)
        return headers["Set-Cookie"].split(";")[0]

    def test_healthz(self):
        status, headers, body = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(body), {"status": "ok", "exports_available": 6, "exports_expected": 6})

    def test_login_flow(self):
        status, _, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'id="username"', body)
        self.assertEqual(self.request("GET", "/portal")[0], 401)
        self.assertEqual(self.login(password="wrong")[0], 401)
        status, headers, _ = self.login()
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/portal")
        status, _, body = self.request("GET", "/portal", headers={"Cookie": self.cookie()})
        self.assertEqual(status, 200)
        for key in paths.EXPORT_FILES:
            self.assertIn(f'id="export-{key}"'.encode(), body)

    def test_serves_all_six_exports_byte_for_byte(self):
        c = self.cookie()
        for key, fname in paths.EXPORT_FILES.items():
            status, headers, body = self.request("GET", f"/export/{key}?", headers={"Cookie": c})
            self.assertEqual(status, 200, key)
            self.assertEqual(headers["Content-Disposition"], f'attachment; filename="{fname}"')
            self.assertEqual(body, (self.data / "exports" / fname).read_bytes(), key)

    def test_errors(self):
        self.assertEqual(self.request("GET", "/export/email")[0], 403)           # not signed in
        c = self.cookie()
        self.assertEqual(self.request("GET", "/export/unknown", headers={"Cookie": c})[0], 404)
        self.assertEqual(self.request("GET", "/nothing-here")[0], 404)
        self.assertEqual(self.request("POST", "/export/email")[0], 404)
        (self.data / "exports" / "pope_sms_export.csv").unlink()
        status, _, body = self.request("GET", "/export/sms", headers={"Cookie": c})
        self.assertEqual((status, body), (404, b"missing pope_sms_export.csv"))
        self.assertEqual(json.loads(self.request("GET", "/healthz")[2])["exports_available"], 5)

    def test_port_can_be_reused_at_once(self):
        c = self.cookie()
        for _ in range(3):
            self.request("GET", "/export/email", headers={"Cookie": c})
        self.stop()
        srv = mock_pope.make_server(self.data, self.port)     # same port, right after use
        srv.server_close()
        self.srv, _ = mock_pope.start_in_thread(self.data, 0)  # so cleanup has a live server

    def test_busy_port_is_an_error(self):
        with self.assertRaises(OSError):
            mock_pope.make_server(self.data, self.port)

    def test_port_held_on_all_interfaces_is_busy(self):
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other:
            other.bind(("0.0.0.0", 0))
            other.listen(1)
            with self.assertRaises(OSError):
                mock_pope.make_server(self.data, other.getsockname()[1])

    def test_plain_folder_of_csvs(self):
        self.assertEqual(mock_pope.exports_dir_for(self.data), self.data / "exports")
        self.assertEqual(mock_pope.exports_dir_for(self.data / "exports"), self.data / "exports")


if __name__ == "__main__":
    unittest.main()
