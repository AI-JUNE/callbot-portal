"""C52: 콘솔 음성 통화를 끊은 뒤(또는 새 통화를 건 뒤) 늦게 끝난 녹음, 인식 결과, 봇 답이 끊긴 통화를 이어 가지 않는다.

옛 판(먼저 재현함): 말하다 통화 종료를 누르면 멈춘 녹음을 서버 인식(/api/stt)으로 보냈고, 늦게 온 인식 결과나
기본 인식이 반쯤 들은 말(「환불」)을 봇에게 보냈으며, 끊은 뒤 온 답을 소리 내 읽었다. 끊고 바로 새 통화를 걸면
지난 통화의 답을 새 통화에서 읽고, 다 읽은 뒤 듣기를 하나 더 열어 두 듣기가 함께 돌았다.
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
        pytest.skip("node 없음 — 콘솔 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_hangup_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_hangup_while_speaking_does_not_send_recording(runs):
    assert runs["rec_hangup"]["sttPosts"] == 0
    assert runs["rec_normal"]["sttPosts"] == 1          # 통화 중 녹음은 예전처럼 보냄


def test_late_recognition_result_is_dropped(runs):
    for k in ("stt_late", "stt_new_call"):
        r = runs[k]
        assert r["apiCalls"] == [] and r["tr"] == [] and r["toasts"] == [] and r["next"] == 0


def test_half_heard_browser_speech_not_sent_after_hangup(runs):
    r = runs["recog_hangup"]
    assert r["apiCalls"] == [] and r["tr"] == []


def test_reply_after_hangup_is_shown_not_spoken(runs):
    for k in ("turn_hangup", "turn_new_call"):
        r = runs[k]
        assert r["speaks"] == [] and r["next"] == 0
        # 이력에 든 답이라 글은 남기되, 새 통화의 답과 섞이지 않게 끊은 통화의 답이라고 표시(C52 다시 봄)
        assert r["tr"] == ["me:환불해 주세요", "bot:[끊은 통화의 답] 주문번호를 알려 주세요"]
    assert runs["turn_hangup_busy"] is False


def test_new_call_resumes_if_its_words_were_dropped(runs):
    r = runs["turn_new_call_dropped"]
    assert r["apiCalls"] == ["환불해 주세요"] and r["speaks"] == [] and r["next"] == 1


DROP = "bot:[안내] 앞 답을 기다리는 중이라 「{}」는 보내지 않았습니다. 다시 듣기 시작하면 한 번 더 말씀해 주세요."


def test_dropped_words_are_shown_not_silently_lost(runs):
    # 옛 판(먼저 재현함): 버려진 말은 아무 데도 안 보이고 화면은 「듣고 있어요」 그대로였다
    r = runs["dropped_now"]
    assert r["tr"] == ["me:환불해 주세요", DROP.format("배송 문의요")]
    assert r["orb"] == "앞 답 기다리는 중…" and r["apiCalls"] == ["환불해 주세요"] and r["next"] == 0
    assert runs["dropped_long"]["tr"][-1] == DROP.format("가" * 40 + "…")
    n = runs["dropped_no_call"]
    assert n["apiCalls"] == ["배송 언제 와요"] and n["tr"] == ["me:배송 언제 와요"]
    assert n["toasts"] == ["앞 답을 기다리는 중입니다. 답이 온 뒤 다시 눌러 주세요."]


def test_stale_failure_does_not_touch_new_call(runs):
    r = runs["stale_fail"]
    assert r["ended"] == 0 and r["tr"] == ["me:환불해 주세요"] and r["next"] == 0
    assert runs["stale_fail_fails"] == 0 and runs["stale_fail_active"] is True
    e = runs["ended_fail"]
    # 옛 판(먼저 재현함): 「다시 보내 주세요」와 함께 「통화 종료」 표시를 「응답 오류」로 덮었다
    assert e["tr"] == ["me:환불해 주세요", "bot:[오류] 응답이 없습니다. 끊은 통화의 마지막 말에는 답을 받지 못했습니다."]
    assert e["orb"] == "통화 종료"


def test_late_speech_end_does_not_open_second_listen(runs):
    assert runs["late_speak_end"]["next"] == 0


def test_call_started_during_text_reply_resumes(runs):
    # 글 답을 기다리는 사이 건 통화의 첫 말은 버려진다. 예전에는 그 뒤 아무도 다시 듣지 않아 통화가 멈췄다.
    t = runs["text_then_call"]
    assert t["next_before"] == 0 and t["next_after_reply"] == 0   # 글 답을 읽는 동안은 듣지 않음
    assert t["next_after_speak"] == 1
    assert t["chat"] == ["me:영수증 주세요", "bot:메일로 보내 드렸습니다"]
    assert runs["text_fail_then_call"]["next"] == 1
    assert runs["text_only"]["next"] == 0


def test_normal_paths_unchanged(runs):
    n = runs["normal"]
    assert n["speaks"] == ["주문번호를 알려 주세요"] and n["next"] == 1
    q = runs["quick_no_call"]
    assert q["speaks"] == ["내일 도착합니다"] and q["next"] == 0


def test_start_call_bumps_sequence():
    h = open(ADMIN, encoding="utf-8").read()
    start = h[h.index("function startCall()"):h.index("function endCall()")]
    assert "callSeq++;turnWait=false;" in start
