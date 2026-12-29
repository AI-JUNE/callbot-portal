# -*- coding: utf-8 -*-
"""C33 AI·검색(RAG) 화면의 숫자에 샘플 표시, 검색 후보 점수를 만든 값으로 보이지 않기.

실행: python -m pytest tests/test_console_rag_sample.py -q
고치기 전: 색인 문서 1,284, 재현율 92%, 정밀도 89%, 180ms 카드와 상태 「정상」에 샘플 표시가 없고,
알림에 「RAG 재현율 92%, 재색인 권장」이 떴다. ragRank 의 후보 점수는 낱말 일치 비율에
제목 글자 수(e[0].length%7)를 더한 값인데 「하이브리드 BM25+벡터 스코어」라고 적고 0.xxx 로 보였다.
"""
import json
import os
import re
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


def _node(js):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def _rank(query, kb, topk=5):
    s = _src()
    code = _line(s, "function _kbEsc(") + _cut(s, "function ragRank(", "var box=document.getElementById('ragRankBox')")
    js = r"""
const els={kmsq:{value:%s},ragTopK:{value:%s},ragRankBox:{innerHTML:''}};
const document={getElementById:(i)=>els[i]||null};
const KB=%s;
""" % (json.dumps(query), json.dumps(str(topk)), json.dumps(kb, ensure_ascii=False)) + code + r"""
ragRank();
process.stdout.write(JSON.stringify({html:els.ragRankBox.innerHTML}));
"""
    return _node(js)["html"]


KB = [
    ["아주 긴 제목의 배송 안내 문서입니다", "배송은 2일 걸립니다"],
    ["환불 기준", "불량이면 환불됩니다"],
    ["불량 환불 절차", "불량 상품은 환불 접수 후 수거합니다"],
    ["교환", "교환은 7일 안에"],
]


def _rows(html):
    return re.findall(r'<span>(\d+)\. (.*?)</span><span class="tag (\w+)">(.*?)</span>', html)


def test_rank_counts_matching_words_only():
    html = _rank("불량이면 환불되나요?", KB, 4)
    assert "BM25" not in html and "벡터" not in html
    assert "입력한 낱말이 들어 있는 정도, 시연 계산" in html
    assert not re.search(r"\d\.\d{3}", html)              # 소수 셋째 자리 점수 없음
    rows = _rows(html)
    assert [r[1] for r in rows] == ["환불 기준", "아주 긴 제목의 배송 안내 문서입니다", "불량 환불 절차", "교환"]
    assert rows[0][3] == "낱말 1/2" and rows[0][2] == "pos"
    assert rows[1][3] == "낱말 0/2" and rows[1][2] == "neg"


def test_title_length_does_not_change_order():
    """제목 글자 수만 다른 두 문서: 예전에는 길이%7 로 순서가 바뀌었다. 이제 같은 일치 수면 목록 순서."""
    kb = [["환불 A", "환불"], ["환불 안내 문서 BBBBBB", "환불"]]
    rows = _rows(_rank("환불", kb, 2))
    assert [r[1] for r in rows] == ["환불 A", "환불 안내 문서 BBBBBB"]
    assert all(r[3] == "낱말 1/1" for r in rows)


def test_rank_escapes_titles_and_handles_odd_input():
    kb = [['<img src=x onerror="alert(1)">', "환불"], [12345, None]]
    html = _rank("환불", kb, 5)
    assert "<img" not in html and "&lt;img" in html
    # 기호만 친 검색어도 0/0 이 아니라 그 글자 그대로 센다
    html = _rank("???", KB, 2)
    assert "/0" not in html and "낱말 0/1" in html


def test_topk_is_bounded():
    """C33 다시 봄: 직접 친 -3 은 「Top--3」과 끝 3개가 빠진 목록, 큰 값은 상한 없음이었다."""
    kb = [["문서 %d" % i, "환불"] for i in range(30)]
    html = _rank("환불", kb, -3)
    assert "Top--" not in html and "Top-1 " in html and len(_rows(html)) == 1
    html = _rank("환불", kb, 999)
    assert "Top-20 " in html and len(_rows(html)) == 20
    html = _rank("환불", kb, "abc")
    assert "Top-5 " in html and len(_rows(html)) == 5


def _js_line(start):
    return _line(_src(), start)


def test_rule_keyword_and_reason_names_are_escaped():
    """C34 다시 봄: 직접 친 경보 키워드와 사유명·대분류가 이스케이프 없이 표에 들어가 태그가 돌았다."""
    s = _src()
    code = (_js_line("function _kbEsc(") + _js_line("function _ruleMatch(")
            + _js_line("function renderRules(")
            + s[s.index("function renderReason("):s.index("function reasonToggle(")])
    js = r"""
const els={ruleBody:{innerHTML:''},reasonBody:{innerHTML:''},reasonQ:{value:''}};
const document={getElementById:(i)=>els[i]||null,querySelectorAll:()=>[]};
var ALERT_RULES=[{kw:'<img src=x onerror="alert(1)">',lv:'경고',on:true}];
var REASONS=[{code:'R-1001',cat:'<b>대</b>',name:'<script>x</script>',type:'인바운드',cnt:0,on:true}];
""" + code + r"""
renderRules();renderReason();
process.stdout.write(JSON.stringify({r:els.ruleBody.innerHTML,s:els.reasonBody.innerHTML}));
"""
    out = _node(js)
    assert "<img" not in out["r"] and "&lt;img" in out["r"]
    assert "<script>" not in out["s"] and "&lt;script&gt;" in out["s"] and "&lt;b&gt;대" in out["s"]


def test_version_list_survives_non_array_storage():
    """C34 다시 봄: 저장된 버전 값이 배열이 아니면(문자열 등) 목록을 그리다 예외로 멈췄다."""
    s = _src()
    code = _js_line("function _scnKey(") + s[s.index("function scnVersions("):s.index("function scnDiffOpen(")]
    for stored in ('"abc"', '{"a":1}', '[1,null,"x"]', 'null'):
        js = r"""
var toasts=[];function toast(m){toasts.push(m);}var LANG='ko',curScn='refund';
const localStorage={getItem:()=>%s,setItem:()=>{}};
function prompt(){return null;}
""" % json.dumps(stored) + code + r"""
scnVersions();
process.stdout.write(JSON.stringify(toasts));
"""
        assert _node(js) == ["저장된 버전이 없습니다"], stored


def test_cards_and_status_say_sample():
    s = _src()
    row = _line(s, '<div class="kpis k4" style="margin:14px 18px 0"><div class="kpi"><div class="l">색인 문서')
    assert '<div class="s" id="ragStatus">샘플 수치</div>' in row
    assert ">정상<" not in row
    for sub in ("샘플 수치, 재현율", "샘플 수치, 정밀도", "샘플 수치, 검색"):
        assert '<div class="s">%s</div>' % sub in row


def test_notification_is_marked_sample_and_does_not_recommend():
    s = _src()
    code = _line(s, "function _notiAgo(") + _cut(s, "function _notiItems(", " return items;}")
    js = r"""
var _notiBorn={};const RAG={docs:1284,recall:92,prec:89,ms:180};
""" + code + r"""
process.stdout.write(JSON.stringify(_notiItems().map(x=>x[0])));
"""
    items = _node(js)
    rag = [x for x in items if "RAG" in x]
    assert rag == ["RAG 재현율 92%(샘플 수치, 측정 아님)"]
    assert not any("재색인 권장" in x for x in items)
