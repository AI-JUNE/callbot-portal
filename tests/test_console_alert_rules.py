# -*- coding: utf-8 -*-
"""C40 콘솔 경보 화면이 재지 않은 건수를 감지했다고 하지 않기.

재현(고치기 전): `_ruleMatch` 가 욕설 2, 소송 1, 해지 3 을 박아 두어 통화가 0건이어도 그 수가,
「해지」 통화가 5건이어도 3 이 나왔다. 규칙 테스트는 그 수를 알림 이력에 「키워드 감지」로 쌓았고,
실시간 알림(`alertTick`)은 정해 둔 문장을 무작위로 띄웠다. `alertCat` 의 정규식은 빈 대안뿐이라
모든 알림이 「경고」였다.

실행: python -m pytest tests/test_console_alert_rules.py -q
노드로 페이지 함수를 가짜 DOM 으로 돌린다(네트워크 없음).
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")


def _src():
    with open(ADMIN, encoding="utf-8") as f:
        return f.read()


def _line(s, start):
    a = s.index(start)
    return s[a:s.index("\n", a)] + "\n"


def _cut(s, start, end_marker):
    a = s.index(start)
    b = s.index(end_marker, a)
    b = s.index("\n", b)
    return s[a:b] + "\n"


def _run(calllog, rules, body):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    s = _src()
    code = (_line(s, "function _kbEsc(") + _line(s, "function _ruleMatch(") + _line(s, "function renderRules(")
            + _cut(s, "function alertRuleTest(", "toast(hits.length?") + _line(s, "function alertCat(")
            + _cut(s, "function renderAlerts(", "el.innerHTML=rows.length") + _line(s, "function alertTick("))
    js = r"""
const toasts=[];function toast(t){toasts.push(t);}
const els={ruleBody:{innerHTML:''},alertsBody:{innerHTML:''}};
const document={getElementById:(i)=>els[i]||null};
var CALLLOG=%s;
var ALERT_RULES=%s;
var NOTI_LOG=[];var alertsF='전체';var alertsOn=true;var curView='alerts';
var ALERT_EVENTS=['상담사 전환 발생'];
function renderNoti(){}
""" % (json.dumps(calllog, ensure_ascii=False), json.dumps(rules, ensure_ascii=False)) + code + body + r"""
process.stdout.write(JSON.stringify({toasts,noti:NOTI_LOG,rules:els.ruleBody.innerHTML,alerts:els.alertsBody.innerHTML}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


RULES = [{"kw": "욕설", "lv": "경고", "on": True}, {"kw": "소송", "lv": "경고", "on": True},
         {"kw": "해지", "lv": "정보", "on": True}]


def _log(*names):
    return [{"scn": n, "cat": "업무"} for n in names]


def test_no_fixed_counts_when_history_has_no_match():
    r = _run(_log("예약변경", "포인트"), RULES, "renderRules();alertRuleTest();")
    assert "2건" not in r["rules"] and "1건" not in r["rules"] and "3건" not in r["rules"]
    assert r["rules"].count("0건") == 3
    assert r["noti"] == []
    assert r["toasts"] == ["통화 이력의 업무·시나리오 이름에 맞는 키워드가 없습니다."]


def test_counts_what_is_in_history():
    r = _run(_log(*(["해지"] * 5 + ["예약변경"])), RULES, "renderRules();alertRuleTest();")
    assert "5건" in r["rules"]
    assert len(r["noti"]) == 1
    n = r["noti"][0]
    assert n["msg"].startswith("규칙 테스트:") and "5건" in n["msg"] and "감지" not in n["msg"]
    assert n["lv"] == "정보"
    assert r["toasts"] == ["규칙 테스트: 해지(5)"]


def test_empty_history_says_not_yet():
    r = _run([], RULES, "renderRules();alertRuleTest();")
    assert r["rules"].count("아직 없음") == 3 and "건<" not in r["rules"]
    assert r["noti"] == []
    assert r["toasts"] == ["통화 이력이 아직 없어 셀 수 없습니다."]


def test_no_active_rule():
    r = _run(_log("해지"), [{"kw": "해지", "lv": "정보", "on": False}], "alertRuleTest();")
    assert r["noti"] == [] and "켜 둔 규칙이 없습니다" in r["toasts"][0]


def test_random_alert_is_marked_example_and_level_is_kept():
    r = _run(_log("해지"), [{"kw": "해지", "lv": "경고", "on": True}],
             "alertTick();alertRuleTest();alertsF='정보';renderAlerts();var a=els.alertsBody.innerHTML;"
             "alertsF='경고';renderAlerts();els.alertsBody.innerHTML=a+'||'+els.alertsBody.innerHTML;")
    info, warn = r["alerts"].split("||")
    assert "[예시] 상담사 전환 발생" in info and "규칙 테스트" not in info
    assert "규칙 테스트" in warn and "[예시]" not in warn


def test_keyword_html_is_escaped_in_alert_list():
    r = _run(_log("<img src=x onerror=alert(1)>"), [{"kw": "<img", "lv": "경고", "on": True}],
             "alertRuleTest();renderAlerts();")
    assert "<img" not in r["alerts"] and "&lt;img" in r["alerts"]


def test_hint_states_facts():
    s = _src()
    assert "실시간 감지에 사용됩니다" not in s
    assert "규칙은 실제 통화 감지에 아직 쓰이지 않습니다" in s
    assert "if(kw==='욕설')n=2" not in s
