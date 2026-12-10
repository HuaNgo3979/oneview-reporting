"""Mock POPE: a stand-in for an internal campaign tool that has no public API.

It mimics the only thing such a tool lets an analyst do: sign in through a web
page and click an Export button that downloads a CSV. The RPA bot drives this
page exactly as it would drive the real console.

The CSVs it serves come from ``<data>/exports/`` (by default the synthetic
sample in ``data/sample``). The login ``analyst`` / ``didi2026`` is a mock
credential for the demo only.

Run:   python3 -m oneview.pipeline.mock_pope [--data data/sample] [--port 8765]
Check: http://127.0.0.1:8765/healthz
"""
from __future__ import annotations

import argparse
import html
import http.client
import http.server
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from .. import paths
from . import DEFAULT_POPE_PORT, ensure_port_free, safe_stdout

CREDS = {os.environ.get("POPE_USER", "analyst"): os.environ.get("POPE_PASS", "didi2026")}

# Export button id -> (file name, label shown on the page)
EXPORTS = {
    "email": (paths.EXPORT_FILES["email"], "POPE - Email"),
    "push": (paths.EXPORT_FILES["push"], "POPE - Push"),
    "sms": (paths.EXPORT_FILES["sms"], "POPE - SMS"),
    "inapp": (paths.EXPORT_FILES["inapp"], "In-app Ads (Promo Zone)"),
    "promo": (paths.EXPORT_FILES["promo"], "Promo-code - Redemptions"),
    "push_hourly": (paths.EXPORT_FILES["push_hourly"], "POPE - Push (hourly)"),
}

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>POPE Console</title>
<style>
 body{{font-family:'Segoe UI',Arial,sans-serif;background:#f4f5f7;margin:0;color:#222}}
 .top{{background:#0b3d2e;color:#fff;padding:14px 28px;font-size:20px;font-weight:700;letter-spacing:.3px}}
 .top span{{color:#8fd3b4;font-weight:400;font-size:14px;margin-left:10px}}
 .wrap{{max-width:760px;margin:40px auto;background:#fff;border:1px solid #e3e3e3;border-radius:12px;padding:34px}}
 h2{{margin:0 0 6px}} .muted{{color:#777;font-size:13px;margin-bottom:24px}}
 label{{display:block;font-size:13px;margin:12px 0 4px;color:#444}}
 input{{width:100%;padding:10px;border:1px solid #ccc;border-radius:8px;box-sizing:border-box;font-size:14px}}
 button{{margin-top:20px;background:#0b3d2e;color:#fff;border:0;padding:11px 20px;border-radius:8px;font-size:14px;cursor:pointer}}
 .card{{border:1px solid #e6e6e6;border-radius:10px;padding:18px 20px;margin:14px 0;display:flex;justify-content:space-between;align-items:center}}
 .card b{{font-size:15px}} .card p{{margin:4px 0 0;color:#888;font-size:12px}}
 .exp{{background:#e07b39}} .err{{color:#c0392b;font-size:13px;margin-top:10px}}
</style></head><body>
<div class="top">POPE <span>Campaign Orchestration Console &middot; DiDi ANZ (mock)</span></div>
<div class="wrap">{body}</div></body></html>"""

LOGIN_BODY = """<h2>Sign in</h2><div class="muted">Internal tool, no API. Export is manual.</div>
<form method="POST" action="/login">
 <label>Username</label><input name="username" id="username" autocomplete="off">
 <label>Password</label><input name="password" id="password" type="password" autocomplete="off">
 <button type="submit" id="login-btn">Log in</button>{err}</form>"""


def portal_body() -> str:
    cards = ""
    for key, (fname, label) in EXPORTS.items():
        cards += (
            f'<div class="card"><div><b>{html.escape(label)}</b><p>{html.escape(fname)}</p></div>'
            f'<form method="GET" action="/export/{key}">'
            f'<button class="exp" id="export-{key}">Export CSV</button></form></div>'
        )
    return (
        '<h2>Reports</h2><div class="muted">Signed in as analyst. '
        f"Click Export to download a period CSV.</div>{cards}"
    )


def exports_dir_for(data_dir) -> Path:
    """<data>/exports if it exists, else the folder itself (a plain folder of CSVs)."""
    d = Path(data_dir)
    sub = d / paths.EXPORTS_SUBDIR
    return sub if sub.is_dir() else d


def make_handler(exports_dir: Path):
    """Build a request handler class bound to one exports folder."""
    exports_dir = Path(exports_dir)
    sessions = set()
    lock = threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "MockPOPE/1.0"

        def log_message(self, *args):  # keep the console quiet; the bot keeps its own log
            pass

        def _cookie_ok(self) -> bool:
            for part in self.headers.get("Cookie", "").split(";"):
                part = part.strip()
                if part.startswith("sid="):
                    with lock:
                        if part[4:] in sessions:
                            return True
            return False

        def _send(self, code, body: bytes, ctype="text/plain; charset=utf-8", headers=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _html(self, body, code=200):
            self._send(code, PAGE.format(body=body).encode("utf-8"), "text/html; charset=utf-8")

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/healthz":
                present = sorted(f for f, _ in EXPORTS.values() if (exports_dir / f).is_file())
                body = json.dumps({"status": "ok", "exports_available": len(present),
                                   "exports_expected": len(EXPORTS)}).encode("utf-8")
                self._send(200, body, "application/json")
                return
            if path == "/":
                self._html(LOGIN_BODY.format(err=""))
                return
            if path == "/portal":
                if not self._cookie_ok():
                    self._html(LOGIN_BODY.format(err='<div class="err">Please sign in.</div>'), 401)
                    return
                self._html(portal_body())
                return
            if path.startswith("/export/"):
                key = path[len("/export/"):]
                if not self._cookie_ok():
                    self._send(403, b"Forbidden")
                    return
                if key not in EXPORTS:
                    self._send(404, b"unknown export")
                    return
                fname = EXPORTS[key][0]
                fpath = exports_dir / fname
                if not fpath.is_file():
                    self._send(404, f"missing {fname}".encode("utf-8"))
                    return
                payload = fpath.read_bytes()
                self._send(200, payload, "text/csv",
                           {"Content-Disposition": f'attachment; filename="{fname}"'})
                return
            self._send(404, b"not found")

        do_HEAD = do_GET

        def do_POST(self):
            if urllib.parse.urlparse(self.path).path != "/login":
                self._send(404, b"not found")
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
            except ValueError:
                n = 0
            form = urllib.parse.parse_qs(self.rfile.read(min(max(n, 0), 65536)).decode("utf-8", "replace"))
            user = form.get("username", [""])[0]
            pwd = form.get("password", [""])[0]
            if user in CREDS and secrets.compare_digest(CREDS[user].encode("utf-8"), pwd.encode("utf-8")):
                sid = secrets.token_hex(16)
                with lock:
                    sessions.add(sid)
                self._send(303, b"", headers={
                    "Set-Cookie": f"sid={sid}; Path=/; HttpOnly; SameSite=Lax",
                    "Location": "/portal",
                })
                return
            self._html(LOGIN_BODY.format(err='<div class="err">Invalid credentials.</div>'), 401)

    return Handler


class _Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = True   # back-to-back runs do not trip over TIME_WAIT sockets
    allow_reuse_port = False     # make_server also probes the port before binding
    daemon_threads = True


def make_server(data_dir, port: int = DEFAULT_POPE_PORT, host: str = "127.0.0.1"):
    """Create (but do not start) the mock server. port=0 picks a free port.

    Raises OSError if the port is already in use.
    """
    ensure_port_free(port, host)
    return _Server((host, port), make_handler(exports_dir_for(data_dir)))


def start_in_thread(data_dir, port: int = DEFAULT_POPE_PORT):
    """Start the server in a daemon thread; returns (server, base_url).

    Call ``server.shutdown(); server.server_close()`` to stop it.
    """
    srv = make_server(data_dir, port)
    t = threading.Thread(target=srv.serve_forever, name="mock-pope", daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def wait_ready(base_url: str, timeout: float = 10.0) -> bool:
    """Poll /healthz until it answers 200 (True) or the timeout passes (False)."""
    parsed = urllib.parse.urlparse(base_url)
    deadline = time.monotonic() + timeout
    while True:
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=1)
        try:
            conn.request("GET", "/healthz")
            if conn.getresponse().status == 200:
                return True
        except OSError:
            pass
        finally:
            conn.close()
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)


def serve(data_dir, port: int = DEFAULT_POPE_PORT) -> None:
    """Serve until Ctrl+C."""
    srv = make_server(data_dir, port)
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    print(f"Mock POPE running at {url}  (exports: {paths.rel(exports_dir_for(data_dir))}; "
          "mock login: analyst / didi2026). Ctrl+C to stop.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.", flush=True)
    finally:
        srv.server_close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m oneview.pipeline.mock_pope",
                                 description="Serve the mock POPE export console.")
    ap.add_argument("--data", default=os.environ.get("POPE_DATA_DIR", str(paths.DATA_SAMPLE)),
                    help="data folder holding exports/ (default: data/sample, or $POPE_DATA_DIR)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("POPE_PORT", DEFAULT_POPE_PORT)),
                    help="port on 127.0.0.1 (default: 8765, or $POPE_PORT)")
    args = ap.parse_args(argv)
    safe_stdout()
    if not exports_dir_for(args.data).is_dir():
        print(f"error: data folder not found: {args.data} (run: python3 oneview.py sample)", file=sys.stderr)
        return 2
    try:
        serve(args.data, args.port)
    except OSError as e:
        print(f"error: cannot listen on 127.0.0.1:{args.port} ({e}); pass --port", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
