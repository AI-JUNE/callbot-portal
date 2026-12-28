# -*- coding: utf-8 -*-
"""C1 처음 온 사람 종단 시험 — 설명 없이 이어지는지 한 번에 돈다.

흐름: 첫 화면(상태·운영 지표) -> 시연 시나리오 모의 통화 -> 상담사 넘김 ->
통화 종료 -> 결과(통화 지표·대기 티켓) 확인.

네트워크 없음: 모델 호출(`_engine._call`)만 정해 둔 응답으로 바꾸고,
나머지(대본 등록부, 가드, 큐, 수집기, 집계)는 실제 코드를 쓴다.
유료 API 와 실제 전화는 쓰지 않는다.

실행: python -m pytest tests/test_first_visit_journey.py -q
"""
import json
import os
import socket
import sys
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import _call_metrics   # noqa: E402
import _engine         # noqa: E402
import _escalation     # noqa: E402
import _ratelimit      # noqa: E402
import ops_stats       # noqa: E402
import sim_call        # noqa: E402
import voice           # noqa: E402


class NetworkTouched(AssertionError):
    pass


def _no_net(*a, **k):
    raise NetworkTouched("network call attempted")


def _text(t):
    return {"candidates": [{"content": {"parts": [{"text": t}]}}],
            "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2}}


def _call_fn(name, args):
    return {"candidates": [{"content": {"parts": [
        {"functionCall": {"name": name, "args": args}}]}}]}


class FakeModel(object):
    """말 내용에 따라 답하는 정해 둔 모델. 호출 횟수를 센다."""

    def __init__(self):
        self.calls = 0

    def __call__(self, model, payload):
        self.calls += 1
        last = payload["contents"][-1]
        parts = last.get("parts") or [{}]
        if last.get("role") == "user" and "상담사" in (parts[0].get("text") or ""):
            return _call_fn("escalate_to_agent",
                            {"reason": "request", "summary": "상담사 연결 요청"})
        return _text("네, 확인했습니다. 도와드리겠습니다.")


class Base(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("CALLBOT_LOG", "CPAAS_LIVE")}
        os.environ["CALLBOT_LOG"] = "off"
        os.environ.pop("CPAAS_LIVE", None)
        self._urlopen, self._conn = urllib.request.urlopen, socket.create_connection
        urllib.request.urlopen = _no_net
        socket.create_connection = _no_net
        self.model = FakeModel()
        self._orig_call = _engine._call
        _engine._call = self.model
        _ratelimit.reset()
        _call_metrics.reset()
        self._old_q, self._old_eq = _escalation.QUEUE, _engine._ESC_QUEUE
        _escalation.QUEUE = _engine._ESC_QUEUE = _escalation.EscalationQueue()
        # 통화 세션도 시험마다 새로(다른 파일이 같은 통화 번호 v1 을 쓰면 지난 녹음 기억이 남는다)
        self._old_sess = voice._Session._mem
        voice._Session._mem = {}

    def tearDown(self):
        voice._Session._mem = self._old_sess
        _engine._call = self._orig_call
        _escalation.QUEUE, _engine._ESC_QUEUE = self._old_q, self._old_eq
        urllib.request.urlopen = self._urlopen
        socket.create_connection = self._conn
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _call_metrics.reset()


class TestFirstVisitJourney(Base):
    def test_first_screen_summary_is_labelled_and_complete(self):
        s = ops_stats.get_ops_summary()
        self.assertTrue(s["ok"])
        self.assertEqual(s["data_source"], "demo")         # 데모 수치임을 숨기지 않는다
        self.assertEqual(s["measured"]["calls"]["total"], 0)  # 실측은 0 으로 시작
        self.assertIsNone(s["measured"]["auto_rate"])       # 없는 비율을 만들지 않는다
        # 게이트는 꺼진 채로 보인다
        self.assertFalse(any(v is True for v in
                             [g.get("on") if isinstance(g, dict) else g
                              for g in s["gates"].values()]))

    def test_every_public_demo_scenario_runs_to_the_end(self):
        for sc in sim_call.SCENARIOS:
            out = sim_call.simulate(sc)
            self.assertTrue(out["ok"], sc)
            self.assertEqual(out["billing"], sim_call.BILLING)
            self.assertGreaterEqual(len(out["turns"]), 1, sc)
            for t in out["turns"]:
                self.assertTrue(t["user"], sc)
                self.assertTrue(t["bot"], sc)   # 빈 답이 한 턴도 없다

    def test_handoff_demo_ends_early_with_transfer(self):
        out = sim_call.simulate("handoff")
        self.assertTrue(out["transferred"])
        self.assertEqual(len(out["turns"]), 1)   # 넘김 뒤에는 더 말을 걸지 않는다

    def test_unknown_scenario_is_rejected_not_replaced(self):
        with self.assertRaises(ValueError):
            sim_call.simulate("없는시나리오")
        self.assertEqual(self.model.calls, 0)     # 엉뚱한 대본에 모델을 쓰지 않는다

    def test_call_to_result_journey(self):
        """전화 연결 -> 말 두 번 -> 상담사 요청 -> 종료 -> 통계와 티켓에 남는다."""
        cid = "journey-1"
        r = voice.handle_event({"type": "answered", "call_id": cid, "from": "01012345678",
                                "scenario": "refund"})
        say = r["actions"][0]
        self.assertEqual(say["action"], "say")
        self.assertTrue(say["text"])               # 첫 인사가 비지 않는다
        self.assertEqual(r["actions"][1]["action"], "record")

        r = voice.handle_event({"type": "speech", "call_id": cid, "from": "01012345678",
                                "scenario": "refund", "text": "배송이 어떻게 됐나요"})
        self.assertEqual(r["actions"][0]["action"], "say")
        self.assertTrue(r["actions"][0]["text"])

        r = voice.handle_event({"type": "speech", "call_id": cid, "from": "01012345678",
                                "scenario": "refund", "text": "상담사 바꿔 주세요"})
        self.assertEqual(r["actions"][1]["action"], "dial")   # 넘김이 끊기지 않는다

        done = voice.handle_event({"type": "completed", "call_id": cid})
        self.assertTrue(done["ok"])

        m = ops_stats.get_ops_summary()["measured"]
        self.assertEqual(m["calls"]["total"], 1)
        self.assertEqual(m["calls"]["transferred"], 1)
        self.assertEqual(m["calls"]["in_progress"], 0)

        tickets = ops_stats.get_escalations()
        self.assertEqual(tickets["ok"], True)
        self.assertEqual(len(tickets["tickets"]), 1)
        self.assertNotIn("01012345678", json.dumps(tickets, ensure_ascii=False))

    def test_silence_asks_again_instead_of_hanging_up(self):
        voice.handle_event({"type": "answered", "call_id": "j2", "from": "01000000000",
                            "scenario": "refund"})
        r = voice.handle_event({"type": "speech", "call_id": "j2", "from": "01000000000",
                                "scenario": "refund", "text": ""})
        self.assertEqual(r["actions"][1]["action"], "record")
        self.assertEqual(self.model.calls, 0)

    def test_no_live_gate_is_opened_by_the_journey(self):
        sim_call.simulate("refund")
        self.assertNotEqual(os.environ.get("CPAAS_LIVE"), "1")


if __name__ == "__main__":
    unittest.main()
