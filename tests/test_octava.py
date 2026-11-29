# -*- coding: utf-8 -*-
"""Клиент Octava (forum_octava.py): чистые функции и chat() на поддельной сессии — без сети и aiohttp.
Запуск: python -m unittest discover -s tests -v"""
import asyncio
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import forum_octava as O  # noqa: E402


class Resp:
    def __init__(self, status, data):
        self.status, self._d = status, data

    async def json(self, content_type=None):
        return self._d

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class Sess:
    """Отдаёт ответы по очереди; запоминает запросы."""
    def __init__(self, posts=(), models=None):
        self.posts, self.models, self.calls = list(posts), models, []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        return Resp(*self.posts.pop(0))

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, None, headers))
        return Resp(200, {"data": [{"id": m} for m in (self.models or [])]})


def ok(text):
    return 200, {"choices": [{"message": {"content": text}}]}


def run(c):
    return asyncio.run(c)


class Pure(unittest.TestCase):
    def test_rank_prefers_chat_over_reasoning(self):
        ids = ["gpt-6.2-sol", "deepseek-r1", "deepseek-v3", "DeepSeek-Chat"]
        self.assertEqual(O.rank_models(ids, "deepseek"), ["deepseek-v3", "DeepSeek-Chat", "deepseek-r1"])
        self.assertEqual(O.rank_models(["gpt-6.2-sol"], "deepseek"), [])

    def test_from_gemini(self):
        c = [{"role": "user", "parts": [{"text": "Привет"}]}, {"role": "model", "parts": [{"text": "Здравствуйте"}]}, {"role": "user", "parts": [{"text": " "}]}]
        self.assertEqual(O.from_gemini(c), [{"role": "user", "content": "Привет"}, {"role": "assistant", "content": "Здравствуйте"}])

    def test_err_code(self):
        self.assertEqual(O.err_code({"error": {"code": 2001}}), 2001)
        self.assertEqual(O.err_code({"code": "5002"}), 5002)
        self.assertEqual(O.err_code({"error": "x"}), 0)
        self.assertEqual(O.err_code(None), 0)

    def test_reply_text_strips_think(self):
        self.assertEqual(O.reply_text(ok("<think>долго думал</think>\nОтвет")[1]), "Ответ")
        self.assertEqual(O.reply_text({}), "")

    def test_parse_json(self):
        self.assertEqual(O.parse_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(O.parse_json('Вот: {"a": 2} готово'), {"a": 2})
        self.assertIsNone(O.parse_json("не json"))
        self.assertIsNone(O.parse_json("[1,2]"))


class Chat(unittest.TestCase):
    def setUp(self):
        for k in ("OCTAVA_API_KEY", "OCTAVA_MODELS", "OCTAVA_MODEL", "OCTAVA_DISABLE", "OCTAVA_BASE_URL"):
            os.environ.pop(k, None)
        os.environ["OCTAVA_API_KEY"] = "sk-test"
        O._down_until = 0.0
        O._bad.clear()
        O._disc.update(t=0.0, ids=[])
        O._sem = None
        self._sleep = asyncio.sleep

        async def fast(*a, **k):
            return None
        O.asyncio.sleep = fast

    def tearDown(self):
        O.asyncio.sleep = self._sleep

    def test_disabled_without_key(self):
        os.environ.pop("OCTAVA_API_KEY")
        self.assertIsNone(run(O.chat([{"role": "user", "content": "hi"}], session=Sess())))

    def test_autodiscovery_and_request_shape(self):
        s = Sess([ok("Привет!")], models=["gpt-6.2-sol", "deepseek-v3"])
        self.assertEqual(run(O.chat([{"role": "user", "content": "hi"}], "Будь краток", session=s)), "Привет!")
        url, body, h = s.calls[-1]
        self.assertEqual(url, "https://octavapi.site/v1/chat/completions")
        self.assertEqual(h["Authorization"], "Bearer sk-test")
        self.assertEqual(body["model"], "deepseek-v3")
        self.assertEqual(body["messages"][0], {"role": "system", "content": "Будь краток"})

    def test_no_deepseek_models_means_none(self):
        self.assertIsNone(run(O.chat([{"role": "user", "content": "hi"}], session=Sess(models=["gpt-6.2-sol"]))))

    def test_retry_on_overload_then_ok(self):
        os.environ["OCTAVA_MODELS"] = "deepseek-v3"
        s = Sess([(503, {}), (500, {"error": {"code": 5002}}), ok("ок")])
        self.assertEqual(run(O.chat([{"role": "user", "content": "x"}], session=s)), "ок")
        self.assertEqual(len(s.calls), 3)

    def test_bad_model_goes_to_next(self):
        os.environ["OCTAVA_MODELS"] = "wrong,deepseek-v3"
        s = Sess([(400, {"error": {"code": 2000}}), ok("вторая")])
        self.assertEqual(run(O.chat([{"role": "user", "content": "x"}], session=s)), "вторая")
        self.assertEqual([c[1]["model"] for c in s.calls], ["wrong", "deepseek-v3"])
        self.assertIn("wrong", O._bad)

    def test_bad_key_trips_breaker(self):
        os.environ["OCTAVA_MODELS"] = "deepseek-v3"
        s = Sess([(401, {"error": {"code": 2001}})])
        self.assertIsNone(run(O.chat([{"role": "user", "content": "x"}], session=s)))
        self.assertGreater(O._down_until, time.monotonic() + 200)
        s2 = Sess([ok("не должно дойти")])
        self.assertIsNone(run(O.chat([{"role": "user", "content": "x"}], session=s2)))
        self.assertEqual(s2.calls, [])

    def test_json_mode_falls_back_without_response_format(self):
        os.environ["OCTAVA_MODELS"] = "deepseek-v3"
        s = Sess([(400, {"error": "unsupported response_format"}), ok('{"corrected": "ок"}')])
        self.assertEqual(run(O.chat_json("верни", "запрос", session=s)), {"corrected": "ок"})
        self.assertIn("response_format", s.calls[0][1])
        self.assertNotIn("response_format", s.calls[1][1])
        self.assertIn("JSON", s.calls[0][1]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
