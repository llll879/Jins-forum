# -*- coding: utf-8 -*-
"""
BAZAR — свои треки в BAZAR WAVE, файлы и медиа в постах / комментариях, Premium.

Подключается из forum.py (install / start). Таблицы создаются сами (DDL).

  • WAVE: любой пользователь выкладывает свой трек НАПРЯМУЮ в BAZAR WAVE (без дистрибьюторов) —
    POST /wave/upload (файл + обложка + название + исполнитель + жанр). Трек сразу доступен всем:
    «Новое от слушателей», профиль артиста, поиск. GET /wave/list, /wave/track, /wave/file/{id}, /wave/cover/{id}.
    Лимит файла — WAVE_FILE_MB (по умолчанию 30, у Premium ×2). Плеер получает обычный трек (id «w123», src = файл).
  • Посты: к посту можно прикрепить ЛЮБЫЕ файлы (например, новый .apk) — таблица forum_files, отдача
    GET /file/{id} всегда как скачивание (не исполняется в браузере), с Range и докачкой, кусками из БД.
    Лимит одного файла — POST_FILE_MB (50, у Premium ×2), на пост — POST_FILES_TOTAL_MB (100, у Premium ×2).
  • Комментарии: фото, видео, голосовые и стикеры/эмодзи — forum_comment_media, GET /cmedia/{id}.
  • Премиум: forum_premium (user_id, until). Выдаёт владелец/админ: POST /premium/grant. Подробности — PREMIUM.md.
"""
from __future__ import annotations

import os
import re
import time
from urllib.parse import quote

from aiohttp import web

import forum as F
from forum import FErr, J, api, jbody, to_int

P = F.P

DDL = """
CREATE TABLE IF NOT EXISTS forum_wave_tracks(
    id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, title TEXT NOT NULL, artist TEXT NOT NULL DEFAULT '', genre TEXT NOT NULL DEFAULT '',
    duration INT NOT NULL DEFAULT 0, audio BYTEA NOT NULL, mime TEXT NOT NULL, size INT NOT NULL DEFAULT 0,
    cover BYTEA, cover_mime TEXT, plays INT NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted BOOLEAN NOT NULL DEFAULT FALSE);
CREATE INDEX IF NOT EXISTS forum_wave_tracks_new_idx ON forum_wave_tracks(id DESC) WHERE NOT deleted;
CREATE INDEX IF NOT EXISTS forum_wave_tracks_user_idx ON forum_wave_tracks(user_id) WHERE NOT deleted;
CREATE TABLE IF NOT EXISTS forum_files(
    id SERIAL PRIMARY KEY, post_id INT NOT NULL REFERENCES forum_posts(id) ON DELETE CASCADE, name TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT 'application/octet-stream', size BIGINT NOT NULL DEFAULT 0, data BYTEA NOT NULL,
    downloads INT NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS forum_files_post_idx ON forum_files(post_id);
CREATE TABLE IF NOT EXISTS forum_comment_media(
    id SERIAL PRIMARY KEY, comment_id INT NOT NULL REFERENCES forum_comments(id) ON DELETE CASCADE, kind TEXT NOT NULL,
    mime TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', dur INT NOT NULL DEFAULT 0, wave TEXT NOT NULL DEFAULT '',
    size INT NOT NULL DEFAULT 0, data BYTEA NOT NULL);
CREATE INDEX IF NOT EXISTS forum_comment_media_idx ON forum_comment_media(comment_id);
CREATE TABLE IF NOT EXISTS forum_premium(
    user_id BIGINT PRIMARY KEY, until TIMESTAMPTZ NOT NULL, granted_by BIGINT, note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now());
"""

# ---------------------------------------------------------------- лимиты
_MB = 1024 * 1024
WAVE_FILE = int(os.getenv("WAVE_FILE_MB", "30")) * _MB
WAVE_COVER = 900 * 1024
WAVE_PER_DAY = int(os.getenv("WAVE_PER_DAY", "10"))
POST_FILE = int(os.getenv("POST_FILE_MB", "50")) * _MB
POST_FILES_TOTAL = int(os.getenv("POST_FILES_TOTAL_MB", "100")) * _MB
POST_FILES_COUNT = int(os.getenv("POST_FILES_COUNT", "8"))
CM_IMG, CM_VID, CM_VOICE = 4 * _MB, 12 * _MB, 4 * _MB
CM_COUNT = 4
CHUNK = 1 * _MB
GENRES = {"hiphop", "pop", "rock", "electronic", "indie", "rnb", "lounge", "jazz", "folk", "metal", "ambient", ""}


# ---------------------------------------------------------------- Premium
async def premium_until(uid):
    r = await P().fetchval("SELECT until FROM forum_premium WHERE user_id=$1 AND until > now()", uid)
    return r


async def is_premium(uid) -> bool:
    return bool(await premium_until(uid))


async def mult(uid) -> int:
    """Множитель лимитов: Premium — ×2."""
    return 2 if await is_premium(uid) else 1


@api
async def a_premium(request):
    me = request["fuid"]
    u = await premium_until(me)
    return J({"active": bool(u), "until": u.timestamp() if u else None,
              "perks": PERKS, "limits": {"wave_mb": WAVE_FILE // _MB, "file_mb": POST_FILE // _MB, "total_mb": POST_FILES_TOTAL // _MB}})


PERKS = [
    {"k": "badge", "t": "Значок ✦ у ника", "d": "Виден в ленте, комментариях, чатах и профиле"},
    {"k": "video", "t": "Видео до 60 МБ", "d": "Вместо 20 МБ, а все вложения одного поста — до 120 МБ вместо 40"},
    {"k": "schedule", "t": "Отложенные посты", "d": "Напишите сейчас — пост выйдет сам в нужное время. До 90 дней вперёд, до 10 постов в очереди, с фото, видео и файлами"},
    {"k": "stats", "t": "Статистика аккаунта", "d": "Просмотры, лайки, комментарии, закладки и новые подписчики по дням, а ещё ваши лучшие посты"},
    {"k": "pin", "t": "Закреплённый пост в профиле", "d": "Один пост всегда первым в вашем профиле — для главной новости, прайса или проекта"},
    {"k": "limits", "t": "Лимиты ×2", "d": "Файлы в постах до 100 МБ (вместо 50), треки в WAVE до 60 МБ (вместо 30), 20 релизов в сутки"},
    {"k": "tracks", "t": "Больше музыки в профиле", "d": "20 треков вместо 10"},
    {"k": "files", "t": "До 16 файлов в посте", "d": "Вместо 8, общий объём до 200 МБ"},
    {"k": "gifs", "t": "300 «Моих GIF»", "d": "Вместо 100 — вся коллекция всегда под рукой"},
    {"k": "themes", "t": "Премиум-цвета и анимированный аватар", "d": "Градиентные акценты, GIF/видео-аватар", "soon": True},
    {"k": "relstats", "t": "Статистика релизов", "d": "Кто и когда слушал ваши треки и скачивал файлы", "soon": True},
]


@api
async def a_premium_grant(request):
    """Выдать / забрать Premium. Только админы (is_staff). {user_id, days} — days=0 забирает."""
    me = request["fuid"]
    if not await F.is_staff(me):
        raise FErr(403, "forbidden", "Только для админов")
    d = await jbody(request)
    uid, days = to_int(d.get("user_id")), max(0, min(to_int(d.get("days")), 3650))
    if not uid or not await P().fetchval("SELECT 1 FROM users WHERE user_id=$1", uid):
        raise FErr(404, "not_found", "Пользователь не найден")
    if not days:
        await P().execute("DELETE FROM forum_premium WHERE user_id=$1", uid)
        return J({"ok": True, "active": False})
    await P().execute(
        "INSERT INTO forum_premium(user_id,until,granted_by,note) VALUES($1, now() + make_interval(days => $2), $3, $4) "
        "ON CONFLICT(user_id) DO UPDATE SET until = GREATEST(forum_premium.until, now()) + make_interval(days => $2), granted_by=$3, note=$4",
        uid, days, me, str(d.get("note") or "")[:120])
    return J({"ok": True, "active": True})


async def premium_ids(ids):
    if not ids:
        return set()
    rows = await P().fetch("SELECT user_id FROM forum_premium WHERE until > now() AND user_id=ANY($1::bigint[])", list(ids))
    return {r["user_id"] for r in rows}


# ---------------------------------------------------------------- вспомогательное
def _clean(v, n, default=""):
    v = re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or "")).strip()
    return v[:n] or default


def _fname(name):
    name = os.path.basename(str(name or "").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f\"<>|:*?]+", "_", name).strip(" .") or "file"
    return name[:120]


_EXT_MIME = {"apk": "application/vnd.android.package-archive", "zip": "application/zip", "pdf": "application/pdf",
             "txt": "text/plain", "json": "application/json", "mp3": "audio/mpeg", "exe": "application/vnd.microsoft.portable-executable"}


def _file_mime(name, mime):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in _EXT_MIME:
        return _EXT_MIME[ext]
    m = str(mime or "").split(";")[0].strip().lower()
    # то, что браузер мог бы ИСПОЛНИТЬ (html, svg, js…), — отдаём просто как бинарник; всё равно всегда attachment
    if not m or m in ("text/html", "application/xhtml+xml", "image/svg+xml", "text/javascript", "application/javascript", "text/xml"):
        return "application/octet-stream"
    return m[:100]


async def _stream(request, table, col, rid, mime, size, headers, filename=None, inline=False):
    """Отдача BYTEA кусками (substring) — большой файл целиком в память не грузим. Поддержка Range."""
    size = int(size)
    h = dict(headers)
    h.update({"Accept-Ranges": "bytes", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})
    if filename:
        h["Content-Disposition"] = ("inline" if inline else "attachment") + "; filename*=UTF-8''" + quote(filename, safe="")
    start, end, status = 0, size - 1, 200
    m = re.match(r"bytes=(\d*)-(\d*)$", (request.headers.get("Range") or "").strip())
    if m and (m.group(1) or m.group(2)) and size:
        a, b = m.groups()
        start, end = (max(size - int(b), 0), size - 1) if not a else (int(a), min(int(b), size - 1) if b else size - 1)
        if start > end or start >= size:
            return web.Response(status=416, headers={"Content-Range": "bytes */%d" % size})
        status = 206
        h["Content-Range"] = "bytes %d-%d/%d" % (start, end, size)
    h["Content-Length"] = str(max(0, end - start + 1))
    resp = web.StreamResponse(status=status, headers=h)
    resp.content_type = mime
    await resp.prepare(request)
    pos = start
    while pos <= end:
        n = min(CHUNK, end - pos + 1)
        part = await P().fetchval(f"SELECT substring({col} from $2 for $3) FROM {table} WHERE id=$1", rid, pos + 1, n)
        if not part:
            break
        await resp.write(bytes(part))
        pos += len(part)
    await resp.write_eof()
    return resp


# ================================================================ WAVE: свои треки
def track_json(r, um=None, viewer=0):
    d = {"id": "w%d" % r["id"], "wid": r["id"], "t": r["title"], "a": r["artist"] or "Неизвестный исполнитель", "d": r["duration"],
         "src": "/forum/api/wave/file/%d" % r["id"], "img": ("/forum/api/wave/cover/%d" % r["id"]) if r["has_cover"] else "",
         "genre": r["genre"], "plays": r["plays"], "uid": r["user_id"], "ts": r["created_at"].timestamp(), "mine": r["user_id"] == viewer}
    if um is not None:
        u = um.get(r["user_id"])
        if u:
            d["by"] = {"id": u["id"], "name": u["name"]}
    return d


_COLS = "id,user_id,title,artist,genre,duration,plays,created_at,(cover IS NOT NULL) has_cover"


async def _rows_json(rows, viewer):
    um = await F.users_map([r["user_id"] for r in rows])
    return [track_json(r, um, viewer) for r in rows]


@api
async def a_wave_list(request):
    """tab: new (по умолчанию) | top | mine | user (id=…) ; q — поиск по названию/исполнителю; genre; offset."""
    me = request["fuid"]
    q = request.query
    tab = q.get("tab") or "new"
    off, limit = max(0, to_int(q.get("offset"))), 30
    where, args = ["NOT deleted"], []

    def add(cond, val):
        args.append(val)
        where.append(cond.replace("?", "$%d" % len(args)))
    if tab == "mine":
        add("user_id=?", me)
    elif tab == "user":
        add("user_id=?", to_int(q.get("id")))
    g = str(q.get("genre") or "")
    if g in GENRES and g:
        add("genre=?", g)
    s = str(q.get("q") or "").strip()[:60]
    if s:
        add("(title ILIKE ? OR artist ILIKE ?)", "%" + s.replace("%", "").replace("_", "\\_") + "%")
    order = "plays DESC, id DESC" if tab == "top" else "id DESC"
    rows = await P().fetch(f"SELECT {_COLS} FROM forum_wave_tracks WHERE {' AND '.join(where)} ORDER BY {order} LIMIT {limit} OFFSET {off}", *args)
    return J({"tracks": await _rows_json(rows, me), "more": len(rows) == limit})


@api
async def a_wave_track(request):
    me = request["fuid"]
    r = await P().fetchrow(f"SELECT {_COLS} FROM forum_wave_tracks WHERE id=$1 AND NOT deleted", to_int(request.query.get("id")))
    if not r:
        raise FErr(404, "not_found", "Трек удалён или не найден")
    return J({"track": (await _rows_json([r], me))[0]})


@api
async def a_wave_upload(request):
    """Загрузить свой трек в BAZAR WAVE: multipart (file, cover?, title, artist, genre, duration)."""
    me = request["fuid"]
    if not F.bm.rate_ok(("wvup", me), 4):
        raise FErr(429, "too_fast", "Не так быстро")
    k = await mult(me)
    limit = WAVE_FILE * k
    form = await request.clone(client_max_size=limit + WAVE_COVER + 2 * _MB).post()
    f = form.get("file")
    if f is None or not hasattr(f, "file"):
        raise FErr(400, "no_file", "Файл не выбран")
    data = f.file.read(limit + 1)
    if not data or len(data) > limit:
        raise FErr(400, "bad_audio", "Файл слишком большой — до %d МБ%s" % (limit // _MB, "" if k > 1 else " (у Premium — до %d)" % (limit * 2 // _MB)))
    mime = F._pm_audio_mime(data)
    if not mime:
        raise FErr(400, "bad_audio", "Нужен аудиофайл: MP3, M4A, OGG, WAV, FLAC или WebM")
    if await P().fetchval("SELECT count(*) FROM forum_wave_tracks WHERE user_id=$1 AND created_at > now() - interval '1 day'", me) >= WAVE_PER_DAY * k:
        raise FErr(429, "limit", "Не больше %d треков в сутки" % (WAVE_PER_DAY * k))
    cover = cmime = None
    c = form.get("cover")
    if c is not None and hasattr(c, "file"):
        cb = c.file.read(WAVE_COVER + 1)
        if cb and len(cb) <= WAVE_COVER and F._pm_cover_mime(cb):
            cover, cmime = cb, F._pm_cover_mime(cb)
    name = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", getattr(f, "filename", "") or "")
    genre = str(form.get("genre") or "").strip().lower()
    me_name = (await F.users_map([me])).get(me, {}).get("name", "")
    rid = await P().fetchval(
        "INSERT INTO forum_wave_tracks(user_id,title,artist,genre,duration,audio,mime,size,cover,cover_mime) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) RETURNING id",
        me, _clean(form.get("title"), 120, _clean(name, 120, "Без названия")), _clean(form.get("artist"), 120, _clean(me_name, 120, "Неизвестный исполнитель")),
        genre if genre in GENRES else "", max(0, min(to_int(form.get("duration")), 36000)), data, mime, len(data), cover, cmime)
    r = await P().fetchrow(f"SELECT {_COLS} FROM forum_wave_tracks WHERE id=$1", rid)
    return J({"ok": True, "track": (await _rows_json([r], me))[0]})


async def _own_track(me, tid):
    r = await P().fetchrow("SELECT user_id FROM forum_wave_tracks WHERE id=$1 AND NOT deleted", tid)
    if not r:
        raise FErr(404, "not_found", "Трек не найден")
    if r["user_id"] != me and not await F.is_staff(me):
        raise FErr(403, "forbidden", "Это не ваш трек")


@api
async def a_wave_edit(request):
    me = request["fuid"]
    d = await jbody(request)
    tid = to_int(d.get("id"))
    await _own_track(me, tid)
    genre = str(d.get("genre") or "").strip().lower()
    await P().execute("UPDATE forum_wave_tracks SET title=$2, artist=$3, genre=$4 WHERE id=$1", tid, _clean(d.get("title"), 120, "Без названия"),
                      _clean(d.get("artist"), 120, "Неизвестный исполнитель"), genre if genre in GENRES else "")
    return J({"ok": True})


@api
async def a_wave_delete(request):
    me = request["fuid"]
    tid = to_int((await jbody(request)).get("id"))
    await _own_track(me, tid)
    await P().execute("UPDATE forum_wave_tracks SET deleted=TRUE, audio='\\x'::bytea, cover=NULL WHERE id=$1", tid)
    return J({"ok": True})


_plays = {}


@api
async def a_wave_play(request):
    me = request["fuid"]
    tid = to_int((await jbody(request)).get("id"))
    if tid and time.monotonic() - _plays.get((me, tid), 0) > 600:
        _plays[(me, tid)] = time.monotonic()
        if len(_plays) > 20000:
            _plays.clear()
        await P().execute("UPDATE forum_wave_tracks SET plays=plays+1 WHERE id=$1 AND NOT deleted AND user_id<>$2", tid, me)
    return J({"ok": True})


async def a_wave_file(request):
    tid = to_int(request.match_info.get("tid"))
    r = await P().fetchrow("SELECT mime,size FROM forum_wave_tracks WHERE id=$1 AND NOT deleted", tid)
    if not r:
        raise web.HTTPNotFound()
    return await _stream(request, "forum_wave_tracks", "audio", tid, r["mime"], r["size"], {"Cache-Control": "public, max-age=86400, immutable"})


async def a_wave_cover(request):
    r = await P().fetchrow("SELECT cover,cover_mime FROM forum_wave_tracks WHERE id=$1 AND NOT deleted AND cover IS NOT NULL", to_int(request.match_info.get("tid")))
    if not r:
        raise web.HTTPNotFound()
    return web.Response(body=bytes(r["cover"]), content_type=r["cover_mime"] or "image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400, immutable", "X-Content-Type-Options": "nosniff"})


# ================================================================ файлы в постах
async def files_from_form(form, already=0, already_bytes=0, uid=0):
    """Поле «file» (много штук): любые файлы. -> [(name, mime, data)]."""
    k = await mult(uid) if uid else 1
    one, total_lim = POST_FILE * k, POST_FILES_TOTAL * k
    out, total = [], already_bytes
    for f in form.getall("file", []):
        if not hasattr(f, "file"):
            continue
        data = f.file.read(one + 1)
        if not data:
            continue
        if len(data) > one:
            raise FErr(400, "file_big", "Файл «%s» больше %d МБ" % (_fname(getattr(f, "filename", "")), one // _MB))
        total += len(data)
        name = _fname(getattr(f, "filename", ""))
        out.append((name, _file_mime(name, getattr(f, "content_type", "")), data))
    if len(out) + already > POST_FILES_COUNT * k:
        raise FErr(400, "too_many_files", "В посте не больше %d файлов" % (POST_FILES_COUNT * k))
    if total > total_lim:
        raise FErr(400, "files_big", "Все файлы поста вместе — не больше %d МБ" % (total_lim // _MB))
    return out


async def files_save(pid, files):
    for name, mime, data in files:
        await P().execute("INSERT INTO forum_files(post_id,name,mime,size,data) VALUES($1,$2,$3,$4,$5)", pid, name, mime, len(data), data)


async def files_of(pids):
    if not pids:
        return {}
    out = {}
    for r in await P().fetch("SELECT id,post_id,name,mime,size,downloads FROM forum_files WHERE post_id=ANY($1::int[]) ORDER BY id", list(pids)):
        out.setdefault(r["post_id"], []).append({"id": r["id"], "name": r["name"], "mime": r["mime"], "size": r["size"], "dl": r["downloads"]})
    return out


async def a_file(request):
    """Скачивание файла поста. Всегда как вложение, с Range (докачка). Открыт без токена — ссылка работает в браузере/APK."""
    fid = to_int(request.match_info.get("fid"))
    r = await P().fetchrow("SELECT f.name,f.mime,f.size FROM forum_files f JOIN forum_posts p ON p.id=f.post_id WHERE f.id=$1 AND NOT p.deleted", fid)
    if not r:
        raise web.HTTPNotFound()
    if not request.headers.get("Range") or request.headers.get("Range", "").startswith("bytes=0-"):
        await P().execute("UPDATE forum_files SET downloads=downloads+1 WHERE id=$1", fid)
    return await _stream(request, "forum_files", "data", fid, r["mime"], r["size"], {"Cache-Control": "public, max-age=3600"}, filename=r["name"])


# ================================================================ медиа в комментариях
def _kind_of(data, mime):
    """-> (kind, mime) | None. Тип — по содержимому."""
    m = F._sniff_media(data, mime)
    if m:
        return ("video" if m[1] else "image"), m[0]
    return None


async def comment_media_from_form(form):
    """Поля: img (фото/видео, до 4), voice (одна запись) + voice_dur, voice_wave."""
    out = []
    for f in form.getall("img", []):
        if not hasattr(f, "file"):
            continue
        data = f.file.read(CM_VID + 1)
        if not data:
            continue
        kind = _kind_of(data, str(getattr(f, "content_type", "") or ""))
        if not kind:
            raise FErr(400, "bad_image", "Фото: JPEG/PNG/WebP/GIF, видео: MP4/WebM")
        k, mime = kind
        if len(data) > (CM_VID if k == "video" else CM_IMG):
            raise FErr(400, "bad_image", "Видео в комментарии — до %d МБ" % (CM_VID // _MB) if k == "video" else "Фото в комментарии — до %d МБ" % (CM_IMG // _MB))
        out.append({"kind": k, "mime": mime, "data": data, "name": "", "dur": 0, "wave": ""})
    v = form.get("voice")
    if v is not None and hasattr(v, "file"):
        data = v.file.read(CM_VOICE + 1)
        if data:
            if len(data) > CM_VOICE:
                raise FErr(400, "bad_voice", "Голосовое слишком длинное")
            mime = (str(getattr(v, "content_type", "") or "audio/webm").split(";")[0].strip().lower())
            if not mime.startswith(("audio/", "video/webm", "video/mp4")):
                mime = "audio/webm"
            out.append({"kind": "voice", "mime": mime[:60], "data": data, "name": "", "dur": max(0, min(to_int(form.get("voice_dur")), 600)),
                        "wave": re.sub(r"[^0-9A-Za-z_\-]", "", str(form.get("voice_wave") or ""))[:80]})
    if len([x for x in out if x["kind"] != "voice"]) > CM_COUNT:
        raise FErr(400, "too_many_images", "В комментарии не больше %d фото или видео" % CM_COUNT)
    return out


async def comment_media_save(cid, items):
    for it in items:
        await P().execute("INSERT INTO forum_comment_media(comment_id,kind,mime,name,dur,wave,size,data) VALUES($1,$2,$3,$4,$5,$6,$7,$8)",
                          cid, it["kind"], it["mime"], it["name"], it["dur"], it["wave"], len(it["data"]), it["data"])


async def comment_media_of(cids):
    if not cids:
        return {}
    out = {}
    for r in await P().fetch("SELECT id,comment_id,kind,mime,dur,wave,size FROM forum_comment_media WHERE comment_id=ANY($1::int[]) ORDER BY id", list(cids)):
        out.setdefault(r["comment_id"], []).append({"id": r["id"], "k": r["kind"], "dur": r["dur"], "wave": r["wave"], "size": r["size"]})
    return out


async def a_cmedia(request):
    mid = to_int(request.match_info.get("mid"))
    r = await P().fetchrow("SELECT m.mime,m.size FROM forum_comment_media m JOIN forum_comments c ON c.id=m.comment_id WHERE m.id=$1 AND NOT c.deleted", mid)
    if not r:
        raise web.HTTPNotFound()
    return await _stream(request, "forum_comment_media", "data", mid, r["mime"], r["size"], {"Cache-Control": "public, max-age=31536000, immutable"})


# ================================================================ подключение
def install(r, A):
    r.add_get(A + "/wave/list", a_wave_list)
    r.add_get(A + "/wave/track", a_wave_track)
    r.add_post(A + "/wave/upload", a_wave_upload)
    r.add_post(A + "/wave/edit", a_wave_edit)
    r.add_post(A + "/wave/delete", a_wave_delete)
    r.add_post(A + "/wave/play", a_wave_play)
    r.add_get(A + "/wave/file/{tid}", a_wave_file)
    r.add_get(A + "/wave/cover/{tid}", a_wave_cover)
    r.add_get(A + "/file/{fid}", a_file)
    r.add_get(A + "/cmedia/{mid}", a_cmedia)
    r.add_get(A + "/premium", a_premium)
    r.add_post(A + "/premium/grant", a_premium_grant)
