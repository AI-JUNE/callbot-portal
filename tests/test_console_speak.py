# -*- coding: utf-8 -*-
"""C45 콘솔 테스트 통화(음성)의 봇 말하기가 실패해도 통화가 멈추거나 두 번 말하지 않는다.

실행: python -m pytest tests/test_console_speak.py -q
예전 speak 는 서버 음성(/api/tts)이 실패하면 onerror 와 play() 거절 두 곳에서 브라우저 음성을 각각
불러 두 번 틀었고, 브라우저 음성(_brSpeak)은 onerror 가 없어 합성이 실패하면 끝 알림이 오지 않아
다음 듣기가 시작되지 않았다(화면은 「응답 중…」에 멈춤). 가짜 Audio, speechSynthesis 로 돌린다
(tests/console_speak_harness.js). 서버는 부르지 않는다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 말하기 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_speak_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_server_voice_ok_calls_back_once(runs):
    assert runs["ok"]["cbs"] == 1 and runs["ok"]["spoken"] == 0
    assert runs["ok"]["src"].startswith("/api/tts?text=")


def test_server_voice_failure_falls_back_once(runs):
    b = runs["both_fail"]
    assert b["spoken"] == 1            # 예전에는 2(onerror, play 거절 둘 다)
    assert b["before_end"] == 0        # 브라우저 음성이 끝나기 전에 다음 듣기로 가지 않음
    assert b["cbs"] == 1


def test_browser_voice_error_still_moves_on(runs):
    assert runs["both_tts_fail"] == {"cbs": 1, "spoken": 1, "plays": 1, "audios": 1}   # 예전에는 cbs 0(멈춤)


def test_our_own_cancel_does_not_call_back(runs):
    assert runs["interrupted"]["cbs"] == 0      # 통화 종료의 cancel 은 예전처럼 조용히


def test_muted_and_empty_skip_audio(runs):
    for k in ("muted", "empty"):
        assert runs[k] == {"cbs": 1, "spoken": 0, "plays": 0, "audios": 0}


def test_play_throwing_and_late_error(runs):
    assert runs["play_throws"]["spoken"] == 1
    assert runs["late_error"] == {"cbs": 1, "spoken": 0, "plays": 1, "audios": 1}
    assert runs["no_cb"]["spoken"] == 1
