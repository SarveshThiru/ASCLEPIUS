"""Test harness.

Redirects SQLite to a throwaway file *before* app modules are imported, then
builds a tiny deterministic network (5 facilities, 2 states, 3 districts,
2 drugs) and mirrors it into the in-memory runtime. An autouse fixture resets
the world to baseline before every test so modules never interfere.
"""
import sys
import tempfile
from datetime import datetime
from pathlib import Path

TMP_DIR = Path(tempfile.mkdtemp(prefix="asclepius-tests-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.config as cfg  # noqa: E402  (must precede any other app import)

cfg.DB_PATH = TMP_DIR / "test.db"

import pytest  # noqa: E402

HIST_DAYS = cfg.HIST_DAYS
BASE_RATE = 10          # flat units/day consumption baked into every series
BASE_STOCK = 500        # -> ~50 days of cover everywhere at baseline
REORDER = 300
SIM_NOW = datetime(2026, 8, 10, 12, 0, 0)

DRUG_A, DRUG_B = "ORS", "ZN50"          # affinity-free pair: no outbreak coupling needed
DRUGS = [DRUG_A, DRUG_B]

STATES = [("KA", "Karnataka", "south"), ("MH", "Maharashtra", "west")]
DISTRICTS = [
    (101, "Bengaluru Urban", "KA", 12.97, 77.59, 9_600_000),
    (201, "Mumbai City",     "MH", 18.96, 72.82, 3_100_000),
    (202, "Pune",            "MH", 18.52, 73.86, 9_400_000),
]
# fid, name, type, district_id, state, lat, lng
FACILITIES = [
    (1, "DH Baseline Central", "DH",  101, "KA", 12.97, 77.59),
    (2, "CHC Near Donor",      "CHC", 101, "KA", 13.03, 77.68),   # ~13 km from fid 1
    (3, "PHC Surge Watch",     "PHC", 101, "KA", 12.85, 77.45),
    (4, "DH Stress Test",      "DH",  202, "MH", 18.52, 73.86),
    (5, "PHC Far East",        "PHC", 201, "MH", 26.14, 91.73),   # ~1900 km from any donor
]


def _series(rate=BASE_RATE):
    return [rate] * HIST_DAYS


@pytest.fixture(scope="session")
def rt():
    from app.db import db, init_db
    from app.core.state import RT

    init_db()
    with db() as c:
        c.executemany("INSERT INTO states(code,name,region) VALUES(?,?,?)", STATES)
        c.executemany(
            "INSERT INTO districts(id,name,state_code,lat,lng,population) VALUES(?,?,?,?,?,?)",
            DISTRICTS,
        )
        c.executemany(
            """INSERT INTO facilities(id,name,type,district_id,state_code,lat,lng,
               population_covered,beds_total,beds_occupied,
               doctors_sanctioned,doctors_present,nurses_sanctioned,nurses_present,
               pharmacists_sanctioned,pharmacists_present,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,60,10,9,20,18,4,3,?)""",
            [(fid, name, typ, did, st, lat, lng, 50_000, 100, SIM_NOW.isoformat(timespec="seconds"))
             for fid, name, typ, did, st, lat, lng in FACILITIES],
        )
        c.executemany(
            "INSERT INTO stock(facility_id,drug_code,on_hand,reorder_level,updated_at) VALUES(?,?,?,?,?)",
            [(fid, drug, BASE_STOCK, REORDER, SIM_NOW.isoformat(timespec="seconds"))
             for fid, *_ in FACILITIES for drug in DRUGS],
        )
        c.executemany(
            "INSERT INTO history(facility_id,drug_code,series) VALUES(?,?,?)",
            [(fid, drug, ",".join(map(str, _series()))) for fid, *_ in FACILITIES for drug in DRUGS],
        )
        c.executemany("INSERT INTO meta(key,value) VALUES(?,?)",
                      [("seeded_at", "tests"), ("sim_time", SIM_NOW.isoformat(timespec="seconds"))])

    RT.load_or_seed()
    assert RT.sim_time is not None
    return RT


@pytest.fixture()
def reset_world(rt):
    """Return the whole simulation to the pristine baseline."""
    def _reset():
        rt.lock.acquire()
        try:
            rt.outbreaks.clear()
            rt.deliveries.clear()
            rt.tick_count = 0
            rt.sim_time = SIM_NOW
            rt.rng.seed(777)
            for key in rt.history:
                rt.history[key] = _series()
                rt.pending[key] = 0.0
            for key in rt.stock:
                rt.stock[key] = BASE_STOCK
        finally:
            rt.lock.release()

        from app.db import db
        ts = SIM_NOW.isoformat(timespec="seconds")
        with db() as c:
            c.execute("DELETE FROM alerts")
            c.execute("DELETE FROM transfers")
            c.execute("UPDATE facilities SET beds_occupied=60, doctors_present=9,"
                      " nurses_present=18, pharmacists_present=3")
            c.execute("UPDATE stock SET on_hand=?", (BASE_STOCK,))
            c.execute("UPDATE meta SET value=? WHERE key='sim_time'", (ts,))

        from app.ml.forecaster import rebuild_forecasts
        from app.services.alerts import regenerate_alerts
        rebuild_forecasts()
        regenerate_alerts()

    _reset()
    return _reset
