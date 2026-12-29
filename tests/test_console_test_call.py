# -*- coding: utf-8 -*-
"""C13 콘솔 테스트 통화 — 응답 실패, 두 번 보내기, 시나리오 바꾸기, 한글 조합 중 Enter.

실행: python -m pytest tests/test_console_test_call.py -q
admin.html 의 api, send, voiceTurn 을 노드로 가짜 응답과 함께 돌린다(tests/console_chat_harness.js).
모델은 부르지 않는다.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
RETRY = "같은 말을 다시 보내 주세요."


def _read():
    with open(ADMIN, encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 테스트 통화 흐름 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_chat_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_normal_reply_keeps_history(runs):
    o = runs["ok"]
    assert o["n"] == 2 and o["last"] == "답" and o["input"] == "" and o["req"] == 1 and not o["busy"]


def test_failure_keeps_history_and_text_then_retry_sends_once(runs):
    f = runs["fail"]
    assert f["n"] == 0                      # 손님 말만 남지 않는다
    assert f["last"] == "[오류] 일시적인 오류입니다. " + RETRY
    assert f["input"] == "환불하고 싶어요"   # 쓴 말을 입력칸에 되돌림
    assert not f["busy"]
    assert runs["retry"]["req"] == ["환불하고 싶어요"]   # 다시 보내도 한 번만
    assert runs["retry"]["n"] == 2


@pytest.mark.parametrize("case,text", [
    ("not_json", "응답을 받지 못했습니다(상태 502)."),
    ("network", "서버에 연결하지 못했습니다."),
    ("ok_with_error", "요청 형식이 올바르지 않습니다."),
])
def test_failure_kinds_say_what_happened_and_next_step(runs, case, text):
    assert runs[case]["last"] == "[오류] " + text + " " + RETRY
    assert runs[case]["n"] == 0


def test_missing_usage_does_not_break_reply(runs):
    assert runs["no_usage"] == {"last": "답", "n": 2, "tot": 0}


def test_empty_reply_is_a_failure_not_a_blank_bubble(runs):
    # C13 다시 봄: 공백·칸 없음·문자열 아닌 답은 빈 말풍선 대신 실패 안내, 이력 그대로, 쓴 말 되돌림
    for o in runs["empty_reply"]:
        assert o == {"last": "[오류] 봇 답이 비어 있습니다. " + RETRY, "n": 0, "input": "배송"}


def test_second_send_while_waiting_is_held(runs):
    d = runs["double"]
    assert d["calls"] == 1 and d["input"] == "둘째 말" and d["n"] == 2 and not d["busy"]


def test_reply_after_scenario_change_is_dropped(runs):
    s = runs["stale"]
    assert s["n"] == 0 and s["said"] == 1 and not s["busy"]


def test_voice_first_failure_keeps_listening_second_ends(runs):
    v1, v2 = runs["voice1"], runs["voice2"]
    assert v1["last"].endswith("다시 한번 말씀해 주세요.") and v1["listens"] == 1 and v1["ended"] == 0
    assert "통화를 마칩니다" in v2["last"] and v2["ended"] == 1 and v2["listens"] == 1
    assert runs["voice_reset"]["ended"] == 0   # 사이에 성공하면 처음부터 센다


SLOW = "봇 답이 90초 안에 오지 않아 기다리기를 멈췄습니다. 대화 이력은 그대로이니 같은 말을 다시 보내 주세요."


def test_no_reply_stops_waiting_keeps_history_and_retry_sends_once(runs):
    # C29: 답하지 않는 서버를 끝없이 기다려 다음 말을 보낼 수 없던 것
    s = runs["slow"]
    assert s["busyWhile"] is True                  # 기다리는 동안은 두 번 보내기 막기 그대로
    assert s["last"] == "[오류] " + SLOW + " " + RETRY
    assert s["n"] == 0 and s["input"] == "환불하고 싶어요" and not s["busy"]
    assert runs["slow_retry"] == {"req": ["환불하고 싶어요"], "n": 2}
    b = runs["slow_body"]
    assert b["last"] == "[오류] " + SLOW + " " + RETRY and b["n"] == 0 and not b["busy"]


def test_voice_no_reply_keeps_listening(runs):
    v = runs["slow_voice"]
    assert SLOW in v["last"] and v["listens"] == 1 and v["ended"] == 0 and not v["busy"]


NC = "대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다. 운영 관리자에게 대화 모델 설정을 요청해 주세요."


def test_model_not_configured_says_so_without_retry(runs):
    """C43: 키 없음은 다시 보내도 같은 답이라 「같은 말을 다시 보내 주세요」를 붙이지 않는다(이력·쓴 말은 그대로)."""
    o = runs["not_configured"]
    assert o == {"last": "[오류] " + NC, "n": 0, "input": "환불하고 싶어요", "busy": False}


def test_model_not_configured_voice_ends_call_at_once(runs):
    v = runs["not_configured_voice"]
    assert v["last"] == "[오류] " + NC + " 통화를 마칩니다."
    assert v["ended"] == 1 and v["listens"] == 0 and not v["busy"]


def test_other_503_still_says_retry(runs):
    assert runs["s503_other"]["last"] == "[오류] 서비스를 일시적으로 사용할 수 없습니다. " + RETRY


def test_enter_during_hangul_composition_does_not_send():
    s = _read()
    m = re.search(r"\$\('#msg'\)\.addEventListener\('keydown',e=>\{([^}]*)\}", s)
    assert m, "입력칸 Enter 처리를 찾지 못함"
    assert "e.isComposing" in m.group(1) and "229" in m.group(1)


def test_state_declared_before_first_use():
    s = _read()
    decl = s.index("let chatBusy=false,chatGen=0,voiceFails=0;")
    assert decl < s.index("function pickDemo(")   # 처음 불려도 선언 전 사용 오류가 나지 않게
