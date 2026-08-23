import json
import sqlite3
import threading
from contextlib import contextmanager

from .config import DB_PATH

_conn = None
_lock = threading.Lock()

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
CREATE TABLE IF NOT EXISTS states (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  region TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS districts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  state_code TEXT NOT NULL,
  lat REAL NOT NULL,
  lng REAL NOT NULL,
  population INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_districts_state ON districts(state_code);
CREATE TABLE IF NOT EXISTS facilities (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL,
  district_id INTEGER NOT NULL REFERENCES districts(id),
  state_code TEXT NOT NULL,
  lat REAL NOT NULL,
  lng REAL NOT NULL,
  population_covered INTEGER NOT NULL,
  beds_total INTEGER NOT NULL,
  beds_occupied INTEGER NOT NULL,
  doctors_sanctioned INTEGER NOT NULL,
  doctors_present INTEGER NOT NULL,
  nurses_sanctioned INTEGER NOT NULL,
  nurses_present INTEGER NOT NULL,
  pharmacists_sanctioned INTEGER NOT NULL,
  pharmacists_present INTEGER NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_facilities_state ON facilities(state_code);
CREATE INDEX IF NOT EXISTS idx_facilities_district ON facilities(district_id);
CREATE TABLE IF NOT EXISTS stock (
  facility_id INTEGER NOT NULL,
  drug_code TEXT NOT NULL,
  on_hand INTEGER NOT NULL,
  reorder_level INTEGER NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (facility_id, drug_code)
);
CREATE INDEX IF NOT EXISTS idx_stock_drug ON stock(drug_code);
CREATE TABLE IF NOT EXISTS history (
  facility_id INTEGER NOT NULL,
  drug_code TEXT NOT NULL,
  series TEXT NOT NULL,
  PRIMARY KEY (facility_id, drug_code)
);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dedupe_key TEXT UNIQUE,
  created_at TEXT NOT NULL,
  sim_time TEXT NOT NULL,
  kind TEXT NOT NULL,
  severity TEXT NOT NULL,
  state_code TEXT NOT NULL,
  district_id INTEGER,
  facility_id INTEGER,
  drug_code TEXT,
  message TEXT NOT NULL,
  metric REAL,
  status TEXT NOT NULL DEFAULT 'OPEN'
);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status, severity);
CREATE TABLE IF NOT EXISTS transfers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  drug_code TEXT NOT NULL,
  qty INTEGER NOT NULL,
  from_facility INTEGER NOT NULL,
  to_facility INTEGER NOT NULL,
  distance_km REAL NOT NULL,
  eta_hours REAL NOT NULL,
  crosses_state INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'RECOMMENDED'
);
CREATE TABLE IF NOT EXISTS fl_rounds (
  round INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  participants INTEGER NOT NULL,
  global_mae REAL NOT NULL,
  mean_local_mae REAL NOT NULL,
  worst_local_mae REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS fl_states (
  state_code TEXT NOT NULL,
  local_mae REAL NOT NULL,
  global_mae REAL NOT NULL,
  samples INTEGER NOT NULL,
  last_round INTEGER NOT NULL,
  PRIMARY KEY (state_code)
);
"""


def init_db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        _conn.commit()
    return _conn


@contextmanager
def db():
    conn = init_db()
    with _lock:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn, key, value):
    conn.execute(
        "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def dump_history(series: list[int]) -> str:
    return json.dumps(series, separators=(",", ":"))


def load_history(text: str) -> list[int]:
    return json.loads(text)
