# -*- coding: utf-8 -*-
"""Premium (forum_prem): разбор времени отложенной публикации и подсчёт дней для графиков — без БД и aiohttp.
Запуск из корня проекта:  python -m unittest tests.test_prem -v
"""
import datetime as dt
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class _FErr(Exception):
    def __init__(self, status, code="", msg=""):
        super().__init__(msg or code)
        self.status, self.code = status, code


# forum и forum_wave тянут БД и aiohttp — подставляем заглушки (так же, как в других тестах проекта)
_fk = types.ModuleType("forum")
_fk.P = lambda: None
_fk.FErr, _fk.J, _fk.api, _fk.jbody, _fk.to_int = _FErr, (lambda d: d), (lambda f: f), None, int
_wv = types.ModuleType("forum_wave")
_wv.is_premium = None
_prev = {k: sys.modules.get(k) for k in ("forum", "forum_wave", "forum_prem")}
sys.modules["forum"], sys.modules["forum_wave"] = _fk, _wv
sys.modules.pop("forum_prem", None)
import forum_prem as FP  # noqa: E402
for _k, _v in _prev.items():
    if _k != "forum_prem":
        sys.modules.pop(_k, None) if _v is None else sys.modules.__setitem__(_k, _v)

NOW = lambda: dt.datetime.now(dt.timezone.utc)  # noqa: E731


class ParseWhen(unittest.TestCase):
    def test_empty_is_none(self):
        self.assertIsNone(FP.parse_when(""))
        self.assertIsNone(FP.parse_when(None))

    def test_garbage(self):
        with self.assertRaises(_FErr):
            FP.parse_when("завтра")

    def test_past_and_too_soon(self):
        for delta in (dt.timedelta(hours=-1), dt.timedelta(seconds=10)):
            with self.assertRaises(_FErr) as c:
                FP.parse_when((NOW() + delta).isoformat())
            self.assertEqual(c.exception.code, "bad_time")

    def test_too_far(self):
        with self.assertRaises(_FErr):
            FP.parse_when((NOW() + dt.timedelta(days=FP.SCHED_DAYS + 5)).isoformat())

    def test_ok_with_z_and_offset(self):
        t = NOW() + dt.timedelta(hours=5)
        a = FP.parse_when(t.isoformat().replace("+00:00", "Z"))
        b = FP.parse_when(t.astimezone(dt.timezone(dt.timedelta(hours=3))).isoformat())
        self.assertEqual(a, b)
        self.assertEqual(a.tzinfo, dt.timezone.utc)


class Fill(unittest.TestCase):
    def test_fill_days(self):
        today = NOW().date()
        out = FP._fill([{"d": today, "n": 4}, {"d": today - dt.timedelta(days=2), "n": 1}, {"d": today - dt.timedelta(days=99), "n": 7}], 5)
        self.assertEqual(out, [0, 0, 1, 0, 4])


if __name__ == "__main__":
    unittest.main()
