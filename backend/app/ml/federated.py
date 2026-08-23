"""Federated learning across state nodes (FedAvg).

Task: predict a district's next-week demand rate (log scale) from 8 features.
Each state node trains locally on its own records — raw rows never leave the
state — and only model weights travel to the coordinator, which aggregates them
weighted by sample counts (FedAvg / McMahan et al.). States with little local
data (NE/hilly/UTs) gain the most from the shared model, which the evaluation
panel measures directly: per-state MAE of local-only vs federated-global model.
"""
import math
from datetime import datetime

import numpy as np

from ..core.state import RT
from ..data.states import FEDERATION_TIERS
from ..db import db

FEATURES = [
    "baseline_demand", "demand_trend", "seasonal_amplitude", "outbreak_intensity",
    "rainfall_index", "footfall_per_capita", "stockout_rate", "bed_occupancy",
    "supply_lead_time", "urbanization", "disease_burden", "cold_chain_reliability",
    "health_worker_density", "travel_time_referral",
]

W_TRUE = np.array([1.10, 0.45, 0.20, 0.65, 0.12, 0.35, -0.30, 0.15,
                   -0.10, 0.08, 0.30, 0.12, -0.18, 0.14])
B_TRUE = 0.18

TIER_SAMPLES = {"tier1_large": 5200, "tier2_mid": 1500, "tier3_small": 120}
TIER_NOISE = {"tier1_large": 0.12, "tier2_mid": 0.20, "tier3_small": 0.30}

LR, ITERATIONS, L2 = 0.08, 900, 1e-4


def _state_of(code: str) -> str:
    for tier, codes in FEDERATION_TIERS.items():
        if code in codes:
            return tier
    return "tier2_mid"


def _live_state_stats() -> dict[str, dict]:
    """Anchor synthetic client datasets to what the platform currently observes."""
    stats: dict[str, dict] = {}
    # occupancy/attendance straight from SQLite
    with db() as conn:
        rows = conn.execute(
            """SELECT state_code,
                      AVG(CAST(beds_occupied AS REAL)/MAX(beds_total,1)) AS occ,
                      AVG(CAST((doctors_present+nurses_present+pharmacists_present) AS REAL)/
                          MAX(doctors_sanctioned+nurses_sanctioned+pharmacists_sanctioned,1)) AS att
               FROM facilities GROUP BY state_code"""
        ).fetchall()
    for r in rows:
        st = stats.setdefault(r["state_code"], {"bed_occ": [], "risk_pairs": 0, "pairs": 0})
        st["occ"] = r["occ"] or 0.6
        st["att"] = r["att"] or 0.85
    for (fid, drug), fc in RT.forecasts.items():
        idx = RT.f_pos[fid]
        code = RT.f_state[idx]
        st = stats.setdefault(code, {"bed_occ": [], "risk_pairs": 0, "pairs": 0})
        st["pairs"] += 1
        if fc["cover"] < 7 or fc["surge"]:
            st["risk_pairs"] += 1
    out = {}
    for code, st in stats.items():
        out[code] = {
            "bed_occ": float(st.get("occ", 0.6)),
            "attendance": float(st.get("att", 0.85)),
            "stockout_rate": (st["risk_pairs"] / st["pairs"]) if st["pairs"] else 0.05,
            "outbreak": any(ob.state_code == code for ob in RT.outbreaks),
        }
    return out


def _make_dataset(rng: np.random.Generator, n: int, live: dict, delta: np.ndarray,
                  sigma: float) -> tuple[np.ndarray, np.ndarray]:
    x = np.empty((n, len(W_TRUE)), dtype=np.float64)
    x[:, 0] = rng.uniform(0.15, 1.30, n)                      # baseline_demand (log-scaled)
    x[:, 1] = rng.uniform(0.55, 1.60, n)                      # demand_trend ratio
    x[:, 2] = rng.uniform(0.0, 1.0, n)                        # seasonal amplitude
    base_ob = 0.75 if live.get("outbreak") else 0.08
    x[:, 3] = np.clip(rng.normal(base_ob, 0.22, n), 0.0, 1.6) # outbreak intensity
    x[:, 4] = np.clip(rng.normal(0.5, 0.28, n), 0.0, 1.0)     # rainfall index
    x[:, 5] = rng.uniform(0.1, 1.1, n)                        # footfall per capita
    x[:, 6] = np.clip(rng.normal(max(live["stockout_rate"], 0.03), 0.10, n), 0.0, 1.0)
    x[:, 7] = np.clip(rng.normal(live["bed_occ"], 0.09, n), 0.05, 1.0)
    x[:, 8] = rng.uniform(0.2, 1.0, n)                        # supply lead time
    x[:, 9] = rng.beta(2.0, 2.0, n)                           # urbanization
    x[:, 10] = rng.beta(2.0, 3.0, n)                          # disease burden
    x[:, 11] = np.clip(rng.normal(0.7, 0.15, n), 0.05, 1.0)   # cold chain reliability
    x[:, 12] = rng.gamma(3.0, 0.18, n)                        # health worker density
    x[:, 13] = rng.gamma(2.5, 0.35, n)                        # travel time to referral

    y = x @ (W_TRUE + delta) + B_TRUE + rng.normal(0, sigma, n)
    return x, y


def _gd_train(x: np.ndarray, y: np.ndarray, iters: int = ITERATIONS, lr: float = LR) -> np.ndarray:
    n = len(x)
    w = np.zeros(x.shape[1] + 1, dtype=np.float64)          # [weights..., bias]
    xb = np.hstack([x, np.ones((n, 1))])
    for _ in range(iters):
        grad = (2.0 / n) * (xb.T @ (xb @ w - y))
        grad[:-1] += 2 * L2 * w[:-1]
        w -= lr * grad
    return w


def _predict(w: np.ndarray, x: np.ndarray) -> np.ndarray:
    return np.hstack([x, np.ones((len(x), 1))]) @ w


def run_federation(rounds: int = 5) -> dict:
    rounds = max(1, min(int(rounds), 30))
    rng = np.random.default_rng(42)
    live = _live_state_stats()
    states = sorted({s for codes in FEDERATION_TIERS.values() for s in codes})

    # persistent per-state heterogeneity + PRNGs so rounds evolve coherently
    if not hasattr(run_federation, "_deltas"):
        d = len(W_TRUE)
        run_federation._deltas = {s: rng.normal(0, 0.015, d) for s in states}
        run_federation._rngs = {s: np.random.default_rng(1000 + abs(hash(s)) % 9000) for s in states}

    with db() as conn:
        row = conn.execute("SELECT MAX(round) r FROM fl_rounds").fetchone()
        start_round = (row["r"] or 0) + 1

    global_w = np.zeros(len(W_TRUE) + 1)
    history = []
    last_eval = {}

    for r_off in range(rounds):
        rnd = start_round + r_off
        ws, ns, evals = [], [], []
        for s in states:
            tier = _state_of(s)
            g = run_federation._rngs[s]
            n_total = int(TIER_SAMPLES[tier] * g.uniform(0.85, 1.15))
            x, y = _make_dataset(g, n_total, live.get(s, {"bed_occ": 0.6, "stockout_rate": 0.05, "outbreak": False}),
                                 run_federation._deltas[s], TIER_NOISE[tier])
            cut = int(n_total * 0.75)
            local_w = _gd_train(x[:cut], y[:cut])
            ws.append(local_w)
            ns.append(cut)
            evals.append({"state": s, "local_w": local_w, "x_test": x[cut:], "y_test": y[cut:],
                          "samples": n_total, "tier": tier})

        # FedAvg: sample-weighted average of client weights
        weights = np.array(ns, dtype=np.float64)
        global_w = (np.stack(ws) * weights[:, None]).sum(axis=0) / weights.sum()

        for e in evals:
            e["local_mae"] = float(np.mean(np.abs(_predict(e.pop("local_w"), e["x_test"]) - e["y_test"])))
            e["global_mae"] = float(np.mean(np.abs(_predict(global_w, e["x_test"]) - e["y_test"])))

        mean_local = float(np.mean([e["local_mae"] for e in evals]))
        mean_global = float(np.mean([e["global_mae"] for e in evals]))
        worst_local = float(np.max([e["local_mae"] for e in evals]))
        history.append({
            "round": rnd,
            "participants": len(states),
            "global_mae": round(mean_global, 4),
            "mean_local_mae": round(mean_local, 4),
            "worst_local_mae": round(worst_local, 4),
        })
        last_eval = {e["state"]: {k: v for k, v in e.items() if k not in ("x_test", "y_test")} for e in evals}

    with db() as conn:
        now_iso = datetime.utcnow().isoformat(timespec="seconds")
        conn.executemany(
            """INSERT INTO fl_rounds(round,ts,participants,global_mae,mean_local_mae,worst_local_mae)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(round) DO UPDATE SET ts=excluded.ts, participants=excluded.participants,
                 global_mae=excluded.global_mae, mean_local_mae=excluded.mean_local_mae,
                 worst_local_mae=excluded.worst_local_mae""",
            [(h["round"], now_iso, h["participants"], h["global_mae"], h["mean_local_mae"], h["worst_local_mae"]) for h in history],
        )
        conn.executemany(
            """INSERT INTO fl_states(state_code,local_mae,global_mae,samples,last_round)
               VALUES(?,?,?,?,?)
               ON CONFLICT(state_code) DO UPDATE SET local_mae=excluded.local_mae,
                 global_mae=excluded.global_mae, samples=excluded.samples, last_round=excluded.last_round""",
            [(s, e["local_mae"], e["global_mae"], e["samples"], history[-1]["round"]) for s, e in last_eval.items()],
        )

    t3 = [e for e in last_eval.values() if e["tier"] == "tier3_small"]
    t1 = [e for e in last_eval.values() if e["tier"] == "tier1_large"]

    def _imp(group):
        if not group:
            return 0.0
        loc = sum(e["local_mae"] for e in group) / len(group)
        glo = sum(e["global_mae"] for e in group) / len(group)
        return round(max(0.0, (loc - glo) / loc) * 100, 1) if loc > 0 else 0.0

    return {
        "rounds_run": rounds,
        "history": history,
        "improvement_pct_small_states": _imp(t3),
        "improvement_pct_large_states": _imp(t1),
        "top_improved": sorted(
            ({"state": s, "gain_pct": round(max(0.0, (e["local_mae"] - e["global_mae"]) / e["local_mae"] * 100), 1)}
             for s, e in last_eval.items()),
            key=lambda d: -d["gain_pct"],
        )[:6],
    }


def federation_status() -> dict:
    with db() as conn:
        rounds = [dict(r) for r in conn.execute(
            "SELECT * FROM fl_rounds ORDER BY round DESC LIMIT 60")]
        per_state = [dict(r) for r in conn.execute(
            """SELECT f.state_code, s.name AS state_name, f.local_mae, f.global_mae, f.samples, f.last_round
               FROM fl_states f JOIN states s ON s.code=f.state_code ORDER BY f.global_mae""")]
        total_rounds = conn.execute("SELECT COUNT(*) c FROM fl_rounds").fetchone()["c"]
    return {
        "method": "FedAvg",
        "features": FEATURES,
        "rounds_completed": total_rounds,
        "recent_rounds": list(reversed(rounds)),
        "per_state": per_state,
        "privacy": {
            "raw_rows_shared": False,
            "shared_payload": "model weight deltas + sample counts",
            "residency": "data stays within each state node",
        },
    }
