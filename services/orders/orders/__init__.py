"""AquaSave single-product checkout; importing this package performs no I/O."""

# Support the source checkout as well as the packaged /app layout.
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).resolve().parents[2]))
