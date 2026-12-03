# -*- coding: utf-8 -*-
"""Чистые функции forum_auth: почта, маска, разбор id_token. Запуск: python -m unittest discover -s tests -v"""
import base64
import json
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import aiohttp  # noqa: F401
except ImportError:                                               # в окружении без зависимостей — заглушка
    m = types.ModuleType("aiohttp")
    m.ClientTimeout, m.web = object, types.SimpleNamespace(HTTPException=Exception)
    sys.modules["aiohttp"] = m
import forum_auth as A


class _FErr(Exception):
    def __init__(self, status, code, msg=""):
        self.status, self.code, self.msg = status, code, msg


class Auth(unittest.TestCase):
    def setUp(self):
        A.F = lambda: types.SimpleNamespace(FErr=_FErr)           # forum.py тянет aiogram/asyncpg — в тесте подменяем

    def test_email_ok(self):
        self.assertEqual(A.norm_email("  Foo.Bar+x@Example.COM "), "foo.bar+x@example.com")

    def test_email_bad(self):
        for bad in ("", "abc", "a@b", "a b@c.de", "@c.de", "a@@c.de", "a@c..de", "x" * 70 + "@c.de"):
            with self.assertRaises(_FErr, msg=bad):
                A.norm_email(bad)

    def test_mask(self):
        self.assertEqual(A.mask_email("ivan@mail.ru"), "i•••@mail.ru")
        self.assertEqual(A.mask_email("a@mail.ru"), "a@mail.ru")

    def test_jwt(self):
        b = base64.urlsafe_b64encode(json.dumps({"sub": "1", "email": "x@y.z"}).encode()).decode().rstrip("=")
        self.assertEqual(A._jwt_claims("h." + b + ".s")["sub"], "1")
        self.assertEqual(A._jwt_claims("junk"), {})

    def test_hash_binds_everything(self):
        self.assertNotEqual(A._h("a@b.cd", "login", 0, "123456"), A._h("a@b.cd", "reset", 0, "123456"))
        self.assertNotEqual(A._h("a@b.cd", "link", 1, "123456"), A._h("a@b.cd", "link", 2, "123456"))

    def test_providers_off(self):
        for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "EMAIL_FROM", "SMTP_FROM", "BREVO_API_KEY", "RESEND_API_KEY", "SMTP_HOST"):
            os.environ.pop(k, None)
        self.assertEqual(A.providers(), {"google": False, "email": False})
        os.environ.update(EMAIL_FROM="BAZAR <a@b.cd>", RESEND_API_KEY="k")
        self.assertEqual(A.mail_provider(), "resend")


if __name__ == "__main__":
    unittest.main()
