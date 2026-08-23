"""Read-side aggregations powering the dashboard APIs."""
from ..config import COVER_HIGH
from ..core.state import RT, districts_with_outbreak
from ..db import db


def _facility_live_stats():
    """(bed_occ, attendance) per facility from SQLite + open alert counts."""
    with db() as conn:
        rows = conn.execute(
            """SELECT id,state_code,district_id,type,
                      beds_total,beds_occupied,
                      doctors_sanctioned+pharmacists_sanctioned+nurses_sanctioned AS sanc,
                      doctors_present+pharmacists_present+nurses_present AS pres
               FROM facilities"""
        ).fetchall()
        open_alerts = {}
        for r in conn.execute(
            "SELECT state_code, severity, COUNT(*) c FROM alerts WHERE status='OPEN' GROUP BY state_code, severity"
        ):
            open_alerts.setdefault(r["state_code"], {})[r["severity"]] = r["c"]
    return rows, open_alerts


def at_risk_by_facility() -> dict[int, dict]:
    """fid -> {worst_cover, worst_drug} across all drugs (cover < COVER_HIGH)."""
    worst: dict[int, dict] = {}
    for (fid, drug), fc in RT.forecasts.items():
        if fc["cover"] >= COVER_HIGH:
            continue
        w = worst.setdefault(fid, {"worst_cover": fc["cover"], "worst_drug": drug})
        if fc["cover"] < w["worst_cover"]:
            w["worst_cover"] = fc["cover"]
            w["worst_drug"] = drug
    return worst


def district_risk_table() -> list[dict]:
    """Risk score per district for the choropleth (0..1)."""
    worst = at_risk_by_facility()
    totals: dict[int, dict] = {}
    for i, did in enumerate(RT.f_district.tolist()):
        t = totals.setdefault(int(did), {"fac": 0})
        t["fac"] += 1

    ob_here = {ob.district_id: ob.intensity for ob in RT.outbreaks}
    out = []
    for did, meta in RT.district_meta.items():
        facs = RT.district_facilities.get(did, [])
        n_at_risk = sum(1 for i in facs if int(RT.fids[i]) in worst)
        share_at_risk = n_at_risk / len(facs) if facs else 0.0
        ob = ob_here.get(did, 0.0)
        risk = min(1.0, 0.75 * share_at_risk + 0.35 * ob)
        out.append({
            "id": did,
            "name": meta["name"],
            "state_code": meta["state"],
            "lat": meta["lat"],
            "lng": meta["lng"],
            "risk": round(risk, 3),
            "n_facilities": len(facs),
            "n_at_risk": n_at_risk,
            "outbreak": ob > 0,
        })
    return out


def state_rows() -> list[dict]:
    rows, open_alerts = _facility_live_stats()
    worst = at_risk_by_facility()
    ob_states: dict[str, int] = {}
    for ob in RT.outbreaks:
        ob_states[ob.state_code] = ob_states.get(ob.state_code, 0) + 1

    agg: dict[str, dict] = {}
    for r in rows:
        a = agg.setdefault(r["state_code"], {
            "state_code": r["state_code"], "facilities": 0,
            "beds_total": 0, "beds_occ": 0, "sanc": 0, "pres": 0, "at_risk_facs": 0,
        })
        a["facilities"] += 1
        a["beds_total"] += r["beds_total"]
        a["beds_occ"] += r["beds_occupied"]
        a["sanc"] += r["sanc"]
        a["pres"] += r["pres"]
        if r["id"] in worst:
            a["at_risk_facs"] += 1

    out = []
    for code, a in agg.items():
        bed_occ = a["beds_occ"] / a["beds_total"] if a["beds_total"] else 0
        att = a["pres"] / a["sanc"] if a["sanc"] else 1
        share = a["at_risk_facs"] / a["facilities"] if a["facilities"] else 0
        alerts = open_alerts.get(code, {})
        sev_score = alerts.get("CRITICAL", 0) * 2 + alerts.get("HIGH", 0) * 1 + alerts.get("MEDIUM", 0) * 0.3
        norm_sev = min(1.0, sev_score / max(6.0, a["facilities"] * 0.12))
        # damp tiny UTs so ranking isn't dominated by 10-facility territories
        scale_damp = 0.8 + 0.2 * min(1.0, a["facilities"] / 40)
        risk = min(1.0, (0.45 * share + 0.2 * bed_occ + 0.15 * (1 - att) + 0.2 * norm_sev + 0.12 * min(1, ob_states.get(code, 0) / 3)) * scale_damp)
        out.append({
            "state_code": code,
            "facilities": a["facilities"],
            "risk": round(risk, 3),
            "bed_occupancy": round(bed_occ, 3),
            "attendance": round(att, 3),
            "at_risk_share": round(share, 3),
            "outbreaks": ob_states.get(code, 0),
            "alerts": alerts,
        })
    out.sort(key=lambda x: -x["risk"])
    return out


def overview() -> dict:
    rows, open_alerts = _facility_live_stats()
    worst = at_risk_by_facility()

    total_beds = sum(r["beds_total"] for r in rows)
    occ_beds = sum(r["beds_occupied"] for r in rows)
    sanc = sum(r["sanc"] for r in rows)
    pres = sum(r["pres"] for r in rows)

    sku_short = sum(1 for v in RT.stock.values() if v <= 0)
    sku_below_reorder = sum(1 for k, v in RT.stock.items() if v < RT.reorder.get(k, 0))

    by_sev = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0}
    for m in open_alerts.values():
        for sev, c in m.items():
            by_sev[sev] = by_sev.get(sev, 0) + c

    districts_at_risk = {int(RT.f_district[RT.f_pos[f]]) for f in worst}

    with db() as conn:
        n_transfers = conn.execute("SELECT COUNT(*) c FROM transfers WHERE status='EXECUTED'").fetchone()["c"]

    return {
        "sim_time": RT.sim_time.isoformat(timespec="seconds") if RT.sim_time else None,
        "tick": RT.tick_count,
        "facilities_reporting": len(rows),
        "states": len({r["state_code"] for r in rows}),
        "districts": len(RT.district_meta),
        "bed_occupancy": round(occ_beds / total_beds, 4) if total_beds else 0,
        "attendance": round(pres / sanc, 4) if sanc else 0,
        "skus_tracked": len(RT.stock),
        "skus_stockout": sku_short,
        "skus_below_reorder": sku_below_reorder,
        "facilities_at_risk": len(worst),
        "districts_at_risk": len(districts_at_risk),
        "open_alerts": by_sev,
        "transfers_executed": n_transfers,
        "outbreaks": districts_with_outbreak(),
    }
