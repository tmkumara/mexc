"""Dashboard HTTP API and login (aiohttp.web). Reads the bot's SQLite database."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from pathlib import Path

from aiohttp import web

from app import db, regime
from app.scanner import rsi as rsi_scan

COOKIE = "sd_session"
SESSION_DAYS = 30
INDEX = Path(__file__).resolve().parent.parent / "web" / "index.html"


def _sign(secret: str, exp: int) -> str:
    sig = hmac.new(secret.encode(), str(exp).encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _valid(secret: str, token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    exp, _ = token.split(".", 1)
    if not exp.isdigit() or int(exp) < (now or time.time()):
        return False
    return hmac.compare_digest(_sign(secret, int(exp)), token)


def make_app(conn: sqlite3.Connection, password: str, secret: str = "") -> web.Application:
    secret = secret or secrets.token_hex(32)  # without a fixed secret, logins end on restart
    app = web.Application()

    @web.middleware
    async def auth(request, handler):
        if request.path.startswith("/api/") and request.path != "/api/login":
            if not _valid(secret, request.cookies.get(COOKIE)):
                return web.json_response({"error": "login required"}, status=401)
        return await handler(request)

    app.middlewares.append(auth)

    async def index(_):
        return web.FileResponse(INDEX)

    async def login(request):
        body = await request.json()
        if not password or not hmac.compare_digest(str(body.get("password", "")), password):
            return web.json_response({"error": "wrong password"}, status=403)
        exp = int(time.time()) + SESSION_DAYS * 86400
        r = web.json_response({"ok": True})
        r.set_cookie(COOKIE, _sign(secret, exp), max_age=SESSION_DAYS * 86400, httponly=True, samesite="Strict",
                     secure=request.secure)
        return r

    async def logout(_):
        r = web.json_response({"ok": True})
        r.del_cookie(COOKIE)
        return r

    async def me(_):
        return web.json_response({"ok": True})

    def _change_24h(symbol):
        df = db.load_candles(conn, symbol, "1h", limit=25)
        if len(df) < 25:
            return None, None
        last, prev = float(df.close.iloc[-1]), float(df.close.iloc[0])
        return last, round(100 * (last / prev - 1), 2)

    async def overview(_):
        syms = db.active_symbols(conn)
        reg = regime.compute(conn, syms)
        btc, btc_ch = _change_24h("BTC_USDT")
        eth, eth_ch = _change_24h("ETH_USDT")
        snap = conn.execute("SELECT * FROM market_snapshots ORDER BY at DESC LIMIT 1").fetchone()
        since = int(time.time()) - 86400
        counts = dict(conn.execute("SELECT kind, COUNT(*) FROM alerts WHERE created_at >= ? GROUP BY kind",
                                   (since,)).fetchall())
        return web.json_response({
            "regime": reg, "btc": {"price": btc, "change_24h": btc_ch}, "eth": {"price": eth, "change_24h": eth_ch},
            "avg_rsi_4h": snap["avg_rsi_4h"] if snap else None, "breadth_4h": snap["breadth_4h"] if snap else None,
            "snapshot_at": snap["at"] if snap else None, "coins": len(syms), "alerts_24h": counts,
            "updated": int(time.time()),
        })

    async def alerts(request):
        limit = min(int(request.query.get("limit", 100)), 500)
        kind = request.query.get("kind")
        q, args = "SELECT * FROM alerts", []
        if kind:
            q, args = q + " WHERE kind = ?", [kind]
        rows = conn.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        return web.json_response([{**json.loads(r["payload_json"]), "id": r["id"], "type": r["kind"], "symbol": r["symbol"], "timeframe": r["timeframe"],
                                   "created_at": r["created_at"], "sent": r["sent_at"] is not None} for r in rows])

    async def candles(request):
        sym = request.query.get("symbol", "BTC_USDT")
        tf = request.query.get("tf", "4h")
        if tf not in ("1h", "4h", "1d"):
            raise web.HTTPBadRequest(text="bad timeframe")
        limit = min(int(request.query.get("limit", 150)), 1000)
        df = db.load_candles(conn, sym, tf, limit=limit)
        return web.json_response([[int(t), r.open, r.high, r.low, r.close, r.volume] for t, r in zip(df.index, df.itertuples())])

    async def heatmap(request):
        tf = request.query.get("tf", "4h")
        rows = rsi_scan.latest_heatmap(conn, tf)
        for r in rows:
            p, ch = _change_24h(r["symbol"])
            r["price"], r["change_24h"] = p, ch
        return web.json_response(rows)

    async def movers(_):
        out = []
        for s in db.active_symbols(conn):
            p, ch = _change_24h(s)
            if p is not None:
                out.append({"symbol": s, "price": p, "change_24h": ch})
        out.sort(key=lambda x: x["change_24h"])
        return web.json_response({"losers": out[:10], "gainers": out[::-1][:10]})

    app.add_routes([web.get("/", index), web.post("/api/login", login), web.post("/api/logout", logout),
                    web.get("/api/me", me), web.get("/api/overview", overview), web.get("/api/alerts", alerts),
                    web.get("/api/candles", candles), web.get("/api/heatmap", heatmap),
                    web.get("/api/movers", movers)])
    return app
