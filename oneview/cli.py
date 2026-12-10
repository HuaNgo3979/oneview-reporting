"""Command line for OneView: ``python3 oneview.py <command> [options]``.

Commands
  sample           generate synthetic sample data into data/sample
  import-xlsx      convert DiDi's xlsx extract into data/raw (needs openpyxl)
  build-data       exports + ref CSVs -> oneview_data.json
  build-dashboard  oneview_data.json -> single-file dashboard HTML
  pipeline         mock POPE -> RPA bot -> transform -> build-data -> build-dashboard
                   (writes dist/OneView_Dashboard_Demo.html)
  console          live local console (Run now / Test run / Run transform)
  verify           rebuild the committed outputs and compare them byte for byte
  demo             sample + pipeline in one go (for a fresh clone)

The builders and the sample generator are imported only when their command
runs, so every command's --help works without optional packages.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import shutil
import sys
from pathlib import Path

from . import paths
from .pipeline import DEFAULT_CONSOLE_PORT, DEFAULT_POPE_PORT, check_run_id, default_run_id, safe_stdout

# Same text as build_dashboard.SAMPLE_BANNER (a test keeps them equal). The template's fixed
# text (captions, highlights, the curated campaign register, the header row count) was written
# for DiDi's extract, so the banner says those parts are not synthetic.
SAMPLE_BANNER = ("Synthetic sample data: charts and tables are built from invented numbers. Fixed "
                 "text such as captions, highlights, the curated campaign register and the header "
                 "row count comes from the published DiDi dashboard.")
# sample_data.generate writes this marker, so any synthetic folder gets the banner.
SAMPLE_MARKER = "SYNTHETIC.txt"
GUIDE_NAME = "OneView_Annotation_Guide.html"
OPTIONAL_EXPORTS = {"push_hourly"}   # the hourly push file only feeds the heat map
# The dashboard's Overview reads DATA.pushLeader[3], so it needs at least four push canvases.
MIN_PUSH_LEADER = 4


class CommandError(Exception):
    """A user-facing error: printed without a traceback, exit code in .code."""

    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def _mod(name):
    """Import oneview.<name> lazily (patchable through sys.modules in tests)."""
    return importlib.import_module(f"oneview.{name}")


def _say(msg=""):
    print(msg, flush=True)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _summarise(result) -> None:
    """Print a short, generic summary of a module's result dict."""
    if not isinstance(result, dict):
        return
    for key, value in result.items():
        if isinstance(value, dict):
            extra = "  ".join(f"{k}={v}" for k, v in value.items()
                              if isinstance(v, (int, float, str)) and len(str(v)) <= 64)
            _say(f"  {key}  {extra}".rstrip())
        elif isinstance(value, (int, float, str)):
            _say(f"  {key}: {value}")
        elif isinstance(value, (list, tuple)):
            _say(f"  {key}: {len(value)} item(s)")


def _data_dirs(data_dir: Path):
    data_dir = Path(data_dir)
    return data_dir / paths.EXPORTS_SUBDIR, data_dir / paths.REF_SUBDIR


def _need_data(data_dir: Path) -> None:
    exports, ref = _data_dirs(data_dir)
    if exports.is_dir() and ref.is_dir():
        return
    hint = ("python3 oneview.py sample" if Path(data_dir).resolve() == paths.DATA_SAMPLE.resolve()
            else "python3 oneview.py import-xlsx <xlsx_dir>" if Path(data_dir).resolve() == paths.DATA_RAW.resolve()
            else "point --data at a folder with exports/ and ref/")
    raise CommandError(f"{paths.rel(data_dir)} has no exports/ and ref/ folders (try: {hint})", 2)


def _is_sample(data_dir: Path) -> bool:
    data_dir = Path(data_dir)
    return data_dir.resolve() == paths.DATA_SAMPLE.resolve() or (data_dir / SAMPLE_MARKER).is_file()


def _copy_guide(dashboard: Path) -> None:
    """Put the Metrics & Method Guide next to a built dashboard so its Explain button works."""
    src = paths.SITE_DASHBOARD.parent / GUIDE_NAME
    dest = Path(dashboard).parent / GUIDE_NAME
    if src.is_file() and dest.resolve() != src.resolve():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)


# ----------------------------------------------------------------------------- commands
def cmd_sample(args) -> int:
    sample_data = _mod("sample_data")
    out = Path(args.out)
    result = sample_data.generate(out, seed=args.seed)
    _say(f"sample data written to {paths.rel(out)} (seed {args.seed})")
    _summarise(result)
    return 0


def cmd_import_xlsx(args) -> int:
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        raise CommandError("import-xlsx needs openpyxl: pip install -r requirements-extract.txt", 2)
    import_xlsx = _mod("import_xlsx")
    xlsx_dir, out = Path(args.xlsx_dir), Path(args.out)
    if not xlsx_dir.is_dir():
        raise CommandError(f"xlsx folder not found: {args.xlsx_dir}", 2)
    import zipfile
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        result = import_xlsx.convert(xlsx_dir, out)
    except (FileNotFoundError, ValueError, zipfile.BadZipFile, InvalidFileException) as e:
        raise CommandError(f"import-xlsx: {e}", 2)
    _say(f"converted {len(result) if isinstance(result, dict) else '?'} file(s) into {paths.rel(out)}")
    if isinstance(result, dict):
        for rel_path, info in result.items():
            if isinstance(info, dict):
                _say(f"  {rel_path:<45} {info.get('rows', '?'):>7} rows  sha256 {info.get('sha256', '')}")
    return 0


def _build_data(exports: Path, ref: Path, out: Path) -> dict:
    build_data = _mod("build_data")
    if not exports.is_dir():
        raise CommandError(f"exports folder not found: {paths.rel(exports)}", 2)
    if not ref.is_dir():
        raise CommandError(f"ref folder not found: {paths.rel(ref)}", 2)
    missing = [f for f in paths.REF_FILES if not (ref / f).is_file()]
    if missing:
        raise CommandError(f"missing ref file(s) in {paths.rel(ref)}: {', '.join(missing)}", 2)
    try:
        obj = build_data.build(exports, ref, None)
    except (ValueError, KeyError, UnicodeDecodeError) as e:
        reason = f"missing column {e}" if isinstance(e, KeyError) else str(e)
        raise CommandError(f"build-data could not read the exports in {paths.rel(exports)}: {reason}", 1)
    build_data.write(obj, out)
    return obj


def cmd_build_data(args) -> int:
    if args.data and (args.exports or args.ref):
        raise CommandError("use either --data or --exports/--ref, not both", 2)
    if args.exports or args.ref:
        if not (args.exports and args.ref):
            raise CommandError("--exports and --ref go together", 2)
        exports, ref = Path(args.exports), Path(args.ref)
    else:
        data = Path(args.data or paths.DATA_RAW)
        _need_data(data)
        exports, ref = _data_dirs(data)
    out = Path(args.out)
    # Never replace the committed real-data JSON with anything but data/raw by accident.
    if (out.resolve() == paths.PROCESSED.resolve() and not args.force
            and exports.resolve() != (paths.DATA_RAW / paths.EXPORTS_SUBDIR).resolve()):
        raise CommandError(
            f"refusing to overwrite {paths.rel(paths.PROCESSED)} (the committed real-data build) "
            f"with data from {paths.rel(exports)}; pass --out FILE, or --force", 2)
    _build_data(exports, ref, out)
    _say(f"wrote {paths.rel(out)}  sha256 {_sha256(out)}")
    return 0


def _warn_if_too_small(data_json: Path) -> None:
    """Warn (stderr) when the data has too few push canvases for the dashboard to load fully."""
    try:
        n = len(json.loads(Path(data_json).read_text(encoding="utf-8"))["DATA"]["pushLeader"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if n < MIN_PUSH_LEADER:
        print(f"warning: the data has {n} distinct push canvas(es); the dashboard's Overview "
              f"needs at least {MIN_PUSH_LEADER} and will stop loading part-way",
              file=sys.stderr, flush=True)


def cmd_build_dashboard(args) -> int:
    build_dashboard = _mod("build_dashboard")
    data_json, out = Path(args.data_json), Path(args.out)
    if args.sample_banner and args.banner:
        raise CommandError("use either --banner or --sample-banner, not both", 2)
    banner = SAMPLE_BANNER if args.sample_banner else args.banner
    if not data_json.is_file():
        raise CommandError(f"data file not found: {paths.rel(data_json)} (run build-data first)", 2)
    if not paths.TEMPLATE.is_file():
        raise CommandError(f"template not found: {paths.rel(paths.TEMPLATE)}", 2)
    result = build_dashboard.build(data_json, paths.TEMPLATE, out, banner)
    written = Path(result) if result else out
    _copy_guide(written)
    _say(f"wrote {paths.rel(written)}  sha256 {_sha256(written)}")
    _warn_if_too_small(data_json)
    return 0


def _collect_without_browser(exports_dir: Path, intake_root: Path, run_id: str) -> Path:
    """Stand-in for the bot when Playwright is not wanted: copy the exports as-is."""
    run_dir = intake_root / run_id
    missing = [f for k, f in paths.EXPORT_FILES.items()
               if k not in OPTIONAL_EXPORTS and not (exports_dir / f).is_file()]
    if missing:
        raise CommandError(f"missing export(s) in {paths.rel(exports_dir)}: {', '.join(missing)}", 1)
    run_dir.mkdir(parents=True, exist_ok=True)
    for fname in paths.EXPORT_FILES.values():      # no stale file from an earlier run survives
        (run_dir / fname).unlink(missing_ok=True)
    for key, fname in paths.EXPORT_FILES.items():
        src = exports_dir / fname
        if src.is_file():
            shutil.copyfile(src, run_dir / fname)
            _say(f"        copied '{fname}' -> {paths.rel(run_dir)}/")
        else:
            _say(f"        skipped '{fname}' (optional, not in the data folder)")
    return run_dir


def run_pipeline(data_dir: Path, run_id: str, *, headed=False, port=DEFAULT_POPE_PORT,
                 no_browser=False, banner=None) -> int:
    """mock POPE -> RPA bot -> transform -> build-data -> build-dashboard."""
    from .pipeline import mock_pope, rpa_bot, transform

    data_dir = Path(data_dir)
    _need_data(data_dir)
    exports_dir, ref_dir = _data_dirs(data_dir)
    run_dir = paths.INTAKE / run_id

    _say(f">> [1/4] collect: {paths.rel(exports_dir)} -> {paths.rel(run_dir)}/")
    if no_browser:
        _say("        --no-browser: copying the exports instead of driving the console")
        _collect_without_browser(exports_dir, paths.INTAKE, run_id)
    else:
        if not _playwright_available():
            raise CommandError(
                "the RPA bot needs Playwright: pip install -r requirements.txt && "
                "python3 -m playwright install chromium\n"
                "       (or add --no-browser to copy the exports without the bot)", 2)
        try:
            srv, base_url = mock_pope.start_in_thread(data_dir, port)
        except OSError as e:
            raise CommandError(f"cannot start mock POPE on 127.0.0.1:{port} ({e}); pass --port", 1)
        try:
            if not mock_pope.wait_ready(base_url):
                raise CommandError(f"mock POPE did not answer on {base_url}/healthz", 1)
            _say(f"        mock POPE up at {base_url}")
            rpa_bot.run(base_url, paths.INTAKE, run_id, headed)
        except rpa_bot.ExportError as e:
            raise CommandError(f"RPA bot: {e}", 1)
        finally:
            srv.shutdown()
            srv.server_close()

    _say(f">> [2/4] transform: {paths.rel(run_dir)}/ -> {paths.rel(paths.TRANSFORM_OUT)}/")
    result = transform.run(run_dir, ref_dir, paths.TRANSFORM_OUT)
    transform.print_summary(result)
    if result["issues"]:
        raise CommandError("transform recorded issues (see above); stopping before the build", 1)

    _say(f">> [3/4] build-data: {paths.rel(run_dir)}/ + {paths.rel(ref_dir)}/ -> "
         f"{paths.rel(paths.PIPELINE_DATA_JSON)}")
    _build_data(run_dir, ref_dir, paths.PIPELINE_DATA_JSON)

    _say(f">> [4/4] build-dashboard -> {paths.rel(paths.DEMO_DASHBOARD)}")
    build_dashboard = _mod("build_dashboard")
    if banner is None and _is_sample(data_dir):
        banner = SAMPLE_BANNER
    build_dashboard.build(paths.PIPELINE_DATA_JSON, paths.TEMPLATE, paths.DEMO_DASHBOARD, banner)
    _copy_guide(paths.DEMO_DASHBOARD)
    _warn_if_too_small(paths.PIPELINE_DATA_JSON)
    _say(f">> done. Open {paths.rel(paths.DEMO_DASHBOARD)} in a browser.")
    return 0


def _run_id(args) -> str:
    try:
        return check_run_id(args.run_id or default_run_id())
    except ValueError as e:
        raise CommandError(str(e), 2)


def cmd_pipeline(args) -> int:
    return run_pipeline(Path(args.data), _run_id(args), headed=args.headed, port=args.port,
                        no_browser=args.no_browser, banner=args.banner)


def cmd_console(args) -> int:
    from .pipeline import demo_console

    data = Path(args.data).resolve()     # child commands run from the repo root
    _need_data(data)
    run_id = _run_id(args)
    try:
        demo_console.serve(data, args.port, args.pope_port, run_id)
    except OSError as e:
        raise CommandError(f"cannot start the console ({e}); pass --port / --pope-port", 1)
    return 0


def _compare(label: str, built: Path, reference: Path) -> bool:
    a, b = Path(built).read_bytes(), Path(reference).read_bytes()
    if a == b:
        _say(f"  MATCH   {label}: {paths.rel(reference)}  sha256 {hashlib.sha256(b).hexdigest()}")
        return True
    first = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    _say(f"  DIFFER  {label}: rebuilt {len(a)} bytes vs {paths.rel(reference)} {len(b)} bytes, "
         f"first difference at byte {first}")
    return False


def cmd_verify(args) -> int:
    out_dir = paths.OUT / "verify"
    ok = True
    _say("verify: rebuild the committed outputs and compare byte for byte")
    for need in (paths.PROCESSED, paths.TEMPLATE, paths.SITE_DASHBOARD):
        if not need.is_file():
            raise CommandError(f"missing {paths.rel(need)}", 2)
    build_dashboard = _mod("build_dashboard")
    dash = out_dir / paths.SITE_DASHBOARD.name
    build_dashboard.build(paths.PROCESSED, paths.TEMPLATE, dash, None)
    ok &= _compare("dashboard from oneview_data.json", dash, paths.SITE_DASHBOARD)

    exports, ref = _data_dirs(paths.DATA_RAW)
    if exports.is_dir() and ref.is_dir():
        data_json = out_dir / paths.PROCESSED.name
        _build_data(exports, ref, data_json)
        ok &= _compare("oneview_data.json from data/raw", data_json, paths.PROCESSED)
    else:
        _say("  SKIP    oneview_data.json from data/raw (data/raw not present; DiDi's extract is not public)")
    _say("verify: OK" if ok else "verify: FAILED")
    return 0 if ok else 1


def _playwright_available() -> bool:
    try:
        importlib.import_module("playwright.sync_api")
    except ImportError:
        return False
    return True


def cmd_demo(args) -> int:
    sample_data = _mod("sample_data")
    run_id = _run_id(args)
    out = paths.DATA_SAMPLE
    _say(f">> sample: writing synthetic data to {paths.rel(out)} (seed {args.seed})")
    sample_data.generate(out, seed=args.seed)
    no_browser = args.no_browser
    if not no_browser and not _playwright_available():
        _say(">> Playwright is not installed, so the exports are copied instead of collected by the bot.\n"
             "   To watch the bot: pip install -r requirements.txt && python3 -m playwright install chromium")
        no_browser = True
    return run_pipeline(out, run_id, headed=args.headed, port=args.port, no_browser=no_browser)


# ----------------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python3 oneview.py",
        description="OneView: campaign reporting prototype (dashboard builder + data pipeline).")
    sub = ap.add_subparsers(dest="command", metavar="<command>")
    sub.required = True

    p = sub.add_parser("sample", help="generate synthetic sample data (data/sample)")
    p.add_argument("--out", default=str(paths.DATA_SAMPLE), help="output folder (default: data/sample)")
    p.add_argument("--seed", type=int, default=2026, help="random seed (default: 2026)")
    p.set_defaults(func=cmd_sample)

    p = sub.add_parser("import-xlsx", help="convert DiDi's xlsx extract to CSV (needs openpyxl)")
    p.add_argument("xlsx_dir", help="folder with the xlsx workbooks")
    p.add_argument("--out", default=str(paths.DATA_RAW), help="output folder (default: data/raw)")
    p.set_defaults(func=cmd_import_xlsx)

    p = sub.add_parser("build-data", help="exports + ref CSVs -> oneview_data.json")
    p.add_argument("--data", default=None, help="data folder with exports/ and ref/ (default: data/raw)")
    p.add_argument("--exports", default=None, help="exports folder (use with --ref instead of --data)")
    p.add_argument("--ref", default=None, help="ref folder (use with --exports)")
    p.add_argument("--out", default=str(paths.PROCESSED),
                   help="output JSON (default: data/processed/oneview_data.json)")
    p.add_argument("--force", action="store_true",
                   help="allow overwriting data/processed/oneview_data.json with non-raw data")
    p.set_defaults(func=cmd_build_data)

    p = sub.add_parser("build-dashboard", help="oneview_data.json -> dashboard HTML")
    p.add_argument("--data-json", default=str(paths.PROCESSED),
                   help="input JSON (default: data/processed/oneview_data.json)")
    p.add_argument("--out", default=str(paths.DIST_DASHBOARD),
                   help="output HTML (default: dist/OneView_Dashboard_Prototype.html)")
    p.add_argument("--banner", default=None, help="optional banner text shown on the dashboard")
    p.add_argument("--sample-banner", action="store_true",
                   help="show the standard synthetic-data notice as the banner")
    p.set_defaults(func=cmd_build_dashboard)

    def pipeline_opts(p, with_data=True):
        if with_data:
            p.add_argument("--data", default=str(paths.DATA_SAMPLE),
                           help="data folder with exports/ and ref/ (default: data/sample)")
        p.add_argument("--run-id", default=None,
                       help="intake folder name out/intake/<run-id> (default: $RUN_DATE or today)")
        p.add_argument("--headed", action="store_true", help="show the browser while the bot works")
        p.add_argument("--port", type=int, default=DEFAULT_POPE_PORT, help="mock POPE port (default: 8765)")
        p.add_argument("--no-browser", action="store_true",
                       help="skip the RPA bot and copy the exports (for machines without Playwright)")

    p = sub.add_parser("pipeline", help="mock POPE -> RPA bot -> transform -> build-data -> build-dashboard")
    pipeline_opts(p)
    p.add_argument("--banner", default=None,
                   help="dashboard banner (default: a synthetic-data notice for sample data)")
    p.set_defaults(func=cmd_pipeline)

    p = sub.add_parser("console", help="live local console (Run now / Test run / Run transform)")
    p.add_argument("--data", default=str(paths.DATA_SAMPLE), help="data folder (default: data/sample)")
    p.add_argument("--port", type=int, default=DEFAULT_CONSOLE_PORT, help="console port (default: 8000)")
    p.add_argument("--pope-port", type=int, default=DEFAULT_POPE_PORT, help="mock POPE port (default: 8765)")
    p.add_argument("--run-id", default=None, help="intake folder name (default: $RUN_DATE or today)")
    p.set_defaults(func=cmd_console)

    p = sub.add_parser("verify", help="rebuild the committed outputs and compare byte for byte")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("demo", help="sample + pipeline (one command for a fresh clone)")
    p.add_argument("--seed", type=int, default=2026, help="sample seed (default: 2026)")
    pipeline_opts(p, with_data=False)
    p.set_defaults(func=cmd_demo)
    return ap


def main(argv=None) -> int:
    safe_stdout()
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except CommandError as e:
        print(f"error: {e}", file=sys.stderr, flush=True)
        return e.code
    except ModuleNotFoundError as e:
        if not (e.name or "").startswith("oneview"):
            raise
        print(f"error: module {e.name} is missing from this checkout", file=sys.stderr, flush=True)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted.", file=sys.stderr, flush=True)
        return 130
