# -*- coding: utf-8 -*-
"""
BAZAR — NFT-подарки: коллекции коллекционных анимированных подарков.

Подключается из forum.py (DDL / install).

  • Каталог лежит в forum_gifts/catalog.json (коллекции → подарки, тираж supply), картинки — forum_gifts/<slug>.webp
    (анимированный webp). Чтобы добавить подарок: положите <slug>.webp и допишите его в catalog.json — перезапуск сервера.
  • Каждый отправленный подарок — уникальный экземпляр: свой порядковый номер («№ 17 из 5 000») и случайный фон.
    Номера выдаются по счётчику (forum_gift_counter), поэтому не повторяются; когда тираж кончился — подарок больше не отправить.
  • Подарок бесплатный. Получатель может скрыть его в профиле или передать дальше. Лимит — 20 действий (отправка + передача) в сутки.

  GET  /forum/api/gifts/catalog            — коллекции, сколько выпущено, сколько действий осталось на сегодня
  GET  /forum/api/gifts/user?id=           — подарки пользователя (скрытые видит только он сам)
  GET  /forum/api/gifts/item?id=           — карточка одного экземпляра
  POST /forum/api/gifts/send               {to, slug, note?}
  POST /forum/api/gifts/transfer           {item_id, to}
  POST /forum/api/gifts/hide               {item_id, hidden}
  GET  /forum/api/gifts/img/{slug}         — картинка (публичная, кэшируется)
"""
from __future__ import annotations

import json
import logging
import os
import random
import re

from aiohttp import web

import forum as F
from forum import FErr, J, api, jbody, to_int

P = F.P
log = logging.getLogger("forum.gifts")

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forum_gifts")
DAILY_LIMIT = 20            # отправок + передач за 24 часа
NOTE_MAX = 120

DDL = """
CREATE TABLE IF NOT EXISTS forum_gift_counter(slug TEXT PRIMARY KEY, n INT NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS forum_gift_items(
    id SERIAL PRIMARY KEY, slug TEXT NOT NULL, serial INT NOT NULL, owner_id BIGINT NOT NULL, creator_id BIGINT NOT NULL,
    backdrop TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', hidden BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(), received_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS forum_gift_items_serial_idx ON forum_gift_items(slug, serial);
CREATE INDEX IF NOT EXISTS forum_gift_items_owner_idx ON forum_gift_items(owner_id, received_at DESC);
CREATE TABLE IF NOT EXISTS forum_gift_log(
    id SERIAL PRIMARY KEY, item_id INT NOT NULL, from_id BIGINT NOT NULL, to_id BIGINT NOT NULL, kind TEXT NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS forum_gift_log_from_idx ON forum_gift_log(from_id, at DESC);
CREATE TABLE IF NOT EXISTS forum_msg_gifts(
    msg_id BIGINT PRIMARY KEY REFERENCES direct_messages(id) ON DELETE CASCADE, item_id INT NOT NULL, kind TEXT NOT NULL DEFAULT 'send');
"""

# фоны экземпляров: (код, название, цвет 1, цвет 2, вес выпадения)
BACKDROPS = [
    ("dusk", "Сумерки", "#3b2f6b", "#14102a", 30),
    ("mint", "Мята", "#2f7d6d", "#0f2b2a", 24),
    ("peach", "Персик", "#c9714f", "#4a2018", 20),
    ("ocean", "Океан", "#2d6fb0", "#0c2140", 14),
    ("rose", "Роза", "#b24a7a", "#3a1229", 8),
    ("gold", "Золото", "#c9a227", "#3d2e05", 3),
    ("void", "Пустота", "#2a2a2e", "#050507", 1),
]
BD = {b[0]: b for b in BACKDROPS}

_CAT = {"collections": [], "items": {}}


def load_catalog():
    """Читает catalog.json; пропускает подарки без картинки."""
    with open(os.path.join(DIR, "catalog.json"), encoding="utf-8") as f:
        raw = json.load(f)
    cols, items = [], {}
    for c in raw.get("collections", []):
        its = []
        for it in c.get("items", []):
            slug = str(it.get("slug", ""))
            if not re.fullmatch(r"[a-z0-9-]{1,40}", slug) or not os.path.exists(os.path.join(DIR, slug + ".webp")) or slug in items:
                log.warning("gift %r пропущен (нет картинки или неверный slug)", slug)
                continue
            d = {"slug": slug, "title": str(it.get("title") or slug)[:60], "supply": max(1, to_int(it.get("supply"), 1000)),
                 "collection": c["id"], "collection_title": c.get("title", "")}
            d["rarity"] = rarity_of(d["supply"])
            its.append(d)
            items[slug] = d
        if its:
            cols.append({"id": c["id"], "title": c.get("title", c["id"]), "emoji": c.get("emoji", ""), "items": its})
    _CAT["collections"], _CAT["items"] = cols, items
    return _CAT


def rarity_of(supply):
    return "legendary" if supply <= 1000 else "epic" if supply <= 5000 else "rare" if supply <= 10000 else "common"


def pick_backdrop(rng=random):
    return rng.choices([b[0] for b in BACKDROPS], weights=[b[4] for b in BACKDROPS])[0]


def _bd_json(code):
    b = BD.get(code) or BD["dusk"]
    return {"code": b[0], "name": b[1], "c1": b[2], "c2": b[3]}


def _item_json(r, um=None):
    g = _CAT["items"].get(r["slug"])
    if not g:
        return None
    out = {"id": r["id"], "slug": r["slug"], "title": g["title"], "collection": g["collection_title"], "rarity": g["rarity"],
           "serial": r["serial"], "supply": g["supply"], "backdrop": _bd_json(r["backdrop"]), "note": r["note"], "hidden": r["hidden"],
           "ts": r["received_at"].timestamp()}
    if um is not None:
        out["owner"] = um.get(r["owner_id"])
        out["creator"] = um.get(r["creator_id"])
    return out


async def _actions_left(uid):
    n = await P().fetchval("SELECT count(*) FROM forum_gift_log WHERE from_id=$1 AND at > now() - interval '24 hours'", uid)
    return max(0, DAILY_LIMIT - n)


async def _check_target(me, to):
    if not to or to <= 0 or to == me or not await P().fetchval("SELECT 1 FROM users WHERE user_id=$1", to):
        raise FErr(400, "bad_user", "Выберите другого получателя")
    by_me, by_peer = await F.bm.block_state(me, to)
    if by_me or by_peer:
        raise FErr(403, "blocked", "Подарок недоступен (блокировка)")
    await F.need_allowed(me, to, "dms")


async def mint(slug, creator, to, note):
    """Выпускает новый экземпляр: берёт следующий номер по счётчику; сверх тиража — ошибка."""
    g = _CAT["items"].get(slug)
    if not g:
        raise FErr(400, "bad_gift", "Такого подарка нет")
    async with P().acquire() as c:
        async with c.transaction():
            n = await c.fetchval(
                "INSERT INTO forum_gift_counter(slug,n) VALUES($1,1) ON CONFLICT(slug) DO UPDATE SET n=forum_gift_counter.n+1 RETURNING n", slug)
            if n > g["supply"]:
                raise FErr(409, "sold_out", "Тираж этого подарка закончился")
            iid = await c.fetchval(
                "INSERT INTO forum_gift_items(slug,serial,owner_id,creator_id,backdrop,note) VALUES($1,$2,$3,$4,$5,$6) RETURNING id",
                slug, n, to, creator, pick_backdrop(), note)
            await c.execute("INSERT INTO forum_gift_log(item_id,from_id,to_id,kind) VALUES($1,$2,$3,'send')", iid, creator, to)
    return iid


async def chat_card(frm, to, iid, kind="send"):
    """Подарок появляется в личном чате карточкой: красивый пузырь с картинкой, номером и подписью.
    Это обычное сообщение (видно в списке чатов и пушах), к которому привязан экземпляр подарка."""
    try:
        r = await P().fetchrow("SELECT slug FROM forum_gift_items WHERE id=$1", iid)
        g = _CAT["items"].get(r["slug"]) if r else None
        if not g:
            return
        body = ("🎁 Передан подарок · " if kind == "transfer" else "🎁 Подарок · ") + g["title"]
        mid = await P().fetchval("INSERT INTO direct_messages(sender_id,recipient_id,body) VALUES($1,$2,$3) RETURNING id", frm, to, body)
        await P().execute("INSERT INTO forum_msg_gifts(msg_id,item_id,kind) VALUES($1,$2,$3)", mid, iid, kind)
        F.push_dm_all(frm, to, None, body, None, None)
    except Exception:
        log.exception("gift chat card failed")


async def msg_gifts(msg_ids):
    """{id сообщения: карточка подарка} для списка сообщений чата."""
    if not msg_ids:
        return {}
    rows = await P().fetch(
        """SELECT g.msg_id, g.kind AS mkind, i.* FROM forum_msg_gifts g JOIN forum_gift_items i ON i.id=g.item_id WHERE g.msg_id=ANY($1::bigint[])""", list(msg_ids))
    out = {}
    for r in rows:
        j = _item_json(r)
        if j:
            j["kind"] = r["mkind"]
            j.pop("hidden", None)
            out[r["msg_id"]] = j
    return out


@api
async def a_catalog(request):
    me = request["fuid"]
    rows = await P().fetch("SELECT slug,n FROM forum_gift_counter")
    made = {r["slug"]: r["n"] for r in rows}
    cols = []
    for c in _CAT["collections"]:
        cols.append({"id": c["id"], "title": c["title"], "emoji": c["emoji"],
                     "items": [{**i, "minted": min(made.get(i["slug"], 0), i["supply"])} for i in c["items"]]})
    return J({"collections": cols, "left": await _actions_left(me), "limit": DAILY_LIMIT})


@api
async def a_user(request):
    me = request["fuid"]
    uid = to_int(request.query.get("id")) or me
    rows = await P().fetch(
        "SELECT * FROM forum_gift_items WHERE owner_id=$1" + ("" if uid == me else " AND NOT hidden") + " ORDER BY received_at DESC LIMIT 200", uid)
    um = await F.users_map([x for r in rows for x in (r["owner_id"], r["creator_id"])])
    items = [j for j in (_item_json(r, um) for r in rows) if j]
    return J({"items": items, "own": uid == me})


@api
async def a_item(request):
    me = request["fuid"]
    r = await P().fetchrow("SELECT * FROM forum_gift_items WHERE id=$1", to_int(request.query.get("id")))
    if not r or (r["hidden"] and r["owner_id"] != me):
        raise FErr(404, "not_found", "Подарок не найден")
    um = await F.users_map([r["owner_id"], r["creator_id"]])
    return J({"item": _item_json(r, um), "mine": r["owner_id"] == me})


@api
async def a_send(request):
    me = request["fuid"]
    d = await jbody(request)
    to = to_int(d.get("to"))
    slug = str(d.get("slug") or "")
    note = " ".join(str(d.get("note") or "").split())[:NOTE_MAX]
    if slug not in _CAT["items"]:
        raise FErr(400, "bad_gift", "Такого подарка нет")
    await _check_target(me, to)
    if await _actions_left(me) <= 0:
        raise FErr(429, "limit", "Лимит подарков на сегодня исчерпан — попробуйте завтра")
    iid = await mint(slug, me, to, note)
    await F.notify(to, "gift", me)
    await chat_card(me, to, iid, "send")
    r = await P().fetchrow("SELECT * FROM forum_gift_items WHERE id=$1", iid)
    return J({"item": _item_json(r), "left": await _actions_left(me)})


@api
async def a_transfer(request):
    me = request["fuid"]
    d = await jbody(request)
    iid, to = to_int(d.get("item_id")), to_int(d.get("to"))
    await _check_target(me, to)
    if await _actions_left(me) <= 0:
        raise FErr(429, "limit", "Лимит подарков на сегодня исчерпан — попробуйте завтра")
    async with P().acquire() as c:
        async with c.transaction():
            ok = await c.fetchval(
                "UPDATE forum_gift_items SET owner_id=$1,hidden=FALSE,received_at=now() WHERE id=$2 AND owner_id=$3 RETURNING 1", to, iid, me)
            if not ok:
                raise FErr(404, "not_found", "Это не ваш подарок")
            await c.execute("INSERT INTO forum_gift_log(item_id,from_id,to_id,kind) VALUES($1,$2,$3,'transfer')", iid, me, to)
    await F.notify(to, "gift", me)
    await chat_card(me, to, iid, "transfer")
    return J({"ok": True, "left": await _actions_left(me)})


@api
async def a_hide(request):
    me = request["fuid"]
    d = await jbody(request)
    ok = await P().fetchval("UPDATE forum_gift_items SET hidden=$1 WHERE id=$2 AND owner_id=$3 RETURNING 1",
                            bool(d.get("hidden")), to_int(d.get("item_id")), me)
    if not ok:
        raise FErr(404, "not_found", "Это не ваш подарок")
    return J({"ok": True})


async def a_img(request):
    slug = request.match_info.get("slug", "")
    if slug.endswith(".webp"):
        slug = slug[:-5]
    if slug not in _CAT["items"]:
        raise web.HTTPNotFound()
    return web.FileResponse(os.path.join(DIR, slug + ".webp"), headers={"Cache-Control": "public, max-age=604800, immutable"})


def install(r, A):
    load_catalog()
    log.info("NFT-подарки: %d коллекций, %d подарков", len(_CAT["collections"]), len(_CAT["items"]))
    r.add_get(A + "/gifts/catalog", a_catalog)
    r.add_get(A + "/gifts/user", a_user)
    r.add_get(A + "/gifts/item", a_item)
    r.add_post(A + "/gifts/send", a_send)
    r.add_post(A + "/gifts/transfer", a_transfer)
    r.add_post(A + "/gifts/hide", a_hide)
    r.add_get(A + "/gifts/img/{slug}", a_img)
