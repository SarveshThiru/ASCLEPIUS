"""REST surface smoke tests against a router-only FastAPI app (no sim loop)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(rt):
    from app.routers.api import router

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as c:
        yield c


def test_overview_shape(client, reset_world):
    r = client.get("/api/overview")
    assert r.status_code == 200
    body = r.json()
    assert body["facilities_reporting"] == 5
    assert body["states"] == 2
    assert body["districts"] == 3
    assert set(body["open_alerts"]) == {"CRITICAL", "HIGH", "MEDIUM"}
    assert body["sim_time"]


def test_drugs_listing(client, reset_world):
    body = client.get("/api/drugs").json()
    assert len(body["drugs"]) >= 10
    ours = [d for d in body["drugs"] if d["code"] in ("ORS", "ZN50")]
    assert all(d["facilities"] == 5 for d in ours)


def test_facility_pagination_and_filters(client, reset_world):
    body = client.get("/api/facilities?limit=2&offset=0").json()
    assert body["total"] == 5 and len(body["items"]) == 2

    by_type = client.get("/api/facilities?type=CHC").json()
    assert {i["type"] for i in by_type["items"]} == {"CHC"}

    searched = client.get("/api/facilities?q=Surge").json()
    assert searched["total"] == 1 and searched["items"][0]["id"] == 3

    ka = client.get("/api/facilities?state=KA").json()
    assert ka["total"] == 3

    # attendance / occupancy computed fields
    item = client.get("/api/facilities?limit=1").json()["items"][0]
    assert 0 < item["attendance"] <= 1
    assert 0 < item["bed_occupancy"] <= 1


def test_risky_only_flag(client, reset_world):
    from app.core.state import RT
    from app.ml.forecaster import rebuild_forecasts

    RT.lock.acquire()
    try:
        RT.stock[(2, "ORS")] = 20
    finally:
        RT.lock.release()
    rebuild_forecasts()

    risky = client.get("/api/facilities?risky_only=true").json()
    ids = {i["id"] for i in risky["items"]}
    assert 2 in ids
    row = next(i for i in risky["items"] if i["id"] == 2)
    assert row["worst_cover"] < 7
    assert row["worst_drug"]


def test_facility_detail_and_series(client, reset_world):
    detail = client.get("/api/facilities/2")
    assert detail.status_code == 200
    d = detail.json()
    codes = {s["drug_code"] for s in d["stock"]}
    assert {"ORS", "ZN50"} <= codes
    assert d["district"] == "Bengaluru Urban"
    assert d["state_name"] == "Karnataka"

    missing = client.get("/api/facilities/9999")
    assert missing.status_code == 404

    series = client.get("/api/facilities/2/series/ORS").json()
    assert len(series["history"]["values"]) == 90
    assert len(series["forecast"]["values"]) == 14
    assert len(series["history"]["dates"]) == len(series["history"]["values"])

    assert client.get("/api/facilities/2/series/NOPE").status_code == 404


def test_alerts_flow(client, reset_world):
    from app.core.state import RT
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    RT.lock.acquire()
    try:
        RT.stock[(2, "ORS")] = 20
    finally:
        RT.lock.release()
    rebuild_forecasts()
    regenerate_alerts()

    listing = client.get("/api/alerts").json()
    target = next(a for a in listing["items"] if a["dedupe_key"] == "SO:2:ORS")
    assert target["facility_name"] == "CHC Near Donor"

    sev_filtered = client.get("/api/alerts?severity=CRITICAL").json()
    assert all(a["severity"] == "CRITICAL" for a in sev_filtered["items"])
    assert any(a["dedupe_key"] == "SO:2:ORS" for a in sev_filtered["items"])

    assert client.post(f"/api/alerts/{target['id']}/ack").json() == {"ok": True}
    with_ack_gone = client.get("/api/alerts").json()
    assert all(a["id"] != target["id"] for a in with_ack_gone["items"])
    assert client.post(f"/api/alerts/{target['id']}/ack").status_code == 404


def test_redistribution_roundtrip(client, reset_world):
    from app.core.state import RT
    from app.ml.forecaster import rebuild_forecasts

    RT.lock.acquire()
    try:
        RT.stock[(2, "ORS")] = 20
    finally:
        RT.lock.release()
    rebuild_forecasts()

    plan = client.get("/api/redistribution?drug=ORS").json()
    assert plan["n_moves"] >= 1
    move = plan["moves"][0]
    for field in ("drug_code", "qty", "from_name", "to_name", "distance_km",
                  "eta_hours", "crosses_state", "receiver_cover_before", "receiver_cover_after", "id"):
        assert field in move

    result = client.post("/api/redistribution/execute", json={"ids": [move["id"]]}).json()
    assert result["n"] == 1

    after = client.get("/api/redistribution?drug=ORS").json()
    assert all(m["id"] != move["id"] for m in after["moves"])   # executed leg no longer recommended


def test_sim_status_and_outbreak(client, reset_world):
    from app.core.state import RT
    from app.ml.forecaster import rebuild_forecasts
    from app.services.alerts import regenerate_alerts

    status = client.get("/api/sim/status").json()
    assert status["tick"] == 0
    assert status["sim_time"]
    assert isinstance(status["outbreak_kinds"], list) and status["outbreak_kinds"]

    spawned = client.post("/api/sim/outbreak", json={"district_id": 202}).json()
    assert spawned["district_id"] == 202
    assert spawned["kind"] in {k for k in ("ADD", "ILI", "DENGUE", "PNEUMONIA", "TYPHOID")}

    map_body = client.get("/api/map/districts").json()
    d202 = next(d for d in map_body["districts"] if d["id"] == 202)
    assert d202["outbreak"] is True
    assert any(o["district_id"] == 202 for o in map_body["outbreaks"])

    # leave the world exactly as we found it
    RT.outbreaks.clear()
    rebuild_forecasts()
    regenerate_alerts()


def test_districts_endpoint(client, reset_world):
    body = client.get("/api/districts?state=KA").json()
    assert {d["name"] for d in body["districts"]} == {"Bengaluru Urban"}


def test_states_endpoint(client, reset_world):
    body = client.get("/api/states").json()
    codes = {s["code"] for s in body["states"]}
    assert codes == {"KA", "MH"}
