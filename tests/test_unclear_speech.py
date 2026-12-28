# -*- coding: utf-8 -*-
"""C8 글자는 잡혔지만 뜻을 알 수 없는 말 — 되묻기, 업무 예시, 상담사 연결.

실행: python -m pytest tests/test_unclear_speech.py -q
네트워크·유료 호출 없음(모델은 정해 둔 응답, 뜻 없는 말에는 부르지도 않는다).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import ops_stats   # noqa: E402
import voice       # noqa: E402


def _ev(cid, text):
    return {"type": "speech", "call_id": cid, "from": "01012345678",
            "scenario": "refund", "text": text}


def _start(cid):
    voice.handle_event({"type": "answered", "call_id": cid, "from": "01012345678",
                        "scenario": "refund"})


def _say(r):
    return r["actions"][0].get("text", "")


class TestIsUnclear(unittest.TestCase):
    def test_noise_and_fragments_are_unclear(self):
        for t in ("ㅇㅇ", "ㅋㅋㅋ", "...", "음", "어어", "음... 그", "저기", "그게", "abc", "ㅂ", "뭐", "ㅎㅏ", "글쎄요"):
            self.assertTrue(voice._is_unclear(t), t)

    def test_real_speech_is_not_unclear(self):
        for t in ("네", "예", "응", "아니요", "아니", "배송이 어떻게 됐나요", "환불해 주세요",
                  "1234", "상담사 연결", "취소", "주문 조회"):
            self.assertFalse(voice._is_unclear(t), t)

    def test_empty_values(self):
        self.assertTrue(voice._is_unclear(""))
        self.assertTrue(voice._is_unclear(None))


class TestUnclearEvent(Base):
    def test_three_in_a_row_reask_then_examples_then_transfer(self):
        _start("u1")
        r1 = voice.handle_event(_ev("u1", "음"))
        self.assertEqual(r1["actions"][1]["action"], "record")
        r2 = voice.handle_event(_ev("u1", "ㅇㅇ"))
        self.assertEqual(r2["actions"][1]["action"], "record")
        self.assertIn("환불", _say(r2))           # 고를 수 있는 업무를 예로 듦
        self.assertIn("상담사", _say(r2))
        self.assertNotEqual(_say(r1), _say(r2))   # 같은 말만 되묻지 않는다
        r3 = voice.handle_event(_ev("u1", "어"))
        self.assertEqual(r3["actions"][1]["action"], "dial")
        voice.handle_event({"type": "completed", "call_id": "u1"})
        tk = ops_stats.get_escalations()["tickets"]
        self.assertEqual(len(tk), 1)
        self.assertEqual(tk[0]["reason"], "repeated_fallback")
        self.assertEqual(self.model.calls, 0)     # 모델을 부르지 않는다

    def test_understood_speech_resets_count(self):
        _start("u2")
        voice.handle_event(_ev("u2", "음"))
        voice.handle_event(_ev("u2", "음"))
        voice.handle_event(_ev("u2", "배송이 어떻게 됐나요"))
        r = voice.handle_event(_ev("u2", "음"))
        self.assertEqual(r["actions"][1]["action"], "record")
        self.assertIn("다시 한번", _say(r))
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 0)

    def test_transfer_once_when_more_noise_arrives(self):
        _start("u3")
        for _ in range(3):
            voice.handle_event(_ev("u3", "ㅇㅇ"))
        r = voice.handle_event(_ev("u3", "ㅇㅇ"))   # 재배달·잡음
        self.assertEqual(r["actions"][1]["action"], "dial")
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)

    def test_counts_are_per_call(self):
        _start("u4a")
        _start("u4b")
        voice.handle_event(_ev("u4a", "음"))
        voice.handle_event(_ev("u4a", "음"))
        r = voice.handle_event(_ev("u4b", "음"))
        self.assertIn("다시 한번", _say(r))

    def test_short_yes_still_goes_to_model(self):
        _start("u5")
        voice.handle_event(_ev("u5", "네"))
        self.assertEqual(self.model.calls, 1)


class TestUnclearVoiceML(Base):
    def setUp(self):
        super().setUp()
        self._agent = os.environ.get("CALLBOT_AGENT_PHONE")
        os.environ["CALLBOT_AGENT_PHONE"] = "01099998888"
        self._stt = voice._transcribe_url
        self.texts = []
        voice._transcribe_url = lambda url: self.texts.pop(0)

    def tearDown(self):
        voice._transcribe_url = self._stt
        if self._agent is None:
            os.environ.pop("CALLBOT_AGENT_PHONE", None)
        else:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()

    def _turn(self, cid, n, text):
        self.texts.append(text)
        return voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678",
                                    "RecordingUrl": "https://x.test/r%d.wav" % n,
                                    "RecordingDuration": "3"})

    def test_second_gives_examples_third_dials_agent(self):
        voice.handle_twilio({"CallId": "v1", "From": "01012345678", "To": "0212345678"})
        a = self._turn("v1", 1, "음")
        b = self._turn("v1", 2, "ㅇㅇ")
        self.assertIn("<Record", a)
        self.assertIn("환불", b)
        self.assertNotIn("<Dial", b)
        c = self._turn("v1", 3, "어")
        self.assertIn("<Dial", c)
        self.assertEqual(self.model.calls, 0)
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)

    def test_no_agent_phone_hangs_up_politely(self):
        os.environ.pop("CALLBOT_AGENT_PHONE", None)
        voice.handle_twilio({"CallId": "v2", "From": "01012345678", "To": "0212345678"})
        self._turn("v2", 1, "음")
        self._turn("v2", 2, "음")
        c = self._turn("v2", 3, "음")
        self.assertIn("<Hangup", c)
        self.assertIn("상담사 연결이 어렵습니다", c)


if __name__ == "__main__":
    unittest.main()
