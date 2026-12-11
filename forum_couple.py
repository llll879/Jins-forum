# -*- coding: utf-8 -*-
"""
BAZAR — «Моя пара»: можно указать вторую половинку в профиле, растить уровень пары и открывать бонусы.

Подключается из forum.py (DDL / install).

Как это работает
  • Один человек — одна пара. Предложение уходит в уведомления и в чат; человек соглашается или отказывается.
    Можно указать, с какой даты вы вместе («Мы вместе с…») — счётчик дней идёт от неё.
  • Уровень пары растёт от опыта (XP): ежедневная отметка «Мы вместе» (у каждого своя, +10), серия дней подряд
    (огонёк 🔥, бонусы за 7 / 30 / 100 дней) и ежедневные задания (написать друг другу, подарить подарок, отметиться вдвоём).
    Выполнение заданий проверяет сервер — по реальным сообщениям и подаркам.
  • Бонусы по уровням: темы карточки, свой статус, значок 💞 у ника, летающие сердечки, двойной XP за отметку, корона 👑.
  • В профиле у обоих появляется красивая карточка пары. Её можно скрыть (останется только у вас двоих).

  GET  /forum/api/couple/me           — моя пара: состояние, уровень, серия, задания, бонусы, темы
  GET  /forum/api/couple/user?id=     — карточка пары в профиле человека (скрытую видят только двое)
  POST /forum/api/couple/propose      {to, since?}        — предложить стать парой (since — YYYY-MM-DD)
  POST /forum/api/couple/respond      {accept}            — ответить на предложение
  POST /forum/api/couple/end          {}                  — отозвать предложение / расстаться
  POST /forum/api/couple/checkin      {}                  — отметка «Мы вместе» за сегодня
  POST /forum/api/couple/claim        {quest}             — забрать награду за задание
  POST /forum/api/couple/settings     {theme?, status?, hidden?}
"""
from __future__ import annotations

import datetime as dt
import logging

import forum as F
from forum import FErr, J, api, jbody, to_int

P = F.P
log = logging.getLogger("forum.couple")

TZ = "Europe/Moscow"
STATUS_MAX = 40
XP_CHECKIN = 10
XP_BOTH = 10

DDL = """
CREATE TABLE IF NOT EXISTS forum_couples(
    id SERIAL PRIMARY KEY, a_id BIGINT NOT NULL, b_id BIGINT NOT NULL, proposer BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', since DATE, theme TEXT NOT NULL DEFAULT 'rose', status_text TEXT NOT NULL DEFAULT '',
    hidden BOOLEAN NOT NULL DEFAULT FALSE, xp INT NOT NULL DEFAULT 0, streak INT NOT NULL DEFAULT 0, best_streak INT NOT NULL DEFAULT 0,
    last_day DATE, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), accepted_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS forum_couple_members(
    user_id BIGINT PRIMARY KEY, couple_id INT NOT NULL REFERENCES forum_couples(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS forum_couple_members_idx ON forum_couple_members(couple_id);
CREATE TABLE IF NOT EXISTS forum_couple_checkin(
    couple_id INT NOT NULL REFERENCES forum_couples(id) ON DELETE CASCADE, user_id BIGINT NOT NULL, day DATE NOT NULL,
    PRIMARY KEY(couple_id, user_id, day));
CREATE TABLE IF NOT EXISTS forum_couple_quest(
    couple_id INT NOT NULL REFERENCES forum_couples(id) ON DELETE CASCADE, day DATE NOT NULL, quest TEXT NOT NULL,
    PRIMARY KEY(couple_id, day, quest));
"""

# опыт, с которого начинается уровень (индекс + 1 = номер уровня)
LEVELS = [0, 40, 120, 260, 450, 700, 1050, 1500, 2100, 2900]

# темы карточки: код, название, с какого уровня
THEMES = [("rose", "Роза", 1), ("lilac", "Сирень", 2), ("gold", "Золото", 4), ("ocean", "Океан", 6), ("night", "Ночь", 8)]
TH = {t[0]: t for t in THEMES}

# что открывается на уровне: (уровень, значок, название, описание)
BONUSES = [
    (1, "💞", "Карточка пары", "Красивая карточка в профиле у вас обоих"),
    (2, "🎨", "Сирень и свой статус", "Новая тема карточки и подпись под именем"),
    (3, "✨", "Значок 💞 у ника", "Рядом с именем в профиле появляется сердечко"),
    (4, "🌕", "Золотая тема", "Тёплая золотая карточка"),
    (5, "🎈", "Летающие сердечки", "На карточке плывут анимированные сердечки"),
    (6, "🌊", "Океан", "Прохладная морская тема"),
    (7, "⚡", "Двойной XP", "Отметка «Мы вместе» даёт вдвое больше опыта"),
    (8, "🌌", "Ночная тема", "Звёздное небо на карточке"),
    (10, "👑", "Корона пары", "Золотая корона над карточкой — высший уровень"),
]

# памятные даты: сколько дней вместе → подпись
MILESTONES = [(7, "Неделя"), (30, "Месяц"), (100, "100 дней"), (180, "Полгода"), (365, "Год"), (500, "500 дней"), (730, "2 года"), (1000, "1000 дней")]

# награды за серию дней подряд
STREAK_BONUS = {7: 50, 30: 150, 100: 500}

QUESTS = [
    ("both", "Отметьтесь вдвоём", "Оба нажали «Мы вместе» сегодня", 10),
    ("msg", "Напишите друг другу", "Каждый отправил хотя бы одно сообщение", 15),
    ("gift", "Подарите подарок", "Любой NFT-подарок друг другу", 25),
]
QX = {q[0]: q for q in QUESTS}


def level_of(xp):
    lv = 1
    for i, need in enumerate(LEVELS):
        if xp >= need:
            lv = i + 1
    return lv


def level_span(xp):
    """(уровень, опыт с начала уровня, сколько нужно до следующего; None на максимуме)."""
    lv = level_of(xp)
    base = LEVELS[lv - 1]
    if lv >= len(LEVELS):
        return lv, xp - base, None
    return lv, xp - base, LEVELS[lv] - base


def themes_for(lv):
    return [{"k": k, "t": n, "lvl": need, "on": lv >= need} for k, n, need in THEMES]


def bonuses_for(lv):
    return [{"lvl": l, "i": i, "t": t, "d": d, "on": lv >= l} for l, i, t, d in BONUSES]


def milestones_for(days):
    done = [{"days": d, "t": t} for d, t in MILESTONES if days >= d]
    nxt = next(({"days": d, "t": t, "left": d - days} for d, t in MILESTONES if days < d), None)
    return {"done": done, "next": nxt}


def clean_status(s):
    return " ".join(str(s or "").split())[:STATUS_MAX]


def parse_day(s):
    """'YYYY-MM-DD' → date; пусто → None; будущее и «древность» — ошибка."""
    s = str(s or "").strip()
    if not s:
        return None
    try:
        d = dt.date.fromisoformat(s[:10])
    except ValueError:
        raise FErr(400, "bad_date", "Неверная дата")
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    if d > today:
        raise FErr(400, "bad_date", "Дата не может быть в будущем")
    if (today - d).days > 365 * 60:
        raise FErr(400, "bad_date", "Слишком давняя дата")
    return d


def pair(a, b):
    return (a, b) if a < b else (b, a)


# ----------------------------------------------------------------------------- данные
async def _today(c=None):
    return await (c or P()).fetchval(f"SELECT (now() AT TIME ZONE '{TZ}')::date")


async def _mine(uid, c=None):
    return await (c or P()).fetchrow(
        "SELECT c.* FROM forum_couples c JOIN forum_couple_members m ON m.couple_id=c.id WHERE m.user_id=$1", uid)


def _partner(c, uid):
    return c["b_id"] if c["a_id"] == uid else c["a_id"]


def _streak_now(c, today):
    """Серия, которая считается живой: если вчера не отмечались — сгорела."""
    if not c["last_day"]:
        return 0
    return c["streak"] if (today - c["last_day"]).days <= 1 else 0


async def _quests(c, today):
    """Состояние заданий на сегодня: выполнено / забрано."""
    a, b = c["a_id"], c["b_id"]
    cks = {r["user_id"] for r in await P().fetch("SELECT user_id FROM forum_couple_checkin WHERE couple_id=$1 AND day=$2", c["id"], today)}
    n_msg = await P().fetchval(
        f"""SELECT count(DISTINCT sender_id) FROM direct_messages
            WHERE ((sender_id=$1 AND recipient_id=$2) OR (sender_id=$2 AND recipient_id=$1))
              AND (created_at AT TIME ZONE '{TZ}')::date=$3 AND left(coalesce(body,''),1) NOT IN ('📞','📹','🎁','💞')""", a, b, today)
    n_gift = await P().fetchval(
        f"""SELECT count(*) FROM forum_gift_log WHERE ((from_id=$1 AND to_id=$2) OR (from_id=$2 AND to_id=$1))
            AND (at AT TIME ZONE '{TZ}')::date=$3""", a, b, today)
    got = {r["quest"] for r in await P().fetch("SELECT quest FROM forum_couple_quest WHERE couple_id=$1 AND day=$2", c["id"], today)}
    done = {"both": a in cks and b in cks, "msg": n_msg >= 2, "gift": n_gift > 0}
    return [{"k": k, "t": t, "d": d, "xp": xp, "done": done[k], "claimed": k in got} for k, t, d, xp in QUESTS], cks


async def _full(uid):
    """Полное состояние для владельца пары."""
    c = await _mine(uid)
    if not c:
        return {"state": "none"}
    today = await _today()
    pid = _partner(c, uid)
    um = await F.users_map([pid])
    partner = um.get(pid) or F.ghost(pid)
    if c["status"] == "pending":
        return {"state": "pending_out" if c["proposer"] == uid else "pending_in", "id": c["id"], "partner": partner,
                "since": c["since"].isoformat() if c["since"] else None}
    lv, cur, need = level_span(c["xp"])
    days = max(0, (today - c["since"]).days) + 1 if c["since"] else 1
    quests, cks = await _quests(c, today)
    st = _streak_now(c, today)
    return {"state": "active", "id": c["id"], "partner": partner, "since": c["since"].isoformat(), "days": days,
            "theme": c["theme"], "status": c["status_text"], "hidden": c["hidden"], "xp": c["xp"], "level": lv, "lvl_cur": cur, "lvl_need": need,
            "max_level": len(LEVELS), "streak": st, "best": c["best_streak"],
            "checked": {"me": uid in cks, "partner": pid in cks}, "quests": quests, "bonuses": bonuses_for(lv), "themes": themes_for(lv),
            "milestones": milestones_for(days), "xp_checkin": XP_CHECKIN * (2 if lv >= 7 else 1), "status_max": STATUS_MAX}


async def public_card(uid, viewer):
    """Карточка пары для профиля пользователя uid (None — нет пары или она скрыта)."""
    c = await _mine(uid)
    if not c or c["status"] != "active":
        return None
    pid = _partner(c, uid)
    if c["hidden"] and viewer not in (uid, pid):
        return None
    today = await _today()
    lv = level_of(c["xp"])
    um = await F.users_map([pid])
    return {"partner": um.get(pid) or F.ghost(pid), "since": c["since"].isoformat(), "days": max(0, (today - c["since"]).days) + 1,
            "theme": c["theme"] if TH.get(c["theme"], ("", "", 99))[2] <= lv else "rose", "status": c["status_text"] if lv >= 2 else "",
            "level": lv, "streak": _streak_now(c, today), "mark": lv >= 3, "fx": lv >= 5, "crown": lv >= len(LEVELS), "hidden": c["hidden"]}


async def _chat_note(frm, to, body):
    """Короткая запись в личный чат («💞 …»): видна обоим."""
    try:
        await P().execute("INSERT INTO direct_messages(sender_id,recipient_id,body) VALUES($1,$2,$3)", frm, to, body)
        F.push_dm_all(frm, to, None, body, None, None)
    except Exception:
        log.exception("couple chat note failed")


# ----------------------------------------------------------------------------- API
@api
async def a_me(request):
    return J(await _full(request["fuid"]))


@api
async def a_user(request):
    me = request["fuid"]
    uid = to_int(request.query.get("id")) or me
    return J({"couple": await public_card(uid, me)})


@api
async def a_propose(request):
    me = request["fuid"]
    d = await jbody(request)
    to = to_int(d.get("to"))
    since = parse_day(d.get("since"))
    if not to or to == me or to <= 0 or not await P().fetchval("SELECT 1 FROM users WHERE user_id=$1", to):
        raise FErr(400, "bad_user", "Выберите другого человека")
    by_me, by_peer = await F.bm.block_state(me, to)
    if by_me or by_peer:
        raise FErr(403, "blocked", "Предложение недоступно (блокировка)")
    await F.need_allowed(me, to, "dms")
    if not F.bm.rate_ok(("couple_prop", me), 5):
        raise FErr(429, "too_fast", "Не так быстро")
    a, b = pair(me, to)
    async with P().acquire() as c:
        async with c.transaction():
            if await c.fetchval("SELECT 1 FROM forum_couple_members WHERE user_id=$1", me):
                raise FErr(409, "busy", "У вас уже есть пара или предложение — сначала завершите его")
            if await c.fetchval("SELECT 1 FROM forum_couple_members WHERE user_id=$1", to):
                raise FErr(409, "busy", "У этого человека уже есть пара или неотвеченное предложение")
            cid = await c.fetchval("INSERT INTO forum_couples(a_id,b_id,proposer,since) VALUES($1,$2,$3,$4) RETURNING id", a, b, me, since)
            await c.execute("INSERT INTO forum_couple_members(user_id,couple_id) VALUES($1,$2),($3,$2)", me, cid, to)
    await F.notify(to, "couple_req", me)
    await _chat_note(me, to, "💞 Предлагает быть парой — ответьте в профиле")
    return J(await _full(me))


@api
async def a_respond(request):
    me = request["fuid"]
    d = await jbody(request)
    async with P().acquire() as c:
        async with c.transaction():
            row = await _mine(me, c)
            if not row or row["status"] != "pending" or row["proposer"] == me:
                raise FErr(404, "not_found", "Предложения нет")
            pid = _partner(row, me)
            if d.get("accept"):
                today = await _today(c)
                await c.execute("UPDATE forum_couples SET status='active',accepted_at=now(),since=COALESCE(since,$2) WHERE id=$1", row["id"], today)
            else:
                await c.execute("DELETE FROM forum_couples WHERE id=$1", row["id"])
    if d.get("accept"):
        await F.notify(pid, "couple_yes", me)
        await _chat_note(me, pid, "💞 Согласен(на) — теперь мы пара!")
    return J(await _full(me))


@api
async def a_end(request):
    me = request["fuid"]
    async with P().acquire() as c:
        async with c.transaction():
            row = await _mine(me, c)
            if not row:
                return J({"state": "none"})
            await c.execute("DELETE FROM forum_couples WHERE id=$1", row["id"])      # участники, отметки и задания уходят каскадом
    return J({"state": "none"})


@api
async def a_checkin(request):
    me = request["fuid"]
    async with P().acquire() as c:
        async with c.transaction():
            row = await c.fetchrow(
                "SELECT c.* FROM forum_couples c JOIN forum_couple_members m ON m.couple_id=c.id WHERE m.user_id=$1 FOR UPDATE OF c", me)
            if not row or row["status"] != "active":
                raise FErr(404, "not_found", "Пары пока нет")
            today = await _today(c)
            ok = await c.fetchval("INSERT INTO forum_couple_checkin(couple_id,user_id,day) VALUES($1,$2,$3) ON CONFLICT DO NOTHING RETURNING 1", row["id"], me, today)
            if not ok:
                raise FErr(409, "done", "Сегодня вы уже отметились")
            gain = XP_CHECKIN * (2 if level_of(row["xp"]) >= 7 else 1)
            streak, best, last = row["streak"], row["best_streak"], row["last_day"]
            both = await c.fetchval("SELECT count(*) FROM forum_couple_checkin WHERE couple_id=$1 AND day=$2", row["id"], today) >= 2
            extra = 0
            if both and last != today:                       # вторая отметка за день — серия растёт
                streak = streak + 1 if last and (today - last).days == 1 else 1
                best = max(best, streak)
                last = today
                extra = STREAK_BONUS.get(streak, 0)
            await c.execute("UPDATE forum_couples SET xp=xp+$2,streak=$3,best_streak=$4,last_day=$5 WHERE id=$1", row["id"], gain + extra, streak, best, last)
    if both:
        await F.notify(_partner(row, me), "couple_day", me)
    out = await _full(me)
    out["gain"] = gain + extra
    out["streak_bonus"] = extra
    return J(out)


@api
async def a_claim(request):
    me = request["fuid"]
    d = await jbody(request)
    k = str(d.get("quest") or "")
    if k not in QX:
        raise FErr(400, "bad_quest", "Такого задания нет")
    row = await _mine(me)
    if not row or row["status"] != "active":
        raise FErr(404, "not_found", "Пары пока нет")
    today = await _today()
    quests, _ = await _quests(row, today)
    q = next(x for x in quests if x["k"] == k)
    if not q["done"]:
        raise FErr(409, "not_done", "Задание ещё не выполнено")
    async with P().acquire() as c:
        async with c.transaction():
            ok = await c.fetchval("INSERT INTO forum_couple_quest(couple_id,day,quest) VALUES($1,$2,$3) ON CONFLICT DO NOTHING RETURNING 1", row["id"], today, k)
            if not ok:
                raise FErr(409, "claimed", "Награда уже получена")
            await c.execute("UPDATE forum_couples SET xp=xp+$2 WHERE id=$1", row["id"], q["xp"])
    out = await _full(me)
    out["gain"] = q["xp"]
    return J(out)


@api
async def a_settings(request):
    me = request["fuid"]
    d = await jbody(request)
    row = await _mine(me)
    if not row or row["status"] != "active":
        raise FErr(404, "not_found", "Пары пока нет")
    lv = level_of(row["xp"])
    sets, args = [], [row["id"]]
    if "theme" in d:
        t = str(d["theme"])
        if t not in TH:
            raise FErr(400, "bad_theme", "Такой темы нет")
        if lv < TH[t][2]:
            raise FErr(403, "locked", f"Тема откроется на {TH[t][2]} уровне")
        args.append(t)
        sets.append(f"theme=${len(args)}")
    if "status" in d:
        s = clean_status(d["status"])
        if s and lv < 2:
            raise FErr(403, "locked", "Свой статус откроется на 2 уровне")
        args.append(s)
        sets.append(f"status_text=${len(args)}")
    if "hidden" in d:
        args.append(bool(d["hidden"]))
        sets.append(f"hidden=${len(args)}")
    if sets:
        await P().execute(f"UPDATE forum_couples SET {', '.join(sets)} WHERE id=$1", *args)
    return J(await _full(me))


def install(r, A):
    r.add_get(A + "/couple/me", a_me)
    r.add_get(A + "/couple/user", a_user)
    r.add_post(A + "/couple/propose", a_propose)
    r.add_post(A + "/couple/respond", a_respond)
    r.add_post(A + "/couple/end", a_end)
    r.add_post(A + "/couple/checkin", a_checkin)
    r.add_post(A + "/couple/claim", a_claim)
    r.add_post(A + "/couple/settings", a_settings)
