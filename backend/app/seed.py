"""Seeds the synthetic national PHC network from the bundled India districts GeoJSON.

Every district in the GeoJSON becomes a district in the DB (exact name match for the
choropleth). Facilities, beds, staff, stock and 90 days of consumption history are
generated deterministically from a fixed seed so demos are reproducible.
"""
import json
import math
import random
import zlib
from datetime import datetime, timedelta

from .config import GEOJSON_PATH, HIST_DAYS
from .data.drugs import DRUGS
from .data.states import STATES
from .db import db

RNG_SEED = 20260815


def _ring_centroid(rings):
    xs = []
    ys = []
    for ring in rings:
        for x, y in ring:
            xs.append(x)
            ys.append(y)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def _feature_centroid(geom):
    if geom["type"] == "Polygon":
        return _ring_centroid(geom["coordinates"])
    if geom["type"] == "MultiPolygon":
        # centroid of the largest polygon (by point count) keeps small islands sane
        best = max(geom["coordinates"], key=len)
        return _ring_centroid(best)
    raise ValueError(f"unsupported geometry {geom['type']}")


def load_districts():
    raw = json.loads(GEOJSON_PATH.read_text(encoding="utf-8"))
    out = []
    seen = set()
    for f in raw["features"]:
        p = f["properties"]
        name = p.get("district")
        st_nm = p.get("st_nm")
        if not name or st_nm not in STATES:
            continue
        key = (st_nm, name)
        if key in seen:
            continue
        seen.add(key)
        lng, lat = _feature_centroid(f["geometry"])
        out.append({"state": st_nm, "name": name, "lat": round(lat, 4), "lng": round(lng, 4)})
    return out


def seed(conn) -> None:
    rng = random.Random(RNG_SEED)
    now = datetime.utcnow()

    conn.execute("DELETE FROM states")
    conn.execute("DELETE FROM districts")
    conn.execute("DELETE FROM facilities")
    conn.execute("DELETE FROM stock")
    conn.execute("DELETE FROM history")
    conn.execute("DELETE FROM alerts")
    conn.execute("DELETE FROM transfers")

    for name, (code, region) in STATES.items():
        conn.execute("INSERT INTO states(code,name,region) VALUES(?,?,?)", (code, name, region))

    districts = load_districts()
    fid = 0
    hist_start = now - timedelta(days=HIST_DAYS)

    for d_idx, d in enumerate(districts):
        state_code = STATES[d["state"]][0]
        # population: lognormal-ish spread, NE/hilly smaller; deterministic per district name
        h = zlib.crc32(d["state"].encode()) & 0xFFFF
        base_pop = rng.uniform(0.6, 2.6) * (1.4 if h % 3 == 0 else 1.0)
        population = int(base_pop * rng.choice([90_000, 140_000, 220_000, 320_000]))
        cur = conn.execute(
            "INSERT INTO districts(name,state_code,lat,lng,population) VALUES(?,?,?,?,?)",
            (d["name"], state_code, d["lat"], d["lng"], population),
        )
        did = cur.lastrowid

        # facility mix per district: 1 DH, 1-2 CHC, 5-9 PHC scaled by population
        n_phc = max(3, min(9, int(population / 55_000)))
        mix = [("DH", 1)] + ([("CHC", 1)] if population > 150_000 else []) + ([("CHC", 2)] if population > 260_000 else []) + [("PHC", n_phc)]
        for ftype, count in mix:
            for i in range(count):
                fid += 1
                jitter = lambda span: rng.uniform(-span, span)  # noqa: E731
                pop_covered = {
                    "DH": int(population * rng.uniform(0.28, 0.42)),
                    "CHC": int(population * rng.uniform(0.10, 0.16)),
                    "PHC": int(population * rng.uniform(0.025, 0.05)),
                }[ftype]
                beds = {"DH": rng.randint(60, 160), "CHC": rng.randint(18, 40), "PHC": rng.randint(4, 12)}[ftype]
                docs = {"DH": rng.randint(8, 22), "CHC": rng.randint(3, 7), "PHC": rng.randint(1, 3)}[ftype]
                nurses = {"DH": rng.randint(16, 45), "CHC": rng.randint(6, 14), "PHC": rng.randint(2, 5)}[ftype]
                pharma = {"DH": rng.randint(4, 9), "CHC": rng.randint(2, 3), "PHC": 1}[ftype]
                occ = int(beds * rng.uniform(0.45, 0.85))
                att = rng.uniform(0.78, 0.99)
                fname = f"{ftype} {d['name']}"
                if count > 1 and i > 1:
                    fname += f" #{i}"
                conn.execute(
                    """INSERT INTO facilities(id,name,type,district_id,state_code,lat,lng,
                       population_covered,beds_total,beds_occupied,
                       doctors_sanctioned,doctors_present,nurses_sanctioned,nurses_present,
                       pharmacists_sanctioned,pharmacists_present,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        fid, fname, ftype, did, state_code,
                        round(d["lat"] + jitter(0.25), 4), round(d["lng"] + jitter(0.25), 4),
                        pop_covered, beds, occ,
                        docs, max(0, int(docs * att)), nurses, max(0, int(nurses * att)), pharma, max(0, int(pharma * att)),
                        now.isoformat(timespec="seconds"),
                    ),
                )

                # per-drug baseline daily demand and history
                for drug in DRUGS:
                    rate = drug["base_daily_per_10k"] * pop_covered / 10_000.0
                    rate *= rng.uniform(0.75, 1.35)
                    series = []
                    for day in range(HIST_DAYS):
                        date = hist_start + timedelta(days=day)
                        wk = 0.92 + 0.16 * math.sin(2 * math.pi * date.weekday() / 7)
                        season = 1.0 + 0.18 * math.sin(2 * math.pi * (date.timetuple().tm_yday / 365))
                        val = rate * wk * season * rng.gauss(1.0, 0.09)
                        series.append(max(0, round(val)))
                    conn.execute(
                        "INSERT INTO history(facility_id,drug_code,series) VALUES(?,?,?)",
                        (fid, drug["code"], ",".join(map(str, series))),
                    )
                    last14 = sum(series[-14:]) / 14.0
                    on_hand = int(last14 * rng.uniform(6.0, 55.0))   # wide spread -> some already short
                    reorder = int(last14 * rng.uniform(11, 15))
                    conn.execute(
                        "INSERT INTO stock(facility_id,drug_code,on_hand,reorder_level,updated_at) VALUES(?,?,?,?,?)",
                        (fid, drug["code"], on_hand, reorder, now.isoformat(timespec="seconds")),
                    )

    conn.execute(
        "INSERT OR REPLACE INTO meta(key,value) VALUES('seeded_at',?)",
        (now.isoformat(timespec="seconds"),),
    )
