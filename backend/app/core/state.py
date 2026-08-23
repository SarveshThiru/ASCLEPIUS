"""In-memory runtime state shared by simulator, ML services and routers.

SQLite remains the source of truth across restarts; this module mirrors the hot
data (consumption histories, stock levels, forecasts) in memory so each 8-second
simulation tick stays fast, flushing back to disk periodically.
"""
import random
import threading
from datetime import datetime

import numpy as np

from ..config import DB_PATH
from ..data.drugs import DRUG_BY_CODE, OUTBREAKS
from ..db import db, get_meta, init_db, set_meta
from ..seed import seed as seed_db


class Outbreak:
    __slots__ = ("kind", "district_id", "state_code", "started", "ends", "intensity")

    def __init__(self, kind, district_id, state_code, started, ends):
        self.kind = kind
        self.district_id = district_id
        self.state_code = state_code
        self.started = started
        self.ends = ends
        self.intensity = 1.0


class Runtime:
    def __init__(self):
        self.lock = threading.RLock()
        self.sim_time: datetime | None = None
        self.tick_count = 0
        self.rng = random.Random(777)

        self.history: dict[tuple[int, str], list[int]] = {}
        self.stock: dict[tuple[int, str], int] = {}
        self.reorder: dict[tuple[int, str], int] = {}
        self.pending: dict[tuple[int, str], float] = {}
        self.forecasts: dict[tuple[int, str], dict] = {}

        # facility index arrays (parallel, ordered by fid)
        self.fids: np.ndarray | None = None          # int64 [F]
        self.f_district: np.ndarray | None = None    # int64 [F]
        self.f_state: list[str] = []
        self.f_type: list[str] = []
        self.f_name: list[str] = []
        self.f_lat: np.ndarray | None = None         # float64 [F]
        self.f_lng: np.ndarray | None = None
        self.f_pos: dict[int, int] = {}              # fid -> row index
        self.district_meta: dict[int, dict] = {}
        self.district_facilities: dict[int, list[int]] = {}

        self.outbreaks: list[Outbreak] = []
        self.deliveries: list[dict] = []             # pending supply deliveries
        self.last_alert_stats = {"created": 0, "closed": 0}

    # ------------------------------------------------------------------
    def load_or_seed(self):
        conn = init_db()
        with self.lock:
            seeded = get_meta(conn, "seeded_at")
            if not seeded:
                seed_db(conn)
                conn.commit()
            self._load_indexes(conn)
            self._load_caches(conn)
            st = get_meta(conn, "sim_time")
            self.sim_time = datetime.fromisoformat(st) if st else datetime.utcnow()
            if self.sim_time.tzinfo is not None:
                self.sim_time = self.sim_time.replace(tzinfo=None)

    def _load_indexes(self, conn):
        facs = conn.execute(
            "SELECT id,district_id,state_code,type,name,lat,lng FROM facilities ORDER BY id"
        ).fetchall()
        n = len(facs)
        fids = np.empty(n, dtype=np.int64)
        fdistrict = np.empty(n, dtype=np.int64)
        flat = np.empty(n, dtype=np.float64)
        flng = np.empty(n, dtype=np.float64)
        fstate: list[str] = []
        ftype: list[str] = []
        fname: list[str] = []
        for i, r in enumerate(facs):
            fids[i] = r["id"]
            fdistrict[i] = r["district_id"]
            flat[i] = r["lat"]
            flng[i] = r["lng"]
            fstate.append(r["state_code"])
            ftype.append(r["type"])
            fname.append(r["name"])
            self.f_pos[r["id"]] = i
        self.fids = fids
        self.f_district = fdistrict
        self.f_lat = flat
        self.f_lng = flng
        self.f_state = fstate
        self.f_type = ftype
        self.f_name = fname

        self.district_meta.clear()
        self.district_facilities.clear()
        for r in conn.execute("SELECT id,name,state_code,lat,lng,population FROM districts"):
            self.district_meta[r["id"]] = {
                "id": r["id"], "name": r["name"], "state": r["state_code"],
                "lat": r["lat"], "lng": r["lng"], "population": r["population"],
            }
        for i, did in enumerate(fdistrict.tolist()):
            self.district_facilities.setdefault(did, []).append(i)

    def _load_caches(self, conn):
        self.history.clear()
        self.stock.clear()
        self.reorder.clear()
        self.pending.clear()
        for r in conn.execute("SELECT facility_id, drug_code, series FROM history"):
            self.history[(r["facility_id"], r["drug_code"])] = [int(v) for v in r["series"].split(",")]
            self.pending[(r["facility_id"], r["drug_code"])] = 0.0
        for r in conn.execute("SELECT facility_id, drug_code, on_hand, reorder_level FROM stock"):
            self.stock[(r["facility_id"], r["drug_code"])] = r["on_hand"]
            self.reorder[(r["facility_id"], r["drug_code"])] = r["reorder_level"]

    def flush(self, conn=None):
        own = conn is None
        if own:
            conn = init_db()
        with self.lock:
            if self.sim_time is None:
                return
            set_meta(conn, "sim_time", self.sim_time.isoformat(timespec="seconds"))
            now_iso = datetime.utcnow().isoformat(timespec="seconds")
            conn.executemany(
                "INSERT INTO history(facility_id,drug_code,series) VALUES(?,?,?) "
                "ON CONFLICT(facility_id,drug_code) DO UPDATE SET series=excluded.series",
                [(fid, drug, ",".join(map(str, s))) for (fid, drug), s in self.history.items()],
            )
            conn.executemany(
                "UPDATE stock SET on_hand=?, updated_at=? WHERE facility_id=? AND drug_code=?",
                [(q, now_iso, fid, drug) for (fid, drug), q in self.stock.items()],
            )
            conn.commit()

    def facility_ids_in_district(self, district_id: int) -> list[int]:
        return [int(self.fids[i]) for i in self.district_facilities.get(district_id, [])]


RT = Runtime()


def outbreak_multiplier_for(district_id: int, drug_code: str) -> float:
    """Combined demand multiplier from active outbreaks touching a district."""
    m = 1.0
    for ob in RT.outbreaks:
        if ob.district_id != district_id:
            continue
        spec = OUTBREAKS.get(ob.kind)
        if spec and drug_code in spec["drugs"]:
            m *= spec["drugs"][drug_code] * (0.8 + 0.4 * ob.intensity)
    return m


def footfall_multiplier_for(district_id: int) -> float:
    m = 1.0
    for ob in RT.outbreaks:
        if ob.district_id == district_id:
            m *= OUTBREAKS[ob.kind]["footfall"] * (0.85 + 0.3 * ob.intensity)
    return m


def districts_with_outbreak(state_code: str | None = None) -> list[dict]:
    out = []
    for ob in RT.outbreaks:
        meta = RT.district_meta.get(ob.district_id)
        if not meta or (state_code and meta["state"] != state_code):
            continue
        out.append({
            "kind": ob.kind,
            "label": OUTBREAKS[ob.kind]["label"],
            "district_id": ob.district_id,
            "district": meta["name"],
            "state_code": meta["state"],
            "started": ob.started.isoformat(timespec="seconds"),
            "ends": ob.ends.isoformat(timespec="seconds"),
            "intensity": round(ob.intensity, 2),
        })
    return sorted(out, key=lambda o: -o["intensity"])
