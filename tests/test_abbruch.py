"""Abbrechbare Planung (0.91.1): trennt der Browser die Verbindung, hoert auch der Server auf."""
import json
import socket
import threading
import time

import pytest
import uvicorn

import abbruch
import planner
import streckenwahl
from test_planner_variants import S, Z, flach, valhalla  # noqa: F401 – Fixtures


@pytest.fixture(autouse=True)
def frisch():
    streckenwahl.clear()


@pytest.fixture
def zeichen():
    ev = threading.Event()
    token = abbruch._stop.set(ev)
    yield ev
    abbruch._stop.reset(token)


def test_ohne_zeichen_nie_abgebrochen():
    abbruch.pruefen()


def test_pool_gibt_das_zeichen_weiter(zeichen):
    with abbruch.Pool(2) as pool:
        assert list(pool.map(lambda x: abbruch.pruefen() or x, [1, 2])) == [1, 2]
        zeichen.set()
        with pytest.raises(abbruch.Abgebrochen):
            pool.submit(abbruch.pruefen).result()


def test_abbruch_beendet_die_variantensuche(valhalla, monkeypatch, zeichen):  # noqa: F811
    voll = len(_zaehle(valhalla, lambda: planner.apply_prefer([S, Z], {}, "fast", prefer="short")))
    streckenwahl.clear()
    post = planner.httpx.post

    def nach_dem_ersten(*a, **k):
        zeichen.set()
        return post(*a, **k)
    monkeypatch.setattr(planner.httpx, "post", nach_dem_ersten)
    vorher = len(valhalla)
    with pytest.raises(abbruch.Abgebrochen):
        planner.apply_prefer([S, Z], {}, "fast", prefer="short")
    time.sleep(0.2)
    assert len(valhalla) - vorher <= 5 < voll   # hoechstens, was schon unterwegs war


def _zaehle(calls, fn):
    n = len(calls)
    fn()
    return calls[n:]


@pytest.fixture
def server(monkeypatch):
    """Die echte App samt Middleware hinter einem echten uvicorn – der TestClient kann keine Verbindung trennen."""
    import main
    monkeypatch.setattr(main.auth, "basic_user", lambda hdr, app: "olaf")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    srv = uvicorn.Server(uvicorn.Config(main.app, log_level="warning", lifespan="off"))
    t = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    end = time.monotonic() + 10
    while not srv.started and time.monotonic() < end:
        time.sleep(0.02)
    yield sock.getsockname()[1]
    srv.should_exit = True
    t.join(10)


@pytest.mark.parametrize("pfad,name", [("/api/plan", "plan"), ("/api/plan/variants", "variants"), ("/api/plan/detour", "detour")])
def test_getrennte_verbindung_stoppt_die_rechnung(server, monkeypatch, pfad, name):
    laeuft, ende = threading.Event(), []

    def rechnet(*a, **k):
        laeuft.set()
        try:
            for _ in range(200):
                abbruch.pruefen()
                time.sleep(0.05)
            ende.append("durchgerechnet")
        except abbruch.Abgebrochen:
            ende.append("abgebrochen")
            raise
    monkeypatch.setattr(planner, name, rechnet)
    body = json.dumps({"points": [S, Z], "vehicle": {}}).encode()
    c = socket.create_connection(("127.0.0.1", server))
    c.sendall(f"POST {pfad} HTTP/1.1\r\nHost: tourakel.de\r\nUser-Agent: okhttp/5\r\nAuthorization: Basic eDp5\r\n"
              f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
    assert laeuft.wait(5)
    time.sleep(1.2)
    assert not ende   # solange der Browser wartet, wird gerechnet
    c.close()
    end = time.monotonic() + 5
    while not ende and time.monotonic() < end:
        time.sleep(0.05)
    assert ende == ["abgebrochen"]
