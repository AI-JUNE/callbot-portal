# -*- coding: utf-8 -*-
"""C12 도입 문의 양식 — 사실대로 안내, 실패해도 쓴 내용 유지, 동의 문구.

실행: python -m pytest tests/test_inquiry_honest.py -q
가짜 응답만 쓴다(tests/inquiry_harness.js, 노드로 페이지 스크립트를 돌림). 실제 접수는 보내지 않는다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = (os.path.join(ROOT, "public", "index.html"), os.path.join(ROOT, "index.html"))
ALT = "info@gowon.co.kr 로 메일을 보내 주시거나 0507-1419-0185 로 전화해 주세요."


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def test_two_pages_are_the_same():
    assert _read(PAGES[0]) == _read(PAGES[1])


def _form(p):
    s = _read(p)
    sec = s[s.index('id="contact"'):]
    return sec[:sec.index("</form>")]


def test_form_without_script_does_not_put_fields_in_address_bar():
    assert '<form class="inq" id="inq" method="post"' in _form(PAGES[0])


def test_consent_says_items_purpose_period_and_refusal():
    sec = _form(PAGES[0])
    i = sec.index('id="inq-consent-d"')
    note = sec[i:sec.index("</p>", i)]
    for word in ("이름", "회사명", "연락처", "이메일", "관심 솔루션", "문의 내용",   # 받는 항목
                 "도입 문의 답변",                                                   # 쓰는 곳
                 "접수 후 6개월",                                                    # 보관 기간
                 "동의하지 않을 수 있으며", "메일이나 전화"):                         # 거부 안내
        assert word in note, word
    assert 'aria-describedby="inq-consent-d"' in sec
    assert "https://www.gowon.co.kr/privacy/" in sec


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 양식 흐름 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "inquiry_harness.js"), PAGES[0]],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_success_only_on_ok_true(runs):
    r = runs["ok"]
    assert r["msg"].startswith("문의가 접수되었습니다")
    assert r["resets"] == 1
    b = r["body"]
    assert (b["service"], b["consent"], b["src"]) == ("aicc", True, "aicc.gowon.co.kr")
    assert b["website"] == ""


def test_server_refusal_says_not_received_and_keeps_text(runs):
    r = runs["rejected"]
    assert r["msg"].startswith("접수되지 않았습니다") and ALT in r["msg"]
    assert (r["resets"], r["name"], r["tel"]) == (0, "홍길동", "010-1234-5678")
    assert r["disabled"] is False                        # 다시 보낼 수 있다


def test_each_refusal_reason_has_its_own_hint(runs):
    assert "연락처 형식" in runs["why_tel"]["msg"]
    assert "이메일 형식" in runs["why_mail"]["msg"]
    assert "여러 번" in runs["why_rate"]["msg"] and ALT in runs["why_rate"]["msg"]


def test_no_answer_is_not_called_a_failure(runs):
    """8초 초과·끊김·이상한 답은 접수됐을 수도 있다 — 「접수되지 않았습니다」라고 단정하지 않는다."""
    for k in ("timeout", "network", "not_json", "late_ok"):
        r = runs[k]
        assert r["msg"].startswith("접수 여부를 확인하지 못했습니다"), k
        assert "접수되지 않았습니다" not in r["msg"], k
        assert ALT in r["msg"], k
        assert (r["resets"], r["name"]) == (0, "홍길동"), k
    assert 8000 in runs["timeout"]["timers"]


def test_bad_phone_is_caught_before_sending(runs):
    assert runs["bad_tel"]["calls"] == 0
    assert "8~15자리" in runs["bad_tel"]["msg"]


def test_double_click_sends_once(runs):
    assert runs["double"]["calls"] == 1
