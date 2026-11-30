# -*- coding: utf-8 -*-
"""
BAZAR — секретные чаты со сквозным шифрованием (end-to-end).

Сервер НИКОГДА не видит ключей и текста: он хранит только шифртекст, номер сообщения и время.
Всё шифрование делает клиент (tools/secret/secret.js, WebCrypto):

  • у каждого секретного чата — своя пара ключей ECDH P-256, созданная на устройстве (приватный ключ не покидает устройство);
  • общий секрет ECDH → HKDF → две цепочки ключей (A→B и B→A), на каждое сообщение — новый ключ (HMAC-ратчет),
    использованный ключ стирается → прошлые сообщения не расшифровать даже при взломе устройства потом (прямая секретность);
  • AES-256-GCM, номер сообщения и участники — в AAD (нельзя переставить, подменить или повторить);
  • вложения (фото, файлы) шифруются отдельным случайным ключом ДО загрузки; ключ лежит внутри зашифрованного сообщения;
  • самоуничтожение: срок жизни сообщения задаёт отправитель — по истечении сервер удаляет шифртекст и вложение;
  • проверка собеседника: «отпечаток» (из двух открытых ключей) — сверьте его при встрече/в звонке, это защита от подмены ключей сервером.

Чат привязан к устройству (как секретные чаты в Telegram): на другом устройстве прочитать его нельзя.
Подключается из forum.py (install / DDL).
"""
from __future__ import annotations

import base64
import re

from aiohttp import web

import forum as F
from forum import FErr, J, api, jbody, to_int

P = F.P

DDL = """
CREATE TABLE IF NOT EXISTS forum_secret_chats(
    id BIGSERIAL PRIMARY KEY, a_id BIGINT NOT NULL, b_id BIGINT NOT NULL, a_pub TEXT NOT NULL, b_pub TEXT,
    state TEXT NOT NULL DEFAULT 'pending', created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS forum_secret_chats_a_idx ON forum_secret_chats(a_id);
CREATE INDEX IF NOT EXISTS forum_secret_chats_b_idx ON forum_secret_chats(b_id);
CREATE TABLE IF NOT EXISTS forum_secret_msgs(
    id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL REFERENCES forum_secret_chats(id) ON DELETE CASCADE, sender_id BIGINT NOT NULL,
    n INT NOT NULL, ct BYTEA NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ);
CREATE INDEX IF NOT EXISTS forum_secret_msgs_chat_idx ON forum_secret_msgs(chat_id, id);
CREATE INDEX IF NOT EXISTS forum_secret_msgs_exp_idx ON forum_secret_msgs(expires_at) WHERE expires_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS forum_secret_blobs(
    id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL REFERENCES forum_secret_chats(id) ON DELETE CASCADE, uploader_id BIGINT NOT NULL,
    data BYTEA NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '8 days');
"""

MSG_MAX = 96 * 1024                  # шифртекст одного сообщения
BLOB_MAX = 12 * 1024 * 1024          # зашифрованное вложение
TTL_ALLOWED = (0, 60, 3600, 86400, 604800)
PUB_RE = re.compile(r"^[A-Za-z0-9_\-]{80,120}$")       # P-256, несжатая точка (65 байт) в base64url
MAX_OPEN = 12                         # открытых секретных чатов на человека


def _b64d(s):
    s = str(s or "")
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except Exception:
        raise FErr(400, "bad_input", "Неверные данные")


def _b64e(b):
    return base64.urlsafe_b64encode(bytes(b)).decode().rstrip("=")


async def _purge():
    await P().execute("DELETE FROM forum_secret_msgs WHERE expires_at IS NOT NULL AND expires_at < now()")
    await P().execute("DELETE FROM forum_secret_blobs WHERE expires_at < now()")


async def _chat(me, cid, need_active=False):
    r = await P().fetchrow("SELECT * FROM forum_secret_chats WHERE id=$1 AND state<>'closed' AND (a_id=$2 OR b_id=$2)", cid, me)
    if not r:
        raise FErr(404, "not_found", "Секретный чат не найден или закрыт")
    if need_active and r["state"] != "active":
        raise FErr(409, "not_active", "Собеседник ещё не принял секретный чат")
    return r


def _chat_json(r, me, um):
    peer = r["b_id"] if r["a_id"] == me else r["a_id"]
    return {"id": r["id"], "peer": um.get(peer) or F.ghost(peer), "state": r["state"], "initiator": r["a_id"] == me,
            "a_pub": r["a_pub"], "b_pub": r["b_pub"], "ts": r["updated_at"].timestamp(), "created": r["created_at"].timestamp()}


@api
async def a_list(request):
    me = request["fuid"]
    await _purge()
    rows = await P().fetch("SELECT * FROM forum_secret_chats WHERE state<>'closed' AND (a_id=$1 OR b_id=$1) ORDER BY updated_at DESC LIMIT 100", me)
    um = await F.users_map([r["a_id"] if r["b_id"] == me else r["b_id"] for r in rows])
    return J({"chats": [_chat_json(r, me, um) for r in rows]})


@api
async def a_start(request):
    """Создать секретный чат: {peer, pub} — pub = открытый ключ устройства для ЭТОГО чата."""
    me = request["fuid"]
    d = await jbody(request)
    peer, pub = to_int(d.get("peer")), str(d.get("pub") or "")
    if not peer or peer == me or not PUB_RE.match(pub):
        raise FErr(400, "bad_input", "Неверный запрос")
    if not await P().fetchval("SELECT 1 FROM users WHERE user_id=$1", peer):
        raise FErr(404, "not_found", "Пользователь не найден")
    from support import SUPPORT_ID
    if peer == SUPPORT_ID:
        raise FErr(400, "bad_input", "Секретный чат с поддержкой невозможен")
    by_me, by_peer = await F.bm.block_state(me, peer)
    if by_me or by_peer:
        raise FErr(403, "blocked", "Сообщения недоступны (блокировка)")
    await F.need_allowed(me, peer, "dms")
    if not F.bm.rate_ok(("fsecst", me), 3):
        raise FErr(429, "too_fast", "Не так быстро")
    if await P().fetchval("SELECT count(*) FROM forum_secret_chats WHERE state<>'closed' AND (a_id=$1 OR b_id=$1)", me) >= MAX_OPEN:
        raise FErr(400, "limit", "Не больше %d секретных чатов — закройте ненужные" % MAX_OPEN)
    cid = await P().fetchval("INSERT INTO forum_secret_chats(a_id,b_id,a_pub) VALUES($1,$2,$3) RETURNING id", me, peer, pub)
    try:
        F.push_dm_all(me, peer, None, "🔒 Запрос на секретный чат", None, None)      # без содержимого — его и нет
    except Exception:
        pass
    return J({"ok": True, "id": cid})


@api
async def a_accept(request):
    me = request["fuid"]
    d = await jbody(request)
    cid, pub = to_int(d.get("id")), str(d.get("pub") or "")
    if not PUB_RE.match(pub):
        raise FErr(400, "bad_input", "Неверный ключ")
    r = await _chat(me, cid)
    if r["b_id"] != me or r["state"] != "pending":
        raise FErr(409, "bad_state", "Чат уже принят или это не ваш запрос")
    await P().execute("UPDATE forum_secret_chats SET b_pub=$2, state='active', updated_at=now() WHERE id=$1", cid, pub)
    return J({"ok": True})


@api
async def a_close(request):
    """Закрыть и удалить секретный чат у обоих (шифртекст стирается с сервера)."""
    me = request["fuid"]
    cid = to_int((await jbody(request)).get("id"))
    await _chat(me, cid)
    await P().execute("DELETE FROM forum_secret_msgs WHERE chat_id=$1", cid)
    await P().execute("DELETE FROM forum_secret_blobs WHERE chat_id=$1", cid)
    await P().execute("UPDATE forum_secret_chats SET state='closed', updated_at=now() WHERE id=$1", cid)
    return J({"ok": True})


@api
async def a_messages(request):
    me = request["fuid"]
    cid = to_int(request.query.get("id"))
    after = to_int(request.query.get("after"))
    r = await _chat(me, cid)
    await _purge()
    rows = await P().fetch(
        "SELECT id,sender_id,n,ct,created_at,expires_at FROM forum_secret_msgs WHERE chat_id=$1 AND id>$2 ORDER BY id LIMIT 200", cid, after)
    alive = {m["id"] for m in rows}
    return J({"state": r["state"], "b_pub": r["b_pub"], "a_pub": r["a_pub"],
              "msgs": [{"id": m["id"], "from": m["sender_id"], "n": m["n"], "ct": _b64e(m["ct"]), "ts": m["created_at"].timestamp(),
                        "exp": m["expires_at"].timestamp() if m["expires_at"] else None} for m in rows],
              "more": len(rows) == 200, "alive": sorted(alive)[-1] if alive else after})


@api
async def a_ids(request):
    """Какие из перечисленных сообщений ещё на сервере (удалённые/просроченные клиент убирает у себя)."""
    me = request["fuid"]
    cid = to_int(request.query.get("id"))
    await _chat(me, cid)
    await _purge()
    ids = [to_int(x) for x in str(request.query.get("ids") or "").split(",") if x.strip()][:400]
    rows = await P().fetch("SELECT id FROM forum_secret_msgs WHERE chat_id=$1 AND id=ANY($2::bigint[])", cid, ids)
    return J({"alive": [r["id"] for r in rows]})


@api
async def a_send(request):
    me = request["fuid"]
    d = await jbody(request)
    cid, n = to_int(d.get("id")), to_int(d.get("n"), -1)
    ct = _b64d(d.get("ct"))
    ttl = to_int(d.get("ttl"))
    if n < 0 or n > 10 ** 9 or not (16 < len(ct) <= MSG_MAX) or ttl not in TTL_ALLOWED:
        raise FErr(400, "bad_input", "Неверное сообщение")
    r = await _chat(me, cid, need_active=True)
    peer = r["b_id"] if r["a_id"] == me else r["a_id"]
    by_me, by_peer = await F.bm.block_state(me, peer)
    if by_me or by_peer:
        raise FErr(403, "blocked", "Сообщения недоступны (блокировка)")
    if not F.bm.rate_ok(("fsecmsg", me), 0.4):
        raise FErr(429, "too_fast", "Не так быстро")
    mid = await P().fetchval(
        "INSERT INTO forum_secret_msgs(chat_id,sender_id,n,ct,expires_at) VALUES($1,$2,$3,$4, CASE WHEN $5>0 THEN now() + make_interval(secs => $5) END) RETURNING id",
        cid, me, n, ct, ttl)
    await P().execute("UPDATE forum_secret_chats SET updated_at=now() WHERE id=$1", cid)
    try:
        F.push_dm_all(me, peer, None, "🔒 Секретное сообщение", None, None)
    except Exception:
        pass
    return J({"ok": True, "id": mid})


@api
async def a_delete(request):
    """Удалить сообщения у обоих: {id, ids:[…]}."""
    me = request["fuid"]
    d = await jbody(request)
    cid = to_int(d.get("id"))
    await _chat(me, cid)
    ids = [to_int(x) for x in (d.get("ids") or [])][:200]
    await P().execute("DELETE FROM forum_secret_msgs WHERE chat_id=$1 AND id=ANY($2::bigint[])", cid, ids)
    return J({"ok": True})


@api
async def a_blob_put(request):
    """Зашифрованное вложение: multipart (id чата, file = шифртекст). Сервер видит только случайные байты."""
    me = request["fuid"]
    form = await request.clone(client_max_size=BLOB_MAX + 1024 * 1024).post()
    cid = to_int(form.get("id"))
    await _chat(me, cid, need_active=True)
    f = form.get("file")
    if f is None or not hasattr(f, "file"):
        raise FErr(400, "no_file", "Нет файла")
    data = f.file.read(BLOB_MAX + 1)
    if not data or len(data) > BLOB_MAX:
        raise FErr(400, "bad_size", "Вложение больше %d МБ" % (BLOB_MAX // 1048576))
    if not F.bm.rate_ok(("fsecblob", me), 1):
        raise FErr(429, "too_fast", "Не так быстро")
    bid = await P().fetchval("INSERT INTO forum_secret_blobs(chat_id,uploader_id,data) VALUES($1,$2,$3) RETURNING id", cid, me, data)
    return J({"ok": True, "id": bid})


async def a_blob_get(request):
    """Отдаёт шифртекст вложения. Нужен токен (Authorization: Bearer) — клиент скачивает через fetch и расшифровывает."""
    try:
        me = await F.uid_of(request, True)
    except FErr as e:
        return J({"error": e.code, "message": e.msg}, e.status)
    bid = to_int(request.match_info.get("bid"))
    r = await P().fetchrow("SELECT b.data,b.chat_id FROM forum_secret_blobs b WHERE b.id=$1 AND b.expires_at > now()", bid)
    if not r:
        raise web.HTTPNotFound()
    try:
        await _chat(me, r["chat_id"])
    except FErr:
        raise web.HTTPNotFound()
    return web.Response(body=bytes(r["data"]), content_type="application/octet-stream",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def install(r, A):
    S = A + "/secret"
    r.add_get(S + "/list", a_list)
    r.add_post(S + "/start", a_start)
    r.add_post(S + "/accept", a_accept)
    r.add_post(S + "/close", a_close)
    r.add_get(S + "/messages", a_messages)
    r.add_get(S + "/ids", a_ids)
    r.add_post(S + "/send", a_send)
    r.add_post(S + "/delete", a_delete)
    r.add_post(S + "/blob", a_blob_put)
    r.add_get(S + "/blob/{bid}", a_blob_get)
