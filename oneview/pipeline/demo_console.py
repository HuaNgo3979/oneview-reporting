"""Live demo console for the pipeline (localhost only).

Serves a small web page whose buttons really run the pipeline steps on this
machine and stream their output live, like a terminal. It also hosts the mock
POPE console the bot signs in to. It is a local demo tool to open on your own
computer and screen-record; it is not something to deploy.

  Run now        -> RPA bot: log in to mock POPE, export all six sources to out/intake/<run-id>/
  Test run       -> transform --check: validate every source, write nothing
  Run transform  -> transform: write out/transform/reporting_long.csv and the base tables

Each step runs as a child process with the same Python (sys.executable).

Run:  python3 oneview.py console [--data data/sample]   then open http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import signal
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

from .. import paths
from . import DEFAULT_CONSOLE_PORT, DEFAULT_POPE_PORT, check_run_id, default_run_id, ensure_port_free, safe_stdout
from . import mock_pope

RUN_TIMEOUT_S = int(os.environ.get("DEMO_RUN_TIMEOUT", "300"))   # wall-clock limit per action

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DiDi RPA Console - Live Demo</title>
<style>
 :root{--orange:#FF6D2E;--orange-d:#E9551A;--ink:#1d2230;--muted:#6b7280;--line:#e7e9ee;
   --bg:#f4f5f8;--card:#fff;--green:#1f9d64;--amber:#d98a00;--sidebar:#131a2b;}
 *{box-sizing:border-box} body{margin:0;font-family:'Segoe UI',system-ui,Arial,sans-serif;background:var(--bg);color:var(--ink)}
 .top{background:var(--sidebar);color:#fff;padding:16px 26px;display:flex;align-items:center;gap:10px}
 .top .dot{width:24px;height:24px;border-radius:7px;background:var(--orange)}
 .top b{font-size:18px;font-weight:800} .top span{color:#9aa4c4;font-size:13px;margin-left:6px}
 .live{margin-left:auto;font-size:12px;font-weight:700;color:#8fd3b4;display:flex;align-items:center;gap:7px}
 .live .p{width:9px;height:9px;border-radius:50%;background:#37d39b;box-shadow:0 0 0 0 rgba(55,211,155,.6);animation:pulse 1.6s infinite}
 @keyframes pulse{0%{box-shadow:0 0 0 0 rgba(55,211,155,.6)}70%{box-shadow:0 0 0 8px rgba(55,211,155,0)}100%{box-shadow:0 0 0 0 rgba(55,211,155,0)}}
 .wrap{max-width:1000px;margin:22px auto;padding:0 22px;display:flex;flex-direction:column;gap:16px}
 .bar{display:flex;gap:12px;flex-wrap:wrap}
 .btn{border:0;border-radius:10px;padding:14px 20px;font-size:14.5px;font-weight:700;cursor:pointer;color:#fff;display:flex;flex-direction:column;gap:2px;min-width:210px}
 .btn small{font-weight:500;opacity:.85;font-size:11.5px}
 .btn.run{background:var(--orange)} .btn.run:hover{background:var(--orange-d)}
 .btn.test{background:#4b57b8} .btn.test:hover{filter:brightness(.94)}
 .btn.tr{background:var(--green)} .btn.tr:hover{filter:brightness(.94)}
 .btn:disabled{opacity:.45;cursor:not-allowed}
 .term{background:#0f1626;color:#cdd6f0;font-family:ui-monospace,Menlo,monospace;font-size:12.7px;line-height:1.75;
   padding:16px 18px;border-radius:12px;height:430px;overflow:auto;white-space:pre-wrap;border:1px solid #202b45}
 .term .cmd{color:#e6b455} .status{font-size:13px;color:var(--muted)}
 .files{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 18px}
 .files h3{margin:0 0 10px;font-size:14px} .files .row{display:flex;justify-content:space-between;font-size:12.7px;
   font-family:ui-monospace,Menlo,monospace;padding:6px 0;border-bottom:1px solid #f1f2f6} .files .row:last-child{border:0}
 .files .muted{color:var(--muted);font-family:inherit;font-size:12.5px}
 .foot{color:var(--muted);font-size:11.5px;text-align:center;padding:4px 0 26px}
 .foot b{color:var(--orange-d)}
</style></head><body>
 <div class="top"><span class="dot"></span><b>DiDi RPA Console</b><span>Campaign Data Automation &middot; LIVE (localhost)</span>
   <span class="live"><span class="p"></span>bot ready</span></div>
 <div class="wrap">
   <div class="bar">
     <button class="btn run"  id="b-run"       onclick="go('run',this)">&#9654; Run now<small>bot exports all 6 sources</small></button>
     <button class="btn test" id="b-testrun"   onclick="go('testrun',this)">&#9654; Test run<small>validate, publish nothing</small></button>
     <button class="btn tr"   id="b-transform" onclick="go('transform',this)">&#9654; Run transform<small>build &amp; publish serving file</small></button>
   </div>
   <div class="status" id="status">Idle. Click a button to run the real pipeline on this machine.</div>
   <div class="term" id="term">OneView pipeline: live console. Output from the RPA bot and the transform streams here.\n</div>
   <div class="files" id="files"><h3>Delivered files</h3><div class="muted">Run something to see collected &amp; published files.</div></div>
   <div class="foot">Local demo tool: real execution on <b>this computer</b>. Not a shareable link (a web page cannot run a script on a remote computer).</div>
 </div>
<script>
 const term=document.getElementById('term'), status=document.getElementById('status');
 const btns=['b-run','b-testrun','b-transform'].map(i=>document.getElementById(i));
 const LABEL={run:'Run now (RPA bot)',testrun:'Test run (transform --check)',transform:'Run transform (transform)'};
 let busy=false;
 function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
 function setBusy(b){busy=b;btns.forEach(x=>x.disabled=b);}
 async function go(action,btn){
   if(busy) return; setBusy(true);
   status.textContent='Running: '+LABEL[action]+' ...';
   term.insertAdjacentHTML('beforeend','\\n<span class="cmd">$ '+esc(LABEL[action])+'</span>\\n');
   term.scrollTop=term.scrollHeight;
   try{
     const resp=await fetch('/api/'+action,{method:'POST'});
     const reader=resp.body.getReader(), dec=new TextDecoder();
     while(true){ const {done,value}=await reader.read(); if(done) break;
       term.appendChild(document.createTextNode(dec.decode(value,{stream:true})));
       term.scrollTop=term.scrollHeight; }
   }catch(e){ term.appendChild(document.createTextNode('\\n[client error] '+e+'\\n')); }
   status.textContent='Done: '+LABEL[action]; setBusy(false); refreshFiles();
 }
 async function refreshFiles(){
   try{ const r=await fetch('/api/files'); const d=await r.json();
     let h='<h3>Delivered files</h3>';
     h+='<div class="muted" style="margin:2px 0 6px">Collected: '+esc(d.raw_dir)+'/</div>';
     h+= d.raw.length? d.raw.map(f=>`<div class="row"><span>${esc(f.name)}</span><span>${esc(f.size)}</span></div>`).join('')
                     : '<div class="muted">none yet</div>';
     h+='<div class="muted" style="margin:12px 0 6px">Published: '+esc(d.out_dir)+'/ (serving)</div>';
     h+= d.out.length? d.out.map(f=>`<div class="row"><span>${esc(f.name)}</span><span>${esc(f.size)}</span></div>`).join('')
                     : '<div class="muted">none yet</div>';
     document.getElementById('files').innerHTML=h;
   }catch(e){}
 }
 refreshFiles();
</script></body></html>"""


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.0f} TB"


def _listing(folder: Path):
    if not folder.is_dir():
        return []
    return [{"name": f.name, "size": human(f.stat().st_size)} for f in sorted(folder.iterdir())
            if f.is_file() and f.suffix in (".csv", ".txt")]


def _kill_tree(proc: subprocess.Popen) -> None:
    """Stop a child and everything it started (the bot's browser included)."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        proc.kill()


def make_handler(*, port: int, data_dir: Path, run_id: str, pope_url: str,
                 intake_root: Path = None, transform_out: Path = None, root: Path = None):
    """Build the request handler. Paths default to the repository layout."""
    # resolve now: the child commands run with cwd=root, not the user's working directory
    intake_root = Path(intake_root or paths.INTAKE).resolve()
    transform_out = Path(transform_out or paths.TRANSFORM_OUT).resolve()
    root = Path(root or paths.ROOT).resolve()
    data_dir = Path(data_dir).resolve()
    run_dir = intake_root / run_id
    py = sys.executable
    actions = {
        "run": [py, "-u", "-m", "oneview.pipeline.rpa_bot", "--base-url", pope_url,
                "--intake", str(intake_root), "--run-id", run_id],
        "testrun": [py, "-u", "-m", "oneview.pipeline.transform", "--exports", str(run_dir),
                    "--ref", str(data_dir / paths.REF_SUBDIR), "--out", str(transform_out), "--check"],
        "transform": [py, "-u", "-m", "oneview.pipeline.transform", "--exports", str(run_dir),
                      "--ref", str(data_dir / paths.REF_SUBDIR), "--out", str(transform_out)],
    }
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}
    lock = threading.Lock()   # one action at a time

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "OneViewConsole/1.0"

        def log_message(self, *args):
            pass

        def _send(self, code, body: bytes, ctype="text/plain; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _trusted(self) -> bool:
            """Only answer requests addressed to this local console (blocks DNS rebinding
            and cross-site POSTs from other pages open in the browser)."""
            if self.headers.get("Host") not in allowed_hosts:
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def do_GET(self):
            if not self._trusted():
                self._send(404, b"not found")
                return
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/files":
                body = json.dumps({
                    "run_id": run_id,
                    "raw_dir": paths.rel(run_dir),
                    "raw": _listing(run_dir),
                    "out_dir": paths.rel(transform_out),
                    "out": _listing(transform_out),
                }).encode("utf-8")
                self._send(200, body, "application/json")
                return
            if path in ("/", "/index.html"):
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
                return
            self._send(404, b"not found")

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            action = path[len("/api/"):] if path.startswith("/api/") else ""
            if action not in actions or not self._trusted():
                self._send(404, b"not found")
                return
            if not lock.acquire(blocking=False):
                self._send(409, b"[busy] another run is in progress\n")
                return
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
                kwargs = {}
                if os.name == "nt":
                    kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    kwargs["start_new_session"] = True
                proc = subprocess.Popen(actions[action], cwd=str(root), env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        bufsize=1, text=True, encoding="utf-8", errors="replace",
                                        **kwargs)
                RUNNING.add(proc)
                timer = threading.Timer(RUN_TIMEOUT_S, _kill_tree, args=(proc,))
                timer.daemon = True
                timer.start()
                try:
                    for line in proc.stdout:
                        try:
                            self.wfile.write(line.encode("utf-8"))
                            self.wfile.flush()
                        except (BrokenPipeError, ConnectionResetError):
                            _kill_tree(proc)   # client went away: stop the whole run
                            break
                    proc.wait()
                finally:
                    timer.cancel()
                    _kill_tree(proc)
                    RUNNING.discard(proc)
                    if proc.stdout:
                        proc.stdout.close()
                try:
                    self.wfile.write(f"\n[process exit {proc.returncode}]\n".encode("utf-8"))
                    self.wfile.flush()
                except OSError:
                    pass
            except OSError as e:
                try:
                    self.wfile.write(f"[server error] {e}\n".encode("utf-8"))
                except OSError:
                    pass
            finally:
                lock.release()

    return Handler


RUNNING: set = set()   # child processes of actions in progress (killed on shutdown)


class _Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    allow_reuse_port = False
    daemon_threads = True


def make_server(data_dir, port: int = DEFAULT_CONSOLE_PORT, pope_url: str = None,
                run_id: str = None, **kwargs):
    """Create the console server (port=0 picks a free port). The handler is bound
    after binding so the Host check knows the real port."""
    run_id = check_run_id(run_id or default_run_id())
    ensure_port_free(port)
    srv = _Server(("127.0.0.1", port), http.server.BaseHTTPRequestHandler)
    real_port = srv.server_address[1]
    srv.RequestHandlerClass = make_handler(
        port=real_port, data_dir=Path(data_dir), run_id=run_id,
        pope_url=pope_url or f"http://127.0.0.1:{DEFAULT_POPE_PORT}", **kwargs)
    return srv


def serve(data_dir, port: int = DEFAULT_CONSOLE_PORT, pope_port: int = DEFAULT_POPE_PORT,
          run_id: str = None) -> None:
    """Start mock POPE (background thread) and the console; serve until Ctrl+C."""
    data_dir = Path(data_dir)
    pope, pope_url = mock_pope.start_in_thread(data_dir, pope_port)
    try:
        if not mock_pope.wait_ready(pope_url):
            raise OSError(f"mock POPE did not answer on {pope_url}")
        srv = make_server(data_dir, port, pope_url=pope_url, run_id=run_id)
    except (OSError, ValueError):
        pope.shutdown()
        pope.server_close()
        raise
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    print(f"OneView live console -> {url}   (mock POPE at {pope_url}, data {paths.rel(data_dir)}). "
          "Ctrl+C to stop.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.", flush=True)
    finally:
        for proc in list(RUNNING):   # handler threads are daemons: stop their children here
            _kill_tree(proc)
        srv.server_close()
        pope.shutdown()
        pope.server_close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m oneview.pipeline.demo_console",
                                 description="Live local console for the pipeline demo.")
    ap.add_argument("--data", default=str(paths.DATA_SAMPLE), help="data folder (default: data/sample)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("DEMO_PORT", DEFAULT_CONSOLE_PORT)),
                    help="console port (default: 8000, or $DEMO_PORT)")
    ap.add_argument("--pope-port", type=int, default=int(os.environ.get("POPE_PORT", DEFAULT_POPE_PORT)),
                    help="mock POPE port (default: 8765, or $POPE_PORT)")
    ap.add_argument("--run-id", default=None, help="run folder name (default: $RUN_DATE or today)")
    args = ap.parse_args(argv)
    safe_stdout()
    if not (Path(args.data) / paths.EXPORTS_SUBDIR).is_dir():
        print(f"error: {args.data}/exports not found (run: python3 oneview.py sample)", file=sys.stderr)
        return 2
    try:
        serve(args.data, args.port, args.pope_port, args.run_id)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"error: cannot start the console ({e}); pass --port / --pope-port", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
