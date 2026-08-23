import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
DATA_DIR = BASE_DIR / "data"
GEOJSON_PATH = BASE_DIR / "app" / "data" / "india_districts.geojson"


def _resolve_db_path() -> Path:
    env = os.environ.get("DB_PATH")
    if env:
        return Path(env)
    candidate = DATA_DIR / "asclepius.db"
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        probe = candidate.parent / ".write_probe"
        probe.touch()
        probe.unlink()
        return candidate
    except OSError:                     # read-only FS (e.g. Vercel lambdas)
        return Path(tempfile.gettempdir()) / "asclepius.db"


DB_PATH = _resolve_db_path()

HIST_DAYS = 90                             # daily consumption buckets retained per series
TICK_SECONDS = 8                           # wall-clock seconds per simulator tick
HOURS_PER_TICK = 3                         # simulated hours advanced per tick

# alert thresholds (days of cover)
COVER_CRITICAL = 3
COVER_HIGH = 7
COVER_WATCH = 10

# redistribution policy
DONOR_MIN_COVER = 21                       # donor must retain >= 21 days of stock
RECEIVER_MAX_COVER = 7                     # receiver only eligible below this
MAX_TRANSFER_RADIUS_KM = 250
TRANSFER_SPEED_KMH = 38                    # avg road speed for ambulance/goods van
HANDLING_HOURS = 6
