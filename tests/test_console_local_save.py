# -*- coding: utf-8 -*-
"""C34 콘솔이 브라우저 저장(localStorage)에 실패했는데 저장했다고 알리지 않기.

실행: python -m pytest tests/test_console_local_save.py -q
고치기 전(재현): scnSaveVer 는 setItem 이 QuotaExceededError 를 내도 「시나리오 버전 저장 (1개 보관)」,
saveCKpi, saveRules, saveReasons 는 try{...}catch(e){} 로 실패를 삼켜 「규칙 추가」 등만 보였다.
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


def _run(mode, body, stored=None):
    """mode: ok | quota | quota_code | security. body: 실행할 JS. stored: 미리 넣어 둘 저장값."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    s = _src()
    code = (_cut(s, "function _scnKey(", "function _lsToast(") + _cut(s, "function scnSaveVer(", "toast('시나리오 버전 저장 (")
            + _line(s, "function kpiAdd(") + _line(s, "function kpiDel(") + _line(s, "function saveCKpi(")
            + _line(s, "function alertRuleAdd(") + _line(s, "function ruleToggle(") + _line(s, "function ruleDel(")
            + _line(s, "function saveRules(")
            + _line(s, "function reasonToggle(") + _line(s, "function reasonAdd(") + _line(s, "function saveReasons("))
    js = r"""
const toasts=[];function toast(t){toasts.push(t);}
const LANG='ko';const MODE=%s;
const store=Object.assign({},%s);
const localStorage={getItem:(k)=>Object.prototype.hasOwnProperty.call(store,k)?store[k]:null,
  setItem:(k,v)=>{
    if(MODE==='quota'){const e=new Error('quota');e.name='QuotaExceededError';throw e;}
    if(MODE==='quota_code'){const e=new Error('q');e.name='Error';e.code=22;throw e;}
    if(MODE==='security'){const e=new Error('denied');e.name='SecurityError';e.code=18;throw e;}
    store[k]=String(v);}};
const els={ruleKw:{value:'환불'},ruleLv:{value:'high'},kpiSel:{value:''}};
const document={getElementById:(i)=>els[i]||{value:''},querySelector:()=>null};
var curScn='refund';const SCN={refund:{flow:[1],edge:[],script:'s'}};
var CKPI=[],ALERT_RULES=[{kw:'욕설',lv:'high',on:true}],REASONS=[{code:'R-1000',cat:'기타',name:'문의',on:true}];
function renderCKpi(){}function renderRules(){}function renderReason(){}
var _prompts=['신규 사유','기타'];function prompt(){return _prompts.shift();}
""" % (json.dumps(mode), json.dumps(stored or {}, ensure_ascii=False)) + code + body + r"""
process.stdout.write(JSON.stringify({toasts,store,rules:ALERT_RULES.length,reasons:REASONS.length}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_scenario_version_saved_says_count():
    r = _run("ok", "scnSaveVer();scnSaveVer();")
    assert r["toasts"] == ["시나리오 버전 저장 (1개 보관)", "시나리오 버전 저장 (2개 보관)"]
    assert len(json.loads(r["store"]["cb_scnver_refund"])) == 2


def test_scenario_version_keeps_ten():
    r = _run("ok", "for(let i=0;i<12;i++)scnSaveVer();")
    assert r["toasts"][-1] == "시나리오 버전 저장 (10개 보관)"
    assert len(json.loads(r["store"]["cb_scnver_refund"])) == 10


@pytest.mark.parametrize("mode,why", [
    ("quota", "브라우저 저장 공간이 꽉 찼습니다"),
    ("quota_code", "브라우저 저장 공간이 꽉 찼습니다"),
    ("security", "이 브라우저에서는 저장이 막혀 있습니다(개인 정보 보호 모드 등)"),
])
def test_scenario_version_failure_is_reported(mode, why):
    old = json.dumps([{"ts": "어제", "data": "{}"}] * 3)
    r = _run(mode, "scnSaveVer();", stored={"cb_scnver_refund": old})
    assert r["toasts"] == ["시나리오 버전을 저장하지 못했습니다. " + why + ". 앞서 보관한 버전은 그대로입니다"]
    assert "보관)" not in r["toasts"][0]
    assert r["store"]["cb_scnver_refund"] == old            # 앞서 보관한 것은 그대로


def test_broken_stored_versions_do_not_crash():
    r = _run("ok", "scnSaveVer();", stored={"cb_scnver_refund": '{"not":"list"}'})
    assert r["toasts"] == ["시나리오 버전 저장 (1개 보관)"]


def test_settings_success_messages_unchanged():
    r = _run("ok", "ruleToggle(0);ruleDel(0);reasonToggle(0);reasonAdd();")
    assert r["toasts"] == ["규칙 삭제", "R-1000 미사용", "사유코드 추가: R-1001"]   # 켜고 끄기는 성공이면 조용히
    assert json.loads(r["store"]["cb_rules"]) == []
    assert len(json.loads(r["store"]["cb_reasons"])) == 2


def test_settings_failure_is_reported_and_screen_keeps_change():
    r = _run("quota", "ruleToggle(0);ruleDel(0);reasonToggle(0);reasonAdd();kpiDel(0);")
    tail = "브라우저에 저장하지 못했습니다. 브라우저 저장 공간이 꽉 찼습니다. 이 화면에는 반영했지만 새로고침하면 사라집니다"
    assert r["toasts"] == [tail, "규칙 삭제. " + tail, "R-1000 미사용. " + tail, "사유코드 추가: R-1001. " + tail, tail]
    assert r["rules"] == 0 and r["reasons"] == 2              # 화면 목록에는 반영
    assert "cb_rules" not in r["store"] and "cb_reasons" not in r["store"]


def test_save_helpers_return_reason_instead_of_swallowing():
    s = _src()
    for name in ("saveCKpi", "saveRules", "saveReasons"):
        body = _line(s, "function %s(" % name)
        assert "catch(e){}" not in body and "return _lsSave(" in body, name
