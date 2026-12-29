# -*- coding: utf-8 -*-
"""C39 도구 반복 한도로 상담사를 연결할 때 티켓을 빠뜨리지 않기.

재현(고치기 전): 모델이 조회 도구만 되풀이하면 「처리가 길어집니다. 상담사 연결할게요.」 하고
전화는 돌리지만 새 티켓 0건(모델이 연결 도구를 부른 때는 1건).

실행: python -m pytest tests/test_hop_limit_ticket.py -q
가짜 모델만 쓴다(네트워크·유료 호출 없음).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import _engine    # noqa: E402
import ops_stats  # noqa: E402
import voice      # noqa: E402

LOOK = {"candidates": [{"content": {"parts": [{"functionCall": {"name": "lookup_recent_order",
                                                                 "args": {"phone": "01012345678"}}}]}}]}
ESC = {"candidates": [{"content": {"parts": [{"functionCall": {"name": "escalate_to_agent",
                                                                "args": {"reason": "request", "summary": "s"}}}]}}]}
SAY = {"candidates": [{"content": {"parts": [{"text": "주문을 찾았습니다."}]}}]}


class Seq(object):
    def __init__(self, items, loop_last=False):
        self.items, self.loop_last, self.calls = list(items), loop_last, 0

    def __call__(self, model, payload):
        self.calls += 1
        if len(self.items) == 1 and self.loop_last:
            return self.items[0]
        return self.items.pop(0)


def _tickets():
    return ops_stats.get_escalations()["tickets"]


class TestHopLimit(Base):
    def setUp(self):
        super().setUp()
        self._agent = os.environ.pop("CALLBOT_AGENT_PHONE", None)

    def tearDown(self):
        if self._agent is not None:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()

    def test_looping_tools_make_one_ticket(self):
        _engine._call = m = Seq([LOOK], loop_last=True)
        r = _engine.run_turn([{"role": "user", "content": "주문 확인해 주세요"}], scenario="refund",
                             session_ref="ref-c39")
        self.assertEqual(m.calls, 5)
        self.assertTrue(r["transferred"])
        self.assertEqual(r["reply"], "처리가 길어집니다. 상담사 연결할게요.")
        tks = _tickets()
        self.assertEqual(len(tks), 1)
        self.assertEqual(tks[0]["reason"], "max_hops")
        self.assertTrue(any(x.get("turn") == "escalation" and x.get("recorded") for x in r["log"]))
        self.assertFalse(any(x.get("turn") == "bot" for x in r["log"]))

    def test_no_second_ticket_when_model_already_escalated_this_turn(self):
        _engine._call = Seq([ESC, LOOK], loop_last=True)
        r = _engine.run_turn([{"role": "user", "content": "상담사 바꿔 주세요"}], scenario="refund")
        self.assertTrue(r["transferred"])
        self.assertEqual(len(_tickets()), 1)

    def test_normal_answer_makes_no_ticket(self):
        _engine._call = Seq([LOOK, SAY])
        r = _engine.run_turn([{"role": "user", "content": "주문 확인해 주세요"}], scenario="refund")
        self.assertFalse(r["transferred"])
        self.assertEqual(_tickets(), [])

    def test_queue_failure_is_logged_not_raised(self):
        _engine._call = Seq([LOOK], loop_last=True)
        old = _engine._ESC_QUEUE
        _engine._ESC_QUEUE = None
        try:
            r = _engine.run_turn([{"role": "user", "content": "주문 확인해 주세요"}], scenario="refund")
        finally:
            _engine._ESC_QUEUE = old
        self.assertTrue(r["transferred"])
        self.assertTrue(any(x.get("turn") == "escalation" and x.get("recorded") is False for x in r["log"]))

    def test_event_path_transfers_with_one_ticket(self):
        _engine._call = Seq([LOOK], loop_last=True)
        voice.handle_event({"type": "answered", "call_id": "c39", "from": "01012345678", "scenario": "refund"})
        r = voice.handle_event({"type": "speech", "call_id": "c39", "from": "01012345678",
                                "scenario": "refund", "text": "주문 확인해 주세요"})
        self.assertEqual(len(_tickets()), 1)
        # 이미 넘긴 통화에 말이 또 와도 티켓을 다시 만들지 않는다(기존 규칙)
        voice.handle_event({"type": "speech", "call_id": "c39", "from": "01012345678",
                            "scenario": "refund", "text": "여보세요"})
        self.assertEqual(len(_tickets()), 1)
        self.assertTrue(voice._Session.get("c39").get("transferred"))


from test_write_then_model_fail import _Count, _fc, CON  # noqa: E402

LOOK_FC = ("lookup_recent_order", {"phone": "01012345678"})


class TestHopLimitAfterWrite(_Count):
    """C39 다시 봄: 같은 턴에 환불을 접수한 뒤 반복 한도에 걸린 경우."""

    def test_accepted_refund_is_told_and_marked_on_ticket(self):
        msgs = self.quoted()
        self.script(_fc(CON), *([_fc(LOOK_FC)] * 4))
        r = _engine.run_turn(msgs, scenario="refund", session_ref="ref-c39w")
        self.assertEqual(self.n["refund"], 1)
        self.assertTrue(r["transferred"])
        self.assertIn("환불 접수는 마쳤습니다", r["reply"])
        tks = self.tickets()
        self.assertEqual(len(tks), 1)
        self.assertEqual(tks[0]["reason"], "max_hops")
        esc = [x for x in r["log"] if x.get("turn") == "escalation"]
        self.assertIn("다시 접수하지 마세요", esc[0]["reason"])
        # 다음 턴 「네」에 모델이 확정을 또 불러도 1건 그대로(C37 가드)
        self.script(_fc(CON), _say_ok())
        _engine.run_turn(r["messages"] + [{"role": "user", "content": "네"}], scenario="refund")
        self.assertEqual(self.n["refund"], 1)

    def test_unconfirmed_refund_is_not_told_as_done(self):
        msgs = self.quoted()
        self.refund_out = {"status": "dry_run", "accepted": False}
        self.script(_fc(CON), *([_fc(LOOK_FC)] * 4))
        r = _engine.run_turn(msgs, scenario="refund", session_ref="ref-c39d")
        self.assertEqual(r["reply"], "처리가 길어집니다. 상담사 연결할게요.")
        esc = [x for x in r["log"] if x.get("turn") == "escalation"]
        self.assertIn("결과 확인 필요", esc[0]["reason"])
        self.assertEqual(len(self.tickets()), 1)


def _say_ok():
    return {"candidates": [{"content": {"parts": [{"text": "이미 접수되었습니다."}]}}]}


class TestConsoleLabel(unittest.TestCase):
    def test_new_reasons_have_korean_labels(self):
        """콘솔 티켓 표가 새 사유를 영문 코드 그대로 보이지 않게(C36, C39)."""
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public", "admin.html")
        with open(p, encoding="utf-8") as f:
            s = f.read()
        line = s[s.index("var ET_REASON="):s.index("\n", s.index("var ET_REASON="))]
        self.assertIn("max_hops:'처리 지연(도구 반복 한도)'", line)
        self.assertIn("engine_error_after_write:'", line)


if __name__ == "__main__":
    unittest.main()
