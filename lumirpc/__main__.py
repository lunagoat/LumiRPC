"""Entrypoint for `python -m lumirpc` and the `lumirpc` CLI command."""

from __future__ import annotations

import sys

from lumirpc.cli import main

if __name__ == "__main__":
    sys.exit(main())
