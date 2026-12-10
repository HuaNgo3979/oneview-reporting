"""Repository paths and shared file names.

Every path is derived from this file's location, so the commands work from any
working directory and on any OS. Nothing here creates folders.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DATA_SAMPLE = ROOT / "data" / "sample"      # synthetic data (generated, gitignored)
DATA_RAW = ROOT / "data" / "raw"            # DiDi's extract as CSV (local only, gitignored)
PROCESSED = ROOT / "data" / "processed" / "oneview_data.json"
TEMPLATE = ROOT / "dashboard" / "template.html"
SITE_DASHBOARD = ROOT / "site" / "OneView_Dashboard_Prototype.html"

OUT = ROOT / "out"                          # generated, gitignored
DIST = ROOT / "dist"                        # generated, gitignored
INTAKE = OUT / "intake"                     # RPA bot drop folder: out/intake/<run-id>/
LOGS = OUT / "logs"
TRANSFORM_OUT = OUT / "transform"           # transform outputs (reporting_long.csv, ...)
PIPELINE_DATA_JSON = OUT / "oneview_data.json"
DIST_DASHBOARD = DIST / "OneView_Dashboard_Prototype.html"   # build-dashboard (stage 2)
DEMO_DASHBOARD = DIST / "OneView_Dashboard_Demo.html"        # pipeline / demo output
MOCKUPS = ROOT / "mockups"

# A data folder (data/sample or data/raw) holds two sub-folders.
EXPORTS_SUBDIR = "exports"
REF_SUBDIR = "ref"

# The six exports the mock POPE console serves, keyed by its Export button id.
EXPORT_FILES = {
    "email": "pope_communications_export.csv",
    "push": "pope_push_export.csv",
    "sms": "pope_sms_export.csv",
    "inapp": "inapp_ads_promozone_export.csv",
    "promo": "promocode_redemptions_export.csv",
    "push_hourly": "pope_push_hourly_export.csv",
}

REF_FILES = ("canvas_lookup.csv", "canvasid_cities.csv")


def rel(path) -> str:
    """Show a path relative to the repository root when it is inside it.

    Used for messages and reports so no absolute (user-specific) path is printed
    into generated files.
    """
    p = Path(path)
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return p.as_posix()
