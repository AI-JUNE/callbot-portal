# -*- coding: utf-8 -*-
"""C16 못 알아들은 같은 녹음이 두 번 와도 한 번으로 센다(이벤트·VoiceML 두 경로).

무음·뜻 없는 말 응답이 녹음 주소를 기억하기 전에 끝나, 웹훅 재시도로 같은 녹음이
다시 오면 두 번째 실패로 세어 바로 티켓과 상담사 연결이 생기던 것을 막는다.
녹음 주소가 없는 이벤트는 지금대로(tests/test_misheard_flow.py 가 고정).

실행: python -m pytest tests/test_unheard_redelivery.py -q
가짜 인식만 쓴다(네트워크·유료 호출 없음).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import ops_stats  # noqa: E402
import voice      # noqa: E402


def _tickets():
    return ops_stats.get_escalations()["tickets"]


class _Stt(Base):
    def setUp(self):
        super().setUp()
        self._agent = os.environ.get("CALLBOT_AGENT_PHONE")
        os.environ["CALLBOT_AGENT_PHONE"] = "01099998888"
        self._stt = voice._transcribe_url
        self.heard = {}       # 녹음 주소 -> 인식 결과
        self.stt_calls = []
        voice._transcribe_url = self._fake

    def _fake(self, url):
        self.stt_calls.append(url)
        return self.heard.get(url, "")

    def tearDown(self):
        voice._transcribe_url = self._stt
        if self._agent is None:
            os.environ.pop("CALLBOT_AGENT_PHONE", None)
        else:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()


class TestVoiceML(_Stt):
    def _turn(self, cid, n, text, dur="3"):
        url = "https://x.test/%s-%d.wav" % (cid, n)
        self.heard[url] = text
        return voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678",
                                    "RecordingUrl": url, "RecordingDuration": dur})

    def _start(self, cid):
        voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678"})

    def test_silent_recording_redelivered_is_one_reask(self):
        self._start("vs1")
        first = self._turn("vs1", 1, "")
        for _ in range(2):
            self.assertEqual(self._turn("vs1", 1, ""), first)
        self.assertIn("<Record", first)
        self.assertNotIn("<Dial", first)
        self.assertEqual(_tickets(), [])
        self.assertEqual(len(self.stt_calls), 1)
        self.assertEqual(voice._Session.get("vs1")["unheard"], 1)

    def test_zero_length_recording_redelivered(self):
        self._start("vs2")
        first = self._turn("vs2", 1, "", dur="0")
        self.assertEqual(self._turn("vs2", 1, "", dur="0"), first)
        self.assertEqual(_tickets(), [])
        self.assertEqual(self.stt_calls, [])    # 길이 0 은 인식하지 않는다

    def test_unclear_recording_redelivered_is_one_reask(self):
        self._start("vu1")
        first = self._turn("vu1", 1, "음")
        for _ in range(2):
            self.assertEqual(self._turn("vu1", 1, "음"), first)
        self.assertIn("다시 한번", first)
        self.assertEqual(_tickets(), [])
        self.assertEqual(len(self.stt_calls), 1)
        self.assertEqual(self.model.calls, 0)

    def test_new_recordings_still_escalate(self):
        self._start("vs3")
        self._turn("vs3", 1, "")
        second = self._turn("vs3", 2, "")
        self.assertIn("<Dial", second)
        self.assertEqual(len(_tickets()), 1)
        # 넘긴 녹음의 재배달은 티켓 1건 그대로
        self.assertEqual(self._turn("vs3", 2, ""), second)
        self.assertEqual(len(_tickets()), 1)

        self._start("vu3")
        self._turn("vu3", 1, "음")
        b = self._turn("vu3", 2, "ㅇㅇ")
        self.assertIn("환불", b)
        c = self._turn("vu3", 3, "어")
        self.assertIn("<Dial", c)
        self.assertEqual(self._turn("vu3", 3, "어"), c)
        self.assertEqual(len(_tickets()), 2)

    def test_no_agent_number_redelivery_hangs_up_once(self):
        os.environ.pop("CALLBOT_AGENT_PHONE", None)
        self._start("vs4")
        self._turn("vs4", 1, "")
        x = self._turn("vs4", 2, "")
        self.assertIn("<Hangup", x)
        self.assertEqual(self._turn("vs4", 2, ""), x)
        self.assertEqual(len(_tickets()), 1)


class TestEvent(_Stt):
    def _start(self, cid):
        voice.handle_event({"type": "answered", "call_id": cid, "from": "01012345678",
                            "scenario": "refund"})

    def _rec(self, cid, n, text):
        url = "https://x.test/%s-%d.wav" % (cid, n)
        self.heard[url] = text
        return voice.handle_event({"type": "speech", "call_id": cid, "from": "01012345678",
                                   "scenario": "refund", "recording_url": url})

    def test_silent_recording_redelivered_is_one_reask(self):
        self._start("es1")
        first = self._rec("es1", 1, "")
        for _ in range(2):
            self.assertEqual(self._rec("es1", 1, ""), first)
        self.assertEqual(first["actions"][1]["action"], "record")
        self.assertEqual(_tickets(), [])
        self.assertEqual(len(self.stt_calls), 1)

    def test_unclear_recording_redelivered_is_one_reask(self):
        self._start("eu1")
        first = self._rec("eu1", 1, "음")
        for _ in range(2):
            self.assertEqual(self._rec("eu1", 1, "음"), first)
        self.assertEqual(first["actions"][1]["action"], "record")
        self.assertEqual(_tickets(), [])
        self.assertEqual(len(self.stt_calls), 1)
        self.assertEqual(self.model.calls, 0)

    def test_new_recordings_still_escalate(self):
        self._start("es3")
        self._rec("es3", 1, "")
        r2 = self._rec("es3", 2, "")
        self.assertEqual(r2["actions"][-1]["action"], "dial")
        self.assertEqual(len(_tickets()), 1)
        self._rec("es3", 2, "")
        self.assertEqual(len(_tickets()), 1)

        self._start("eu3")
        self._rec("eu3", 1, "음")
        self._rec("eu3", 2, "음")
        r3 = self._rec("eu3", 3, "음")
        self.assertEqual(r3["actions"][-1]["action"], "dial")
        self._rec("eu3", 3, "음")
        self.assertEqual(len(_tickets()), 2)

    def test_no_recording_url_counts_each_time(self):
        # 녹음 주소가 없는 이벤트는 구분할 수 없어 지금대로 매번 센다
        self._start("en1")
        voice.handle_event({"type": "speech", "call_id": "en1", "from": "01012345678",
                            "scenario": "refund", "text": ""})
        r = voice.handle_event({"type": "speech", "call_id": "en1", "from": "01012345678",
                                "scenario": "refund", "text": ""})
        self.assertEqual(r["actions"][-1]["action"], "dial")
        self.assertEqual(len(_tickets()), 1)


if __name__ == "__main__":
    unittest.main()
