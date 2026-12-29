# -*- coding: utf-8 -*-
"""C45, C46 다시 봄(12-29) — 콘솔 테스트 통화(음성).

실행: python -m pytest tests/test_console_call_review.py -q
(1) 통화 종료(endCall)는 브라우저 음성만 끊어, 서버 음성(/api/tts)은 종료 뒤에도 끝까지 들렸다.
    지금 틀고 있는 서버 음성을 `_ttsStop` 이 멈추고 endCall 이 그것을 부른다.
(2) 인터넷이 끊기면 기본 인식이 network 오류 → 끝 → 다시 듣기를 쉬지 않고 되풀이했다.
    말 없음·우리가 끊은 것이 아닌 오류가 결과 없이 3번 이어지면 한 번 알리고 마친다.
가짜 Audio, 음성 인식으로 돌린다(tests/console_speak_harness.js, tests/console_listen_harness.js). 서버는 부르지 않는다.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
NET_MSG = "[오류] 음성 인식에 연결하지 못해 통화를 마칩니다. 인터넷 연결을 확인한 뒤 통화 시작을 다시 눌러 주세요."
NET_ORB = ["", "통화 종료", "음성 인식 연결 실패", ""]


def _run(name):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 콘솔 통화 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", name), ADMIN], capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


@pytest.fixture(scope="module")
def speak():
    return _run("console_speak_harness.js")


@pytest.fixture(scope="module")
def listen():
    return _run("console_listen_harness.js")


def _src():
    with open(ADMIN, encoding="utf-8") as f:
        return f.read()


# -- (1) 통화 종료가 서버 음성도 멈춘다 ------------------------------------------
def test_stop_pauses_server_voice_and_drops_callbacks(speak):
    s = speak["stopped"]
    assert s["paused"] == 1                           # 두 번 불러도 한 번만 멈춤
    assert s["onended"] is None and s["onerror"] is None
    assert s["cbs"] == 0 and s["spoken"] == 0         # 끝 알림도, 브라우저 대체 음성도 없음


def test_stop_with_nothing_playing_is_safe(speak):
    s = speak["stop_nothing"]
    assert s["paused"] == 0 and s["cbs"] == 1 and s["audios"] == 0


def test_end_call_stops_server_voice():
    m = re.search(r"function endCall\(\)\{(.*?)\n", _src())
    assert m, "endCall 을 찾지 못함"
    assert "_ttsStop()" in m.group(1) and "speechSynthesis.cancel()" in m.group(1)


def test_speak_does_not_cut_previous_voice():
    # 새 말이 앞 말을 끊으면 앞 말의 끝 알림이 사라져 다음 듣기가 시작되지 않을 수 있다
    m = re.search(r"function speak\(t,cb\)\{.*?\n(?:.*\n){0,4}", _src())
    assert m and "_ttsStop()" not in m.group(0)


# -- (2) 인식 연결 오류가 이어지면 한 번 알리고 마친다 -----------------------------
def test_network_errors_in_a_row_stop_once(listen):
    r = listen["sr_net_run"]
    assert r["ended"] == 1 and r["active"] is False
    assert r["srs"] == 3                              # 예전에는 끝없이 새로 시작
    assert r["tr"] == [NET_MSG] and r["orb"] == NET_ORB


def test_result_resets_the_run(listen):
    r = listen["sr_net_reset"]
    assert r["ended"] == 0 and r["active"] is True and r["tr"] == []
    assert r["turns"] == ["주문 조회"]


def test_no_speech_and_aborted_never_count(listen):
    r = listen["sr_quiet_run"]
    assert r["ended"] == 0 and r["active"] is True and r["srs"] == 7


def test_late_end_after_stop_does_not_repeat(listen):
    r = listen["sr_net_late"]
    assert r["ended"] == 1 and r["tr"] == [NET_MSG]


def test_single_network_error_still_keeps_listening(listen):
    r = listen["sr_network"]                          # C46 때의 동작 그대로(한 번은 다시 듣는다)
    assert r["ended"] == 0 and r["srs"] == 2


def test_message_is_plain():
    for bad in ("network", "Error", "STT"):
        assert bad not in NET_MSG
    assert NET_MSG in _src()


def test_start_call_resets_the_run():
    m = re.search(r"function startCall\(\)\{(.*?)\n(.*?)\n", _src())
    assert m and "srErrRun=0" in m.group(0)
