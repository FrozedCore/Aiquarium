"""Shared test helpers. Import this module first in every test module.

It puts ``src/`` on ``sys.path`` so the tests run without installing the package.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

PRESETS_DIR = ROOT / "presets"
