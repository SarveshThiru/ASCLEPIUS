"""Batch demand forecaster for the whole network in one vectorized pass.

Model per (facility, drug) series:
    forecast(day k) = EWMA level  x  weekday seasonal index  x  outbreak multiplier
Days-of-cover = on_hand / mean(forecast next 7 days). Runs in ~50ms for ~40k
series so it can be rebuilt after every simulation tick.
"""
import numpy as np

from ..config import COVER_WATCH, HIST_DAYS
from ..core.state import RT, outbreak_multiplier_for

_EPS = 0.02


def _weekday_columns(sim_date):
    """Column j holds consumption for date sim_date - (HIST_DAYS-1-j)."""
    from datetime import timedelta

    return [(sim_date - timedelta(days=HIST_DAYS - 1 - j)).weekday() for j in range(HIST_DAYS)]


def rebuild_forecasts():
    with RT.lock:
        if RT.sim_time is None:
            return
        keys = list(RT.history.keys())
        n = len(keys)
        if n == 0:
            return
        hist = np.empty((n, HIST_DAYS), dtype=np.float32)
        stock = np.empty((n,), dtype=np.float32)
        mult = np.ones((n,), dtype=np.float32)
        pos_by_fid = RT.f_pos
        districts = RT.f_district
        for i, key in enumerate(keys):
            hist[i] = hist_row = RT.history[key]
            stock[i] = RT.stock.get(key, 0)
            m = outbreak_multiplier_for(districts[pos_by_fid[key[0]]], key[1])
            if m != 1.0:
                mult[i] = m

        # exponentially smoothed level over the trailing 3 weeks
        w = 0.72 ** np.arange(20, -1, -1)
        w = (w / w.sum()).astype(np.float32)
        level = hist[:, -21:] @ w

        recent7 = hist[:, -7:].mean(axis=1)
        prior = np.maximum(hist[:, -35:-7].mean(axis=1), 0.05)
        trend = recent7 / prior                                   # >1 means rising demand

        # weekday seasonal indices from the last 5 weeks
        dows = np.array(_weekday_columns(RT.sim_time.date()))
        tail = hist[:, -35:]
        tail_dow = dows[-35:]
        overall = np.maximum(tail.mean(axis=1, keepdims=True), 0.05)
        season = np.ones((n, 7), dtype=np.float32)
        for d in range(7):
            mask = tail_dow == d
            if not mask.any():
                continue
            season[:, d] = tail[:, mask].mean(axis=1) / overall[:, 0]

        fc_dow = [(RT.sim_time.date().weekday() + k) % 7 for k in range(1, 15)]
        idx = np.array(fc_dow)
        fmat = level[:, None] * season[:, idx] * mult[:, None]      # (n, 14)

        base28 = hist[:, -28:].mean(axis=1)
        fc7 = np.maximum(fmat[:, :7].mean(axis=1), _EPS)
        cover = stock / fc7
        surge = fc7 > np.maximum(2.2 * base28, base28 + 2)

        rt_fc = RT.forecasts
        rt_fc.clear()
        f14 = fmat.astype(np.float64).round(1).tolist()
        cover_l = cover.round(2).tolist()
        fc7_l = fc7.round(2).tolist()
        trend_l = trend.round(3).tolist()
        surge_l = surge.tolist()
        at_risk_flags = []
        for i, key in enumerate(keys):
            c = cover_l[i]
            rt_fc[key] = {
                "fc14": f14[i],
                "fc7": fc7_l[i],
                "cover": c,
                "trend": trend_l[i],
                "surge": surge_l[i],
                "at_risk": c < COVER_WATCH,
            }
            at_risk_flags.append(c < COVER_WATCH)


def get_forecast(fid: int, drug_code: str) -> dict | None:
    return RT.forecasts.get((fid, drug_code))
