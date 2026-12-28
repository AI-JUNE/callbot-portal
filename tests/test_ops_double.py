# -*- coding: utf-8 -*-
"""C5 상용 운영 점검 — 같은 이벤트가 두 번 와도 통화·티켓·기록이 두 번 처리되지 않는다.

실행: python -m pytest tests/test_ops_double.py -q
네트워크·유료 호출 없음(모델은 정해 둔 응답).
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import ops_stats   # noqa: E402
import voice       # noqa: E402

PHONE = "01012345678"


def _ev(kind, cid, text=None):
    e = {"type": kind, "call_id": cid, "from": PHONE, "scenario": "refund"}
    if text is not None:
        e["text"] = text
    return e


class TestDouble(Base):
    def test_completed_twice_counts_one_call(self):
        voice.handle_event(_ev("answered", "d1"))
        voice.handle_event(_ev("speech", "d1", "안녕하세요"))
        voice.handle_event(_ev("completed", "d1"))
        voice.handle_event(_ev("completed", "d1"))
        calls = ops_stats.get_ops_summary()["measured"]["calls"]
        self.assertEqual(calls["total"], 1)

    def test_answered_twice_keeps_history_and_one_call(self):
        voice.handle_event(_ev("answered", "d2"))
        voice.handle_event(_ev("speech", "d2", "안녕하세요"))
        voice.handle_event(_ev("answered", "d2"))
        voice.handle_event(_ev("completed", "d2"))
        calls = ops_stats.get_ops_summary()["measured"]["calls"]
        self.assertEqual(calls["total"], 1)

    def test_transfer_request_twice_makes_one_ticket(self):
        voice.handle_event(_ev("answered", "d3"))
        voice.handle_event(_ev("speech", "d3", "상담사 연결해 주세요"))
        voice.handle_event(_ev("speech", "d3", "상담사 연결해 주세요"))
        voice.handle_event(_ev("completed", "d3"))
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)

    def test_silence_after_transfer_makes_no_second_ticket(self):
        voice.handle_event(_ev("answered", "d4"))
        voice.handle_event(_ev("speech", "d4", ""))
        voice.handle_event(_ev("speech", "d4", ""))
        voice.handle_event(_ev("speech", "d4", ""))
        voice.handle_event(_ev("completed", "d4"))
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)

    def test_voiceml_silence_after_transfer_makes_no_second_ticket(self):
        for i in range(3):
            voice.handle_twilio({"CallId": "d6", "From": PHONE, "To": "0212345678",
                                 "RecordingUrl": "https://x.example/r%d" % i,
                                 "RecordingDuration": "0"})
        self.assertEqual(len(ops_stats.get_escalations()["tickets"]), 1)

    def test_call_log_has_no_raw_phone_or_card(self):
        buf = io.StringIO()
        os.environ["CALLBOT_LOG"] = "on"
        try:
            with redirect_stdout(buf):
                voice.handle_event(_ev("answered", "d5"))
                voice.handle_event(_ev("speech", "d5", "카드번호 1234-5678-9012-3456 이에요"))
                voice.handle_event(_ev("completed", "d5"))
        finally:
            os.environ["CALLBOT_LOG"] = "off"
        out = buf.getvalue()
        self.assertNotIn(PHONE, out)
        self.assertNotIn("1234-5678-9012-3456", out)
        for line in json.dumps(list(voice.RECENT), ensure_ascii=False).split("\n"):
            self.assertNotIn(PHONE, line)
            self.assertNotIn("1234-5678-9012-3456", line)


if __name__ == "__main__":
    unittest.main()
