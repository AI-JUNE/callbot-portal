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
    # C23: 접수 서버(home.js parseLead)는 0으로 시작하는 9~11자리만 받는다
    assert "0으로 시작하는 9~11자리" in runs["bad_tel"]["msg"]


# ---- C23: 접수 서버 기준과 같게 검사(말없이 잘리거나 번호가 버려지지 않게) ----

def test_country_code_is_turned_into_zero(runs):
    for k, want in (("tel_plus82", "01012345678"), ("tel_82", "01012345678"),
                    ("tel_0082", "01012345678"), ("tel_plus82_seoul", "021234567")):
        r = runs[k]
        assert r["calls"] == 1, k
        assert r["body"]["tel"] == want, k


def test_domestic_numbers_still_go(runs):
    assert runs["tel_seoul9"]["calls"] == 1 and runs["tel_seoul9"]["body"]["tel"] == "021234567"
    assert runs["mail_only"]["calls"] == 1 and runs["mail_only"]["body"]["tel"] == ""


def test_numbers_server_drops_are_stopped_even_with_mail(runs):
    """0507 안심번호, 1588 대표번호는 서버가 버린다. 이메일이 있어도 보내지 않고 까닭을 알린다."""
    r = runs["tel_0507_mail"]
    assert r["calls"] == 0 and "안심번호" in r["msg"] and "이메일로만" in r["msg"]
    r = runs["tel_1588_mail"]
    assert r["calls"] == 0 and "대표번호" in r["msg"] and "이메일로만" in r["msg"]
    r = runs["tel_1588"]
    assert r["calls"] == 0 and "대표번호" in r["msg"] and "이메일로만" not in r["msg"]
    r = runs["tel_short_mail"]
    assert r["calls"] == 0 and "9~11자리" in r["msg"]


@pytest.mark.parametrize("ok_key,over_key,label,limit", [
    ("msg_1000", "msg_1001", "문의 내용", "1,000"),
    ("name_30", "name_31", "이름", "30"),
    ("shop_60", "shop_61", "회사명", "60"),
    ("mail_100", "mail_101", "이메일", "100"),
])
def test_length_limit_same_as_server(runs, ok_key, over_key, label, limit):
    assert runs[ok_key]["calls"] == 1, ok_key
    r = runs[over_key]
    assert r["calls"] == 0, over_key
    assert r["msg"].startswith(label + "은 " + limit + "자까지"), r["msg"]


def test_long_message_is_kept_in_the_box(runs):
    r = runs["msg_1001"]
    assert r["msgField"] == "가" * 1001                  # 지우거나 자르지 않는다
    assert "1,001자" in r["msg"]


def test_length_counts_like_server(runs):
    """서버는 앞뒤 빈칸을 지운 뒤 센다 — 앞뒤 빈칸 때문에 1,000자 글을 막지 않는다."""
    assert runs["msg_1000_pad"]["calls"] == 1


def test_review_edge_cases(runs):
    """다시 봄(C23): 숫자 없는 연락처는 이메일이 있어도 막고 이메일로만 보내는 길을 알린다.
    「+82 010-…」처럼 0을 남겨 쓴 꼴도 01012345678 로 보낸다. 글자 수는 서버(자바스크립트
    slice)와 같은 단위로 세어 이모지 하나를 2로 센다 — 화면이 통과시킨 이름이 서버에서 잘리지 않는다."""
    r = runs["tel_words_mail"]
    assert r["calls"] == 0 and "9~11자리" in r["msg"] and "이메일로만" in r["msg"]
    r = runs["tel_plus82_zero"]
    assert r["calls"] == 1 and r["body"]["tel"] == "01012345678"
    assert runs["name_emoji_30"]["calls"] == 1
    assert runs["name_emoji_31"]["calls"] == 0 and "지금 31자" in runs["name_emoji_31"]["msg"]


def test_no_maxlength_that_cuts_pasted_text():
    for p in PAGES:
        sec = _form(p)
        for name in ('name="name"', 'name="shop"', 'name="tel"', 'name="mail"', 'name="msg"'):
            i = sec.index(name)
            tag = sec[sec.rindex("<", 0, i):sec.index(">", i)]
            assert "maxlength" not in tag, (p, name)


def test_double_click_sends_once(runs):
    assert runs["double"]["calls"] == 1
