"""A browser waiting on a dashboard gets the committed snapshot without periodic reads."""
import asyncio
import secrets

from httpx import ASGITransport, AsyncClient

from app import dashboard_updates
from app.main import app


def test_teacher_watch_checks_key_and_wakes_after_a_join(monkeypatch):
    monkeypatch.setattr(dashboard_updates, "WAIT_S", 60)

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/rooms", json={"level": "beginner"})
            assert response.status_code == 200
            room = response.json()
            path = f"/api/rooms/{room['code']}"
            headers = {"X-Teacher-Key": room["teacher_key"]}
            assert (await client.get(f"{path}/updates")).status_code == 403
            initial = (await client.get(f"{path}/updates", headers=headers)).json()
            assert initial["snapshot"]["players"] == []
            watching = asyncio.create_task(client.get(f"{path}/updates", headers=headers,
                                                        params={"since": initial["revision"]}))
            player = await client.post(f"{path}/join", json={})
            assert player.status_code == 200
            update = (await asyncio.wait_for(watching, 5)).json()
            assert update["revision"] != initial["revision"]
            assert update["snapshot"]["players"][0]["player_id"] == player.json()["player_id"]

    asyncio.run(scenario())


def test_race_watch_wakes_when_a_run_starts(monkeypatch):
    monkeypatch.setattr(dashboard_updates, "WAIT_S", 60)

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            identity = {"nickname": "Mèo Xanh 42", "device_id": secrets.token_hex(16)}
            response = await client.post("/api/races", json={"level": "beginner", **identity})
            assert response.status_code == 200
            code = response.json()["code"]
            path = f"/api/races/{code}/updates"
            initial = (await client.get(path)).json()
            assert initial["snapshot"]["playing"] == 0
            watching = asyncio.create_task(client.get(path, params={"since": initial["revision"]}))
            started = await client.post("/api/runs", json={"kind": "race", "race": code, **identity})
            assert started.status_code == 200
            update = (await asyncio.wait_for(watching, 5)).json()
            assert update["revision"] != initial["revision"]
            assert update["snapshot"]["playing"] == 1

    asyncio.run(scenario())


def test_disconnect_releases_waiter_without_waiting_for_a_heartbeat(monkeypatch):
    monkeypatch.setattr(dashboard_updates, "WAIT_S", 60)

    async def scenario():
        code = "SMOKE"
        revision = await dashboard_updates.wait("race", code, None)
        incoming = asyncio.Queue()
        waiting = asyncio.create_task(dashboard_updates.wait_for_client(incoming.get, "race", code, revision))
        for _ in range(10):
            await asyncio.sleep(0)
            if ("race", code) in dashboard_updates._waiters:
                break
        assert ("race", code) in dashboard_updates._waiters
        incoming.put_nowait({"type": "http.disconnect"})
        assert await asyncio.wait_for(waiting, 1) is None
        assert ("race", code) not in dashboard_updates._waiters

    asyncio.run(scenario())
