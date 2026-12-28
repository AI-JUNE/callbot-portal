# -*- coding: utf-8 -*-
"""C18 콘솔 「연동 테스트」(모의 통화, 어댑터 상태, 캠페인 dry-run)가 실패를 사실대로 알리기.

실행: python -m pytest tests/test_console_cpaas.py -q
admin.html 의 cpaasSim, cpaasStatus, cpaasCampaign 을 노드로 가짜 응답과 함께 돌린다
(tests/console_cpaas_harness.js). 모델 호출과 발신은 없다.

고치기 전에는 JSON 아닌 답(예: 시간 초과로 온 504 HTML)이면 「요청 실패: SyntaxError: Unexpected
token…」 영문이 나오고, 빈 봇 답은 빈 말풍선, 캠페인 오류는 「발신 예정 0건」처럼 보였으며,
응답을 기다리는 동안 또 누르면 모델을 부르는 요청이 겹쳤다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
RETRY = "잠시 뒤 같은 단추를 다시 눌러 주세요."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 연동 테스트 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_cpaas_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_success_shows_conversation_and_transfer(runs):
    g = runs["good"]
    assert "상담사 바꿔 주세요" in g["html"] and "상담사에게 연결해 드리겠습니다." in g["html"]
    assert "상담사 전환" in g["html"] and "[오류]" not in g["html"]
    assert g["urls"] == ["/api/sim_call?scenario=handoff"]


@pytest.mark.parametrize("case,why", [
    ("err500", "일시적인 오류가 발생했습니다."),
    ("err429", "요청이 너무 잦습니다(분당 한도)."),
    ("not_json_504", "서버 답을 읽지 못했습니다(응답 504, 형식 오류)."),
    ("not_json_200", "서버 답을 읽지 못했습니다(응답 200, 형식 오류)."),
    ("net", "서버에 연결하지 못했습니다(네트워크 끊김 또는 시간 초과)."),
    ("ok_false_200", "엔진 준비 실패."),
    ("no_turns", "서버 답에 대화 내용이 없습니다."),
    ("array", "서버 답에 대화 내용이 없습니다."),
])
def test_sim_failures_are_korean_with_next_step(runs, case, why):
    html = runs[case]["html"]
    assert "[오류] 모의 통화를 하지 못했습니다. " + why + " " + RETRY in html, html
    for bad in ("SyntaxError", "Unexpected token", "TypeError", "Failed to fetch", "[object", "..", "상담사 전환"):
        assert bad not in html, (case, bad)


def test_empty_bot_reply_is_marked_not_blank(runs):
    html = runs["empty_bot"]["html"]
    assert html.count("(봇 답 없음)") == 2
    assert "빈 답 2건" in html and "봇 답이 빈 턴이 2건 있습니다" in html
    assert "접수했습니다" in html and ">7<" in html        # 숫자 발화도 깨지지 않는다


def test_non_string_fields_do_not_break(runs):
    html = runs["bad_fields"]["html"]
    assert "네 안녕하세요" in html and "[오류]" not in html


def test_second_click_while_waiting_sends_nothing(runs):
    o = runs["overlap"]
    assert o["busy"]["calls"] == 1                         # 모의 통화·캠페인 모두 보내지 않음
    assert o["busy"]["toast"] == "앞 요청이 아직 처리 중입니다. 결과가 나온 뒤 다시 눌러 주세요."
    assert o["after"] == 2                                 # 끝나면 다시 된다
    assert o["urls"] == ["/api/sim_call?scenario=handoff", "/api/sim_call?scenario=refund"]


def test_can_retry_after_failure_and_after_render_error(runs):
    r = runs["retry"]
    assert "[오류]" in r["failHtml"] and "[오류]" not in r["okHtml"] and r["calls"] == 2
    b = runs["boom"]
    assert "[오류] 모의 통화 결과를 보여 주지 못했습니다." in b["html"] and b["calls"] == 2


def test_campaign_error_is_not_shown_as_zero_planned(runs):
    assert "발신 예정 2건" in runs["camp_good"]["html"]
    for case, why in (("camp_err", "번호 형식이 올바르지 않습니다."),
                      ("camp_net", "서버에 연결하지 못했습니다(네트워크 끊김 또는 시간 초과).")):
        html = runs[case]["html"]
        assert "[오류] 캠페인 dry-run 을 하지 못했습니다. " + why + " " + RETRY in html, html
        assert "발신 예정" not in html


def test_adapter_status_keeps_json_view_and_explains_failures(runs):
    assert "어댑터 연결됨" in runs["st_good"]["html"]
    s = runs["st_503"]["html"]
    assert "어댑터 응답 오류" in s and "&quot;" not in s and '"ok": false' in s
    assert "[오류] 어댑터 상태를 확인하지 못했습니다. 서버 답을 읽지 못했습니다(응답 502, 형식 오류)." in runs["st_not_json"]["html"]
    assert "[오류] 어댑터 상태를 확인하지 못했습니다. 서버에 연결하지 못했습니다" in runs["st_net"]["html"]


def test_no_raw_error_text_left_in_cpaas_functions():
    with open(ADMIN, encoding="utf-8") as f:
        h = f.read()
    a = h.index("/* C18 연동 테스트")
    b = h.index("function cpaasCopyHook", a)
    assert "요청 실패: '+e" not in h[a:b]
