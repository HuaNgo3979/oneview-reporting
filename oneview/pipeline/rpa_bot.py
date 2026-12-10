"""RPA bot: does the analyst's morning export run through the console's web UI.

Click for click, it repeats what an analyst does in POPE every morning:
  1. open the console
  2. log in
  3. click every Export button (all six sources)
  4. save each downloaded CSV into the run folder ``out/intake/<run-id>/``

No API is used: the bot drives the UI, as Power Automate Desktop would on a
Windows host. Playwright is used here because it is cross-platform and records
cleanly for a demo. One failed export is logged and the bot moves on to the
next; the run ends with an error listing the failed sources.

Run:  python3 -m oneview.pipeline.rpa_bot [--base-url URL] [--run-id ID] [--headed]
      (start the mock console first: python3 -m oneview.pipeline.mock_pope)
Needs: pip install -r requirements.txt && python3 -m playwright install chromium
"""
from __future__ import annotations

import argparse
import datetime
import os
import sys
import time
from pathlib import Path

from .. import paths
from . import DEFAULT_POPE_PORT, check_run_id, default_run_id, safe_stdout

USER = os.environ.get("POPE_USER", "analyst")      # mock credentials, demo only
PASSWORD = os.environ.get("POPE_PASS", "didi2026")

# Export button ids on the mock console, in click order, with their labels.
EXPORTS = [
    ("email", "POPE - Email"),
    ("push", "POPE - Push"),
    ("sms", "POPE - SMS"),
    ("inapp", "In-app Ads (Promo Zone)"),
    ("promo", "Promo-code - Redemptions"),
    ("push_hourly", "POPE - Push (hourly)"),
]
# The hourly push file only feeds the dashboard heat map and may be absent from a
# data folder: a missing one is logged and skipped instead of failing the run.
OPTIONAL = {"push_hourly"}


class ExportError(RuntimeError):
    """Raised at the end of a run when one or more exports failed."""

    def __init__(self, failed, run_dir):
        self.failed = failed
        self.run_dir = run_dir
        super().__init__("; ".join(failed))


def default_base_url() -> str:
    return os.environ.get("POPE_BASE_URL") or f"http://127.0.0.1:{os.environ.get('POPE_PORT', DEFAULT_POPE_PORT)}"


def _export_one(page, key: str, timeout_ms: int):
    """Click one Export button; return the Download, or raise on an error page or timeout."""
    got = {"download": None, "status": None}

    def on_download(d):
        got["download"] = d

    def on_response(r):
        if f"/export/{key}" in r.url and r.status >= 400:
            got["status"] = r.status

    page.on("download", on_download)
    page.on("response", on_response)
    try:
        page.click(f"#export-{key}")
        deadline = time.monotonic() + timeout_ms / 1000
        while got["download"] is None and got["status"] is None:
            if time.monotonic() > deadline:
                raise TimeoutError(f"no download within {timeout_ms} ms")
            page.wait_for_timeout(50)
    finally:
        page.remove_listener("download", on_download)
        page.remove_listener("response", on_response)
    if got["download"] is None:
        raise RuntimeError(f"console answered HTTP {got['status']}")
    return got["download"]


def run(base_url: str, intake_root, run_id: str, headed: bool = False, *,
        log_dir=None, timeout_ms: int | None = None, simulate_schedule: bool = False) -> Path:
    """Log in to the console at base_url and save every export into intake_root/run_id/.

    Returns the run folder. Raises ExportError (after trying every source) if any
    export failed, and ImportError if Playwright is not installed.
    """
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    run_id = check_run_id(run_id)
    base_url = base_url.rstrip("/")
    intake_root = Path(intake_root)
    run_dir = intake_root / run_id
    log_dir = Path(log_dir) if log_dir is not None else paths.LOGS
    if timeout_ms is None:
        timeout_ms = int(os.environ.get("RPA_TIMEOUT_MS", "15000"))
    log_dir.mkdir(parents=True, exist_ok=True)
    for fname in paths.EXPORT_FILES.values():   # a source that fails this run must not leave
        (run_dir / fname).unlink(missing_ok=True)   # an older file behind for the transform

    with open(log_dir / f"rpa_{run_id}.log", "a", encoding="utf-8") as logf:
        def log(msg):
            line = f"[{datetime.datetime.now():%H:%M:%S}] {msg}"
            logf.write(line + "\n")
            logf.flush()
            print(line, flush=True)

        if simulate_schedule:
            log("SCHEDULED TRIGGER (simulated 07:00 daily): starting the morning run")
            time.sleep(1)
        log(f"=== RPA run {run_id} started (attended bot, no API) ===")
        dropped, failed = [], []
        shown_dir = paths.rel(run_dir)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=not headed, slow_mo=600 if headed else 0)
                try:
                    page = browser.new_page(accept_downloads=True)
                    page.set_default_timeout(timeout_ms)

                    log(f"STEP 1  open POPE console  {base_url}")
                    page.goto(base_url + "/", wait_until="load")

                    log("STEP 2  enter credentials + log in")
                    page.fill("#username", USER)
                    page.fill("#password", PASSWORD)
                    page.click("#login-btn")
                    page.wait_for_url("**/portal")
                    log("        login OK -> reached /portal")

                    for i, (key, label) in enumerate(EXPORTS, 1):
                        log(f"STEP 3.{i}  click Export -> {label}")
                        try:
                            dl = _export_one(page, key, timeout_ms)
                            run_dir.mkdir(parents=True, exist_ok=True)   # created only once a file arrives
                            name = Path(dl.suggested_filename).name or f"{key}.csv"   # never a path
                            target = run_dir / name
                            dl.save_as(target)
                            size = target.stat().st_size
                            shown_size = f"{size:,} bytes" if size < 1024 else f"{size / 1024:,.0f} KB"
                            log(f"        downloaded '{name}' ({shown_size}) -> {shown_dir}/")
                            dropped.append(target)
                        except (PlaywrightError, TimeoutError, RuntimeError) as e:
                            msg = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                            if key in OPTIONAL and "HTTP 404" in msg:
                                log(f"        skipped {label}: not available (optional source)")
                            else:
                                log(f"        FAILED {label}: {msg}")
                                failed.append(f"{label}: {msg}")
                            try:
                                page.goto(base_url + "/portal", wait_until="load")   # back to the export list
                            except PlaywrightError:
                                pass
                finally:
                    browser.close()
        except PlaywrightError as e:
            msg = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
            if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
                msg = "Chromium for Playwright is not installed (run: python3 -m playwright install chromium)"
            log(f"RUN ABORTED: {msg}")
            failed.append(f"run aborted: {msg}")

        log(f"STEP 4  {len(dropped)} file(s) in {shown_dir}/ (one folder per run, transform reads here)")
        if failed:
            log(f"=== RPA run finished with {len(failed)} failure(s); {len(dropped)} file(s) collected ===")
            raise ExportError(failed, run_dir)
        log(f"=== RPA run finished. {len(dropped)} source(s) collected. ===")
        log("Analyst touch this run: 0 clicks (bot did login + all exports).")
    return run_dir


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m oneview.pipeline.rpa_bot",
                                 description="Drive the mock POPE console and save every export.")
    ap.add_argument("--base-url", default=default_base_url(),
                    help="console URL (default: $POPE_BASE_URL or http://127.0.0.1:$POPE_PORT, port 8765)")
    ap.add_argument("--intake", default=str(paths.INTAKE), help="drop folder root (default: out/intake)")
    ap.add_argument("--run-id", default=None, help="run folder name (default: $RUN_DATE or today, YYYY-MM-DD)")
    ap.add_argument("--headed", action="store_true", default=os.environ.get("HEADED") == "1",
                    help="show the browser (slowed down, for recording a demo)")
    ap.add_argument("--timeout-ms", type=int, default=None, help="per-step timeout (default: $RPA_TIMEOUT_MS or 15000)")
    ap.add_argument("--simulate-schedule", action="store_true",
                    default=os.environ.get("SIMULATE_SCHEDULE") == "1",
                    help="print a simulated 07:00 scheduled trigger first (demo only)")
    args = ap.parse_args(argv)
    safe_stdout()
    try:
        run_id = check_run_id(args.run_id or default_run_id())
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    try:
        run(args.base_url, args.intake, run_id, args.headed,
            timeout_ms=args.timeout_ms, simulate_schedule=args.simulate_schedule)
    except ImportError:
        print("error: Playwright is not installed. Run: pip install -r requirements.txt && "
              "python3 -m playwright install chromium", file=sys.stderr, flush=True)
        return 2
    except ExportError as e:
        print(f"error: {e}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
