# -*- coding: utf-8 -*-
"""C11 상담사가 안 받은 뒤 같은 연결만 되풀이되지 않는가(VoiceML 경로).

실행: python -m pytest tests/test_agent_no_answer.py -q
실제 엔진(run_turn)에 정해 둔 가짜 모델을 붙인다(네트워크·유료 호출 없음).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import _call_metrics  # noqa: E402
import ops_stats      # noqa: E402
import voice          # noqa: E402

TEXTS = {
    "https://cdn.clawops.io/agent1.wav": "상담사 바꿔 주세요",
    "https://cdn.clawops.io/plain.wav": "배송은 언제 오나요",
    "https://cdn.clawops.io/agent2.wav": "그래도 상담사 연결해 주세요",
}


class _VML(Base):
    def setUp(self):
        super().setUp()
        self._tu = voice._transcribe_url
        voice._transcribe_url = lambda u: TEXTS.get(u, "")
        self._agent = os.environ.get("CALLBOT_AGENT_PHONE")
        os.environ["CALLBOT_AGENT_PHONE"] = "0299998888"

    def tearDown(self):
        voice._transcribe_url = self._tu
        if self._agent is None:
            os.environ.pop("CALLBOT_AGENT_PHONE", None)
        else:
            os.environ["CALLBOT_AGENT_PHONE"] = self._agent
        super().tearDown()

    def say(self, cid, key):
        return voice.handle_twilio({"CallId": cid, "From": "01012345678", "To": "0212345678",
                                    "RecordingUrl": "https://cdn.clawops.io/%s.wav" % key,
                                    "RecordingDuration": "3"})

    def dial_result(self, cid, status):
        return voice.handle_twilio({"CallId": cid, "From": "01012345678", "DialCallStatus": status})

    def begin(self, cid):
        voice.handle_twilio({"CallId": cid, "From": "01012345678"})


class TestNoAnswer(_VML):
    def test_bot_answers_after_no_answer_then_one_more_try_then_ends(self):
        self.begin("n1")
        self.assertIn("<Dial", self.say("n1", "agent1"))
        x = self.dial_result("n1", "no-answer")
        self.assertIn("용건을 말씀해 주시면", x)
        self.assertIn("<Record", x)
        x = self.say("n1", "plain")                      # 일반 용건 — 또 걸지 않는다
        self.assertNotIn("<Dial", x)
        self.assertIn("도와드리겠습니다", x)
        self.assertIn("<Dial", self.say("n1", "agent2"))  # 다시 찾으면 한 번 더 잇는다
        x = self.dial_result("n1", "busy")
        self.assertIn("연결하지 못했습니다", x)            # 사실대로 안내하고 마친다
        self.assertIn("<Hangup/>", x)
        self.assertNotIn("<Record", x)
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 2)
        voice.handle_twilio({"CallId": "n1", "CallStatus": "completed"})
        s = _call_metrics.summary()
        self.assertEqual(s["calls"]["transferred"], 0)  # 연결 실패를 넘김 성공으로 세지 않는다
        self.assertEqual(s["calls"]["bot_completed"], 0)  # C56: 두 번 실패해 끊은 통화는 봇 완결이 아니다
        self.assertEqual(s["calls"]["failed"], 1)

    def test_second_failure_redelivered_counts_once_and_one_failure_then_answered_is_transfer(self):
        self.begin("n4")
        self.say("n4", "agent1")
        self.dial_result("n4", "no-answer")
        self.say("n4", "agent2")
        self.dial_result("n4", "busy")
        x = self.dial_result("n4", "busy")                 # 같은 알림 재배달
        self.assertIn("<Hangup/>", x)
        voice.handle_twilio({"CallId": "n4", "CallStatus": "completed"})
        # 한 번 실패한 뒤 상담사가 받은 통화는 전환 1
        self.begin("n5")
        self.say("n5", "agent1")
        self.dial_result("n5", "no-answer")
        self.say("n5", "agent2")                           # 두 번째 연결을 시도
        self.dial_result("n5", "completed")                # 이번에는 받아서 상담 종료
        voice.handle_twilio({"CallId": "n5", "CallStatus": "completed"})
        s = _call_metrics.summary()["calls"]
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["bot_completed"], 0)
        self.assertEqual(s["transferred"], 1)

    def test_redelivered_dial_callback_counts_once(self):
        self.begin("n2")
        self.say("n2", "agent1")
        self.dial_result("n2", "failed")
        x = self.dial_result("n2", "failed")              # 같은 콜백이 또 와도
        self.assertIn("<Record", x)                        # 두 번 실패로 세어 끊지 않는다
        self.assertEqual(voice._Session.get("n2")["agent_failed"], 1)

    def test_counters_restart_after_failed_dial(self):
        self.begin("n3")
        self.say("n3", "agent1")
        self.dial_result("n3", "no-answer")
        x = self.say("n3", "silence")                      # 못 알아들음 한 번은 되묻기
        self.assertNotIn("<Dial", x)
        self.assertIn("<Record", x)

    def test_engine_hop_limit_reply_still_transfers(self):
        """연결 실패 뒤라도 엔진이 「상담사 연결할게요」로 끝낸 턴은 그 말대로 잇는다."""
        self.begin("n5")
        self.say("n5", "agent1")
        self.dial_result("n5", "no-answer")
        rt = voice.run_turn
        voice.run_turn = lambda messages, **kw: {
            "reply": "처리가 길어집니다. 상담사 연결할게요.", "messages": list(messages),
            "log": [{"turn": "tool", "tool": "lookup_recent_order"}], "transferred": True}
        try:
            self.assertIn("<Dial", self.say("n5", "plain"))
        finally:
            voice.run_turn = rt

    def test_failed_dial_closes_only_this_calls_waiting_ticket(self):
        """C11 남은 것: 연결 실패한 통화의 티켓은 30분 기다리지 않고 바로 이탈. 다른 통화 티켓은 그대로."""
        import _engine
        q = _engine._ESC_QUEUE
        self.begin("w1")
        self.say("w1", "agent1")                          # 다른 손님 — 아직 연결 중
        self.begin("n6")
        self.say("n6", "agent1")
        mine = voice._session_ref("n6")
        other = voice._session_ref("w1")
        self.assertEqual([t["state"] for t in q.list() if t["session_id"] == mine], ["queued"])
        self.dial_result("n6", "no-answer")
        self.assertEqual([t["state"] for t in q.list() if t["session_id"] == mine], ["abandoned"])
        self.assertEqual([t["state"] for t in q.list() if t["session_id"] == other], ["queued"])
        notes = [a["note"] for a in q.audit_log() if a["to"] == "abandoned"]
        self.assertEqual(notes, ["상담사 연결 실패:no-answer"])
        self.dial_result("n6", "no-answer")               # 같은 콜백 재배달은 다시 적지 않는다
        self.assertEqual(len([a for a in q.audit_log() if a["to"] == "abandoned"]), 1)
        self.say("n6", "agent2")                          # 다시 찾으면 새 티켓은 대기로
        self.assertEqual(sorted(t["state"] for t in q.list() if t["session_id"] == mine),
                         ["abandoned", "queued"])
        self.assertEqual(q.stats()["queued"], 2)          # w1 과 n6 의 새 티켓

    def test_close_session_ignores_shared_or_empty_refs(self):
        import _escalation
        q = _escalation.EscalationQueue()
        for ref in ("call-unknown", "sim-refund", "call-unknown"):
            q.enqueue(ref, "request")
        for ref in ("", None, "call-unknown", "sim-refund", "call-없는값"):
            self.assertEqual(q.close_session(ref, "x"), 0)
        self.assertEqual(q.stats()["queued"], 3)
        t = q.enqueue("call-abc", "request")
        q.transition(t["id"], "assigned")
        self.assertEqual(q.close_session("call-abc", "상담사 연결 실패:busy"), 1)
        self.assertEqual(q.close_session("call-abc", "again"), 0)   # 이미 닫힌 것은 그대로
        self.assertEqual(q.stats()["abandoned"], 1)

    def test_queue_failure_does_not_break_the_call(self):
        import _engine
        orig = _engine._ESC_QUEUE.close_session

        def boom(*a, **k):
            raise RuntimeError("장부 고장")
        _engine._ESC_QUEUE.close_session = boom
        try:
            self.begin("n7")
            self.say("n7", "agent1")
            x = self.dial_result("n7", "busy")
        finally:
            _engine._ESC_QUEUE.close_session = orig
        self.assertIn("용건을 말씀해 주시면", x)
        self.assertIn("<Record", x)

    def test_answered_agent_is_counted_as_transfer(self):
        self.begin("n4")
        self.say("n4", "agent1")
        x = self.dial_result("n4", "completed")
        self.assertIn("상담이 종료", x)
        voice.handle_twilio({"CallId": "n4", "CallStatus": "completed"})
        self.assertEqual(_call_metrics.summary()["calls"]["transferred"], 1)


if __name__ == "__main__":
    unittest.main()
