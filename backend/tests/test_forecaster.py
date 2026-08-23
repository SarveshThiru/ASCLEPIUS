"""Forecaster maths: cover, trend, surge detection, seasonality sanity."""
import pytest

from conftest import BASE_RATE, BASE_STOCK, DRUG_A


def _fc(rt, fid, drug=DRUG_A):
    return rt.forecasts[(fid, drug)]


def test_cover_is_stock_over_fc7(rt, reset_world):
    fc = _fc(rt, 1)
    assert fc["fc7"] == pytest.approx(BASE_RATE, abs=1.0)          # flat series -> flat forecast
    assert fc["cover"] == pytest.approx(BASE_STOCK / fc["fc7"], abs=0.5)
    assert not fc["surge"]
    assert not fc["at_risk"]


def test_low_stock_marks_at_risk(rt, reset_world):
    rt.lock.acquire()
    try:
        rt.stock[(3, DRUG_A)] = 25                                  # ~2.5 days of cover
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    rebuild_forecasts()

    fc = _fc(rt, 3)
    assert fc["cover"] == pytest.approx(2.5, abs=0.4)
    assert fc["at_risk"]


def test_surge_detected_on_step_jump(rt, reset_world):
    # flat demand, then a 6x spike over the last 7 days
    series = [BASE_RATE] * (len(rt.history[(3, DRUG_A)]) - 7) + [60] * 7
    rt.lock.acquire()
    try:
        rt.history[(3, DRUG_A)] = list(series)
        rt.stock[(3, DRUG_A)] = 20_000                              # huge stock: isolate surge flag
    finally:
        rt.lock.release()
    from app.ml.forecaster import rebuild_forecasts
    rebuild_forecasts()

    fc = _fc(rt, 3)
    assert fc["surge"] is True
    assert fc["fc7"] > BASE_RATE * 2


def test_no_false_surge_on_flat_series(rt, reset_world):
    for fid in (1, 2, 4, 5):
        assert _fc(rt, fid)["surge"] is False


def test_forecast_horizon_is_14_days(rt, reset_world):
    assert len(_fc(rt, 2)["fc14"]) == 14


def test_outbreak_multiplier_raises_demand(rt, reset_world):
    from app.core.state import Outbreak

    rt.lock.acquire()
    try:
        rt.outbreaks.clear()
        ob = Outbreak("ADD", 101, "KA", rt.sim_time, rt.sim_time)
        rt.outbreaks.append(ob)
    finally:
        rt.lock.release()

    from app.ml.forecaster import rebuild_forecasts
    rebuild_forecasts()
    hit, miss = _fc(rt, 1), _fc(rt, 4)

    # ORS is an ADD-affinity drug: demand rises inside district 101 only
    assert hit["fc14"][0] > BASE_RATE * 2
    assert miss["fc14"][0] == pytest.approx(BASE_RATE, abs=1.0)
    rt.outbreaks.clear()
