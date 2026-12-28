# -*- coding: utf-8 -*-
"""C3 못 알아들었을 때 흐름 — 무음이 이어지면 되묻기만 하지 않고 상담사로 넘긴다.

실행: python -m pytest tests/test_misheard_flow.py -q
네트워크·유료 호출 없음(모델은 정해 둔 응답).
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


class TestMisheard(Base):
    def test_first_silence_reasks(self):
        _start("m1")
        r = voice.handle_event(_ev("m1", ""))
        self.assertEqual(r["actions"][1]["action"], "record")

    def test_second_silence_in_a_row_transfers_with_ticket(self):
        _start("m2")
        voice.handle_event(_ev("m2", ""))
        r = voice.handle_event(_ev("m2", ""))
        self.assertEqual(r["actions"][1]["action"], "dial")
        voice.handle_event({"type": "completed", "call_id": "m2"})
        self.assertEqual(ops_stats.get_ops_summary()["measured"]["calls"]["transferred"], 1)
        tk = ops_stats.get_escalations()["tickets"]
        self.assertEqual(len(tk), 1)
        self.assertEqual(tk[0]["reason"], "repeated_fallback")
        self.assertEqual(self.model.calls, 0)   # 모델은 한 번도 부르지 않는다

    def test_understood_speech_resets_the_count(self):
        _start("m3")
        voice.handle_event(_ev("m3", ""))
        voice.handle_event(_ev("m3", "배송이 어떻게 됐나요"))
        r = voice.handle_event(_ev("m3", ""))        # 다시 첫 번째 무음
        self.assertEqual(r["actions"][1]["action"], "record")
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 0)

    def test_silence_without_prior_answered_still_counts(self):
        voice.handle_event(_ev("m4", ""))            # 연결 알림이 유실된 통화
        r = voice.handle_event(_ev("m4", ""))
        self.assertEqual(r["actions"][1]["action"], "dial")

    def test_counts_are_per_call(self):
        _start("m5a")
        _start("m5b")
        voice.handle_event(_ev("m5a", ""))
        r = voice.handle_event(_ev("m5b", ""))
        self.assertEqual(r["actions"][1]["action"], "record")

    def test_explicit_agent_request_still_transfers(self):
        _start("m6")
        r = voice.handle_event(_ev("m6", "상담사 바꿔 주세요"))
        self.assertEqual(r["actions"][1]["action"], "dial")

    def test_speech_after_completed_does_not_crash(self):
        _start("m7")
        voice.handle_event({"type": "completed", "call_id": "m7"})
        r = voice.handle_event(_ev("m7", ""))        # 끊긴 뒤 늦게 온 이벤트
        self.assertIn("actions", r)


if __name__ == "__main__":
    unittest.main()
