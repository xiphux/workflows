"""Entry point: `python3 -I` leaves the script's directory off the path."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from audit.main import dependencies

dependencies()
