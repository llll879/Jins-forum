# -*- coding: utf-8 -*-
"""Юридические страницы (forum_legal) и письмо с кодом (forum_auth._mail_body) — без aiohttp и без БД.
Запуск из корня проекта:  python -m unittest tests.test_legal -v
"""
import os
import re
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import aiohttp  # noqa: F401
except ImportError:                      # заглушка, как в tests/test_calls.py
    _aio = types.ModuleType("aiohttp")
    _aio.web = types.SimpleNamespace(HTTPNotFound=Exception, Response=object)
    _aio.ClientTimeout = object
    sys.modules["aiohttp"] = _aio

import forum_legal as L
import forum_auth as A

BASE = "https://bazar.example"


class Docs(unittest.TestCase):
    def test_all_docs_have_content(self):
        self.assertEqual([d[0] for d in L.DOCS],
                         ["terms", "privacy", "consent", "rules", "cookies", "premium", "copyright"])
        for slug, title, short, sections in L.DOCS:
            self.assertTrue(title and short and sections, slug)
            self.assertGreater(len(L.text_of(slug)), 300, slug)

    def test_no_unresolved_placeholders(self):
        for slug in L.BY_SLUG:
            self.assertIsNone(re.search(r"\{(op|contacts|upd|addr)\}", L.render_doc(BASE, slug)), slug)

    def test_pages_render_and_link_each_other(self):
        idx = L.render_index(BASE)
        for slug, title, _ in L.doc_list():
            self.assertIn(f"{BASE}/forum/legal/{slug}", idx)
            page = L.render_doc(BASE, slug)
            self.assertIn(title, page)
            self.assertIn(f"{BASE}/forum/legal/privacy", page)         # в подвале каждой страницы есть все документы

    def test_operator_is_escaped(self):
        os.environ["LEGAL_OPERATOR"] = '<script>alert(1)</script> ООО "Тест"'
        try:
            page = L.render_doc(BASE, "privacy")
            self.assertNotIn("<script>alert", page)
            self.assertIn("&lt;script&gt;", page)
        finally:
            del os.environ["LEGAL_OPERATOR"]

    def test_contact_email_from_env(self):
        old = {k: os.environ.pop(k, None) for k in ("LEGAL_EMAIL", "EMAIL_FROM", "SMTP_FROM")}
        try:
            self.assertEqual(L.contact_email(), "")
            self.assertIn("через раздел «Поддержка»", L._contacts_line())
            os.environ["EMAIL_FROM"] = "BAZAR <noreply@bazar.example>"
            self.assertEqual(L.contact_email(), "noreply@bazar.example")
            os.environ["LEGAL_EMAIL"] = "legal@bazar.example"
            self.assertEqual(L.contact_email(), "legal@bazar.example")
        finally:
            for k in ("LEGAL_EMAIL", "EMAIL_FROM", "SMTP_FROM"):
                os.environ.pop(k, None)
                if old[k] is not None:
                    os.environ[k] = old[k]

    def test_images_exist(self):
        for name, path in L._IMG.items():
            self.assertTrue(os.path.isfile(path), name)


class Mail(unittest.TestCase):
    def test_code_and_links(self):
        text, html = A._mail_body("501662", "link", BASE)
        self.assertIn("501662", text)
        self.assertIn("501662", html)
        self.assertIn("10 минут", text)
        self.assertIn("Привязка почты к аккаунту BAZAR.", html)
        for slug, title, _ in L.doc_list():
            self.assertIn(f"{BASE}/forum/legal/{slug}", html, slug)
            self.assertIn(f"{BASE}/forum/legal/{slug}", text, slug)
        for img in ("mark.png", "clock.png", "shield.png"):
            self.assertIn(f"{BASE}/forum/legal/img/{img}", html)
        self.assertIn("#000000", html)                                  # тёмный фон

    def test_every_purpose(self):
        for purpose in ("register", "login", "reset", "link", "неизвестная"):
            text, html = A._mail_body("123456", purpose, BASE)
            self.assertIn("123456", html)

    def test_minutes_plural(self):
        self.assertEqual(A._minutes(10), "10 минут")
        self.assertEqual(A._minutes(1), "1 минуту")
        self.assertEqual(A._minutes(2), "2 минуты")
        self.assertEqual(A._minutes(11), "11 минут")
        self.assertEqual(A._minutes(21), "21 минуту")


if __name__ == "__main__":
    unittest.main()
