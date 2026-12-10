"""OneView: campaign reporting prototype (dashboard builder + data pipeline).

Run ``python3 oneview.py --help`` from the repository root for the commands.
"""

import sys

if sys.version_info < (3, 10):   # stop cleanly for tests and `python -m` entry points too
    raise SystemExit("OneView needs Python 3.10 or newer (found %d.%d)." % sys.version_info[:2])

__version__ = "1.0.0"
