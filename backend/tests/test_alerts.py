"""Early-warning engine: creation, dedupe, auto-close, facility conditions."""
import pytest

from conftest import DRUG_A, DRUG_B
from app.db import db


def _open_keys():
    with db() as c:
        return {r["dedupe_key"]: r for r in db_rows(c)}


def db_rows(conn):
    return conn.execute("SELECT * FROM alerts WHERE status='OPEN'").fetchall()


def test_stockout_alert_created_and_deduped(rt, reset_world):
    rt.lock.acquire()
    try:
        rt.stock[(2, DRUG_A)] = 20                      # cover ~2d -> CRITICAL (<3d)
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    rebuild_forecasts()
    regenerate_alerts()
    keys = _open_keys()
    assert "SO:2:" + DRUG_A in keys
    assert keys["SO:2:" + DRUG_A]["severity"] == "CRITICAL"

    # re-running must refresh the same row, not spawn a duplicate
    regenerate_alerts()
    with db() as conn:
        n = conn.execute("SELECT COUNT(*) c FROM alerts WHERE dedupe_key=?", ("SO:2:" + DRUG_A,)).fetchone()["c"]
    assert n == 1


def test_condition_clear_closes_alert(rt, reset_world):
    rt.lock.acquire()
    try:
        rt.stock[(2, DRUG_A)] = 20
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    rebuild_forecasts()
    regenerate_alerts()
    assert "SO:2:" + DRUG_A in _open_keys()

    # restock -> alert auto-closes on next evaluation
    rt.lock.acquire()
    try:
        rt.stock[(2, DRUG_A)] = 900
    finally:
        rt.lock.release()
    rebuild_forecasts()
    regenerate_alerts()
    assert "SO:2:" + DRUG_A not in _open_keys()
    with db() as conn:
        st = conn.execute("SELECT status FROM alerts WHERE dedupe_key=?", ("SO:2:" + DRUG_A,)).fetchone()["status"]
    assert st == "CLOSED"


def test_facility_conditions_beds_and_absenteeism(rt, reset_world):
    with db() as conn:
        conn.execute("UPDATE facilities SET beds_occupied=95 WHERE id=4")     # 95% saturation
        conn.execute("UPDATE facilities SET doctors_present=2, nurses_present=4 WHERE id=4")
    from app.services.alerts import regenerate_alerts

    regenerate_alerts()
    keys = _open_keys()
    assert "BD:4" in keys and keys["BD:4"]["severity"] == "HIGH"
    assert "AB:4" in keys and keys["AB:4"]["severity"] == "MEDIUM"


def test_district_rollup_at_share_threshold(rt, reset_world):
    # district 101 has 6 facility-drug pairs; push 2 of them below cover-7 => 33% >= 20%
    rt.lock.acquire()
    try:
        rt.stock[(2, DRUG_A)] = 30
        rt.stock[(2, DRUG_B)] = 30
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    rebuild_forecasts()
    regenerate_alerts()
    keys = _open_keys()
    assert "DR:101" in keys
    row = keys["DR:101"]
    assert row["severity"] == "HIGH"
    assert "supply stress" in row["message"]


def test_below_threshold_no_district_alert(rt, reset_world):
    rt.lock.acquire()
    try:
        rt.stock[(2, DRUG_A)] = 30                          # 1 of 6 pairs ~17% < 20%
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    rebuild_forecasts()
    regenerate_alerts()
    assert "DR:101" not in _open_keys()


def test_surge_alert_from_step_jump(rt, reset_world):
    series_len = len(rt.history[(3, DRUG_A)])
    rt.lock.acquire()
    try:
        rt.history[(3, DRUG_A)] = [10] * (series_len - 7) + [60] * 7
        rt.stock[(3, DRUG_A)] = 20_000                      # plenty of stock: isolate SURGE kind
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    rebuild_forecasts()
    regenerate_alerts()
    keys = _open_keys()
    assert f"SG:3:{DRUG_A}" in keys
    assert keys[f"SG:3:{DRUG_A}"]["kind"] == "SURGE"
