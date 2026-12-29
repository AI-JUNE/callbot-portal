"""C51: 콘솔 음성 통화의 서버 인식(/api/stt)이 이어서 실패하면 말할 때마다 「STT 오류」만 되풀이하지 않는다.

옛 판은 502, 429 같은 실패마다 알림만 띄우고 다시 녹음해, 봇이 한 번도 답하지 않은 채 통화가 이어졌다
(실패 5번이면 알림 5번, 다시 녹음 5번, 끝나지 않음). 이제 처음 한 번은 다시 말해 달라고 하고,
이어서 2번째면 브라우저 기본 인식으로 바꾸거나(있을 때) 까닭을 알리고 통화를 마친다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
WHY = "외부 서비스 응답에 실패했습니다."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 콘솔 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_stt_fail_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_second_failure_switches_to_browser_recognition(runs):
    r = runs["fallback"]
    assert r["toasts"] == ["STT 오류: " + WHY]          # 첫 실패는 예전처럼 한 번 알리고 다시 녹음
    assert r["rerecord"] == 1 and r["listen"] == 1 and r["ended"] == 0
    assert r["tr"] == ["[안내] 정밀 인식이 이어서 실패해 이 통화는 브라우저 기본 인식으로 듣습니다. 까닭: " + WHY]
    assert r["sttOff"] is True
    # 봇이 답한 뒤 다음 듣기도 기본 인식(녹음 인식으로 돌아가 또 실패하지 않음)
    assert runs["fallback_next_listen"] == 2


def test_without_browser_recognition_call_ends_once(runs):
    r = runs["no_sr"]
    assert r["ended"] == 1 and r["rerecord"] == 1 and r["listen"] == 0
    assert r["tr"] == ["[오류] 음성 인식이 이어서 실패해 통화를 마칩니다. 까닭: " + WHY + " 잠시 뒤 통화 시작을 다시 눌러 주세요."]
    assert r["orb"] == ["", "통화 종료", "음성 인식 실패", ""]


def test_success_between_failures_resets_count(runs):
    for k, turns in (("reset", ["환불해 주세요"]), ("reset_empty", [])):
        r = runs[k]
        assert r["turns"] == turns and r["listen"] == 0 and r["ended"] == 0 and r["tr"] == []
        assert r["sttOff"] is False and r["sttFails"] == 1


def test_after_hangup_only_toasts(runs):
    r = runs["after_hangup"]
    assert r["rerecord"] == 0 and r["listen"] == 0 and r["ended"] == 0 and r["tr"] == []
    assert r["sttFails"] == 0


def test_non_string_error_is_not_object_text(runs):
    r = runs["obj_error"]
    assert r["toasts"] == ["STT 오류: 음성 인식 서버가 오류를 알렸습니다."]
    assert "[object Object]" not in json.dumps(r, ensure_ascii=False)


def test_normal_next_listen_uses_recording(runs):
    r = runs["normal_next"]
    assert r["rerecord"] == 1 and r["listen"] == 0


def test_post_non_json_and_offline(runs):
    r = runs["post_nonjson"]
    assert r["toasts"] == ["STT 오류: 음성 인식 서버의 답을 읽지 못했습니다(응답 504)."] and r["rerecord"] == 1
    assert runs["post_sent"] == ["/api/stt", {"audio": "QUJD", "mime": "audio/webm"}]
    o = runs["post_offline"]
    assert o["toasts"] == ["STT 오류: 음성 인식 서버에 연결하지 못했습니다."]
    assert o["listen"] == 1 and o["sttOff"] is True
    ok = runs["post_ok"]
    assert ok["turns"] == ["네"] and ok["toasts"] == [] and ok["sttFails"] == 0


def test_start_call_resets_and_recording_uses_post():
    h = open(ADMIN, encoding="utf-8").read()
    start = h[h.index("function startCall()"):h.index("function endCall()")]
    assert "sttFails=0;sttOff=false;" in start
    rec = h[h.index("async function recordUtterance"):h.index("/* ===== SLA 준수 모니터")]
    assert "_sttPost(b64,blob.type,lsn)" in rec      # 빠른 답변으로 끊은 듣기면 버리도록 듣기 번호를 함께 넘김
    assert "fetch('/api/stt'" not in rec
