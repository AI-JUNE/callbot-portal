# -*- coding: utf-8 -*-
"""C50 지식 목록이 2만 자를 넘으면 지식 검색, 답변 생성이 매번 400 이던 것.

/api/assist 는 text, kb 를 2만 자까지만 받는데 콘솔은 지식 목록 전체를 kb 로 보냈다. FAQ 파일을 올려
목록이 커지면(예: 300건 × 100자) 모든 검색이 400 이었고, 화면은 「잠시 뒤 다시 눌러 주세요」만 되풀이했다.

실행: python -m pytest tests/test_console_kb_limit.py -q
admin.html 의 함수를 노드로 가짜 응답과 함께 돌린다(tests/console_kb_limit_harness.js). 모델은 부르지 않는다.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "api"))

import assist                                  # noqa: E402
from test_chat_assist import call, SAME_ORIGIN, Base   # noqa: E402

NOTE = "지식 301건 중 188건만 넣어 답했습니다(질문 낱말이 든 지식을 먼저 넣음, 한 번에 보낼 수 있는 글은 2만 자)."
NONE = "지식이 한 건마다 2만 자를 넘어 넣을 수 있는 지식이 없습니다. 긴 지식을 나누어 등록한 뒤 다시 눌러 주세요."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 콘솔 흐름 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_kb_limit_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_screen_limit_matches_server(runs):
    with open(os.path.join(ROOT, "api", "assist.py"), encoding="utf-8") as f:
        src = f.read()
    for name in ("text", "kb"):
        m = re.search(r'as_str\(b, "%s".*?max_len=(\d+)' % name, src)
        assert m and int(m.group(1)) == runs["max"], name


def test_small_list_sent_whole_without_note(runs):
    s = runs["small"]
    assert s["kb"] == "환불 기간: 7일 안에 신청\n배송 조회: 마이페이지"
    assert "건으로 답했습니다" not in s["html"]


def test_big_list_fits_and_keeps_matching_entry(runs):
    b = runs["big"]
    assert b["kbLen"] <= 20000
    assert b["hasHit"] is True                    # 목록 뒤쪽(251번째)의 맞는 지식이 빠지지 않음
    assert NOTE in b["html"]
    assert b["firstLine"].startswith("일반 안내 0:")   # 보낸 지식은 목록 순서 그대로
    s = runs["sllm"]
    assert s["kbLen"] <= 20000 and NOTE in s["html"]


def test_length_400_says_shorten_not_retry(runs):
    assert "2만 자 아래로 줄여 다시 눌러 주세요." in runs["text400"]
    assert "지식 목록을 줄여 다시 눌러 주세요." in runs["kb400"]
    for k in ("text400", "kb400"):
        assert "잠시 뒤 다시 눌러 주세요" not in runs[k]
    assert runs["other400"].endswith("잠시 뒤 다시 눌러 주세요.</div>")   # 다른 400 은 예전 그대로


def test_pack_edges(runs):
    p = runs["pack"]
    assert p["exact"] == {"kb": "a: " + "b" * 17, "used": 1, "total": 1}     # 딱 20자
    assert p["overOne"] == {"kb": "배송: 나", "used": 1, "total": 2}          # 혼자 넘는 건만 뺌
    assert p["empty"] == {"kb": "", "used": 0, "total": 0}
    assert p["notList"] == {"kb": "", "used": 0, "total": 0}
    assert p["weird"]["used"] == 3
    assert p["zero"] == {"kb": "", "used": 0, "total": 1}


def test_review_note_does_not_claim_all_are_close(runs):
    """C50 다시 봄: 188건 대부분은 질문 낱말이 없는 지식이라 「질문과 가까운 188건」은 사실이 아니었다."""
    assert "질문과 가까운" not in runs["big"]["html"]
    assert NOTE in runs["big"]["html"]


def test_review_no_fitting_entry_is_not_sent(runs):
    """지식마다 2만 자를 넘으면 지식 없이 답하게 보내지 않고, 다시 누르라고도 하지 않는다."""
    for k in ("none_kms", "none_sllm"):
        o = runs[k]
        assert o["calls"] == 0, k
        assert NONE in o["html"] and "잠시 뒤 다시 눌러 주세요" not in o["html"], k


class TestAssistLimitShape(Base):
    """화면이 읽는 400 의 꼴(details[0].field 가 text 나 kb, reason 에 「최대」)을 서버 쪽에서 고정한다."""

    def _post(self, body):
        return call(assist, "POST", dict(SAME_ORIGIN), body)

    def test_kb_over_limit(self):
        h = self._post({"task": "kms", "text": "환불", "kb": "가" * 20001})
        d = h.body()["details"][0]
        self.assertEqual(h.status, 400)
        self.assertEqual(d["field"], "kb")
        self.assertIn("최대", d["reason"])

    def test_text_over_limit(self):
        h = self._post({"task": "summary", "text": "가" * 20001})
        d = h.body()["details"][0]
        self.assertEqual(h.status, 400)
        self.assertEqual(d["field"], "text")
        self.assertIn("최대", d["reason"])

    def test_kb_at_limit_is_not_length_error(self):
        h = self._post({"task": "kms", "text": "환불", "kb": "가" * 20000})
        self.assertNotEqual(h.status, 400)       # 키가 없어 모델 없음 등으로 끝나도 길이 오류는 아님
