"""콘솔 테스트 통화 중 「빠른 답변」 단추(네, 아니요, 예약변경, 상담사 등)가 듣던 것을 모두 멈추고 버린다.

옛 판(먼저 재현함): quickSay 가 브라우저 기본 인식만 멈춰, 실시간 정밀 인식(기본 켜짐)의 녹음은 그대로 돌았다.
답을 다 읽은 뒤 새 녹음이 하나 더 열려 녹음 두 개가 함께 돌고, 손님이 한 번 말해도 서버 인식(유료)이 두 번 나갔다.
녹음이 막 끝난 참이면 단추를 눌러도 그 녹음을 서버 인식으로 보냈고, 인식 중이던 결과는 늦게 와서 「보내지 않았습니다」가 떴다.
기본 인식은 반쯤 들은 말(「환불」)을 봇에게 보내 단추로 누른 말이 버려졌다.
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
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_quick_say_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_quick_answer_stops_realtime_recording(runs):
    v = runs["vad"]
    assert v["afterQuick"] == 0          # 누르자마자 돌던 녹음이 멈춤
    assert v["afterReply"] == 1          # 답을 다 읽은 뒤 녹음은 하나만
    assert v["sttPosts"] == 1            # 한 번 말하면 서버 인식도 한 번
    assert v["apiCalls"] == ["네"] and v["speaks"] == ["확인했습니다"]


def test_pending_recognition_result_is_dropped(runs):
    r = runs["inflight"]
    assert r["posted"] == 1
    assert r["apiCalls"] == ["상담사 연결해 주세요"] and r["tr"] == ["me:상담사 연결해 주세요"]


def test_finished_recording_not_sent_after_quick_answer(runs):
    r = runs["before_post"]
    assert r["sttPosts"] == 0 and r["apiCalls"] == ["아니요"]


def test_browser_recognition_sends_button_not_half_heard(runs):
    r = runs["sr"]
    assert r["apiCalls"] == ["네"]
    assert r["srBefore"] == 1 and r["srAfter"] == 2 and r["running"] == 1   # 답 뒤에 듣기 하나만 다시 엶
    assert runs["sr_empty"] == {"srs": 1, "apiCalls": ["네"]}               # 답을 기다리는 동안 새로 듣지 않음


def test_paths_without_quick_answer_unchanged(runs):
    n = runs["no_call"]
    assert n["apiCalls"] == ["예약 변경하고 싶어요"] and n["speaks"] == ["확인했습니다"] and n["recs"] == 0
    s = runs["normal"]
    assert s["reopened"] == 2 and s["recording"] == 0 and s["sttPosts"] == 1


def test_quick_answer_while_bot_speaks_opens_one_listen(runs):
    # 다시 봄(먼저 재현함): 봇이 읽는 도중 누르면 앞 답의 음성이 끝날 때 듣기가 열리고 새 답 뒤에 또 열려 녹음이 둘이었다
    b = runs["barge"]
    assert b["cancels"] == 1 and b["ttsStops"] == 1      # 읽던 음성(브라우저, 서버 둘 다)을 멈춤
    assert b["afterOld"] == 0                            # 앞 답의 늦은 끝 알림으로 듣기를 열지 않음
    assert b["recording"] == 1 and b["apiCalls"] == ["환불해 주세요", "네"]
    h = open(ADMIN, encoding="utf-8").read()
    start = h[h.index("function startCall()"):h.index("function endCall()")]
    assert "sl===lsnSeq&&cs===callSeq" in start          # 인사말 도중 눌러도 같음


def test_precision_button_in_call_records_once(runs):
    # C54 옛 판(먼저 재현함): 통화 중 「정밀 녹음」을 누르면 실시간 녹음이 함께 돌아 한 번 말해도 서버 인식이 두 번 나갔다
    p = runs["prec_call"]
    assert p["precOnly"] == 1 and p["postsWhile"] == 0 and p["sttPosts"] == 1
    assert p["apiCalls"] == ["환불해 주세요"]


def test_precision_while_bot_thinks_keeps_one_recording(runs):
    # C54 다시 봄(먼저 재현함): 봇이 답을 만드는 동안 누르면 답을 읽은 뒤 실시간 녹음이 함께 열려 녹음이 둘이었다
    assert runs["prec_busy"] == {"recording": 1, "recs": 1}


def test_precision_failure_in_call_listens_again(runs):
    f = runs["prec_fail"]
    assert f["recording"] == 1 and f["apiCalls"] == []
    assert f["toasts"][-1] == "STT 오류: 음성 인식 서버 오류"


def test_precision_recording_not_sent_after_hangup(runs):
    assert runs["prec_hang"] == {"sttPosts": 0, "apiCalls": []}
    h = open(ADMIN, encoding="utf-8").read()
    end = h[h.index("function endCall()"):h.index("let lastInterim")]
    assert "mediaRec.stop()" in end                     # 끊으면 정밀 녹음도 멈춤


def test_precision_without_call_unchanged(runs):
    n = runs["prec_no_call"]
    assert n["apiCalls"] == ["배송 문의요"]
    assert n["emptyRecs"] == 1 and n["emptyToasts"][-1] == "인식 결과 없음, 다시 시도"


def test_precision_result_during_bot_reply_is_held_and_sent_once(runs):
    # C55 옛 판(먼저 재현함): 「보내지 않았습니다」가 뜨고 손님이 다시 말해야 했다
    h = runs["held"]
    assert h["mid"] == ["환불해 주세요"]                                  # 답이 끝나기 전에는 보내지 않음
    assert h["apiCalls"] == ["환불해 주세요", "배송이요 AS도요"]            # 순서대로 한 줄, 한 번
    assert not any("보내지 않았습니다" in t for t in h["tr"])
    assert sum("잡아 두었습니다" in t for t in h["tr"]) == 2


def test_held_words_dropped_after_hangup_or_new_call(runs):
    assert runs["held_hang"]["apiCalls"] == ["환불해 주세요"]
    assert runs["held_newcall"]["apiCalls"] == ["환불해 주세요"]


def test_quick_say_uses_listen_cut():
    h = open(ADMIN, encoding="utf-8").read()
    q = h[h.index("function quickSay("):h.index("var mediaRec=null")]
    assert "_listenCut()" in q
    cut = h[h.index("function _listenCut()"):]
    cut = cut[:cut.index("\n")]
    assert "lsnSeq++" in cut and "recog.stop()" in cut and "vadRec.stop()" in cut
