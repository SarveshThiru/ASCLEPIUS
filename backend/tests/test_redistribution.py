"""Redistribution planner: reserve policy, radius cap, cross-state flag, execution."""
import pytest

from conftest import BASE_STOCK, DRUG_A
from app.config import DONOR_MIN_COVER, MAX_TRANSFER_RADIUS_KM, TRANSFER_SPEED_KMH, HANDLING_HOURS


def _stage_shortage(rt):
    """fid 1 = healthy donor; fids 2 (near, KA) + 5 (far) + 3 (near-ish) = shortages."""
    rt.lock.acquire()
    try:
        rt.stock[(2, DRUG_A)] = 20       # cover ~2d -> receiver
        rt.stock[(3, DRUG_A)] = 20       # cover ~2d -> receiver (~30 km from donor)
        rt.stock[(5, DRUG_A)] = 20       # cover ~2d -> but ~840 km away: out of radius
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    rebuild_forecasts()


def test_plan_respects_radius_and_reserve(rt, reset_world):
    _stage_shortage(rt)
    from app.services.redistribution import generate_plan

    plan = generate_plan(DRUG_A)
    moves = plan["moves"]
    by_to = {m["to_facility"]: m for m in moves}

    # near receivers served, far one excluded by MAX_TRANSFER_RADIUS_KM
    assert 2 in by_to and 3 in by_to
    assert 5 not in by_to

    for m in moves:
        assert m["distance_km"] <= MAX_TRANSFER_RADIUS_KM
        assert m["qty"] <= BASE_STOCK - 280               # donor keeps >= 21d + buffer week
        assert m["receiver_cover_after"] <= 21.0
        assert m["eta_hours"] == pytest.approx(
            m["distance_km"] / TRANSFER_SPEED_KMH + HANDLING_HOURS, abs=0.1)

    near = by_to[2]
    assert near["crosses_state"] is False                 # KA -> KA


def test_inter_state_flag_and_priority_order(rt, reset_world):
    _stage_shortage(rt)
    rt.lock.acquire()
    try:
        rt.stock[(1, DRUG_A)] = 2000                      # fat donor: surplus covers every receiver
        rt.stock[(4, DRUG_A)] = 15                        # Pune (MH): ~735 km -> beyond default radius
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    rebuild_forecasts()

    import app.services.redistribution as redist
    original = redist.MAX_TRANSFER_RADIUS_KM
    redist.MAX_TRANSFER_RADIUS_KM = 900                   # widen so the MH leg is reachable
    try:
        from app.services.redistribution import generate_plan
        plan = generate_plan(DRUG_A)
    finally:
        redist.MAX_TRANSFER_RADIUS_KM = original

    by_to = {m["to_facility"]: m for m in plan["moves"]}
    assert {2, 3, 4} <= set(by_to)
    assert by_to[4]["crosses_state"] is True              # KA donor -> MH receiver

    # planner emits receivers most-critical-first (ascending cover-before)
    seq = [m["receiver_cover_before"] for m in plan["moves"]]
    assert seq == sorted(seq)


def test_execute_moves_stock_and_marks_rows(rt, reset_world):
    _stage_shortage(rt)
    from app.services.redistribution import generate_plan, execute_transfers

    plan = generate_plan(DRUG_A)
    ids = [m["id"] for m in plan["moves"]]
    before_donor = rt.stock[(1, DRUG_A)]

    result = execute_transfers(ids=ids)
    assert result["n"] == len(ids) > 0

    moved_total = sum(m["qty"] for m in plan["moves"])
    assert rt.stock[(1, DRUG_A)] == before_donor - moved_total
    for m in plan["moves"]:
        key = (m["to_facility"], DRUG_A)
        assert rt.stock[key] == 20 + m["qty"]

    from app.db import db
    with db() as conn:
        statuses = [r["status"] for r in conn.execute(
            f"SELECT status FROM transfers WHERE id IN ({','.join('?'*len(ids))})", ids)]
    assert set(statuses) == {"EXECUTED"}


def test_execution_clamps_to_available_stock(rt, reset_world):
    _stage_shortage(rt)
    from app.services.redistribution import generate_plan, execute_transfers

    plan = generate_plan(DRUG_A)
    first = min(plan["moves"], key=lambda m: -m["qty"])
    rt.lock.acquire()
    try:
        rt.stock[(first["from_facility"], DRUG_A)] = 50   # donor drained after planning
    finally:
        rt.lock.release()

    result = execute_transfers(ids=[first["id"]])
    assert result["n"] == 1
    assert result["executed"][0]["moved"] == 50           # clamped to what the donor actually had
    assert rt.stock[(first["to_facility"], DRUG_A)] == 20 + 50
