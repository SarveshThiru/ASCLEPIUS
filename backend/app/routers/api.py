from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query

from ..core.state import RT, districts_with_outbreak
from ..data.drugs import DRUGS, OUTBREAKS
from ..db import db
from ..ml.federated import federation_status, run_federation
from ..ml.forecaster import get_forecast, rebuild_forecasts
from ..services import metrics
from ..services.alerts import regenerate_alerts
from ..services.redistribution import execute_transfers, generate_plan
from ..simulator import tick, trigger_outbreak

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- overview / map
@router.get("/overview")
def overview():
    return metrics.overview()


@router.get("/map/districts")
def map_districts():
    return {"districts": metrics.district_risk_table(), "outbreaks": districts_with_outbreak()}


@router.get("/states")
def states():
    rows = {r["state_code"]: r for r in metrics.state_rows()}
    out = []
    with db() as conn:
        for r in conn.execute("SELECT code,name,region FROM states ORDER BY name"):
            d = dict(r)
            d.update(rows.get(r["code"], {}))
            out.append(d)
    return {"states": out}


@router.get("/drugs")
def drugs():
    agg: dict[str, dict] = {}
    for (fid, drug), fc in RT.forecasts.items():
        a = agg.setdefault(drug, {"n": 0, "at_risk": 0, "stockout": 0, "cover_sum": 0.0})
        a["n"] += 1
        a["cover_sum"] += min(fc["cover"], 90)
        if fc["cover"] < 3:
            a["stockout"] += 1
        if fc["cover"] < 7:
            a["at_risk"] += 1
    out = []
    for d in DRUGS:
        a = agg.get(d["code"], {"n": 0, "at_risk": 0, "stockout": 0, "cover_sum": 0.0})
        out.append({
            **d,
            "facilities": a["n"],
            "at_risk": a["at_risk"],
            "stockouts": a["stockout"],
            "avg_cover_days": round(a["cover_sum"] / a["n"], 1) if a["n"] else None,
        })
    return {"drugs": out}


@router.get("/districts")
def districts(state: str | None = None):
    where, args = [], []
    if state:
        where.append("state_code=?")
        args.append(state)
    wsql = ("WHERE " + " AND ".join(where)) if where else ""
    with db() as conn:
        rows = conn.execute(f"SELECT id,name,state_code FROM districts {wsql} ORDER BY name", args).fetchall()
    return {"districts": [dict(r) for r in rows]}


# ---------------------------------------------------------------- facilities
@router.get("/facilities")
def facilities(
    state: str | None = None,
    district: int | None = None,
    type: str | None = None,
    q: str | None = None,
    risky_only: bool = False,
    limit: int = Query(50, le=300),
    offset: int = 0,
):
    worst = metrics.at_risk_by_facility() if risky_only else {}
    where, args = ["1=1"], []
    if state:
        where.append("f.state_code=?")
        args.append(state)
    if district:
        where.append("f.district_id=?")
        args.append(district)
    if type:
        where.append("f.type=?")
        args.append(type)
    if q:
        where.append("(f.name LIKE ? OR d.name LIKE ?)")
        args += [f"%{q}%", f"%{q}%"]
    wsql = " AND ".join(where)

    with db() as conn:
        if risky_only:
            rows = conn.execute(
                f"""SELECT f.id,f.name,f.type,f.lat,f.lng,f.beds_total,f.beds_occupied,
                           f.doctors_sanctioned,f.doctors_present,f.nurses_sanctioned,f.nurses_present,
                           f.pharmacists_sanctioned,f.pharmacists_present,
                           d.name AS district,d.id AS district_id,f.state_code,s.name AS state_name
                    FROM facilities f JOIN districts d ON d.id=f.district_id JOIN states s ON s.code=f.state_code
                    WHERE {wsql} ORDER BY f.id""",
                args,
            ).fetchall()
            items, total = [], 0
            for r in rows:
                if r["id"] not in worst:
                    continue
                total += 1
                if not (offset <= total - 1 < offset + limit):
                    continue
                item = dict(r)
                item["worst_cover"] = worst[r["id"]]["worst_cover"]
                item["worst_drug"] = worst[r["id"]]["worst_drug"]
                items.append(item)
            return {"total": total, "items": items[:limit], "offset": offset}

        total = conn.execute(
            f"SELECT COUNT(*) c FROM facilities f JOIN districts d ON d.id=f.district_id WHERE {wsql}", args
        ).fetchone()["c"]
        rows = conn.execute(
            f"""SELECT f.id,f.name,f.type,f.lat,f.lng,f.beds_total,f.beds_occupied,
                       f.doctors_sanctioned,f.doctors_present,f.nurses_sanctioned,f.nurses_present,
                       f.pharmacists_sanctioned,f.pharmacists_present,
                       d.name AS district,d.id AS district_id,f.state_code,s.name AS state_name
                FROM facilities f JOIN districts d ON d.id=f.district_id JOIN states s ON s.code=f.state_code
                WHERE {wsql} ORDER BY f.id LIMIT ? OFFSET ?""",
            args + [limit, offset],
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        sanctioned = r["doctors_sanctioned"] + r["nurses_sanctioned"] + r["pharmacists_sanctioned"]
        present = r["doctors_present"] + r["nurses_present"] + r["pharmacists_present"]
        item["attendance"] = round(present / sanctioned, 3) if sanctioned else None
        item["bed_occupancy"] = round(r["beds_occupied"] / r["beds_total"], 3) if r["beds_total"] else None
        items.append(item)

    return {"total": total, "items": items[:limit], "offset": offset}


@router.get("/facilities/{fid}")
def facility_detail(fid: int):
    with db() as conn:
        fac = conn.execute(
            """SELECT f.*, d.name AS district, d.population AS district_population, s.name AS state_name
               FROM facilities f JOIN districts d ON d.id=f.district_id JOIN states s ON s.code=f.state_code
               WHERE f.id=?""",
            (fid,),
        ).fetchone()
    if not fac:
        raise HTTPException(404, "facility not found")
    detail = dict(fac)
    sanctioned = fac["doctors_sanctioned"] + fac["nurses_sanctioned"] + fac["pharmacists_sanctioned"]
    present = fac["doctors_present"] + fac["nurses_present"] + fac["pharmacists_present"]
    detail["attendance"] = round(present / sanctioned, 3) if sanctioned else None

    drug_names = {d["code"]: d for d in DRUGS}
    stock_rows = []
    for d in DRUGS:
        key = (fid, d["code"])
        fc = get_forecast(fid, d["code"])
        stock_rows.append({
            "drug_code": d["code"],
            "drug_name": d["name"],
            "unit": d["unit"],
            "on_hand": RT.stock.get(key, 0),
            "reorder_level": RT.reorder.get(key),
            "fc7": fc["fc7"] if fc else None,
            "cover": round(fc["cover"], 1) if fc else None,
            "trend": fc["trend"] if fc else None,
            "surge": fc["surge"] if fc else False,
            "in_transit": sum(x["qty"] for x in RT.deliveries if x["fid"] == fid and x["drug"] == d["code"]),
        })
    with db() as conn:
        alerts = [dict(a) for a in conn.execute(
            "SELECT * FROM alerts WHERE status='OPEN' AND facility_id=? ORDER BY CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END", (fid,)
        )]
    detail["stock"] = stock_rows
    detail["open_alerts"] = alerts
    return detail


@router.get("/facilities/{fid}/series/{drug}")
def facility_series(fid: int, drug: str):
    hist = RT.history.get((fid, drug))
    if hist is None:
        raise HTTPException(404, "series not found")
    fc = get_forecast(fid, drug)
    end = RT.sim_time.date()
    dates_hist = [(end - timedelta(days=len(hist) - 1 - i)).isoformat() for i in range(len(hist))]
    dates_fc = [(end + timedelta(days=i + 1)).isoformat() for i in range(14)]
    return {
        "history": {"dates": dates_hist, "values": hist},
        "forecast": {"dates": dates_fc, "values": (fc or {}).get("fc14", [])},
        "cover": (fc or {}).get("cover"),
    }


# ---------------------------------------------------------------- alerts
@router.get("/alerts")
def alerts(
    severity: str | None = None,
    state: str | None = None,
    district: int | None = None,
    kind: str | None = None,
    status: str = "OPEN",
    limit: int = Query(150, le=500),
):
    where = ["a.status=?"]
    args = [status]
    if severity:
        where.append("a.severity=?")
        args.append(severity)
    if state:
        where.append("a.state_code=?")
        args.append(state)
    if district:
        where.append("a.district_id=?")
        args.append(district)
    if kind:
        where.append("a.kind=?")
        args.append(kind)
    with db() as conn:
        rows = conn.execute(
            f"""SELECT a.*, f.name AS facility_name, f.type AS facility_type, d.name AS district
                FROM alerts a LEFT JOIN facilities f ON f.id=a.facility_id
                LEFT JOIN districts d ON d.id=a.district_id
                WHERE {' AND '.join(where)}
                ORDER BY CASE a.severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,
                         a.sim_time DESC LIMIT ?""",
            args + [limit],
        ).fetchall()
        counts = {r["severity"]: r["c"] for r in conn.execute(
            "SELECT severity, COUNT(*) c FROM alerts WHERE status='OPEN' GROUP BY severity")}
    return {"items": [dict(r) for r in rows], "counts": counts}


@router.post("/alerts/{alert_id}/ack")
def ack(alert_id: int):
    with db() as conn:
        cur = conn.execute("UPDATE alerts SET status='ACK' WHERE id=? AND status='OPEN'", (alert_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "not open")
    return {"ok": True}


# ---------------------------------------------------------------- redistribution
@router.get("/redistribution")
def redistribution(drug: str | None = None):
    return generate_plan(drug)


@router.post("/redistribution/execute")
def redistribute_execute(payload: dict):
    ids = payload.get("ids")
    drug = payload.get("drug")
    result = execute_transfers(ids=ids, drug_code=drug)
    rebuild_forecasts()
    regenerate_alerts()
    return result


# ---------------------------------------------------------------- federation
@router.get("/federation/status")
def fed_status():
    return federation_status()


@router.post("/federation/run")
def fed_run(payload: dict | None = None):
    rounds = (payload or {}).get("rounds", 5)
    return run_federation(rounds)


# ---------------------------------------------------------------- simulation controls
@router.get("/sim/status")
def sim_status():
    return {
        "tick": RT.tick_count,
        "sim_time": RT.sim_time.isoformat(timespec="seconds") if RT.sim_time else None,
        "deliveries_in_flight": len(RT.deliveries),
        "outbreaks": districts_with_outbreak(),
        "last_tick_alerts": RT.last_alert_stats,
        "outbreak_kinds": [{"kind": k, "label": v["label"]} for k, v in OUTBREAKS.items()],
    }


@router.post("/sim/tick")
def sim_tick():
    return tick(force_flush=False)


@router.post("/sim/outbreak")
def sim_outbreak(payload: dict | None = None):
    p = payload or {}
    district_id = p.get("district_id")
    if not district_id and p.get("state_code"):
        cands = [d for d, m in RT.district_meta.items() if m["state"] == p["state_code"]]
        district_id = RT.rng.choice(cands) if cands else None
    spawned = trigger_outbreak(district_id, p.get("kind"))
    rebuild_forecasts()
    regenerate_alerts()
    return spawned
