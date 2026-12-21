"""Compute per-page diagnostics in a child process with the backend's own measure()+route().

    python -m src.api.pagediag <pdf> <out.json>
"""

from __future__ import annotations

import sys

from src.api.studio import _compute_pages

if __name__ == "__main__":
    _compute_pages(sys.argv[1], sys.argv[2])
