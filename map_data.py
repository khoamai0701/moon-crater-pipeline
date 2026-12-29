"""Where the big map files live: outside the project, so iCloud does not sync them."""
import os
from pathlib import Path

MAP_DATA = Path(os.environ.get("MOON_DATA", Path.home() / "moon-data"))
