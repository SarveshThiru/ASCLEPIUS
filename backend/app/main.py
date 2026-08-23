import asyncio
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import TICK_SECONDS
from .core.state import RT
from .ml.forecaster import rebuild_forecasts
from .routers.api import router
from .services.alerts import regenerate_alerts
from .simulator import tick


async def _tick_loop():
    while True:
        await asyncio.sleep(TICK_SECONDS)
        with contextlib.suppress(Exception):
            await asyncio.to_thread(tick)


@asynccontextmanager
async def lifespan(app: FastAPI):
    RT.load_or_seed()
    rebuild_forecasts()
    regenerate_alerts()
    task = asyncio.create_task(_tick_loop())
    yield
    task.cancel()
    with contextlib.suppress(Exception):
        from .db import db

        with db() as conn:
            RT.flush(conn)


app = FastAPI(title="Asclepius", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.get("/api/health")
def health():
    return {"ok": True, "sim_time": RT.sim_time.isoformat(timespec="seconds") if RT.sim_time else None}


# ------------------------------------------------------------------
# Single-server mode: when a production frontend build exists, serve it
# straight from this process so the prototype runs with one command.
DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")

    @app.get("/{spa_path:path}", include_in_schema=False)
    def spa(spa_path: str):
        if spa_path.startswith("api/") or spa_path == "docs":
            raise HTTPException(404)
        target = DIST_DIR / spa_path
        if spa_path and target.is_file():
            return FileResponse(target)
        return FileResponse(DIST_DIR / "index.html")
