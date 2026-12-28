# -*- coding: utf-8 -*-
"""C35 A/B 화면의 프롬프트 「저장, 적용」이 봇에 적용됐다고 알리지 않기.

실행: python -m pytest tests/test_console_abtest_honest.py -q
고치기 전: 「저장, 적용」 단추가 「프롬프트 저장, 적용됨」, 변형 단추가 「운영 변형: B」와 「현재 운영: 변형 B」를
보였지만 ABTEST 프롬프트는 /api/chat 으로 가지 않아 테스트 통화와 실제 통화의 봇 답에 쓰인 적이 없다.
브라우저 저장 실패도 삼켰고, 저장된 변형 값이 A·B 가 아니면 화면 그리기가 예외로 멈췄다.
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


def _run(mode, body, stored=None):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    s = _src()
    code = (_cut(s, "function _lsSave(", "function _lsToast(") + _cut(s, "function abLoadPrompts(", " return why;}"))
    js = r"""
const toasts=[];function toast(t){toasts.push(t);}
const LANG='ko';const MODE=%s;const store=Object.assign({},%s);
const localStorage={getItem:(k)=>Object.prototype.hasOwnProperty.call(store,k)?store[k]:null,
  setItem:(k,v)=>{if(MODE==='quota'){const e=new Error('q');e.name='QuotaExceededError';throw e;}store[k]=String(v);}};
const els={abNameA:{value:''},abPromptA:{value:''},abNameB:{value:''},abPromptB:{value:''},abActive:{textContent:''},
  abActA:{classList:{toggle(){}}},abActB:{classList:{toggle(){}}}};
const document={getElementById:(i)=>els[i]||null};
var ABTEST={active:'B',A:{name:'A안',prompt:'pa'},B:{name:'B안',prompt:'pb'}};function renderAbtest(){}
""" % (json.dumps(mode), json.dumps(stored or {}, ensure_ascii=False)) + code + body + r"""
process.stdout.write(JSON.stringify({toasts,store,active:els.abActive.textContent,cur:ABTEST.active}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_save_says_browser_only_not_applied():
    r = _run("ok", "abLoadPrompts();els.abPromptA.value='새 프롬프트';abSavePrompts();abSetActive('A');")
    assert r["toasts"] == ["프롬프트를 이 브라우저에 저장했습니다. 봇 답에는 쓰이지 않습니다(시연)",
                           "변형 A 선택(시연, 봇 답에는 쓰이지 않음)"]
    assert r["active"] == "선택: 변형 A (A안), 봇 답에는 쓰이지 않음"
    saved = json.loads(r["store"]["cb_abtest"])
    assert saved["ap"] == "새 프롬프트" and saved["act"] == "A"
    joined = " ".join(r["toasts"]) + r["active"]
    assert "적용됨" not in joined and "운영" not in joined


def test_save_failure_is_reported():
    r = _run("quota", "abLoadPrompts();abSavePrompts();abSetActive('A');")
    assert r["toasts"][0] == ("프롬프트를 저장하지 못했습니다. 브라우저 저장 공간이 꽉 찼습니다. "
                              "이 화면에는 반영했지만 새로고침하면 사라집니다")
    assert r["toasts"][1].startswith("변형 A 선택(시연, 봇 답에는 쓰이지 않음). 브라우저에 저장하지 못했습니다.")
    assert "cb_abtest" not in r["store"]


def test_bad_stored_variant_does_not_break_screen():
    for act in ("C", "", None, 1, "__proto__"):
        stored = {"cb_abtest": json.dumps({"an": "x", "ap": "y", "act": act})}
        r = _run("ok", "abLoadPrompts();abSetActive('Z');", stored=stored)
        assert r["cur"] == "B", act
        assert r["active"] == "선택: 변형 B (B안), 봇 답에는 쓰이지 않음", act
        assert r["toasts"] == [], act                     # A·B 가 아닌 값은 아무것도 하지 않음


def test_screen_labels_and_prompt_is_not_sent():
    s = _src()
    assert ">저장, 적용<" not in s and "적용 변형 <" not in s
    assert "테스트 통화와 실제 통화의 봇 답에는 쓰이지 않습니다" in s
    # 봇 요청(api 함수)이 ABTEST 프롬프트를 보내지 않는다는 사실이 바뀌면 이 시험과 문구를 함께 고친다
    for ln in s.splitlines():
        if "fetch(" in ln or "/api/chat" in ln:
            assert not re.search(r"ABTEST|abPrompt|cb_abtest", ln), ln[:120]
