# -*- coding: utf-8 -*-
"""C36 환불·재배달을 접수한 뒤 모델이 끊겨도 두 번 접수하지 않기.

재현(고치기 전): 159,000원 안내 → 「네」 → 확정 통과 → 바로 뒤 모델 시간 초과 →
「다시 한번 말씀해 주시겠어요?」 → 또 「네」 → 접수 2건. 예외가 나면 호출부가 그 턴의
이력을 버려 접수 사실을 잊었다.

실행: python -m pytest tests/test_write_then_model_fail.py -q
가짜 모델만 쓴다(네트워크·유료 호출 없음).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import _engine            # noqa: E402
import _order_backend     # noqa: E402
import ops_stats          # noqa: E402
import voice              # noqa: E402

ITEM = "[생방송] 한우 1++ 선물세트 1.6kg"
O = "SSG-20260630-10042"


def _fc(*cs):
    return {"candidates": [{"content": {"parts": [{"functionCall": {"name": n, "args": a}} for n, a in cs]}}]}


def _say(t):
    return {"candidates": [{"content": {"parts": [{"text": t}]}}]}


POL = ("get_refund_policy", {"order_id": O, "issue_type": "변심"})
QUO = ("quote_refund", {"order_id": O, "missing_items": [{"name": ITEM, "qty": 1}]})
CON = ("confirm_refund", {"order_id": O, "refund_amount": 159000, "user_confirmed": True})
RED = ("request_redelivery", {"order_id": O, "items": [{"name": ITEM, "qty": 1}]})


class Seq(object):
    """순서대로 답하는 가짜 모델. 예외 객체를 넣으면 그 자리에서 던진다."""

    def __init__(self, items):
        self.items = list(items)

    def __call__(self, model, payload):
        if not self.items:
            raise AssertionError("가짜 모델 응답 소진")
        x = self.items.pop(0)
        if isinstance(x, BaseException):
            raise x
        return x


class _Count(Base):
    def setUp(self):
        super().setUp()
        self.n = {"refund": 0, "redelivery": 0}
        n = self.n
        result = self

        class B(_order_backend.DemoOrderBackend):
            def confirm_refund(self, i):
                n["refund"] += 1
                return result.refund_out or super().confirm_refund(i)

            def request_redelivery(self, i):
                n["redelivery"] += 1
                return super().request_redelivery(i)

        self.refund_out = None
        self._gb = _engine.get_backend
        b = B()
        _engine.get_backend = lambda: b
        self._agent = os.environ.pop("CALLBOT_AGENT_PHONE", None)

    def tearDown(self):
        _engine.get_backend = self._gb
        if self._agent is not None:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()

    def script(self, *items):
        _engine._call = Seq(items)

    def tickets(self):
        return ops_stats.get_escalations()["tickets"]

    def quoted(self):
        """견적 안내까지 끝난 이력 + 손님 「네」."""
        self.script(_fc(POL), _fc(QUO), _say("환불 금액은 159,000원입니다. 진행할까요?"))
        r = _engine.run_turn([{"role": "user", "content": "어제 산 거 환불해 주세요"}], scenario="refund")
        return r["messages"] + [{"role": "user", "content": "네"}]


class TestEngine(_Count):
    def test_failure_after_refund_keeps_the_refund_in_history(self):
        msgs = self.quoted()
        self.script(_fc(CON), TimeoutError("모델 시간 초과"))
        r = _engine.run_turn(msgs, scenario="refund")
        self.assertEqual(self.n["refund"], 1)
        self.assertIn("환불 접수를 마쳤습니다", r["reply"])
        self.assertFalse(r["transferred"])
        self.assertTrue(any(m.get("role") == "tool" and m.get("name") == "confirm_refund"
                            for m in r["messages"]))
        self.assertTrue(any(x.get("turn") == "engine_error_after_write" for x in r["log"]))
        self.assertEqual(self.tickets(), [])
        # 다음 턴 손님이 또 「네」 하고 모델이 확정을 또 불러도 접수는 1건 그대로
        self.script(_fc(CON), _say("이미 접수되었습니다."))
        r2 = _engine.run_turn(r["messages"] + [{"role": "user", "content": "네"}], scenario="refund")
        self.assertEqual(self.n["refund"], 1)
        self.assertEqual([a["decision"] for a in r2["audit"]], ["block"])

    def test_failure_before_any_write_still_raises(self):
        """접수 전 실패는 예전처럼 올린다(호출부가 다시 청하고, 다음 「네」에 1건)."""
        msgs = self.quoted()
        self.script(TimeoutError("모델 시간 초과"))
        with self.assertRaises(TimeoutError):
            _engine.run_turn(msgs, scenario="refund")
        self.assertEqual(self.n["refund"], 0)
        self.script(_fc(CON), _say("환불 접수했습니다."))
        r = _engine.run_turn(msgs, scenario="refund")
        self.assertEqual(self.n["refund"], 1)
        self.assertEqual(r["reply"], "환불 접수했습니다.")

    def test_unconfirmed_write_result_is_not_told_as_done(self):
        """접수 결과가 accepted 가 아니면(시험 모드 dry_run 등) 마쳤다고 말하지 않고 넘긴다."""
        msgs = self.quoted()
        self.refund_out = {"status": "dry_run", "accepted": False}
        self.script(_fc(CON), RuntimeError("model down"))
        r = _engine.run_turn(msgs, scenario="refund", session_ref="ref-1")
        self.assertNotIn("마쳤습니다", r["reply"])
        self.assertTrue(r["transferred"])
        self.assertEqual(len(self.tickets()), 1)
        self.assertEqual(self.n["refund"], 1)

    def test_tool_exception_after_refund_keeps_the_refund(self):
        """C36 다시 봄: 접수 뒤 같은 턴의 다른 도구가 예외를 내도 이력을 버리지 않는다."""
        msgs = self.quoted()
        b = _engine.get_backend()

        def boom(i):
            raise RuntimeError("주문 서버 끊김")

        b.lookup_recent_order = boom
        self.script(_fc(CON), _fc(("lookup_recent_order", {"phone": "01012345678"})), _say("환불 접수했습니다."))
        r = _engine.run_turn(msgs, scenario="refund")
        self.assertEqual(self.n["refund"], 1)
        self.assertEqual(r["reply"], "환불 접수했습니다.")
        self.assertTrue(any(m.get("name") == "confirm_refund" for m in r["messages"] if m.get("role") == "tool"))
        self.assertEqual(_engine._mem(r["messages"])["refunded"], {O: 159000})

    def test_tool_exception_before_any_write_still_raises(self):
        b = _engine.get_backend()

        def boom(i):
            raise RuntimeError("주문 서버 끊김")

        b.lookup_recent_order = boom
        self.script(_fc(("lookup_recent_order", {"phone": "01012345678"})))
        with self.assertRaises(RuntimeError):
            _engine.run_turn([{"role": "user", "content": "주문 확인해 주세요"}], scenario="refund")

    def test_redelivery_then_failure(self):
        self.script(_fc(("lookup_recent_order", {"phone": "01012345678"})), _say("주문을 찾았습니다."))
        r0 = _engine.run_turn([{"role": "user", "content": "배달이 안 왔어요"}], scenario="refund")
        msgs = r0["messages"] + [{"role": "user", "content": "네 다시 보내 주세요"}]
        self.script(_fc(RED), TimeoutError("x"))
        r = _engine.run_turn(msgs, scenario="refund")
        self.assertEqual(self.n["redelivery"], 1)
        self.assertIn("재배달 접수를 마쳤습니다", r["reply"])


class TestVoicePaths(_Count):
    def _speak(self, cid, text):
        return voice.handle_event({"type": "speech", "call_id": cid, "from": "01000000000",
                                   "scenario": "refund", "text": text, "recording_url": None})

    def test_event_path_one_refund_and_told(self):
        cid = "c36-ev"
        voice.handle_event({"type": "answered", "call_id": cid, "from": "01000000000", "to": "",
                            "scenario": "refund"})
        self.script(_fc(POL), _fc(QUO), _say("환불 금액은 159,000원입니다. 진행할까요?"),
                   _fc(CON), TimeoutError("모델 시간 초과"),
                   _fc(CON), _say("환불 접수했습니다."))
        self._speak(cid, "어제 산 거 환불해 주세요")
        r2 = self._speak(cid, "네")
        self.assertIn("환불 접수를 마쳤습니다", r2["actions"][0]["text"])
        self._speak(cid, "네")
        self.assertEqual(self.n["refund"], 1)

    def test_voiceml_path_one_refund_and_told(self):
        texts = iter(["어제 산 거 환불해 주세요", "네", "네"])
        old = voice._transcribe_url
        voice._transcribe_url = lambda u: next(texts)
        try:
            self.script(_fc(POL), _fc(QUO), _say("환불 금액은 159,000원입니다. 진행할까요?"),
                       _fc(CON), TimeoutError("모델 시간 초과"),
                       _fc(CON), _say("환불 접수했습니다."))
            voice.handle_twilio({"CallId": "c36-v", "From": "01012345678"})
            outs = []
            for i in range(3):
                outs.append(voice.handle_twilio({"CallId": "c36-v", "From": "01012345678", "To": "0212345678",
                                                 "RecordingUrl": "https://cdn.clawops.io/%d.wav" % i,
                                                 "RecordingDuration": "3"}))
        finally:
            voice._transcribe_url = old
        self.assertIn("환불 접수를 마쳤습니다", outs[1])
        self.assertEqual(self.n["refund"], 1)


if __name__ == "__main__":
    unittest.main()
