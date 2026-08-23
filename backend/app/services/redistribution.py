"""Cross-district redistribution planner.

Greedy nearest-donor matching under a safety-reserve policy:
  - a facility may donate only surplus above DONOR_MIN_COVER days of stock
  - receivers are topped toward a 21-day target
  - inter-state legs are flagged (they require state nodal-officer sign-off)
Distances are haversine over facility coordinates, computed vectorized.
"""
import math
from datetime import datetime

import numpy as np

from ..config import (
    DONOR_MIN_COVER,
    HANDLING_HOURS,
    MAX_TRANSFER_RADIUS_KM,
    RECEIVER_MAX_COVER,
    TRANSFER_SPEED_KMH,
)
from ..core.state import RT
from ..db import db

EARTH_R = 6371.0


def _haversine(lat1, lng1, lat2, lng2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(lng2 - lng1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return EARTH_R * 2 * np.arcsin(np.sqrt(a))


def _plan_for_drug(drug: str) -> list[dict]:
    donors_i, donors_qty = [], []
    receivers = []
    pos = RT.f_pos
    for key, fc in RT.forecasts.items():
        if key[1] != drug:
            continue
        idx = pos[key[0]]
        on_hand = RT.stock.get(key, 0)
        fc7 = max(fc["fc7"], 0.05)
        if fc["cover"] > DONOR_MIN_COVER:
            surplus = int(on_hand - fc7 * (DONOR_MIN_COVER + 7))
            if surplus >= max(25, fc7 * 3):
                donors_i.append(idx)
                donors_qty.append(surplus)
        elif fc["cover"] < RECEIVER_MAX_COVER:
            need = int(fc7 * 21 - on_hand)
            if need >= max(20, fc7 * 2):
                receivers.append((idx, need, fc["cover"], fc7))

    if not donors_i or not receivers:
        return []

    d_lat = RT.f_lat[donors_i]
    d_lng = RT.f_lng[donors_i]
    remaining = np.array(donors_qty, dtype=np.int64)
    receivers.sort(key=lambda r: r[2])          # most critical first

    moves = []
    for ridx, need, cover, fc7 in receivers:
        if remaining.sum() == 0:
            break
        dists = _haversine(RT.f_lat[ridx], RT.f_lng[ridx], d_lat, d_lng)
        order = np.argsort(dists + np.where(remaining <= 0, 1e9, 0))
        for j in order[:8]:                      # check 8 closest viable donors
            if remaining[j] <= 0 or dists[j] > MAX_TRANSFER_RADIUS_KM:
                continue
            qty = int(min(need, remaining[j]))
            if qty < max(20, fc7):
                continue
            didx = donors_i[int(j)]
            crosses = RT.f_state[didx] != RT.f_state[ridx]
            distance = float(dists[j])
            moves.append({
                "drug_code": drug,
                "qty": qty,
                "from_facility": int(RT.fids[didx]),
                "from_name": RT.f_name[didx],
                "from_state": RT.f_state[didx],
                "to_facility": int(RT.fids[ridx]),
                "to_name": RT.f_name[ridx],
                "to_state": RT.f_state[ridx],
                "distance_km": round(distance, 1),
                "eta_hours": round(distance / TRANSFER_SPEED_KMH + HANDLING_HOURS, 1),
                "crosses_state": bool(crosses),
                "receiver_cover_before": round(cover, 2),
                "receiver_cover_after": round(min(cover + qty / fc7, 21.0), 2),
                "status": "RECOMMENDED",
            })
            remaining[j] -= qty
            need -= qty
            if need <= 0:
                break
    return moves


def generate_plan(drug_code: str | None = None) -> dict:
    drugs = [drug_code] if drug_code else sorted({k[1] for k in RT.forecasts})
    all_moves = []
    with RT.lock:
        for d in drugs:
            all_moves.extend(_plan_for_drug(d))
        # keep the most urgent moves so plans stay actionable
        all_moves.sort(key=lambda m: (m["receiver_cover_before"], -m["qty"]))
        all_moves = all_moves[:400]
        if all_moves:
            with db() as conn:
                conn.execute("DELETE FROM transfers WHERE status='RECOMMENDED'")
                conn.executemany(
                    """INSERT INTO transfers(created_at,drug_code,qty,from_facility,to_facility,
                       distance_km,eta_hours,crosses_state,status)
                       VALUES(?,?,?,?,?,?,?,?,'RECOMMENDED')""",
                    [
                        (datetime.utcnow().isoformat(timespec="seconds"), m["drug_code"], m["qty"],
                         m["from_facility"], m["to_facility"], m["distance_km"], m["eta_hours"],
                         int(m["crosses_state"]))
                        for m in all_moves
                    ],
                )
                rows = conn.execute(
                    "SELECT id FROM transfers WHERE status='RECOMMENDED' ORDER BY id"
                ).fetchall()
                for row, m in zip(rows, all_moves):
                    m["id"] = row["id"]
    total_units = sum(m["qty"] for m in all_moves)
    return {
        "generated_at": datetime.utcnow().isoformat(timespec="seconds"),
        "moves": all_moves,
        "n_moves": len(all_moves),
        "total_units": total_units,
        "cross_state_moves": sum(1 for m in all_moves if m["crosses_state"]),
        "avg_distance_km": round(sum(m["distance_km"] for m in all_moves) / len(all_moves), 1) if all_moves else 0,
    }


def execute_transfers(ids: list[int] | None = None, drug_code: str | None = None) -> dict:
    """Move stock for accepted recommendations and mark them EXECUTED."""
    with RT.lock:
        with db() as conn:
            q, args = ("SELECT id,drug_code,qty,from_facility,to_facility,distance_km,eta_hours,crosses_state "
                       "FROM transfers WHERE status='RECOMMENDED'"), ()
            if ids is not None:
                if not ids:
                    return {"executed": []}
                q += f" AND id IN ({','.join('?'*len(ids))})"
                args = tuple(ids)
            elif drug_code:
                q += " AND drug_code=?"
                args = (drug_code,)
            rows = conn.execute(q, args).fetchall()
            executed = []
            stock_updates = []
            for r in rows:
                src = (r["from_facility"], r["drug_code"])
                dst = (r["to_facility"], r["drug_code"])
                move = min(r["qty"], RT.stock.get(src, 0))
                if move <= 0:
                    continue
                RT.stock[src] = RT.stock.get(src, 0) - move
                RT.stock[dst] = RT.stock.get(dst, 0) + move
                stock_updates.append((move, src, dst))
                executed.append({**dict(r), "moved": move})
            conn.executemany(
                "UPDATE transfers SET status='EXECUTED' WHERE id=?",
                [(r["id"],) for r in rows],
            )
    return {"executed": executed, "n": len(executed)}
