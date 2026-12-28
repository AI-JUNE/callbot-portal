# -*- coding: utf-8 -*-
"""C10 대화 모델이 실패하거나 빈 답을 줄 때 통화 살리기(이벤트·VoiceML 두 경로).

실행: python -m pytest tests/test_model_failure.py -q
가짜 모델만 쓴다(네트워크·유료 호출 없음).
"""
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import _call_metrics  # noqa: E402
import ops_stats      # noqa: E402
import voice          # noqa: E402

OK_REPLY = "주문번호를 말씀해 주시겠어요?"


def _ok(messages, **kw):
    return {"reply": OK_REPLY, "messages": list(messages) + [{"role": "assistant", "content": OK_REPLY}]}


def _boom(messages, **kw):
    raise RuntimeError("model down")


def _timeout(messages, **kw):
    raise socket.timeout("timed out")


def _empty(messages, **kw):
    return {"reply": "   ", "messages": list(messages)}


def _junk(messages, **kw):
    return "not a dict"


def _no_history(messages, **kw):
    return {"reply": "답은 있는데 이력 칸이 없음", "messages": None}


def _none_reply(messages, **kw):
    return {"reply": None, "messages": list(messages)}


class Seq(object):
    """정해 둔 순서대로 답하는 가짜 모델."""

    def __init__(self, *fns):
        self.fns, self.calls = list(fns), 0

    def __call__(self, messages, **kw):
        fn = self.fns[min(self.calls, len(self.fns) - 1)]
        self.calls += 1
        return fn(messages, **kw)


def _tickets():
    return ops_stats.get_escalations()["tickets"]


class _Patch(Base):
    def setUp(self):
        super().setUp()
        self._rt, self._tu = voice.run_turn, voice._transcribe_url
        self._agent = os.environ.pop("CALLBOT_AGENT_PHONE", None)

    def tearDown(self):
        voice.run_turn, voice._transcribe_url = self._rt, self._tu
        if self._agent is None:
            os.environ.pop("CALLBOT_AGENT_PHONE", None)
        else:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()


def _answer(cid):
    voice.handle_event({"type": "answered", "call_id": cid, "from": "01012345678",
                        "scenario": "refund"})


def _speak(cid, text="환불해 주세요", rec=None):
    ev = {"type": "speech", "call_id": cid, "from": "01012345678", "scenario": "refund", "text": text}
    if rec:
        ev["recording_url"] = rec
    return voice.handle_event(ev)


class TestEventPath(_Patch):
    def test_each_failure_kind_gets_a_normal_reask(self):
        for i, fn in enumerate((_boom, _timeout, _empty, _junk, _no_history, _none_reply)):
            cid = "e%d" % i
            voice.run_turn = fn
            _answer(cid)
            r = _speak(cid)
            self.assertEqual(r["actions"][0]["text"], voice.MODEL_RETRY_TEXT, fn.__name__)
            self.assertEqual(r["actions"][1]["action"], "record", fn.__name__)
            sess = voice._Session.get(cid)
            self.assertEqual([m for m in sess["messages"] if m["role"] == "user"], [])  # 실패한 말은 이력에서 뺌
        self.assertEqual(_tickets(), [])

    def test_second_failure_transfers_with_one_ticket(self):
        voice.run_turn = _boom
        _answer("e9")
        _speak("e9")
        r2 = _speak("e9")
        self.assertEqual(r2["actions"][1]["action"], "dial")
        r3 = _speak("e9")                                  # 넘긴 뒤 말이 또 와도
        self.assertEqual(r3["actions"][1]["action"], "dial")
        voice.handle_event({"type": "completed", "call_id": "e9"})
        tk = _tickets()
        self.assertEqual(len(tk), 1)
        self.assertEqual(tk[0]["reason"], "repeated_fallback")
        self.assertEqual(_call_metrics.summary()["calls"]["transferred"], 1)

    def test_success_resets_the_count(self):
        voice.run_turn = Seq(_boom, _ok, _boom)
        _answer("e10")
        _speak("e10")
        self.assertEqual(_speak("e10")["actions"][0]["text"], OK_REPLY)
        r = _speak("e10")
        self.assertEqual(r["actions"][1]["action"], "record")   # 다시 처음부터 센다
        self.assertEqual(_tickets(), [])

    def test_same_recording_redelivered_counts_once(self):
        voice.run_turn = m = Seq(_boom, _boom, _boom)
        _answer("e11")
        r1 = _speak("e11", rec="https://cdn.clawops.io/a.wav")
        r1b = _speak("e11", rec="https://cdn.clawops.io/a.wav")
        self.assertEqual(r1, r1b)
        self.assertEqual(m.calls, 1)
        self.assertEqual(_tickets(), [])
        r2 = _speak("e11", rec="https://cdn.clawops.io/b.wav")
        self.assertEqual(r2["actions"][1]["action"], "dial")
        _speak("e11", rec="https://cdn.clawops.io/b.wav")
        self.assertEqual(len(_tickets()), 1)

    def test_engine_missing_says_what_it_does(self):
        voice.run_turn = None
        _answer("e12")
        r = _speak("e12")
        self.assertIn("점검", r["actions"][0]["text"])
        self.assertEqual(r["actions"][1]["action"], "dial")      # 「연결해 드리겠습니다」와 동작이 같다
        self.assertEqual(len(_tickets()), 1)


class TestVoiceMLPath(_Patch):
    def _call(self, cid, rec):
        return voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678",
                                    "RecordingUrl": rec, "RecordingDuration": "3"})

    def test_failure_reasks_then_dials_agent(self):
        os.environ["CALLBOT_AGENT_PHONE"] = "0299998888"
        voice._transcribe_url = lambda u: "환불해 주세요"
        voice.run_turn = m = Seq(_boom, _timeout)
        voice.handle_twilio({"CallId": "v1", "From": "01012345678"})
        x1 = self._call("v1", "https://cdn.clawops.io/1.wav")
        self.assertIn("다시 한번 말씀해", x1)
        self.assertIn("<Record", x1)
        self.assertEqual(self._call("v1", "https://cdn.clawops.io/1.wav"), x1)   # 재배달
        self.assertEqual(m.calls, 1)
        x2 = self._call("v1", "https://cdn.clawops.io/2.wav")
        self.assertIn("<Dial", x2)
        self.assertIn("0299998888", x2)
        self._call("v1", "https://cdn.clawops.io/2.wav")
        self.assertEqual(len(_tickets()), 1)

    def test_no_agent_number_is_told_honestly(self):
        voice._transcribe_url = lambda u: "환불해 주세요"
        voice.run_turn = _empty
        voice.handle_twilio({"CallId": "v2", "From": "01012345678"})
        self._call("v2", "https://cdn.clawops.io/1.wav")
        x = self._call("v2", "https://cdn.clawops.io/2.wav")
        self.assertIn("상담사 연결이 어렵습니다", x)
        self.assertIn("<Hangup/>", x)
        self.assertEqual(len(_tickets()), 1)

    def test_good_reply_still_works(self):
        voice._transcribe_url = lambda u: "환불해 주세요"
        voice.run_turn = _ok
        voice.handle_twilio({"CallId": "v3", "From": "01012345678"})
        x = self._call("v3", "https://cdn.clawops.io/1.wav")
        self.assertIn(OK_REPLY, x)
        self.assertIn("<Record", x)


if __name__ == "__main__":
    unittest.main()
