# -*- coding: utf-8 -*-
"""C14 콘솔 AI 분석이 실패하면 사실대로 알린다.

실행: python -m pytest tests/test_console_assist.py -q
admin.html 의 nluSim, sllmGen, kmsSearch, reportSummary, assistCall, renderAssist 를
노드로 가짜 응답과 함께 돌린다(tests/console_assist_harness.js). 모델은 부르지 않는다.
서버(api/assist.py)는 형식이 깨진 답을 200 과 {"raw": …} 로 주므로(서버 시험이 고정) 화면이 가려낸다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
FUNCS = ("nlu", "sllm", "kms", "report", "qa", "ta", "summary")
CASES = {
    "s500": "일시적인 오류입니다.",
    "s429": "요청이 많아 잠시 막혔습니다.",
    "not_json": "응답을 받지 못했습니다(상태 502).",
    "not_json_200": "응답 형식이 올바르지 않습니다.",
    "network": "서버에 연결하지 못했습니다.",
    "raw": "AI 답의 형식이 올바르지 않습니다.",
    "raw_empty": "AI 답의 형식이 올바르지 않습니다.",
    "empty": "AI 답이 비어 있습니다.",
    "err_obj": "요청 형식이 올바르지 않습니다.",
}


def _read():
    with open(ADMIN, encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 콘솔 AI 분석 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_assist_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


@pytest.mark.parametrize("fn", FUNCS)
def test_every_failure_says_so_in_korean_with_next_step(runs, fn):
    for case, why in CASES.items():
        html = runs[fn][case]["html"]
        assert "[오류]" in html and "못했습니다" in html, (fn, case, html)
        assert why in html, (fn, case, html)
        assert "다시 눌러 주세요" in html, (fn, case, html)
        # 영문 예외 문구, 0점, 중립 같은 가짜 결과가 나오지 않는다
        for bad in ("Unexpected token", "Failed to fetch", "HTTP ", "/100", "중립", "undefined"):
            assert bad not in html, (fn, case, bad, html)


NOT_CONFIGURED = "대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다."


@pytest.mark.parametrize("fn", FUNCS)
def test_model_not_configured_does_not_say_retry(runs, fn):
    """C43: 서버가 503 MODEL_NOT_CONFIGURED 로 답하면 사실을 알리고 「다시 눌러 주세요」는 붙이지 않는다."""
    html = runs[fn]["not_configured"]["html"]
    assert "[오류]" in html and NOT_CONFIGURED in html, html
    assert "운영 관리자에게 대화 모델 설정을 요청해 주세요" in html
    assert "다시 눌러 주세요" not in html, html


def test_typed_text_stays_after_failure(runs):
    for fn, want in (("nlu", "환불해 주세요"), ("sllm", "환불 기간"), ("kms", "환불 기간"),
                     ("qa", "고객: 환불\n상담사: 네")):
        for case in CASES:
            assert runs[fn][case]["input"] == want, (fn, case)


def test_report_failure_is_split_from_screen_numbers_without_canned_advice(runs):
    for case in CASES:
        html = runs["report"][case]["html"]
        assert "AI 요약을 만들지 못했습니다" in html and "아래는 화면 수치입니다" in html
        assert "<b>화면 수치</b> 최근 7일 인바운드 700콜" in html
        for canned in ("양호", "목표 달성", "재컨택 캠페인", "최신화 권장", "<b>요약</b>", "AI 요약</b>"):
            assert canned not in html, (case, canned)


def test_report_success_is_labeled_ai(runs):
    h = runs["report_ok"]
    assert "<b>AI 요약</b> 처리율 안정" in h and "• 전환 8건" in h and "<b>제언</b> 지식 점검" in h


def test_real_zero_score_shows_zero(runs):
    h = runs["qa_zero"]
    assert '800">0<span' in h and "<b>0</b>" in h and "점수 없음" not in h


def test_missing_fields_are_not_filled_with_fake_values(runs):
    assert "감정 없음" in runs["ta_no_emotion"] and "중립" not in runs["ta_no_emotion"]
    assert "판정 없음" in runs["ta_no_emotion"]
    assert '<span class="tag neg">불만</span>' in runs["ta_ok"] and "환불 요청" in runs["ta_ok"]
    assert "<b>답변</b> 7" in runs["kms_num"]


def test_empty_source_asks_for_input_and_sends_nothing(runs):
    o = runs["no_text"]
    assert o["calls"] == 0
    assert "테스트 통화에서 대화를 나눈 뒤" in o["summary"]
    assert "상담 원문을 붙여 넣은 뒤" in o["qa"]
    assert "검색할 질문을 입력한 뒤" in o["kms"]


def test_pasted_text_is_what_gets_sent(runs):
    assert runs["qa_body"] == {"task": "qa", "text": "고객: 배송"}


def test_blank_only_answers_are_empty_answers(runs):
    """다시 봄(12-29): 공백만 든 답이 빈 말풍선으로 나가던 것."""
    for fn, html in runs["blank"].items():
        assert "[오류]" in html and "AI 답이 비어 있습니다." in html, (fn, html)
        assert "<b>답변</b>" not in html and "AI 요약</b>" not in html, (fn, html)


def test_report_with_zero_calls_has_no_nan(runs):
    h = runs["zero_days"]
    assert "오늘 봇 처리율 없음(오늘 인입 0건)" in h
    for bad in ("NaN", "Infinity", "undefined"):
        assert bad not in h
    n = runs["no_days"]
    assert n["calls"] == 0 and "요약할 운영 지표가 없습니다" in n["html"]


def test_canned_sample_conversation_is_gone():
    h = _read()
    assert "어제 받은 한우세트가 불량이에요" not in h
    assert "아웃바운드 재컨택 캠페인 지속" not in h
