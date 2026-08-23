# Asclepius — National Health Grid

A live-simulation control room for India's public-health supply chain: demand
forecasting, early-warning alerts, cross-district stock redistribution and a
federated learning layer — all running on synthetic data for ~6,000 facilities
across 724 districts.

![stack](https://img.shields.io/badge/fastapi-0.11x-059669) ![stack](https://img.shields.io/badge/react%2018-vite%206-06b6d4)

## What it does

| Page | What happens there |
|---|---|
| **Overview** | National risk choropleth (d3-geo), KPI strip, live early-warning feed, state ranking |
| **Facilities** | Filterable/paginated facility network; click any row for per-drug cover, forecast chart, ACK actions |
| **Early Warnings** | Streaming alert inbox (stock-out risk, demand surge, district stress, absenteeism, bed saturation) with dedupe + auto-close |
| **Redistribution** | Greedy nearest-donor planner: donors keep a 21-day reserve, receivers top toward 21 days, inter-state legs flagged for nodal sign-off; one-click execute + CSV export |
| **Federation** | FedAvg across 36 state nodes (only weight deltas travel); convergence chart, per-state MAE-gain leaderboard |

The backend runs an **8-second simulation tick**: facilities consume stock,
demand follows weekday seasonality + trends, outbreaks inject surges, supply
deliveries land in transit. Forecasts (EWMA × seasonal index × outbreak
multiplier) and the alert engine recompute every tick; hot state lives in
memory and flushes to SQLite periodically.

## Quickstart

```bat
run.bat
```

That provisions the venv, installs deps, launches API (`:8000`) + dashboard
(`:5173`), and opens the browser. First start seeds ~6k facilities / 73k
stock rows (takes a few seconds).

Manual route:

```powershell
# backend
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements.txt
cd backend && .venv\Scripts\python -m uvicorn app.main:app --port 8000

# frontend
cd frontend && npm install && npm run dev
```

### Utilities

```powershell
powershell -File scripts\reset_db.ps1          # wipe sim DB, reseed on next start (-Force skips prompt)
cd backend && .venv\Scripts\python -m pytest   # run test-suite
```

### Single-server mode

Build the frontend once and the API serves it — one process, one port:

```powershell
cd frontend && npm run build && cd ..
backend\.venv\Scripts\python -m uvicorn app.main:app --port 8000
# dashboard + API both on http://localhost:8000
```

If `frontend/dist/` exists, FastAPI serves it (with SPA route fallback); delete
the folder or use `npm run dev` to go back to live-reload development on `:5173`.

## Architecture

```
backend/app/
  main.py            FastAPI app, lifespan: load-or-seed → forecasts → alert loop (tick every 8s)
  simulator.py       consumption, deliveries, outbreak lifecycle
  core/state.py      RT runtime mirror of SQLite hot-state (+ numpy facility indexes)
  ml/forecaster.py   vectorised EWMA×season×outbreak forecast for every (facility, drug)
  ml/federated.py    FedAvg coordinator + per-state evaluation harness
  services/          alerts.py (dedupe-key early warning), redistribution.py (planner),
                     metrics.py (read-model aggregations)
  routers/api.py     REST surface under /api
frontend/src/
  pages/             Overview · Facilities · Alerts · Redistribution · Federation
  components/        Layout (responsive nav), IndiaMap (d3-geo), ui primitives
  lib/               api hooks (useLive polling), formatters
```

**Data flow:** simulator → RT memory → forecaster → alerts/planner → REST →
5s-polling dashboard. SQLite persists series/stock/alerts/transfers/FL rounds;
the sim clock survives restarts.

## Configuration knobs

`backend/app/config.py` — tick cadence (`TICK_SECONDS`), alert thresholds
(`COVER_CRITICAL/HIGH/WATCH`), transfer policy (`DONOR_MIN_COVER=21`,
`RECEIVER_MAX_COVER=7`, `MAX_TRANSFER_RADIUS_KM=250`, road speed & handling).

## API sketch

`GET /api/overview` · `/api/map/districts` · `/api/states` · `/api/drugs` ·
`/api/facilities?state&district&type&q&risky_only&limit&offset` ·
`/api/facilities/{id}` · `/api/facilities/{id}/series/{drug}` ·
`GET|POST /api/alerts…{id}/ack` · `GET /api/redistribution[?drug]` ·
`POST /api/redistribution/execute {ids|drug}` ·
`GET /api/federation/status` · `POST /api/federation/run {rounds}` ·
`GET /api/sim/status` · `POST /api/sim/tick` · `POST /api/sim/outbreak {district_id?|state_code?, kind?}`

Interactive docs at `/docs` when the backend is up.

## Notes

- All data is **synthetic demonstration data** — no real patient records.
- The federated layer is a faithful FedAvg simulation over synthetic client
  datasets anchored to live platform stats; raw rows never leave "state nodes".
