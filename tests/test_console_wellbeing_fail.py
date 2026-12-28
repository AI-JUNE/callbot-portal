# -*- coding: utf-8 -*-
"""C20 콘솔 안부 확인 화면의 실패 안내가 태그 글자 없이 읽히기.

실행: python -m pytest tests/test_console_wellbeing_fail.py -q
admin.html 의 wbRun, wbSpec, wbRecent, wbFail 을 노드로 가짜 응답과 함께 돌린다
(tests/console_wellbeing_fail_harness.js). 발신과 웹훅은 없다.

고치기 전에는 wbFail 이 넘겨받은 HTML(입력 오류 목록, 세션 만료 줄바꿈, [승인 필요] 표)까지
이스케이프해 화면에 「&lt;ul style=…&gt;」 같은 태그 글자가 그대로 보였고, 연결이 끊기면
「요청 실패: TypeError: Failed to fetch」 영문이 나왔다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
NET = "서버에 연결하지 못했습니다(네트워크 끊김 또는 시간 초과). 연결을 확인한 뒤 다시 시도하세요."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 안부 화면 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_wellbeing_fail_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def _no_tag_text(html):
    for bad in ("&lt;ul", "&lt;li", "&lt;br", "&lt;span", "&lt;/ul"):
        assert bad not in html, bad


def test_validation_details_render_as_list(runs):
    r = runs["e400"]
    _no_tag_text(r["html"])
    assert '<ul style="margin:8px 0 0 18px"><li><b>senior_id</b>: ' in r["html"]
    assert "&lt;b&gt;허용&lt;/b&gt; 문자만" in r["html"]          # 서버 값은 여전히 이스케이프
    assert r["seniorErr"] == "<b>허용</b> 문자만"                 # textContent 로 넣어 안전
    assert r["btn"] is False


def test_session_note_and_approval_tag_are_html(runs):
    _no_tag_text(runs["e401"]["html"])
    assert "<br>콘솔 세션이 만료되었을 수 있습니다." in runs["e401"]["html"]
    _no_tag_text(runs["e501"]["html"])
    assert '<span class="tag neg">[승인 필요]</span>' in runs["e501"]["html"]


def test_server_error_text_is_still_escaped(runs):
    h = runs["evil"]["html"]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt; (HTTP 500)" in h
    assert "<ul" not in h                                         # 목록이 아닌 details 는 무시


@pytest.mark.parametrize("case", ["net_run", "net_spec", "net_recent"])
def test_network_failure_is_korean(runs, case):
    h = runs[case]["html"]
    assert NET in h
    assert "TypeError" not in h and "Failed to fetch" not in h and "요청 실패: " not in h
    assert runs[case]["btn"] is False


def test_render_error_is_not_called_network_failure(runs):
    h = runs["draw_spec"]["html"]
    assert "결과를 받았지만 화면에 보여 주지 못했습니다. 잠시 뒤 다시 시도하세요." in h
    assert NET not in h and runs["draw_spec"]["btn"] is False
    assert "기분은 어떠세요?" in runs["ok_spec"]["html"]


SLOW = "서버가 40초 안에 답하지 않아 기다리기를 멈췄습니다. 잠시 뒤 다시 시도하세요."


@pytest.mark.parametrize("case", ["slow_run", "slow_spec", "slow_recent"])
def test_no_reply_stops_waiting_and_unlocks_buttons(runs, case):
    # C20 다시 봄: 답 없는 서버를 끝없이 기다려 단추가 잠긴 채 남던 것
    h = runs[case]["html"]
    assert SLOW in h and NET not in h
    assert runs[case]["btn"] is False
    assert runs[case]["busyBtn"] is True                          # 기다리는 동안은 잠겨 있었음


def test_body_cut_is_network_not_draw(runs):
    h = runs["body_cut"]["html"]
    assert NET in h and "화면에 보여 주지 못했습니다" not in h
    assert runs["body_cut"]["btn"] is False


def test_fast_reply_is_not_timed_out(runs):
    h = runs["ok_fast"]["html"]
    assert SLOW not in h and "요청을 처리하지 못했습니다" not in h
    assert "mode: sim" in h


def test_not_json_reply(runs):
    assert "서버 응답을 해석하지 못했습니다 (HTTP 504)." in runs["not_json"]["html"]
