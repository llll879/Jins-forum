# -*- coding: utf-8 -*-
"""
BAZAR — способы входа в аккаунт: логин+пароль, почта с кодом подтверждения, Google. Telegram остаётся как был.

Что умеет
  • Бизнес-аккаунт (Telegram) может ДОБАВИТЬ логин и пароль, привязать почту и Google и дальше входить без Telegram.
  • Регистрация по почте: email + пароль → код из письма → аккаунт. Регистрация и вход через Google.
  • Вход по коду из письма (без пароля), восстановление пароля по почте.
  • «Вход и безопасность» в настройках: что привязано, привязать / отвязать (последний способ входа убрать нельзя).

Устройство
  • Один человек = один user_id. Telegram-аккаунт: user_id = Telegram ID. Остальные: служебный id ≥ forum.ACC_BASE.
  • Способы входа лежат в таблицах: forum_accounts (логин + пароль), forum_emails (подтверждённая почта), forum_google (Google sub).
  • Коды из писем — forum_email_codes (в базе только хэш, живут 10 минут, 5 попыток, повтор не чаще раза в минуту).
  • Google — серверный OAuth (authorization code), как вход через Telegram: приложение открывает ссылку в браузере и опрашивает
    /auth/poll. Работает и в браузере, и в APK (WebView), и в десктопе. Ключи Google в приложение не попадают.

Настройка (переменные окружения; подробности — в .env.example и FORUM.md)
  Почта: EMAIL_FROM + один из вариантов — BREVO_API_KEY | RESEND_API_KEY | SMTP_HOST (+SMTP_PORT/SMTP_USER/SMTP_PASS).
         На бесплатных хостингах (Render и др.) SMTP-порты часто закрыты — берите Brevo или Resend (HTTPS).
  Google: GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET; в Google Cloud добавьте redirect URI  <FORUM_URL>/forum/api/auth/google/cb
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html as _html
import json
import logging
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from urllib.parse import urlencode

from aiohttp import ClientTimeout, web

log = logging.getLogger("jins.forum.auth")

CODE_TTL = 600            # код из письма действует 10 минут
CODE_TRIES = 5            # неверных вводов на один код
RESEND_GAP = 60           # повторная отправка не чаще раза в минуту
GOOGLE_TTL = 900          # вход через Google: 15 минут на всё

DDL = """
ALTER TABLE forum_login ADD COLUMN IF NOT EXISTS kind TEXT;
ALTER TABLE forum_login ADD COLUMN IF NOT EXISTS link_uid BIGINT;
ALTER TABLE forum_login ADD COLUMN IF NOT EXISTS err TEXT;
ALTER TABLE forum_login ADD COLUMN IF NOT EXISTS done BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE forum_login ADD COLUMN IF NOT EXISTS ua TEXT;
ALTER TABLE forum_login ADD COLUMN IF NOT EXISTS ip TEXT;
ALTER TABLE forum_accounts ALTER COLUMN login DROP NOT NULL;
ALTER TABLE forum_accounts ALTER COLUMN pass_hash DROP NOT NULL;
CREATE TABLE IF NOT EXISTS forum_emails(
    user_id BIGINT PRIMARY KEY, email TEXT NOT NULL, verified_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS forum_emails_email_idx ON forum_emails(email);
CREATE TABLE IF NOT EXISTS forum_google(
    sub TEXT PRIMARY KEY, user_id BIGINT NOT NULL, email TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS forum_google_user_idx ON forum_google(user_id);
CREATE TABLE IF NOT EXISTS forum_email_codes(
    id BIGSERIAL PRIMARY KEY, email TEXT NOT NULL, purpose TEXT NOT NULL, user_id BIGINT NOT NULL DEFAULT 0,
    code_hash TEXT NOT NULL, payload TEXT, tries INT NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS forum_email_codes_idx ON forum_email_codes(email, purpose, user_id);
"""

_mail_ip = {}             # ip -> [время отправок…]
_mail_addr = {}           # email -> [время отправок…]
_code_fail = {}           # email -> [время неверных кодов…]
_g_ip = {}                # ip -> [время запусков Google…]
EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


def F():
    import forum                      # лениво: forum подключает нас же
    return forum


def P():
    return F().P()


def FErr(status, code, msg=""):
    return F().FErr(status, code, msg)


# ============================================================================ настройки
def google_cfg():
    cid, sec = (os.getenv("GOOGLE_CLIENT_ID") or "").strip(), (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    return (cid, sec) if cid and sec else None


def mail_provider():
    """brevo | resend | smtp | '' (почта не настроена)."""
    if not (os.getenv("EMAIL_FROM") or os.getenv("SMTP_FROM")):
        return ""
    if os.getenv("BREVO_API_KEY"):
        return "brevo"
    if os.getenv("RESEND_API_KEY"):
        return "resend"
    if os.getenv("SMTP_HOST"):
        return "smtp"
    return ""


def providers():
    """Что включено на сервере — клиент прячет кнопки, которые не заработают."""
    return {"google": bool(google_cfg()), "email": bool(mail_provider())}


# ============================================================================ почта
def norm_email(raw):
    e = str(raw or "").strip().lower()
    if len(e) > 254 or not EMAIL_RE.match(e):
        raise FErr(400, "bad_email", "Введите корректный адрес почты")
    return e


def mask_email(e):
    n, _, d = (e or "").partition("@")
    return (n[:1] + "•" * max(1, min(len(n) - 1, 5)) if len(n) > 1 else n) + "@" + d


def _from():
    return (os.getenv("EMAIL_FROM") or os.getenv("SMTP_FROM") or "").strip()


def _parse_from(s):
    m = re.match(r"^\s*(.*?)\s*<([^>]+)>\s*$", s)
    return (m.group(1).strip('"') or "BAZAR", m.group(2)) if m else ("BAZAR", s.strip())


def _smtp_send(to, subject, text, html):
    host, port = os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT") or 0)
    user, pw = os.getenv("SMTP_USER"), os.getenv("SMTP_PASS")
    use_ssl = os.getenv("SMTP_SSL", "").lower() in ("1", "true", "yes") or port == 465
    name, addr = _parse_from(_from())
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, f"{name} <{addr}>", to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()
    if use_ssl:
        s = smtplib.SMTP_SSL(host, port or 465, timeout=20, context=ctx)
    else:
        s = smtplib.SMTP(host, port or 587, timeout=20)
        s.ehlo()
        if os.getenv("SMTP_STARTTLS", "1").lower() not in ("0", "false", "no"):
            s.starttls(context=ctx)
            s.ehlo()
    try:
        if user:
            s.login(user, pw or "")
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


async def send_mail(to, subject, text, html):
    """Отправляет письмо через настроенный канал. Кидает FErr, если почта выключена или не ушла."""
    prov = mail_provider()
    if not prov:
        if os.getenv("EMAIL_DEV_LOG") in ("1", "true"):                       # только для проверки у себя: код — в лог
            log.warning("EMAIL_DEV_LOG: письмо для %s — %s | %s", to, subject, text)
            return
        raise FErr(503, "email_off", "Отправка писем не настроена на сервере")
    name, addr = _parse_from(_from())
    try:
        if prov == "smtp":
            await asyncio.wait_for(asyncio.to_thread(_smtp_send, to, subject, text, html), 30)
            return
        http = getattr(F().bm, "HTTP", None)
        if http is None:
            raise RuntimeError("нет HTTP-сессии")
        if prov == "brevo":
            r = await http.post("https://api.brevo.com/v3/smtp/email", timeout=ClientTimeout(total=20),
                                headers={"api-key": os.environ["BREVO_API_KEY"], "accept": "application/json"},
                                json={"sender": {"name": name, "email": addr}, "to": [{"email": to}], "subject": subject,
                                      "htmlContent": html, "textContent": text})
        else:
            r = await http.post("https://api.resend.com/emails", timeout=ClientTimeout(total=20),
                                headers={"Authorization": "Bearer " + os.environ["RESEND_API_KEY"]},
                                json={"from": f"{name} <{addr}>", "to": [to], "subject": subject, "html": html, "text": text})
        async with r:
            if r.status >= 300:
                raise RuntimeError("%s -> %s %s" % (prov, r.status, (await r.text())[:300]))
    except FErr:
        raise
    except Exception as e:
        log.error("не удалось отправить письмо: %s", e)
        raise FErr(502, "email_fail", "Не удалось отправить письмо. Проверьте адрес или попробуйте позже")


_PURPOSE_TXT = {
    "register": "Вы регистрируетесь в BAZAR.",
    "login": "Вход в BAZAR по коду.",
    "reset": "Восстановление пароля BAZAR.",
    "link": "Привязка почты к аккаунту BAZAR.",
}


def _minutes(n):
    return f"{n} " + ("минуту" if n % 10 == 1 and n % 100 != 11 else
                      "минуты" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "минут")


def _mail_body(code, purpose, base=None):
    """Письмо с кодом: тёмный дизайн BAZAR (таблицы + inline-стили — так его одинаково рисуют Gmail, Apple Mail, Outlook,
    Яндекс и Mail.ru), внизу — ссылки на все документы. Возвращает (text, html)."""
    import forum_legal as L
    if base is None:
        try:
            base = F()._base()
        except Exception:
            base = ""
    what = _PURPOSE_TXT.get(purpose, "Подтверждение действия в BAZAR.")
    ttl = _minutes(CODE_TTL // 60)
    docs = L.doc_list()
    e = _html.escape
    img = lambda n: f"{L.doc_url(base)}/img/{n}"
    ff = "'Montserrat','Segoe UI',-apple-system,Roboto,'Helvetica Neue',Arial,sans-serif"
    mail = L.contact_email()
    op = e(L.operator())

    # ---- обычный текст (для клиентов без HTML и для превью) ----
    text = (f"Код подтверждения BAZAR: {code}\n\n{what}\nКод действует {ttl}. "
            f"Никому его не сообщайте. Если это были не вы — просто проигнорируйте письмо.\n\n"
            f"С заботой о безопасности,\nBAZAR\n\n--\n"
            + "\n".join(f"{t}: {L.doc_url(base, s)}" for s, t, _ in docs)
            + f"\n\nЭто автоматическое письмо, отвечать на него не нужно. {L.operator()}"
            + (f"\nВопросы: {mail}" if mail else ""))

    # ---- HTML ----
    digits = "".join(f'<span style="display:inline-block">{e(c)}</span>' for c in code)   # код копируется без пробелов
    links = " &nbsp;·&nbsp; ".join(
        f'<a href="{L.doc_url(base, s)}" style="color:#8c8c8c;text-decoration:underline;white-space:nowrap">{e(t)}</a>' for s, t, _ in docs)
    html = f"""<!doctype html>
<html lang="ru" xmlns="http://www.w3.org/1999/xhtml"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="dark">
<meta name="supported-color-schemes" content="dark"><title>Код подтверждения BAZAR</title>
<style>body,table,td,a{{-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%}}img{{border:0;outline:none;text-decoration:none;-ms-interpolation-mode:bicubic}}
@media only screen and (max-width:480px){{.code{{font-size:36px !important;letter-spacing:8px !important;padding-left:8px !important}}.ttl{{font-size:27px !important}}.px{{padding-left:20px !important;padding-right:20px !important}}.wm{{font-size:21px !important;letter-spacing:9px !important}}}}</style>
</head>
<body style="margin:0;padding:0;background:#000000;color:#ffffff" bgcolor="#000000">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;font-size:1px;line-height:1px;color:#000000">Ваш код: {e(code)}. Действует {ttl}. {e(what)}&#8199;&zwnj;&#8199;&zwnj;&#8199;&zwnj;&#8199;&zwnj;&#8199;&zwnj;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#000000" style="background:#000000"><tr><td align="center" style="padding:44px 12px 36px">
<table role="presentation" width="520" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:520px">

<tr><td align="center" class="px" style="padding:0 28px 54px">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center"><tr>
    <td valign="middle"><img src="{img('mark.png')}" width="84" height="68" alt="BAZAR" style="display:block;width:84px;height:68px"></td>
    <td valign="middle" style="padding:0 22px"><div style="width:1px;height:62px;background:#3a3a3a;line-height:62px;font-size:1px">&nbsp;</div></td>
    <td valign="middle" class="wm" style="font-family:{ff};font-size:26px;font-weight:300;letter-spacing:13px;color:#ffffff;padding-left:2px">BAZAR</td>
  </tr></table>
</td></tr>

<tr><td align="center" class="px ttl" style="padding:0 28px 12px;font-family:{ff};font-size:34px;line-height:1.2;font-weight:600;color:#ffffff">Код подтверждения</td></tr>
<tr><td align="center" class="px" style="padding:0 28px 38px;font-family:{ff};font-size:17px;line-height:1.5;color:#6e6e6e">{e(what)}</td></tr>

<tr><td class="px" style="padding:0 20px 38px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#050505" style="width:100%;background:#050505;border:1px solid #2b2b2b;border-radius:22px"><tr>
    <td align="center" class="code" style="padding:30px 0 30px 16px;font-family:{ff};font-size:46px;line-height:1;font-weight:600;letter-spacing:16px;color:#ffffff">{digits}</td>
  </tr></table>
</td></tr>

<tr><td align="center" class="px" style="padding:0 28px 28px">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center"><tr>
    <td valign="middle" style="padding-right:14px"><img src="{img('clock.png')}" width="30" height="30" alt="" style="display:block;width:30px;height:30px"></td>
    <td valign="middle" style="font-family:{ff};font-size:17px;color:#8a8a8a">Код действует <span style="color:#ffffff">{ttl}</span>.</td>
  </tr></table>
</td></tr>

<tr><td align="center" class="px" style="padding:0 28px 44px;font-family:{ff};font-size:16px;line-height:1.65;color:#7a7a7a">Никому его не сообщайте. Если это были не вы&nbsp;&#8211; просто проигнорируйте письмо.</td></tr>

<tr><td class="px" style="padding:0 28px 22px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
    <td width="46%" style="border-top:1px solid #262626;font-size:1px;line-height:1px">&nbsp;</td>
    <td width="8%" align="center" style="padding:0 14px"><img src="{img('shield.png')}" width="28" height="28" alt="" style="display:block;width:28px;height:28px"></td>
    <td width="46%" style="border-top:1px solid #262626;font-size:1px;line-height:1px">&nbsp;</td>
  </tr></table>
</td></tr>

<tr><td align="center" class="px" style="padding:0 28px 44px;font-family:{ff};font-size:15px;line-height:1.8;color:#6e6e6e">С заботой о безопасности,<br><span style="font-size:14px;letter-spacing:6px;color:#c8c8c8;font-weight:500">BAZAR</span></td></tr>

<tr><td align="center" class="px" style="padding:26px 28px 0;border-top:1px solid #161616;font-family:{ff};font-size:12px;line-height:1.9;color:#595959">
  {links}<br>
  <span style="display:inline-block;padding-top:10px">Это автоматическое письмо, отвечать на него не нужно. Вы получили его, потому что этот адрес указали в BAZAR.</span><br>
  {op}{(' &nbsp;·&nbsp; <a href="mailto:' + e(mail) + '" style="color:#8c8c8c;text-decoration:underline">' + e(mail) + '</a>') if mail else ''}
</td></tr>

</table></td></tr></table></body></html>"""
    return text, html


# ============================================================================ коды
def _h(email, purpose, uid, code):
    return hashlib.sha256(f"{email}|{purpose}|{uid}|{code}".encode()).hexdigest()


async def issue_code(request, email, purpose, uid=0, payload=None, *, silent=False):
    """Создаёт код и отправляет письмо. silent=True — не выдаёт, существует ли адрес (вызывающий уже решил, слать ли)."""
    ip = F()._client_ip(request)
    if F()._too_many(_mail_ip, ip, 12, 3600) or F()._too_many(_mail_addr, email, 6, 3600):
        raise FErr(429, "too_fast", "Слишком много писем. Попробуйте через час")
    last = await P().fetchval("SELECT extract(epoch FROM now()-created_at) FROM forum_email_codes WHERE email=$1 AND purpose=$2 AND user_id=$3",
                              email, purpose, uid)
    if last is not None and last < RESEND_GAP:
        raise FErr(429, "too_fast", "Код уже отправлен. Повторить можно через %d с" % max(1, int(RESEND_GAP - last)))
    code = "%06d" % secrets.randbelow(10 ** 6)
    await P().execute("DELETE FROM forum_email_codes WHERE email=$1 AND purpose=$2 AND user_id=$3", email, purpose, uid)
    await P().execute("INSERT INTO forum_email_codes(email,purpose,user_id,code_hash,payload) VALUES($1,$2,$3,$4,$5)",
                      email, purpose, uid, _h(email, purpose, uid, code), json.dumps(payload) if payload is not None else None)
    F()._bump(_mail_ip, ip)
    F()._bump(_mail_addr, email)
    text, html = _mail_body(code, purpose)
    try:
        await send_mail(email, f"{code} — код подтверждения BAZAR", text, html)
    except Exception:
        await P().execute("DELETE FROM forum_email_codes WHERE email=$1 AND purpose=$2 AND user_id=$3", email, purpose, uid)
        raise


async def take_code(email, purpose, uid, code, *, consume=True):
    """Проверяет код. Возвращает payload (dict) или {} при успехе; при ошибке кидает FErr. Верный код сгорает."""
    code = re.sub(r"\D", "", str(code or ""))
    if len(code) != 6:
        raise FErr(400, "bad_code", "Введите 6 цифр из письма")
    if F()._too_many(_code_fail, email, 12, 900):
        raise FErr(429, "too_fast", "Слишком много попыток. Подождите несколько минут")
    row = await P().fetchrow("SELECT id,code_hash,payload,tries,extract(epoch FROM now()-created_at) age FROM forum_email_codes "
                             "WHERE email=$1 AND purpose=$2 AND user_id=$3", email, purpose, uid)
    if not row or row["age"] > CODE_TTL:
        if row:
            await P().execute("DELETE FROM forum_email_codes WHERE id=$1", row["id"])
        raise FErr(400, "code_expired", "Код устарел. Запросите новый")
    if not secrets.compare_digest(row["code_hash"], _h(email, purpose, uid, code)):
        F()._bump(_code_fail, email)
        n = await P().fetchval("UPDATE forum_email_codes SET tries=tries+1 WHERE id=$1 RETURNING tries", row["id"])
        if n >= CODE_TRIES:
            await P().execute("DELETE FROM forum_email_codes WHERE id=$1", row["id"])
            raise FErr(400, "code_expired", "Слишком много неверных вводов. Запросите новый код")
        raise FErr(400, "bad_code", "Неверный код")
    if consume:
        # DELETE ... RETURNING: два одновременных запроса с верным кодом — успех только у одного
        if not await P().fetchval("DELETE FROM forum_email_codes WHERE id=$1 RETURNING id", row["id"]):
            raise FErr(400, "code_expired", "Код уже использован")
    return json.loads(row["payload"]) if row["payload"] else {}


# ============================================================================ аккаунты
async def email_owner(email):
    return await P().fetchval("SELECT user_id FROM forum_emails WHERE email=$1", email)


async def _free_username(seed):
    import forum_names
    base = re.sub(r"[^a-z0-9_]", "", (seed or "").lower().split("@")[0])[:20].lstrip("0123456789_")
    if len(base) < 4:
        base = (base + "user")[:8]
    for i in range(30):
        cand = base if i == 0 else f"{base[:24]}{secrets.randbelow(10 ** (2 + i // 10)):d}"
        if forum_names.valid(cand) is None and not await forum_names.taken_error(cand, "user", 0):
            return cand
    return "u" + secrets.token_hex(6)


async def create_account(name, *, login=None, pass_hash=None, email=None, google=None):
    """Создаёт обычный аккаунт (user_id ≥ ACC_BASE). login=None — подберётся из почты/имени. Возвращает user_id."""
    import forum_names
    f = F()
    seed = login or (email or "") or (name or "") or "user"
    for attempt in range(4):
        uname = login or await _free_username(seed)
        try:
            async with P().acquire() as con:
                async with con.transaction():
                    uid = f.ACC_BASE + await con.fetchval("SELECT nextval('forum_acc_seq')")
                    await con.execute("INSERT INTO users(user_id,username,first_name,last_name,last_seen) VALUES($1,NULL,$2,NULL,now())",
                                      uid, (name or uname)[:40])
                    await con.execute("INSERT INTO forum_accounts(user_id,login,pass_hash) VALUES($1,$2,$3)", uid, uname, pass_hash)
                    await con.execute("INSERT INTO forum_names(name,kind,ref) VALUES($1,'user',$2)", uname, uid)
                    if email:
                        await con.execute("INSERT INTO forum_emails(user_id,email) VALUES($1,$2)", uid, email)
                    if google:
                        await con.execute("INSERT INTO forum_google(sub,user_id,email) VALUES($1,$2,$3)", google[0], uid, google[1])
            return uid
        except Exception as e:
            if getattr(e, "sqlstate", None) == "23505":
                if login:
                    raise FErr(409, "name_taken", "Этот логин уже занят")
                continue                                # случайно совпало автоимя — подбираем другое
            raise
    raise FErr(409, "name_taken", "Не удалось подобрать логин, укажите свой")


async def methods(uid):
    """Что привязано к аккаунту: пароль, почта, Google, Telegram."""
    row = await P().fetchrow("SELECT login,pass_hash FROM forum_accounts WHERE user_id=$1", uid)
    em = await P().fetchval("SELECT email FROM forum_emails WHERE user_id=$1", uid)
    g = await P().fetchrow("SELECT email FROM forum_google WHERE user_id=$1", uid)
    import forum_names
    return {"biz": F().is_biz(uid), "telegram": F().is_biz(uid),
            "login": (row["login"] if row and row["login"] else None) or await forum_names.get("user", uid),
            "has_password": bool(row and row["pass_hash"] and row["login"]),
            "email": em, "google": g["email"] if g else None, "has_google": bool(g)}


def _count(m):
    return int(m["telegram"]) + int(m["has_password"]) + int(bool(m["email"])) + int(m["has_google"])


async def _tg_notice(uid, text):
    """Предупреждение в Telegram о смене способов входа (только бизнес-аккаунт) — чтобы владелец заметил чужие действия."""
    f = F()
    if not f.is_biz(uid) or not getattr(f.bm, "_BOT", None):
        return
    try:
        await f.bm._BOT.send_message(uid, "🔐 <b>BAZAR · безопасность</b>\n" + f.bm.esc(text) +
                                     "\nЕсли это были не вы — зайдите в BAZAR → Настройки → «Вход и безопасность» и завершите чужие сеансы.")
    except Exception:
        pass


def _cur_token(request):
    h = request.headers.get("Authorization") or ""
    return h[7:].strip()


# ============================================================================ состояние
async def a_boot_info():
    return providers()


async def a_account(request):
    f = F()
    uid = await f.uid_of(request)
    m = await methods(uid)
    m["email_masked"] = mask_email(m["email"]) if m["email"] else None
    m["providers"] = providers()
    m["count"] = _count(m)
    return f.J(m)


# ============================================================================ пароль / логин
async def a_password(request):
    """Смена пароля. Если пароля ещё нет (бизнес-аккаунт, вход через Google/почту) — задаёт его; у бизнес-аккаунта вместе с логином."""
    f = F()
    import forum_names
    uid = await f.uid_of(request)
    d = await f.jbody(request)
    if f._too_many(f._auth_fail, ("pw", uid), 6, 600):
        raise FErr(429, "too_fast", "Слишком много попыток. Подождите несколько минут")
    new = d.get("new")
    f._check_password(new)
    row = await P().fetchrow("SELECT login,pass_hash FROM forum_accounts WHERE user_id=$1", uid)
    if row and row["pass_hash"]:                                          # смена: нужен текущий пароль
        old = d.get("old")
        if not isinstance(old, str) or not await asyncio.to_thread(f._check_pw, old, row["pass_hash"]):
            f._bump(f._auth_fail, ("pw", uid))
            raise FErr(403, "bad_credentials", "Текущий пароль неверный")
        if (row["login"] or "") and row["login"] in new.lower():
            raise FErr(400, "bad_password", "Пароль не должен содержать логин")
        await P().execute("UPDATE forum_accounts SET pass_hash=$2 WHERE user_id=$1", uid, await asyncio.to_thread(f._hash_pw, new))
        await P().execute("DELETE FROM forum_sessions WHERE user_id=$1 AND token<>$2", uid, _cur_token(request))
        await _tg_notice(uid, "Пароль для входа в BAZAR изменён.")
        return f.J({"ok": True})
    # пароля нет: первый раз. Логин — юзернейм (exg/имя)
    cur = (row["login"] if row and row["login"] else None) or await forum_names.get("user", uid)
    raw = d.get("login")
    login = await forum_names.check(raw if raw else (cur or ""), "user", uid)
    if login in new.lower():
        raise FErr(400, "bad_password", "Пароль не должен содержать логин")
    ph = await asyncio.to_thread(f._hash_pw, new)
    try:
        async with P().acquire() as con:
            async with con.transaction():
                await con.execute("INSERT INTO forum_names(name,kind,ref) VALUES($1,'user',$2) ON CONFLICT (kind,ref) DO UPDATE SET name=EXCLUDED.name, created_at=now()",
                                  login, uid)
                await con.execute("INSERT INTO forum_accounts(user_id,login,pass_hash) VALUES($1,$2,$3) "
                                  "ON CONFLICT(user_id) DO UPDATE SET login=EXCLUDED.login, pass_hash=EXCLUDED.pass_hash", uid, login, ph)
    except Exception as e:
        if getattr(e, "sqlstate", None) == "23505":
            raise FErr(409, "name_taken", "Этот логин уже занят")
        raise
    await _tg_notice(uid, f"К аккаунту добавлен вход по логину и паролю (логин: {login}).")
    return f.J({"ok": True, "login": login})


async def a_password_remove(request):
    f = F()
    uid = await f.uid_of(request)
    d = await f.jbody(request)
    if f._too_many(f._auth_fail, ("pw", uid), 6, 600):
        raise FErr(429, "too_fast", "Слишком много попыток. Подождите несколько минут")
    row = await P().fetchrow("SELECT pass_hash FROM forum_accounts WHERE user_id=$1", uid)
    if not row or not row["pass_hash"]:
        raise FErr(400, "no_password", "Пароль не задан")
    pw = d.get("password")
    if not isinstance(pw, str) or not await asyncio.to_thread(f._check_pw, pw, row["pass_hash"]):
        f._bump(f._auth_fail, ("pw", uid))
        raise FErr(403, "bad_credentials", "Пароль неверный")
    m = await methods(uid)
    if _count(m) < 2:
        raise FErr(400, "last_method", "Это единственный способ входа. Сначала привяжите почту или Google")
    await P().execute("UPDATE forum_accounts SET pass_hash=NULL WHERE user_id=$1", uid)
    await P().execute("DELETE FROM forum_sessions WHERE user_id=$1 AND token<>$2", uid, _cur_token(request))
    await _tg_notice(uid, "Вход по паролю в BAZAR отключён.")
    return f.J({"ok": True})


# ============================================================================ почта: регистрация и вход
async def a_email_register(request):
    """Шаг 1: адрес + пароль (+ имя, логин) → письмо с кодом. Аккаунт появится после подтверждения."""
    f = F()
    import forum_names
    d = await f.jbody(request)
    email = norm_email(d.get("email"))
    pw = d.get("password")
    f._check_password(pw)
    name = " ".join(str(d.get("name") or "").split())[:40]
    login = None
    if d.get("login"):
        login = f._clean_login(d.get("login"))
        err = forum_names.valid(login)
        if err:
            raise FErr(400, "bad_login", "Логин: " + err[0].lower() + err[1:])
        if login in pw.lower():
            raise FErr(400, "bad_password", "Пароль не должен содержать логин")
        if await P().fetchval("SELECT 1 FROM forum_accounts WHERE login=$1", login) or await forum_names.taken_error(login, "user", 0):
            raise FErr(409, "name_taken", "Этот логин уже занят")
    if email.split("@")[0] in pw.lower() and len(email.split("@")[0]) >= 4:
        raise FErr(400, "bad_password", "Пароль не должен содержать часть адреса почты")
    if await email_owner(email):
        raise FErr(409, "email_taken", "Эта почта уже зарегистрирована. Войдите или восстановите пароль")
    if f._too_many(f._reg_ip, f._client_ip(request), 5, 3600):
        raise FErr(429, "too_fast", "Слишком много регистраций с этого адреса. Попробуйте позже")
    ph = await asyncio.to_thread(f._hash_pw, pw)
    await issue_code(request, email, "register", 0, {"ph": ph, "name": name, "login": login})
    return f.J({"status": "code_sent", "email": email, "ttl": CODE_TTL, "gap": RESEND_GAP})


async def a_email_code(request):
    """Код для входа без пароля (purpose=login) или для восстановления пароля (purpose=reset). Не раскрывает, есть ли такой адрес."""
    f = F()
    d = await f.jbody(request)
    email = norm_email(d.get("email"))
    purpose = "reset" if d.get("purpose") == "reset" else "login"
    uid = await email_owner(email)
    if uid:
        await issue_code(request, email, purpose, 0)
    else:
        # тот же ответ и те же лимиты, письмо не уходит
        if f._too_many(_mail_ip, f._client_ip(request), 12, 3600):
            raise FErr(429, "too_fast", "Слишком много писем. Попробуйте через час")
        f._bump(_mail_ip, f._client_ip(request))
    return f.J({"status": "code_sent", "email": email, "ttl": CODE_TTL, "gap": RESEND_GAP})


async def a_email_verify(request):
    """Шаг 2: код из письма. purpose=register — создаёт аккаунт; purpose=login — входит. Возвращает токен сессии."""
    f = F()
    d = await f.jbody(request)
    email = norm_email(d.get("email"))
    purpose = d.get("purpose")
    if purpose not in ("register", "login"):
        raise FErr(400, "bad_request", "Неверный запрос")
    if purpose == "register":
        pl = await take_code(email, "register", 0, d.get("code"))
        if await email_owner(email):
            raise FErr(409, "email_taken", "Эта почта уже зарегистрирована")
        uid = await create_account(pl.get("name") or "", login=pl.get("login"), pass_hash=pl.get("ph"), email=email)
        f._bump(f._reg_ip, f._client_ip(request))
    else:
        uid = await email_owner(email)
        await take_code(email, "login", 0, d.get("code"))           # код проверяем всегда — даже если адреса нет (одинаковое поведение)
        if not uid:
            raise FErr(400, "bad_code", "Неверный код")
    return f.J({"status": "ok", "token": await f._new_session(uid, request), "me": await f.me_json(uid)})


async def a_email_reset(request):
    """Новый пароль по коду из письма (purpose=reset). Остальные сеансы завершаются."""
    f = F()
    import forum_names
    d = await f.jbody(request)
    email = norm_email(d.get("email"))
    pw = d.get("password")
    f._check_password(pw)
    uid = await email_owner(email)
    await take_code(email, "reset", 0, d.get("code"))
    if not uid:
        raise FErr(400, "bad_code", "Неверный код")
    row = await P().fetchrow("SELECT login FROM forum_accounts WHERE user_id=$1", uid)
    login = (row["login"] if row and row["login"] else None) or await forum_names.get("user", uid)
    if not login:
        raise FErr(400, "no_login", "У аккаунта нет логина. Войдите по коду из письма и задайте логин и пароль в настройках")
    if login in pw.lower():
        raise FErr(400, "bad_password", "Пароль не должен содержать логин")
    ph = await asyncio.to_thread(f._hash_pw, pw)
    await P().execute("INSERT INTO forum_accounts(user_id,login,pass_hash) VALUES($1,$2,$3) ON CONFLICT(user_id) DO UPDATE SET pass_hash=EXCLUDED.pass_hash, login=EXCLUDED.login",
                      uid, login, ph)
    await P().execute("DELETE FROM forum_sessions WHERE user_id=$1", uid)
    await _tg_notice(uid, "Пароль для входа в BAZAR сброшен через почту.")
    return f.J({"status": "ok", "token": await f._new_session(uid, request), "me": await f.me_json(uid)})


# ============================================================================ почта: привязка к аккаунту
async def a_email_link_start(request):
    f = F()
    uid = await f.uid_of(request)
    d = await f.jbody(request)
    email = norm_email(d.get("email"))
    owner = await email_owner(email)
    if owner == uid:
        raise FErr(400, "same_email", "Эта почта уже привязана к вашему аккаунту")
    if owner:
        raise FErr(409, "email_taken", "Эта почта уже привязана к другому аккаунту")
    await issue_code(request, email, "link", uid)
    return f.J({"status": "code_sent", "email": email, "ttl": CODE_TTL, "gap": RESEND_GAP})


async def a_email_link_confirm(request):
    f = F()
    uid = await f.uid_of(request)
    d = await f.jbody(request)
    email = norm_email(d.get("email"))
    await take_code(email, "link", uid, d.get("code"))
    try:
        await P().execute("INSERT INTO forum_emails(user_id,email) VALUES($1,$2) ON CONFLICT(user_id) DO UPDATE SET email=EXCLUDED.email, verified_at=now()", uid, email)
    except Exception as e:
        if getattr(e, "sqlstate", None) == "23505":
            raise FErr(409, "email_taken", "Эта почта уже привязана к другому аккаунту")
        raise
    await _tg_notice(uid, f"К аккаунту привязана почта {mask_email(email)}.")
    return f.J({"ok": True, "email": email})


async def a_email_remove(request):
    f = F()
    uid = await f.uid_of(request)
    m = await methods(uid)
    if not m["email"]:
        return f.J({"ok": True})
    if _count(m) < 2:
        raise FErr(400, "last_method", "Это единственный способ входа. Сначала привяжите другой")
    await P().execute("DELETE FROM forum_emails WHERE user_id=$1", uid)
    await _tg_notice(uid, "Почта отвязана от аккаунта.")
    return f.J({"ok": True})


# ============================================================================ Google (OAuth, серверный)
def _redirect_uri():
    return f"{F()._base()}/forum/api/auth/google/cb"


def _jwt_claims(tok):
    try:
        b = tok.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
    except Exception:
        return {}


async def a_google_start(request):
    """Запускает вход через Google. mode=login — вход/регистрация; mode=link — привязка к текущему аккаунту (нужен токен)."""
    f = F()
    cfg = google_cfg()
    if not cfg:
        raise FErr(503, "google_off", "Вход через Google не настроен на сервере")
    d = await f.jbody(request)
    ip = f._client_ip(request)
    if f._too_many(_g_ip, ip, 20, 600):
        raise FErr(429, "too_fast", "Слишком много попыток. Подождите несколько минут")
    f._bump(_g_ip, ip)
    link = d.get("mode") == "link"
    uid = await f.uid_of(request, required=link)
    if link and await P().fetchval("SELECT 1 FROM forum_google WHERE user_id=$1", uid):
        raise FErr(400, "already", "Google уже привязан к вашему аккаунту")
    await P().execute("DELETE FROM forum_login WHERE created_at < now() - interval '15 minutes'")
    code = secrets.token_urlsafe(24)
    await P().execute("INSERT INTO forum_login(code,kind,link_uid,ua,ip) VALUES($1,$2,$3,$4,$5)", code, "gl" if link else "g", uid if link else None,
                      (request.headers.get("User-Agent") or "")[:300], ip)
    return f.J({"code": code, "url": f"{f._base()}/forum/api/auth/google/go?c={code}"})


_PAGE = ("<!doctype html><html lang=ru><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>BAZAR</title>"
         "<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#000;color:#fff;font:16px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;text-align:center}"
         ".c{max-width:360px;padding:28px}.l{font-size:26px;font-weight:700;letter-spacing:3px;margin-bottom:14px}p{color:#b4b4b4}"
         "a.b{display:inline-block;margin-top:14px;background:#fff;color:#000;text-decoration:none;font-weight:600;border-radius:26px;padding:14px 28px}"
         "small{display:block;color:#777;margin-top:16px}</style><div class=c><div class=l>BAZAR</div>%s</div>")


def _page(inner, status=200):
    return web.Response(text=_PAGE % inner, status=status, content_type="text/html", headers={"Cache-Control": "no-store"})


async def a_google_go(request):
    """Промежуточная страница: показывает, ЧЬЁ устройство просит вход, и только по нажатию уходит в Google (защита от подсунутой ссылки)."""
    f = F()
    cfg = google_cfg()
    code = (request.query.get("c") or "")[:80]
    row = await P().fetchrow("SELECT kind,ua,ip FROM forum_login WHERE code=$1 AND kind IN ('g','gl') AND NOT done AND created_at > now() - interval '15 minutes'", code) if cfg else None
    if not row:
        return _page("<p>Ссылка устарела. Вернитесь в приложение и нажмите «Войти через Google» ещё раз.</p>", 410)
    q = urlencode({"client_id": cfg[0], "redirect_uri": _redirect_uri(), "response_type": "code", "scope": "openid email profile",
                   "state": code, "prompt": "select_account", "access_type": "online"})
    dev = _html.escape(f._device(row["ua"])) + (" · " + _html.escape(row["ip"]) if row["ip"] else "")
    what = "привязать Google к аккаунту" if row["kind"] == "gl" else "войти в BAZAR"
    return _page(f"<p>Запрос: {what}.<br>Устройство, с которого он пришёл:<br><b style='color:#fff'>{dev}</b></p>"
                 f"<a class=b href='{_html.escape('https://accounts.google.com/o/oauth2/v2/auth?' + q, quote=True)}'>Продолжить через Google</a>"
                 "<small>Если вы этого не запрашивали — закройте страницу.</small>")


async def _google_exchange(code):
    cfg = google_cfg()
    http = getattr(F().bm, "HTTP", None)
    async with http.post("https://oauth2.googleapis.com/token", timeout=ClientTimeout(total=20),
                         data={"code": code, "client_id": cfg[0], "client_secret": cfg[1], "redirect_uri": _redirect_uri(),
                               "grant_type": "authorization_code"}) as r:
        data = await r.json(content_type=None)
        if r.status != 200 or not data.get("id_token"):
            raise RuntimeError("google token: %s %s" % (r.status, str(data)[:200]))
    cl = _jwt_claims(data["id_token"])
    # id_token получен напрямую от Google по TLS с нашим секретом — подпись проверять не требуется (OIDC Core 3.1.3.7); сверяем остальное
    if cl.get("iss") not in ("https://accounts.google.com", "accounts.google.com") or cl.get("aud") != cfg[0] or int(cl.get("exp") or 0) < time.time() or not cl.get("sub"):
        raise RuntimeError("google id_token не прошёл проверку")
    return cl


async def a_google_cb(request):
    f = F()
    q = request.query
    state = (q.get("state") or "")[:80]
    row = await P().fetchrow("SELECT kind,link_uid FROM forum_login WHERE code=$1 AND kind IN ('g','gl') AND NOT done AND created_at > now() - interval '15 minutes'", state)
    if not row:
        return _page("<p>Ссылка устарела. Вернитесь в приложение и начните вход заново.</p>", 410)

    async def fail(msg):
        await P().execute("UPDATE forum_login SET err=$2 WHERE code=$1", state, msg)
        return _page(f"<p>{_html.escape(msg)}</p><small>Вернитесь в приложение и попробуйте снова.</small>", 400)

    if q.get("error") or not q.get("code"):
        return await fail("Вход через Google отменён")
    # одноразовость: «забираем» строку; повторный заход по той же ссылке не сработает
    if not await P().fetchval("UPDATE forum_login SET done=TRUE WHERE code=$1 AND NOT done RETURNING code", state):
        return _page("<p>Эта ссылка уже использована.</p>", 410)
    try:
        cl = await _google_exchange(q["code"])
    except Exception as e:
        log.error("google oauth: %s", e)
        return await fail("Не удалось войти через Google. Попробуйте ещё раз")
    sub, email, verified = str(cl["sub"]), str(cl.get("email") or "").lower(), cl.get("email_verified") in (True, "true")
    name = " ".join(str(cl.get("name") or "").split())[:40]
    try:
        if row["kind"] == "gl":                                           # привязка к существующему аккаунту
            uid = row["link_uid"]
            owner = await P().fetchval("SELECT user_id FROM forum_google WHERE sub=$1", sub)
            if owner and owner != uid:
                return await fail("Этот Google-аккаунт уже привязан к другому аккаунту BAZAR")
            if not owner:
                try:
                    await P().execute("INSERT INTO forum_google(sub,user_id,email) VALUES($1,$2,$3)", sub, uid, email or None)
                except Exception as e:
                    if getattr(e, "sqlstate", None) == "23505":
                        return await fail("К вашему аккаунту уже привязан другой Google")
                    raise
            await _tg_notice(uid, f"К аккаунту привязан Google ({mask_email(email)}).")
            return _page("<p>✅ Google привязан.</p><small>Можно закрыть эту страницу и вернуться в приложение.</small><script>try{window.close()}catch(e){}</script>")
        # вход / регистрация
        uid = await P().fetchval("SELECT user_id FROM forum_google WHERE sub=$1", sub)
        if not uid:
            if not email or not verified:
                return await fail("У этого Google-аккаунта нет подтверждённой почты")
            uid = await email_owner(email)
            if uid:                                                        # почта уже подтверждена у нас → тот же человек, привязываем Google
                if not await P().fetchval("SELECT 1 FROM forum_google WHERE user_id=$1", uid):
                    await P().execute("INSERT INTO forum_google(sub,user_id,email) VALUES($1,$2,$3)", sub, uid, email)
            else:
                uid = await create_account(name, email=email, google=(sub, email))
        await P().execute("UPDATE forum_login SET user_id=$2 WHERE code=$1", state, uid)
    except FErr as e:
        return await fail(e.msg)
    except Exception:
        log.exception("google callback")
        return await fail("Что-то пошло не так. Попробуйте ещё раз")
    return _page("<p>✅ Готово.</p><small>Вернитесь в приложение — вход завершится сам. Эту страницу можно закрыть.</small><script>try{window.close()}catch(e){}</script>")


async def a_google_unlink(request):
    f = F()
    uid = await f.uid_of(request)
    m = await methods(uid)
    if not m["has_google"]:
        return f.J({"ok": True})
    if _count(m) < 2:
        raise FErr(400, "last_method", "Это единственный способ входа. Сначала привяжите другой")
    await P().execute("DELETE FROM forum_google WHERE user_id=$1", uid)
    await _tg_notice(uid, "Google отвязан от аккаунта.")
    return f.J({"ok": True})


# ============================================================================ подключение
def _wrap(fn):
    """Единый формат ошибок для публичных эндпоинтов (как в forum.api, но без обязательной авторизации)."""
    async def w(request):
        f = F()
        try:
            return await fn(request)
        except f.FErr as e:
            return f.J({"error": e.code, "message": e.msg}, e.status)
        except web.HTTPException:
            raise
        except Exception:
            log.exception("forum auth failed: %s", request.path)
            return f.J({"error": "server", "message": "Что-то пошло не так, попробуйте позже"}, 500)
    return w


def install(r, A):
    for method, path, fn in (
        ("post", "/auth/password", a_password),
        ("post", "/auth/password/remove", a_password_remove),
        ("post", "/auth/email/register", a_email_register),
        ("post", "/auth/email/code", a_email_code),
        ("post", "/auth/email/verify", a_email_verify),
        ("post", "/auth/email/reset", a_email_reset),
        ("post", "/account/email/start", a_email_link_start),
        ("post", "/account/email/confirm", a_email_link_confirm),
        ("post", "/account/email/remove", a_email_remove),
        ("get", "/account", a_account),
        ("post", "/auth/google/start", a_google_start),
        ("post", "/account/google/unlink", a_google_unlink),
    ):
        getattr(r, "add_" + method)(A + path, _wrap(fn))
    r.add_get(A + "/auth/google/go", a_google_go)
    r.add_get(A + "/auth/google/cb", a_google_cb)


async def start(bot_module):
    await bot_module.pool.execute(DDL)
    log.info("auth: почта=%s, google=%s", mail_provider() or "выкл", "вкл" if google_cfg() else "выкл")
