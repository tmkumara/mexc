import json

from app import db
from app.webapi import _sign, _valid, make_app
from tests.shapes import path
from tests.test_patterns import CASES


async def test_login_and_api(aiohttp_client, conn):
    df = path(CASES["double_top"])
    db.save_candles(conn, "BTC_USDT", "4h", df)
    db.add_alert(conn, "pattern_near", "BTC_USDT", "4h", "k", {"symbol": "BTC_USDT", "kind": "double_top"})
    client = await aiohttp_client(make_app(conn, "pw", "secret"))
    assert (await client.get("/api/alerts")).status == 401
    assert (await client.post("/api/login", json={"password": "bad"})).status == 403
    assert (await client.post("/api/login", json={"password": "pw"})).status == 200
    rows = await (await client.get("/api/alerts")).json()
    assert rows[0]["type"] == "pattern_near" and rows[0]["kind"] == "double_top" and rows[0]["symbol"] == "BTC_USDT"
    cs = await (await client.get("/api/candles?symbol=BTC_USDT&tf=4h&limit=10")).json()
    assert len(cs) == 10 and len(cs[0]) == 6
    ov = await (await client.get("/api/overview")).json()
    assert ov["regime"]["regime"] in ("bull", "bear", "mixed") and ov["alerts_24h"]["pattern_near"] == 1
    assert (await client.get("/")).status == 200


def test_cookie_signature():
    t = _sign("s", 2_000_000_000)
    assert _valid("s", t, now=1_900_000_000)
    assert not _valid("other", t, now=1_900_000_000)
    assert not _valid("s", t, now=2_100_000_000)
    assert not _valid("s", "123.abc")
