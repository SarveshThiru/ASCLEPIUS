"""Early-warning engine.

Recomputed after every simulation tick. Alert identity is a deterministic dedupe
key so repeated evaluations UPDATE in place (message/metric refresh) instead of
spamming duplicates; conditions that clear are CLOSED automatically.
"""
from datetime import datetime

from ..config import COVER_CRITICAL, COVER_HIGH, RECEIVER_MAX_COVER
from ..core.state import RT
from ..data.drugs import OUTBREAKS
from ..db import db


def _stockout_and_surge() -> dict[str, tuple]:
    """Per facility-drug stock-out risk + demand surge detection."""
    out: dict[str, tuple] = {}
    districts_at_risk: dict[int, dict] = {}
    for key, fc in RT.forecasts.items():
        fid, drug = key
        idx = RT.f_pos[fid]
        state = RT.f_state[idx]
        did = int(RT.f_district[idx])
        cover = fc["cover"]
        if cover < COVER_HIGH:
            d = districts_at_risk.setdefault(did, {"n": 0, "total": 0})
            d["n"] += 1
        d_all = districts_at_risk.setdefault(did, {"n": 0, "total": 0})
        d_all["total"] += 1

        if cover >= COVER_CRITICAL * 3 and not fc["surge"]:
            continue

        if cover < COVER_CRITICAL * 3:
            if cover < COVER_CRITICAL:
                sev = "CRITICAL"
                msg = f"{drug}: stock-out imminent — {cover:.1f} days of cover left"
            elif cover < COVER_HIGH:
                sev = "HIGH"
                msg = f"{drug}: below safety buffer — {cover:.1f} days of cover left"
            else:
                sev = "MEDIUM"
                msg = f"{drug}: trending low — {cover:.1f} days of cover left"
            out[f"SO:{fid}:{drug}"] = (
                "STOCKOUT_RISK", sev, state, did, fid, drug, msg, round(cover, 2),
            )
        if fc["surge"]:
            out[f"SG:{fid}:{drug}"] = (
                "SURGE", "HIGH", state, did, fid, drug,
                f"{drug}: abnormal demand surge — 7d forecast far above baseline",
                round(fc["fc7"], 1),
            )
    return out, districts_at_risk


def _district_rollup(districts_at_risk: dict[int, dict]) -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    outbreak_here = {ob.district_id: ob.kind for ob in RT.outbreaks}
    for did, agg in districts_at_risk.items():
        meta = RT.district_meta.get(did)
        if not meta or agg["total"] == 0:
            continue
        share = agg["n"] / agg["total"]
        ob_kind = outbreak_here.get(did)
        if ob_kind or share >= 0.20:
            sev = "CRITICAL" if (ob_kind and share >= 0.25) else ("HIGH" if share >= 0.15 or ob_kind else "MEDIUM")
            label = OUTBREAKS[ob_kind]["label"] if ob_kind else "rising shortages"
            msg = (
                f"District under supply stress ({share*100:.0f}% of facility-stock pairs at risk)"
                + (f" — {label}" if ob_kind else "")
            )
            out[f"DR:{did}"] = ("DISTRICT_RISK", sev, meta["state"], did, None, None, msg, round(share, 3))
    return out


def _facility_conditions() -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    with db() as conn:
        rows = conn.execute(
            """SELECT id,district_id,state_code,beds_total,beds_occupied,
                      doctors_sanctioned,doctors_present,nurses_sanctioned,nurses_present
               FROM facilities"""
        ).fetchall()
    for r in rows:
        sanctioned = r["doctors_sanctioned"] + r["nurses_sanctioned"]
        present = r["doctors_present"] + r["nurses_present"]
        att = present / sanctioned if sanctioned else 1.0
        if att < 0.72:
            out[f"AB:{r['id']}"] = (
                "ABSENTEEISM", "MEDIUM", r["state_code"], r["district_id"], r["id"], None,
                f"Staff attendance down to {att*100:.0f}%", round(att, 3),
            )
        if r["beds_total"] and r["beds_occupied"] / r["beds_total"] >= 0.93:
            occ = r["beds_occupied"] / r["beds_total"]
            out[f"BD:{r['id']}"] = (
                "BED_SATURATION", "HIGH", r["state_code"], r["district_id"], r["id"], None,
                f"Bed saturation {occ*100:.0f}%", round(occ, 3),
            )
    return out


def regenerate_alerts() -> dict:
    so_by, districts_at_risk = _stockout_and_surge()
    current = {}
    current.update(so_by)
    current.update(_district_rollup(districts_at_risk))
    current.update(_facility_conditions())

    now_iso = datetime.utcnow().isoformat(timespec="seconds")
    sim_iso = RT.sim_time.isoformat(timespec="seconds") if RT.sim_time else now_iso

    created = closed = 0
    with db() as conn:
        open_keys = {r["dedupe_key"] for r in conn.execute("SELECT dedupe_key FROM alerts WHERE status='OPEN'")}
        new_keys = set(current.keys())

        for k in new_keys - open_keys:
            kind, sev, state, did, fid, drug, msg, metric = current[k]
            conn.execute(
                """INSERT INTO alerts(dedupe_key,created_at,sim_time,kind,severity,state_code,
                   district_id,facility_id,drug_code,message,metric,status)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?, 'OPEN')
                   ON CONFLICT(dedupe_key) DO UPDATE SET status='OPEN', message=excluded.message,
                       metric=excluded.metric, sim_time=excluded.sim_time""",
                (k, now_iso, sim_iso, kind, sev, state, did, fid, drug, msg, metric),
            )
            created += 1

        for k in new_keys & open_keys:
            _, sev, _, _, _, _, msg, metric = current[k]
            conn.execute(
                "UPDATE alerts SET message=?, metric=?, severity=?, sim_time=? WHERE dedupe_key=? AND status='OPEN'",
                (msg, metric, sev, sim_iso, k),
            )

        stale = list(open_keys - new_keys)
        if stale:
            qmarks = ",".join("?" * len(stale))
            cur = conn.execute(f"UPDATE alerts SET status='CLOSED' WHERE status='OPEN' AND dedupe_key IN ({qmarks})", stale)
            closed = cur.rowcount

    stats = {"alerts_created": created, "alerts_closed": closed}
    RT.last_alert_stats = stats
    return stats
