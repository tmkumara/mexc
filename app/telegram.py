"""Telegram Bot API over aiohttp (sendPhoto / sendMessage)."""

from __future__ import annotations

import aiohttp

API = "https://api.telegram.org/bot{token}/{method}"


async def send_photo(session: aiohttp.ClientSession, token: str, chat_id: str, png: bytes, caption: str) -> None:
    form = aiohttp.FormData()
    form.add_field("chat_id", chat_id)
    form.add_field("caption", caption[:1024])
    form.add_field("parse_mode", "HTML")
    form.add_field("photo", png, filename="chart.png", content_type="image/png")
    async with session.post(API.format(token=token, method="sendPhoto"), data=form) as r:
        body = await r.json(content_type=None)
        if not body.get("ok"):
            raise RuntimeError(f"Telegram sendPhoto failed: {body}")


async def send_message(session: aiohttp.ClientSession, token: str, chat_id: str, text: str) -> None:
    async with session.post(API.format(token=token, method="sendMessage"),
                            json={"chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML"}) as r:
        body = await r.json(content_type=None)
        if not body.get("ok"):
            raise RuntimeError(f"Telegram sendMessage failed: {body}")
