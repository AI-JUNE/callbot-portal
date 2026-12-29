# -*- coding: utf-8 -*-
"""C49 콘솔 테스트 통화가 길어지면 「같은 말을 다시 보내 주세요」만 되풀이되던 것.

/api/chat 은 이력 100개, 말 하나 8000자를 넘으면 400 으로 거절한다. 콘솔은 매번 전체 이력을
다시 보내므로(도구를 쓰는 턴은 이력이 4개씩 는다) 대화가 길어지면 그 뒤로는 모든 말이 400 이었고,
안내는 「다시 보내 주세요」라 다시 보내도 같은 실패만 났다.

실행: python -m pytest tests/test_console_chat_limit.py -q
admin.html 의 api, send, voiceTurn 을 노드로 가짜 응답과 함께 돌린다(tests/console_chat_limit_harness.js).
서버 쪽 한도는 api/chat.py 처리기를 소켓 없이 불러 확인한다. 모델은 부르지 않는다.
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

import chat                                   # noqa: E402
from test_chat_assist import call, SAME_ORIGIN, Base   # noqa: E402

LONG = "대화가 길어 이 테스트 통화는 더 이어 갈 수 없습니다. 샘플 시나리오 단추를 눌러 새 대화로 시작해 주세요."
BIG = "한 번에 보낸 말이 8000자를 넘습니다. 말을 줄여 다시 보내 주세요."
RETRY = "같은 말을 다시 보내 주세요."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 콘솔 흐름 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_chat_limit_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_screen_limits_match_server(runs):
    """화면 한도가 서버(api/chat.py)와 어긋나면 안내가 너무 일찍 나오거나 다시 400 이 된다."""
    c = runs["consts"]
    assert c["CHAT_MAX_LEN"] == chat.MAX_CONTENT
    with open(os.path.join(ROOT, "api", "chat.py"), encoding="utf-8") as f:
        m = re.search(r'as_list\(body, "messages".*?max_items=(\d+)', f.read())
    assert m and int(m.group(1)) == c["CHAT_MAX_MSGS"]
    assert c["CHAT_LONG"] == LONG and c["CHAT_BIG"] == BIG


def test_long_history_is_not_sent_and_says_start_new(runs):
    o = runs["long"]
    assert o == {"calls": 0, "last": "[오류] " + LONG, "n": 100, "input": "환불이요", "busy": False}
    assert RETRY not in o["last"]
    r = runs["long_reset"]
    assert r == {"calls": 1, "last": "답", "n": 2}     # 시나리오 단추 뒤에는 이어진다


def test_exactly_server_limit_is_sent(runs):
    assert runs["edge"] == {"calls": 1, "last": "답", "n": 101}


def test_too_long_text_is_not_sent(runs):
    assert runs["big"] == {"calls": 0, "last": "[오류] " + BIG, "n": 0, "inputLen": 8001}
    assert runs["big_edge"] == {"calls": 1, "last": "답"}


def test_server_limit_400_gets_same_message(runs):
    assert runs["srv_long"] == {"last": "[오류] " + LONG, "n": 0, "input": "배송"}
    assert runs["srv_big"]["last"] == "[오류] " + BIG


def test_other_failures_keep_old_retry_message(runs):
    for last in runs["srv_other"]:
        assert last.endswith(RETRY), last
        assert LONG not in last and BIG not in last


def test_voice_ends_call_once_with_reason(runs):
    v = runs["voice"]
    assert v["calls"] == 0 and v["ended"] == 1 and v["listens"] == 0 and not v["busy"]
    assert v["last"] == "[오류] " + LONG + " 통화를 마칩니다."
    assert v["orb"] == "새 대화로 시작하세요"              # 「대화 모델 설정 필요」라고 하지 않음
    i = runs["voice_idle"]
    assert i["last"] == "[오류] " + LONG and i["ended"] == 0 and i["orb"] == "새 대화로 시작하세요"
    assert runs["voice_nc"] == {"orb": "대화 모델 설정 필요", "ended": 1}


def test_review_counts_code_points_like_server(runs):
    """C49 다시 봄: 이모지 8000개는 서버가 받는다(len 8000). 화면이 JS length(16000)로 세면 막아 버린다."""
    assert runs["emoji_edge"] == {"calls": 1, "last": "답"}
    assert runs["emoji_big"] == {"calls": 0, "last": "[오류] " + BIG}
    assert len("😀" * 8000) <= chat.MAX_CONTENT


def test_review_old_item_too_long_says_start_new(runs):
    """지난 이력 항목이 걸린 400 에 「말을 줄여」라고 하면 줄여도 같은 실패만 된다."""
    assert runs["srv_old_item"] == {"last": "[오류] " + LONG, "n": 3}
    assert runs["srv_new_item"]["last"] == "[오류] " + BIG


def test_review_full_history_does_not_start_call(runs):
    f = runs["call_full"]
    assert f == {"call": False, "last": "[오류] " + LONG, "orb": "새 대화로 시작하세요", "n": 100}
    assert runs["call_ok"] == {"call": True, "last": "안녕하세요"}


class TestServerLimitShape(Base):
    """화면이 읽는 400 의 꼴(details[0].field, reason 의 「최대」)을 서버 쪽에서 고정한다."""

    def _post(self, msgs):
        return call(chat, "POST", dict(SAME_ORIGIN), {"messages": msgs})

    def test_101_messages_field_is_messages(self):
        h = self._post([{"role": "user", "content": "x"}] * 101)
        d = h.body()
        self.assertEqual(h.status, 400)
        self.assertEqual(d["details"][0]["field"], "messages")

    def test_long_content_field_and_reason(self):
        h = self._post([{"role": "user", "content": "가" * (chat.MAX_CONTENT + 1)}])
        d = h.body()["details"][0]
        self.assertEqual(h.status, 400)
        self.assertEqual(d["field"], "messages[0].content")
        self.assertIn("최대", d["reason"])
