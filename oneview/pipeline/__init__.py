"""Data pipeline prototype: mock POPE console -> RPA bot -> transform.

- ``mock_pope``: a stand-in export console (login + Export CSV buttons, no API).
- ``rpa_bot``: Playwright drives that console and saves every export into
  ``out/intake/<run-id>/``.
- ``transform``: validates the exports and maps them to one long-form table
  (``out/transform/reporting_long.csv``).
- ``demo_console``: a local web console whose buttons run the steps above.

Only ``rpa_bot`` needs a third-party package (Playwright); the rest is stdlib.
"""
from __future__ import annotations

import datetime
import os
import re
import sys

DEFAULT_POPE_PORT = 8765
DEFAULT_CONSOLE_PORT = 8000

_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def default_run_id() -> str:
    """Run id used when none is given: $RUN_DATE if set, else today's local date."""
    return os.environ.get("RUN_DATE") or datetime.date.today().isoformat()


def check_run_id(run_id: str) -> str:
    """Return run_id if it is a safe single folder name, else raise ValueError."""
    if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
        raise ValueError(
            f"invalid run id {run_id!r}: use letters, digits, '.', '_' or '-' "
            "(max 64 characters, no slashes), for example 2026-08-13"
        )
    return run_id


def safe_stdout() -> None:
    """Never crash on a character the console cannot show (e.g. a cp1252 pipe on Windows)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def ensure_port_free(port: int, host: str = "127.0.0.1") -> None:
    """Raise OSError if something already answers on host:port.

    SO_REUSEADDR lets macOS bind 127.0.0.1:P while another server listens on
    0.0.0.0:P, so a bind alone does not prove the port is free. port 0 is skipped.
    """
    import socket
    if not port:
        return
    try:
        with socket.create_connection((host, port), timeout=0.3):
            pass
    except OSError:
        return
    raise OSError(f"port {port} is already in use")
