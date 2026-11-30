# -*- coding: utf-8 -*-
"""База знаний ИИ-поддержки: это помощник BAZAR (не KMBP EXCHANGE) и знает ключевые возможности.
support.py здесь не импортируется (нужны aiohttp/aiogram/БД) — вырезаем константы из исходника.
Запуск: python -m unittest discover -s tests -v"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(ROOT, "support.py"), encoding="utf-8").read()
README = open(os.path.join(ROOT, "README.txt"), encoding="utf-8").read()
ns = {}
exec(SRC[SRC.index("GREETING = ("):SRC.index("_kb_cache = {")], ns)
exec(SRC[SRC.index('SYSTEM_RULES = """'):SRC.index("# ====", SRC.index('SYSTEM_RULES = """'))], ns)


class Kb(unittest.TestCase):
    def test_identity_is_bazar(self):
        self.assertIn("ИИ-помощник BAZAR", ns["SYSTEM_RULES"])
        self.assertIn("не биржи", ns["SYSTEM_RULES"])
        self.assertIn("BAZAR", ns["GREETING"])
        self.assertNotIn("KMBP", ns["GREETING"])
        self.assertNotIn("KMBP", SRC[SRC.index("SUPPORT_BIO"):SRC.index("SUPPORT_BIO") + 120])

    def test_static_covers_bazar_features(self):
        kb = ns["KB_STATIC"]
        for w in ("BAZAR WAVE", "Звонки", "Группы", "каналы", "кружки", "стикеров", "exg/", "любимая песня", "Обычный аккаунт", "оператор"):
            self.assertIn(w, kb, w)

    def test_handbook_sections(self):
        self.assertTrue(README.startswith("СПРАВОЧНИК BAZAR"))
        for w in ("BAZAR WAVE", "Режим «любимая песня»", "Таймер сна", "ЗВОНКИ", "ГРУППЫ И КАНАЛЫ", "ЛИМИТЫ", "ВХОД И ТИПЫ АККАУНТОВ", "ПОДДЕРЖКА И ОПЕРАТОР"):
            self.assertIn(w, README, w)
        self.assertNotIn("Telegram Stars", README)
        self.assertLess(len(README), 60000)             # база уходит в каждый запрос к ИИ — держим компактной

    def test_old_exchange_is_not_taught(self):
        for bad in ("Для сумм выше 1000", "Юзербот гаранта", "Подать (объявление)", "Мои заявки"):
            self.assertNotIn(bad, ns["KB_STATIC"] + README)

    def test_no_old_dynamic_sources(self):
        self.assertNotIn("FROM topics", SRC)
        self.assertNotIn("recruit_open", SRC)
        self.assertNotIn("FROM texts", SRC)


if __name__ == "__main__":
    unittest.main()
