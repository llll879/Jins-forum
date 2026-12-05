# -*- coding: utf-8 -*-
"""
BAZAR Premium — функции, которые меняют то, как человек пользуется форумом (значок и лимиты — в forum_wave.py):

  • Отложенные посты        — пост пишется сейчас, выходит в выбранное время (до 90 дней вперёд, до 10 в очереди).
                              Пока пост ждёт, он лежит в forum_scheduled (с фото, видео, обложками и файлами) и нигде не виден;
                              в нужную минуту фоновая задача создаёт настоящий пост — со свежим id, поэтому он встаёт в ленту наверх.
  • Статистика аккаунта     — просмотры, лайки, комментарии, закладки, подписчики; по дням за 14 дней; лучшие посты.
  • Пост, закреплённый в профиле — один пост всегда первым в вашем профиле.

  GET  /forum/api/premium/stats                — статистика (только Premium)
  GET  /forum/api/premium/scheduled            — очередь отложенных
  POST /forum/api/premium/scheduled/cancel     {id}
  POST /forum/api/premium/scheduled/now        {id} — опубликовать сразу
  POST /forum/api/premium/pin                  {post_id} — закрепить пост в профиле (0 — открепить)
"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging

import forum as F
import forum_wave as W
from forum import FErr, J, api, jbody, to_int

P = F.P
log = logging.getLogger("forum.prem")

SCHED_MAX = 10          # сколько постов может ждать в очереди
SCHED_DAYS = 90         # на сколько дней вперёд можно отложить
SCHED_MIN_SEC = 60      # не раньше, чем через минуту
STAT_DAYS = 14

DDL = """
CREATE TABLE IF NOT EXISTS forum_scheduled(
    id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, board_id INT, title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
    publish_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS forum_scheduled_at_idx ON forum_scheduled(publish_at);
CREATE INDEX IF NOT EXISTS forum_scheduled_user_idx ON forum_scheduled(user_id);
CREATE TABLE IF NOT EXISTS forum_sched_media(
    id SERIAL PRIMARY KEY, sched_id INT NOT NULL REFERENCES forum_scheduled(id) ON DELETE CASCADE,
    data BYTEA NOT NULL, mime TEXT NOT NULL, poster BYTEA, poster_mime TEXT);
CREATE INDEX IF NOT EXISTS forum_sched_media_idx ON forum_sched_media(sched_id);
CREATE TABLE IF NOT EXISTS forum_sched_files(
    id SERIAL PRIMARY KEY, sched_id INT NOT NULL REFERENCES forum_scheduled(id) ON DELETE CASCADE,
    name TEXT NOT NULL, mime TEXT NOT NULL, data BYTEA NOT NULL);
CREATE INDEX IF NOT EXISTS forum_sched_files_idx ON forum_sched_files(sched_id);
CREATE TABLE IF NOT EXISTS forum_profile_pin(
    user_id BIGINT PRIMARY KEY, post_id INT NOT NULL REFERENCES forum_posts(id) ON DELETE CASCADE);
"""


async def need_premium(uid, what="Эта функция"):
    if not await W.is_premium(uid):
        raise FErr(403, "premium_required", f"{what} — для BAZAR Premium")


# ============================================================================ отложенные посты
def parse_when(v):
    """'2026-12-05T18:30:00Z' / с часовым поясом -> aware datetime (UTC). Пусто -> None. Мусор или время вне окна -> FErr."""
    v = str(v or "").strip()
    if not v:
        return None
    try:
        t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise FErr(400, "bad_time", "Не удалось понять дату публикации")
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    t = t.astimezone(dt.timezone.utc)
    now = dt.datetime.now(dt.timezone.utc)
    if t < now + dt.timedelta(seconds=SCHED_MIN_SEC):
        raise FErr(400, "bad_time", "Выберите время хотя бы на минуту позже текущего")
    if t > now + dt.timedelta(days=SCHED_DAYS):
        raise FErr(400, "bad_time", f"Отложить можно не дальше чем на {SCHED_DAYS} дней")
    return t


async def schedule_post(uid, when, board, title, body, media, docs):
    """media: [(data, mime, poster, poster_mime)], docs: [(name, mime, data)]. -> id в очереди."""
    await need_premium(uid, "Отложенные посты")
    if await P().fetchval("SELECT count(*) FROM forum_scheduled WHERE user_id=$1", uid) >= SCHED_MAX:
        raise FErr(400, "sched_full", f"В очереди не больше {SCHED_MAX} постов — опубликуйте или отмените один из них")
    async with P().acquire() as con:
        async with con.transaction():
            sid = await con.fetchval("INSERT INTO forum_scheduled(user_id,board_id,title,body,publish_at) VALUES($1,$2,$3,$4,$5) RETURNING id",
                                     uid, board, title, body, when)
            for data, mime, pd, pm in media:
                await con.execute("INSERT INTO forum_sched_media(sched_id,data,mime,poster,poster_mime) VALUES($1,$2,$3,$4,$5)", sid, data, mime, pd, pm)
            for name, mime, data in docs:
                await con.execute("INSERT INTO forum_sched_files(sched_id,name,mime,data) VALUES($1,$2,$3,$4)", sid, name, mime, data)
    return sid


async def publish_scheduled(sid, only_user=None):
    """Превращает запись очереди в настоящий пост. -> id поста или None (уже опубликован / отменён / чужой)."""
    async with P().acquire() as con:
        async with con.transaction():
            r = await con.fetchrow("SELECT * FROM forum_scheduled WHERE id=$1 FOR UPDATE SKIP LOCKED", sid)
            if not r or (only_user is not None and r["user_id"] != only_user):
                return None
            board = r["board_id"]
            if board and not await con.fetchval("SELECT 1 FROM forum_boards WHERE id=$1", board):
                board = None
            pid = await con.fetchval("INSERT INTO forum_posts(user_id,board_id,title,body) VALUES($1,$2,$3,$4) RETURNING id",
                                     r["user_id"], board, r["title"], r["body"])
            for m in await con.fetch("SELECT data,mime,poster,poster_mime FROM forum_sched_media WHERE sched_id=$1 ORDER BY id", sid):
                await con.execute("INSERT INTO forum_images(post_id,data,mime,poster,poster_mime) VALUES($1,$2,$3,$4,$5)",
                                  pid, m["data"], m["mime"], m["poster"], m["poster_mime"])
            for f in await con.fetch("SELECT name,mime,data FROM forum_sched_files WHERE sched_id=$1 ORDER BY id", sid):
                await con.execute("INSERT INTO forum_files(post_id,name,mime,size,data) VALUES($1,$2,$3,$4,$5)",
                                  pid, f["name"], f["mime"], len(f["data"]), f["data"])
            await con.execute("DELETE FROM forum_scheduled WHERE id=$1", sid)
    try:
        await F.mentions(f"{r['title']}\n{r['body']}", r["user_id"], pid)
    except Exception:
        log.exception("mentions for scheduled post %s", pid)
    return pid


async def publish_due():
    n = 0
    for row in await P().fetch("SELECT id FROM forum_scheduled WHERE publish_at <= now() ORDER BY publish_at LIMIT 20"):
        try:
            if await publish_scheduled(row["id"]):
                n += 1
        except Exception:
            log.exception("publish scheduled %s", row["id"])
    return n


async def _loop():
    await asyncio.sleep(5)
    while True:
        try:
            await publish_due()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduler")
        await asyncio.sleep(20)


_task = None


def start():
    """Фоновая задача: раз в 20 секунд публикует созревшие отложенные посты."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.ensure_future(_loop())


@api
async def a_sched_list(request):
    me = request["fuid"]
    rows = await P().fetch(
        "SELECT s.id,s.title,s.body,s.board_id,s.publish_at,"
        "(SELECT count(*) FROM forum_sched_media m WHERE m.sched_id=s.id)::int media,"
        "(SELECT count(*) FROM forum_sched_files f WHERE f.sched_id=s.id)::int files "
        "FROM forum_scheduled s WHERE s.user_id=$1 ORDER BY s.publish_at", me)
    return J({"items": [{"id": r["id"], "title": r["title"], "body": r["body"][:200], "board_id": r["board_id"], "at": r["publish_at"].timestamp(),
                         "media": r["media"], "files": r["files"]} for r in rows], "max": SCHED_MAX})


@api
async def a_sched_cancel(request):
    me = request["fuid"]
    sid = to_int((await jbody(request)).get("id"))
    ok = await P().fetchval("DELETE FROM forum_scheduled WHERE id=$1 AND user_id=$2 RETURNING 1", sid, me)
    if not ok:
        raise FErr(404, "not_found", "Пост уже опубликован или удалён")
    return J({"ok": True})


@api
async def a_sched_now(request):
    me = request["fuid"]
    pid = await publish_scheduled(to_int((await jbody(request)).get("id")), only_user=me)
    if not pid:
        raise FErr(404, "not_found", "Пост уже опубликован или удалён")
    return J({"ok": True, "id": pid})


# ============================================================================ статистика
def _fill(rows, days):
    """[(date, n)] -> список из days чисел за последние дни (последний — сегодня, UTC)."""
    by = {r["d"]: r["n"] for r in rows}
    today = dt.datetime.now(dt.timezone.utc).date()
    return [by.get(today - dt.timedelta(days=days - 1 - i), 0) for i in range(days)]


@api
async def a_stats(request):
    me = request["fuid"]
    await need_premium(me, "Статистика")
    days = STAT_DAYS
    t = await P().fetchrow(
        "SELECT (SELECT count(*) FROM forum_posts WHERE user_id=$1 AND NOT deleted)::int posts,"
        "(SELECT coalesce(sum(views),0) FROM forum_posts WHERE user_id=$1 AND NOT deleted)::bigint views,"
        "(SELECT count(*) FROM forum_likes l JOIN forum_posts p ON p.id=l.target_id WHERE l.kind='p' AND p.user_id=$1 AND NOT p.deleted AND l.user_id<>$1)::int likes,"
        "(SELECT count(*) FROM forum_comments c JOIN forum_posts p ON p.id=c.post_id WHERE p.user_id=$1 AND NOT p.deleted AND NOT c.deleted AND c.user_id<>$1)::int comments,"
        "(SELECT count(*) FROM forum_bookmarks b JOIN forum_posts p ON p.id=b.post_id WHERE p.user_id=$1 AND NOT p.deleted AND b.user_id<>$1)::int saves,"
        "(SELECT count(*) FROM forum_follows WHERE followee_id=$1)::int followers", me)
    lk = await P().fetch(
        "SELECT (l.created_at AT TIME ZONE 'UTC')::date d, count(*)::int n FROM forum_likes l JOIN forum_posts p ON p.id=l.target_id "
        "WHERE l.kind='p' AND p.user_id=$1 AND l.user_id<>$1 AND l.created_at > now() - make_interval(days => $2) GROUP BY 1", me, days)
    cm = await P().fetch(
        "SELECT (c.created_at AT TIME ZONE 'UTC')::date d, count(*)::int n FROM forum_comments c JOIN forum_posts p ON p.id=c.post_id "
        "WHERE p.user_id=$1 AND c.user_id<>$1 AND NOT c.deleted AND c.created_at > now() - make_interval(days => $2) GROUP BY 1", me, days)
    fl = await P().fetch(
        "SELECT (created_at AT TIME ZONE 'UTC')::date d, count(*)::int n FROM forum_follows WHERE followee_id=$1 "
        "AND created_at > now() - make_interval(days => $2) GROUP BY 1", me, days)
    top = await P().fetch(
        "SELECT p.id,p.title,p.body,p.views,"
        "(SELECT count(*) FROM forum_likes l WHERE l.kind='p' AND l.target_id=p.id)::int likes,"
        "(SELECT count(*) FROM forum_comments c WHERE c.post_id=p.id AND NOT c.deleted)::int comments "
        "FROM forum_posts p WHERE p.user_id=$1 AND NOT p.deleted "
        "ORDER BY ((SELECT count(*) FROM forum_likes l WHERE l.kind='p' AND l.target_id=p.id)*2 + "
        "(SELECT count(*) FROM forum_comments c WHERE c.post_id=p.id AND NOT c.deleted)*3 + p.views/25.0) DESC, p.id DESC LIMIT 5", me)
    return J({"total": dict(t), "days": days, "likes": _fill(lk, days), "comments": _fill(cm, days), "followers": _fill(fl, days),
              "top": [{"id": r["id"], "title": r["title"] or " ".join((r["body"] or "").split())[:80] or "Пост",
                       "views": r["views"], "likes": r["likes"], "comments": r["comments"]} for r in top]})


# ============================================================================ пост, закреплённый в профиле
@api
async def a_pin(request):
    me = request["fuid"]
    pid = to_int((await jbody(request)).get("post_id"))
    if not pid:
        await P().execute("DELETE FROM forum_profile_pin WHERE user_id=$1", me)
        return J({"ok": True, "pinned": False})
    await need_premium(me, "Закреплённый пост в профиле")
    if not await P().fetchval("SELECT 1 FROM forum_posts WHERE id=$1 AND user_id=$2 AND NOT deleted", pid, me):
        raise FErr(404, "not_found", "Закрепить можно только свой пост")
    await P().execute("INSERT INTO forum_profile_pin(user_id,post_id) VALUES($1,$2) ON CONFLICT(user_id) DO UPDATE SET post_id=$2", me, pid)
    return J({"ok": True, "pinned": True})


async def pinned_of(pids):
    """Какие из постов закреплены в профиле автора -> set(post_id)."""
    if not pids:
        return set()
    rows = await P().fetch("SELECT post_id FROM forum_profile_pin WHERE post_id=ANY($1::int[])", list(pids))
    return {r["post_id"] for r in rows}


def install(r, A):
    r.add_get(A + "/premium/stats", a_stats)
    r.add_get(A + "/premium/scheduled", a_sched_list)
    r.add_post(A + "/premium/scheduled/cancel", a_sched_cancel)
    r.add_post(A + "/premium/scheduled/now", a_sched_now)
    r.add_post(A + "/premium/pin", a_pin)
