# -*- coding: utf-8 -*-
"""C17 잇지 못한 통화를 「상담사 전환」으로 세지 않기와 티켓 저장 안내.

(1) VoiceML 경로에서 상담사 번호가 없어 「지금은 상담사 연결이 어렵습니다」라고 끊은
    통화는 통계에서 failed 다(무음, 뜻 없는 말, 모델 실패, 엔진 전환 네 갈래). 티켓은 그대로.
(2) 티켓 목록 응답의 volatile 은 큐가 말한 값(stats.volatile)과 같다. 파일 저장이면 False.

실행: python -m pytest tests/test_transfer_outcome.py -q
가짜 모델·가짜 인식만 쓴다(네트워크·유료 호출 없음).
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import _call_metrics  # noqa: E402
import _escalation    # noqa: E402
import _store         # noqa: E402
import ops_stats      # noqa: E402
import voice          # noqa: E402


def _boom(messages, **kw):
    raise RuntimeError("model down")


def _engine_transfer(messages, **kw):
    return {"reply": "상담사에게 연결해 드리겠습니다.", "transferred": True,
            "messages": list(messages) + [{"role": "assistant", "content": "상담사 연결"}],
            "log": [{"turn": "escalation"}]}


class _VoiceML(Base):
    def setUp(self):
        super().setUp()
        self._agent = os.environ.pop("CALLBOT_AGENT_PHONE", None)
        self._stt, self._rt = voice._transcribe_url, voice.run_turn
        self.heard = {}
        voice._transcribe_url = lambda url: self.heard.get(url, "")

    def tearDown(self):
        voice._transcribe_url, voice.run_turn = self._stt, self._rt
        if self._agent is None:
            os.environ.pop("CALLBOT_AGENT_PHONE", None)
        else:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()

    def _start(self, cid):
        voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678"})

    def _turn(self, cid, n, text):
        url = "https://x.test/%s-%d.wav" % (cid, n)
        self.heard[url] = text
        return voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678",
                                    "RecordingUrl": url, "RecordingDuration": "3"})

    def _end(self, cid):
        voice.handle_twilio({"CallId": cid, "From": "01012345678", "CallStatus": "completed"})

    def _calls(self):
        return _call_metrics.summary()["calls"]


class TestNoAgentNumberIsFailed(_VoiceML):
    def _check(self, cid, last):
        self.assertIn("<Hangup", last)
        self.assertIn("상담사 연결이 어렵습니다", last)
        self._end(cid)
        c = self._calls()
        self.assertEqual((c["transferred"], c["failed"]), (0, 1), cid)
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)   # 티켓은 그대로

    def test_silence(self):
        self._start("n1")
        self._turn("n1", 1, "")
        self._check("n1", self._turn("n1", 2, ""))

    def test_unclear(self):
        self._start("n2")
        self._turn("n2", 1, "음")
        self._turn("n2", 2, "음")
        self._check("n2", self._turn("n2", 3, "음"))

    def test_model_failure(self):
        voice.run_turn = _boom
        self._start("n3")
        self._turn("n3", 1, "환불해 주세요")
        self._check("n3", self._turn("n3", 2, "환불해 주세요"))

    def test_engine_transfer(self):
        voice.run_turn = _engine_transfer
        self._start("n4")
        last = self._turn("n4", 1, "상담사 바꿔 주세요")
        self.assertIn("<Hangup", last)
        self._end("n4")
        c = self._calls()
        self.assertEqual((c["transferred"], c["failed"]), (0, 1))

    def test_redelivered_hangup_still_one_failed(self):
        self._start("n5")
        self._turn("n5", 1, "")
        self._turn("n5", 2, "")
        self._turn("n5", 2, "")
        self._end("n5")
        c = self._calls()
        self.assertEqual((c["total"], c["transferred"], c["failed"]), (1, 0, 1))


class TestNoEngine(_VoiceML):
    """다시 봄(12-29): 응대 엔진이 없으면 티켓 없이 끊고 「고객 포기」로 세던 것."""

    def test_no_engine_no_agent_leaves_ticket_and_counts_failed(self):
        voice.run_turn = None
        self._start("e1")
        last = self._turn("e1", 1, "환불해 주세요")
        self.assertIn("<Hangup", last)
        self.assertIn("점검 중", last)
        self.assertIn("상담사 연결도 어렵습니다", last)
        again = voice.handle_twilio({"CallId": "e1", "From": "01012345678", "To": "0212345678",
                                     "RecordingUrl": "https://x.test/e1-1.wav", "RecordingDuration": "3"})
        self.assertEqual(again, last)                                      # 재배달은 첫 응답 그대로
        self._end("e1")
        c = self._calls()
        self.assertEqual((c["total"], c["transferred"], c["failed"], c["abandoned"]), (1, 0, 1, 0))
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)

    def test_no_engine_with_agent_dials_and_says_why(self):
        os.environ["CALLBOT_AGENT_PHONE"] = "01099998888"
        voice.run_turn = None
        self._start("e2")
        x = self._turn("e2", 1, "환불해 주세요")
        self.assertIn("<Dial", x)
        self.assertIn("점검 중입니다", x)
        self._turn("e2", 2, "여보세요")                                   # 이어 와도 티켓은 1건
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)
        voice.handle_twilio({"CallId": "e2", "From": "01012345678", "DialCallStatus": "completed"})
        self._end("e2")
        self.assertEqual(self._calls()["transferred"], 1)


class TestAgentNumberAnsweredIsTransferred(_VoiceML):
    def test_dial_then_completed_counts_transfer(self):
        os.environ["CALLBOT_AGENT_PHONE"] = "01099998888"
        self._start("t1")
        self._turn("t1", 1, "")
        x = self._turn("t1", 2, "")
        self.assertIn("<Dial", x)
        voice.handle_twilio({"CallId": "t1", "From": "01012345678", "DialCallStatus": "completed"})
        self._end("t1")
        c = self._calls()
        self.assertEqual((c["transferred"], c["failed"]), (1, 0))


class TestDefinition(unittest.TestCase):
    def test_definition_matches_behavior(self):
        d = ops_stats.MEASURED_DEFINITION
        self.assertIn("연결하지 못한 통화는 세지 않음", d["transferred"])
        self.assertIn("상담사 번호가 없어", d["failed"])


class TestTicketVolatile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self._tmp.name, "portal_data", "callbot.sqlite3")
        self._q = _escalation.QUEUE

    def tearDown(self):
        _escalation.QUEUE = self._q
        _store.STORE.open(None)
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        _escalation.QUEUE.__init__()
        self._tmp.cleanup()

    def test_memory_is_volatile(self):
        e = ops_stats.get_escalations()
        self.assertIs(e["volatile"], True)
        self.assertIs(e["stats"]["volatile"], True)

    def test_file_store_is_not_volatile(self):
        _store.STORE.open(self.path)
        _escalation.QUEUE.__init__()
        e = ops_stats.get_escalations()
        self.assertIs(e["stats"]["volatile"], False)
        self.assertIs(e["volatile"], False)

    def test_unreadable_queue_says_volatile(self):
        class Broken(object):
            def stats(self):
                raise RuntimeError("x")

            def list(self):
                return []
        _escalation.QUEUE = Broken()
        e = ops_stats.get_escalations()
        self.assertIs(e["volatile"], True)

    def test_non_bool_value_says_volatile(self):
        class Odd(object):
            def stats(self):
                return {"volatile": "no"}

            def list(self):
                return []
        _escalation.QUEUE = Odd()
        self.assertIs(ops_stats.get_escalations()["volatile"], True)


if __name__ == "__main__":
    unittest.main()
