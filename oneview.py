#!/usr/bin/env python3
"""OneView command line. Run ``python3 oneview.py --help`` for the commands."""
import sys

if sys.version_info < (3, 10):
    sys.exit("OneView needs Python 3.10 or newer (found %d.%d)." % sys.version_info[:2])

from oneview.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
