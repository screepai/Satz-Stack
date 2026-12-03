import pytest
from app import client_limits, tutor, rooms, custom, ranked, sync, listen_tts


def test_tutor_device_and_ip_quotas():
    def take(device):
        with tutor._call_slot(client_limits.identity("school", device)) as outcome:
            return outcome
    for _ in range(40):
        assert not take("a")
    assert take("a") == "canned:client_limit"
    assert not take("b")
    for i in range(209):
        assert not take(str(i))
    assert take("new") == "canned:client_limit"
    tutor.reset()
    for _ in range(40):
        assert not take(None)
    assert take(None) == "canned:client_limit"


@pytest.mark.parametrize("kind,limit", [("rooms",5),("custom",10),("ranked",30),("race",10),("pvp",60),("nickname",60),("listen",60),("sync",5)])
def test_existing_limiter_seams(kind, limit):
    if kind in ("rooms", "custom"):
        module = rooms if kind == "rooms" else custom
        module.reset_rate_limits()
        take = lambda client: module._take_slot(client_limits.keys(client))
    elif kind == "listen":
        listen_tts._hits.clear()
        take = listen_tts._take_slot
    elif kind == "sync":
        sync.reset_rate_limits()
        take = lambda client: sync._take_slot("create", client)
    else:
        limiter = {"ranked": ranked._run_limiter, "race": ranked._race_limiter,
                   "pvp": ranked._pvp_limiter, "nickname": ranked._nickname_limiter}[kind]
        limiter.reset()
        take = limiter.take
    for _ in range(limit):
        take(("school", "a"))
    with pytest.raises(Exception) as err:
        take(("school", "a"))
    assert getattr(err.value, "status", getattr(err.value, "status_code", None)) == 429
    for i in range(limit * 9):
        take(("school", str(i)))
    with pytest.raises(Exception):
        take(("school", "new"))
    for _ in range(limit):
        take("other-ip")
    with pytest.raises(Exception):
        take("other-ip")


def test_optional_header(client):
    from starlette.requests import Request
    request = Request({"type":"http", "headers":[(b"x-device-id",b"device")], "client":("school",1)})
    assert client_limits.request_client(request) == ("school", "device")
