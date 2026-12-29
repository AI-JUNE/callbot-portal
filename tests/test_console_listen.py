# -*- coding: utf-8 -*-
"""C46 콘솔 테스트 통화(음성)가 마이크를 못 쓸 때 듣기를 끝없이 다시 시작하지 않는다.

실행: python -m pytest tests/test_console_listen.py -q
예전에는 (1) 마이크 권한을 거부하면 기본 인식이 오류 → 끝 → 다시 듣기를 끝없이 되풀이했고,
(2) 기본 인식이 없는 브라우저에서 정밀 실시간 인식을 끄면 listen 과 nextListen 이 서로 끝없이 불렀으며,
(3) 녹음 인식에서 마이크가 거부되면 기본 인식으로 넘겼다가 같은 거부로 다시 돌아왔다.
가짜 음성 인식, 마이크로 돌린다(tests/console_listen_harness.js). 서버는 부르지 않는다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
STOP_ORB = ["", "통화 종료", "마이크 권한 필요", ""]


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 듣기 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_listen_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def _stopped_once(r, msg):
    assert r["ended"] == 1 and r["active"] is False
    assert r["tr"] == [msg] and r["orb"] == STOP_ORB


@pytest.mark.parametrize("err", ["not-allowed", "audio-capture", "service-not-allowed"])
def test_recognition_mic_errors_stop_once(runs, err):
    r = runs["sr_" + err]
    _stopped_once(r, runs["MSG"])
    assert r["srs"] == 1 and r["starts"] == 1        # 다시 듣지 않음(예전에는 끝없이 새로 시작)


def test_message_is_plain_and_actionable(runs):
    m = runs["MSG"]
    assert "마이크" in m and "허용" in m and "통화 시작을 다시" in m
    for bad in ("not-allowed", "NotAllowedError", "Error"):
        assert bad not in m


def test_no_speech_and_network_keep_listening(runs):
    for k in ("sr_no_speech", "sr_network"):
        r = runs[k]
        assert r["ended"] == 0 and r["active"] is True and r["srs"] == 2 and r["tr"] == []
    assert runs["sr_network"]["orb"] == ["", "마이크 오류", "(network)", ""]


def test_no_recognition_with_realtime_off_does_not_recurse(runs):
    r = runs["no_sr_rt_off"]
    assert r["threw"] is None                       # 예전에는 스택 넘침(RangeError)
    assert r["gum"] == 1                            # 녹음 인식으로 한 번 넘어가 마이크를 물음
    _stopped_once(r, runs["MSG"])                   # 마이크 거부 → 한 번 알리고 마침


def test_no_recognition_no_recorder_stops(runs):
    _stopped_once(runs["no_sr_no_mr"], runs["MSG"])
    _stopped_once(runs["twice"], runs["MSG"])       # 이미 끊었으면 두 번 알리지 않음


def test_recorder_mic_denied_does_not_bounce_to_default(runs):
    r = runs["vad_denied"]
    _stopped_once(r, runs["MSG"])
    assert r["srs"] == 0 and r["toasts"] == []


def test_recorder_other_failure_falls_back_as_before(runs):
    r = runs["vad_other_fail"]
    assert r["ended"] == 0 and r["srs"] == 1 and r["toasts"] == ["마이크 접근 실패, 기본 인식 사용"]
    _stopped_once(runs["vad_other_fail_no_sr"], runs["MSG"])


def test_fatal_error_names(runs):
    assert runs["fatal"] == [True] * 7 + [False] * 6
