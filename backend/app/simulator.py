"""Live network simulator.

Every TICK_SECONDS of wall clock advances the national picture by HOURS_PER_TICK
of simulated time: consumption accrues against stock, days roll into history,
bed occupancy and staff attendance drift, supply deliveries arrive, outbreaks
ignite and burn out. Forecasts and early warnings are recomputed after each tick.
"""
import math
import random
from datetime import timedelta

from .config import HIST_DAYS, HOURS_PER_TICK
from .core.state import (
    RT,
    Outbreak,
    footfall_multiplier_for,
    outbreak_multiplier_for,
)
from .data.drugs import OUTBREAKS
from .db import db
from .ml.forecaster import rebuild_forecasts
from .services.alerts import regenerate_alerts

FLUSH_EVERY_TICKS = 20


def _consume_tick(frac: float) -> None:
    rng = RT.rng
    date = RT.sim_time.date()
    wd_factor_base = 0.92 + 0.16 * math.sin(2 * math.pi * date.weekday() / 7)
    districts = RT.f_district
    pos_by_fid = RT.f_pos

    for key, series in RT.history.items():
        fid, drug = key
        rate = sum(series[-14:]) / 14.0
        mult = outbreak_multiplier_for(districts[pos_by_fid[fid]], drug)
        ff = 1.0 + 0.35 * (footfall_multiplier_for(districts[pos_by_fid[fid]]) - 1.0)
        expected = rate * frac * wd_factor_base * mult * min(ff, 1.8)
        consumed = int(expected)
        frac_part = expected - consumed
        if rng.random() < frac_part:
            consumed += 1
        if consumed <= 0:
            continue
        cur = RT.stock.get(key, 0)
        RT.stock[key] = max(0, cur - consumed)
        RT.pending[key] += consumed


def _roll_day(conn) -> None:
    """Commit yesterday's accrued consumption into history; refresh staff/beds."""
    rng = RT.rng
    for key, pend in list(RT.pending.items()):
        series = RT.history[key]
        series.append(max(0, round(pend)))
        if len(series) > HIST_DAYS:
            del series[: len(series) - HIST_DAYS]
        RT.pending[key] = 0.0

    # supply deliveries landing today
    now_t = RT.sim_time
    arrived = [d for d in RT.deliveries if d["due"] <= now_t]
    if arrived:
        for d in arrived:
            k = (d["fid"], d["drug"])
            RT.stock[k] = RT.stock.get(k, 0) + d["qty"]
        RT.deliveries = [d for d in RT.deliveries if d["due"] > now_t]

    # reorder sweep: shorted facilities get a replenishment order with pipeline delay
    scheduled = {(d["fid"], d["drug"]) for d in RT.deliveries}
    for key, on_hand in list(RT.stock.items()):
        if on_hand >= RT.reorder.get(key, 10**9):
            continue
        if key in scheduled or rng.random() > 0.22:
            continue
        RT.deliveries.append({
            "fid": key[0], "drug": key[1],
            "qty": int(RT.reorder[key] * rng.uniform(1.4, 2.2)),
            "due": now_t + timedelta(days=rng.uniform(2, 6)),
        })
        scheduled.add(key)

    _refresh_facility_stats(conn)


def _refresh_facility_stats(conn) -> None:
    """Daily re-roll of attendance + bed occupancy; persisted straight to SQLite."""
    rng = RT.rng
    rows = conn.execute(
        "SELECT id,beds_total,beds_occupied,doctors_sanctioned,nurses_sanctioned,"
        "pharmacists_sanctioned,district_id FROM facilities"
    ).fetchall()
    upd_att, upd_beds = [], []
    hot_districts = {ob.district_id for ob in RT.outbreaks}
    for r in rows:
        strain = 0.06 if r["district_id"] in hot_districts else 0.0
        att = min(1.0, max(0.52, rng.gauss(0.88 - strain, 0.07)))
        upd_att.append((
            max(0, round(r["doctors_sanctioned"] * att)),
            max(0, round(r["nurses_sanctioned"] * att)),
            max(0, round(r["pharmacists_sanctioned"] * att)),
            r["id"],
        ))
        ff = footfall_multiplier_for(r["district_id"])
        drift = rng.randint(-2, 2) + int((ff - 1.0) * r["beds_total"] * 0.08)
        occ = min(r["beds_total"], max(0, r["beds_occupied"] + drift))
        upd_beds.append((occ, r["id"]))
    conn.executemany(
        "UPDATE facilities SET doctors_present=?,nurses_present=?,pharmacists_present=? WHERE id=?",
        upd_att,
    )
    conn.executemany("UPDATE facilities SET beds_occupied=? WHERE id=?", upd_beds)


def _step_outbreaks() -> None:
    rng = RT.rng
    now_t = RT.sim_time
    RT.outbreaks = [ob for ob in RT.outbreaks if ob.ends > now_t]
    if len(RT.outbreaks) < 6 and rng.random() < 0.02 and RT.district_meta:
        did = rng.choice(list(RT.district_meta.keys()))
        kind = rng.choice(list(OUTBREAKS.keys()))
        lo, hi = OUTBREAKS[kind]["days"]
        meta = RT.district_meta[did]
        RT.outbreaks.append(Outbreak(kind, did, meta["state"], now_t, now_t + timedelta(days=rng.uniform(lo, hi))))
    for ob in RT.outbreaks:
        span = (ob.ends - ob.started).total_seconds()
        t = (now_t - ob.started).total_seconds() / max(span, 1.0)
        ob.intensity = math.sin(min(max(t, 0.0), 1.0) * math.pi) ** 0.7


def trigger_outbreak(district_id: int | None = None, kind: str | None = None) -> dict:
    if kind not in OUTBREAKS:
        kind = RT.rng.choice(list(OUTBREAKS.keys()))
    if district_id is None or district_id not in RT.district_meta:
        existing = {ob.district_id for ob in RT.outbreaks}
        candidates = [d for d in RT.district_meta if d not in existing]
        district_id = RT.rng.choice(candidates)
    lo, hi = OUTBREAKS[kind]["days"]
    meta = RT.district_meta[district_id]
    ob = Outbreak(kind, district_id, meta["state"], RT.sim_time, RT.sim_time + timedelta(days=RT.rng.uniform(lo, hi)))
    RT.outbreaks.append(ob)
    return {"kind": kind, "district_id": district_id, "district": meta["name"], "state_code": meta["state"]}


def tick(force_flush: bool = False) -> dict:
    with RT.lock:
        prev_date = RT.sim_time.date()
        RT.sim_time += timedelta(hours=HOURS_PER_TICK)
        RT.tick_count += 1

        _consume_tick(HOURS_PER_TICK / 24.0)
        rolled = False
        if RT.sim_time.date() != prev_date:
            rolled = True
            with db() as conn:
                _roll_day(conn)
        _step_outbreaks()

        rebuild_forecasts()
        stats = regenerate_alerts()

        flush_due = force_flush or RT.tick_count % FLUSH_EVERY_TICKS == 0
        if flush_due:
            with db() as conn:
                RT.flush(conn)

        return {
            "tick": RT.tick_count,
            "sim_time": RT.sim_time.isoformat(timespec="seconds"),
            "rolled_day": rolled,
            "outbreaks": len(RT.outbreaks),
            **stats,
        }
