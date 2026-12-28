# -*- coding: utf-8 -*-
"""C28 NLU 재학습, RAG 재색인 시연이 끝날 때 지표를 무작위로 올리지 않기.

실행: python -m pytest tests/test_console_demo_no_fake_gain.py -q
고치기 전: nluTrain 은 성능 지표(NLUPERF, 의도별 정확도)를 무작위로 올리고 「재학습 완료, 성능 향상 반영」,
ragReindex 는 문서 수를 12~51건 무작위로 늘리고 재현율과 정밀도를 1씩 올렸다. 실제 학습과 색인은 없다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")


def _cut(s, start, end_marker):
    a = s.index(start)
    b = s.index(end_marker, a)
    b = s.index("\n", b)
    return s[a:b] + "\n"


@pytest.fixture(scope="module")
def run():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    with open(ADMIN, encoding="utf-8") as f:
        s = f.read()
    code = _cut(s, "function nluTrain(", "var NLU_TRAIN_DONE=") + \
        _cut(s, "function ragReindex(", "var RAG_REINDEX_DONE=")
    js = r"""
const toasts=[];function toast(t){toasts.push(t);}
const LANG='ko';const window={};
const timers=[];function setInterval(f){timers.push(f);return timers.length;}function clearInterval(){}
const st={textContent:''};const document={getElementById:(i)=>i==='ragStatus'?st:null};
let NLUPERF=[91,88,85];const INTENTS=[{acc:90},{acc:0},{acc:97}];
let drawn=0;function rNlu(){drawn++;}function renderNluData(){drawn++;}
const RAG={docs:1284,recall:92,prec:89,ms:180};function renderRag(){drawn++;}
""" + code + r"""
Math.random=()=>0.99;
nluTrain();for(let i=0;i<10;i++)timers[0]();
ragReindex();for(let i=0;i<10;i++)timers[1]();
process.stdout.write(JSON.stringify({perf:NLUPERF,acc:INTENTS.map(x=>x.acc),rag:RAG,toasts,st:st.textContent,drawn}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


@pytest.fixture(scope="module")
def sllm():
    """C30 sLLM 파인튜닝 시연: 끝나도 채택률을 바꾸지 않고, 피드백이 학습에 쓰인다고 말하지 않는다."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    with open(ADMIN, encoding="utf-8") as f:
        s = f.read()
    code = _cut(s, "function sllmFeedback(", "function sllmFeedback(") + \
        _cut(s, "function sllmTrain(", "var SLLM_TRAIN_DONE=")
    js = r"""
const toasts=[];function toast(t){toasts.push(t);}
const window={};const timers=[];function setInterval(f){timers.push(f);return timers.length;}function clearInterval(){}
const els={ftEpoch:{value:'3'},ftModel:{value:'ko-sLLM'},ftMode:{value:'LoRA'},ftBar:{style:{}},ftStatus:{textContent:''},
  sllmAdopt:{textContent:'91%'},sllmFb:{textContent:''}};
const document={getElementById:(i)=>els[i]||null};function mkLine(){}
const sllmFb={up:0,down:0};
""" + code + r"""
sllmFeedback(true);
sllmTrain();for(let i=0;i<40;i++)timers[0]();
process.stdout.write(JSON.stringify({adopt:els.sllmAdopt.textContent,status:els.ftStatus.textContent,fb:els.sllmFb.textContent,toasts}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_sllm_train_does_not_change_adoption(sllm):
    done = "파인튜닝 절차 시연을 마쳤습니다. 이 화면에서는 실제 학습과 저장을 하지 않아 채택률은 바뀌지 않습니다."
    assert sllm["adopt"] == "91%"
    assert sllm["status"] == done and sllm["toasts"][-1] == done
    joined = " ".join(sllm["toasts"]) + sllm["status"]
    assert "향상" not in joined and "스냅샷 저장" not in joined


def test_sllm_feedback_is_not_said_to_retrain(sllm):
    assert sllm["fb"] == "피드백 누적 1, 0 (이 화면에서만 셈, 학습에 쓰이지 않음)"
    assert "RLHF" not in sllm["fb"]


def _sllm_epoch(value):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    with open(ADMIN, encoding="utf-8") as f:
        s = f.read()
    code = _cut(s, "function sllmTrain(", "var SLLM_TRAIN_DONE=")
    js = r"""
const toasts=[];function toast(t){toasts.push(t);}
const window={};const timers=[];function setInterval(f){timers.push(f);return timers.length;}function clearInterval(){}
const els={ftEpoch:{value:%s},ftModel:{value:'ko-sLLM'},ftMode:{value:'LoRA'},ftBar:{style:{}},ftStatus:{textContent:''},
  sllmAdopt:{textContent:'91%%'}};
const document={getElementById:(i)=>els[i]||null};function mkLine(){}
""" % json.dumps(value) + code + r"""
sllmTrain();
const first=els.ftStatus.textContent;let ticks=0;
while(ticks<1000&&els.ftStatus.textContent!==SLLM_TRAIN_DONE){timers[0]();ticks++;}
process.stdout.write(JSON.stringify({first,ticks,width:els.ftBar.style.width,toasts}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_c30_review_epoch_is_clamped_to_1_to_20():
    """C30 다시 봄: 입력칸 min·max 는 직접 친 값을 막지 않는다. -3, 0, 999, 빈 값, 글자."""
    for value, epoch in (("-3", 1), ("0", 3), ("999", 20), ("", 3), ("abc", 3), ("5", 5)):
        r = _sllm_epoch(value)
        assert r["first"] == "학습 절차 시연 시작, ko-sLLM / LoRA / Epoch %d" % epoch, value
        assert r["ticks"] == epoch * 10, value
        assert r["width"] == "100%", value


def test_c28_c30_review_start_messages_say_demo(run, sllm):
    assert "재학습 절차 시연 시작, 5모델 앙상블" in run["toasts"]
    assert not any(t.startswith("학습 중") for t in run["toasts"])
    assert "재색인 절차 시연 시작" in run["toasts"]
    assert "파인튜닝 절차 시연 시작, ko-sLLM" in sllm["toasts"]


def test_c28_review_deploy_does_not_claim_a_request_was_sent():
    with open(ADMIN, encoding="utf-8") as f:
        s = f.read()
    body = _cut(s, "function nluDeploy(", "function nluDeploy(")
    assert "요청했습니다" not in body and "requested" not in body
    assert "배포 승인 요청을 보내지 않았습니다" in body


def test_nlu_numbers_do_not_change(run):
    assert run["perf"] == [91, 88, 85]
    assert run["acc"] == [90, 0, 97]
    assert "성능 향상" not in " ".join(run["toasts"])
    assert "재학습 절차 시연을 마쳤습니다. 이 화면에서는 실제 학습을 하지 않아 성능 지표는 바뀌지 않습니다." in run["toasts"]


def test_rag_numbers_do_not_change(run):
    assert run["rag"] == {"docs": 1284, "recall": 92, "prec": 89, "ms": 180}
    # C33(12-29): 상태 칸이 측정한 값처럼 보이지 않게 「샘플 수치」 표시를 남긴다(예전 기대값 「시연 완료」)
    assert run["st"] == "샘플 수치, 시연 완료"
    assert run["toasts"][-1] == "재색인 절차 시연을 마쳤습니다. 이 화면에서는 실제 색인을 하지 않아 문서 수와 지표는 바뀌지 않습니다."
    assert run["drawn"] >= 3                           # 화면은 그대로 다시 그린다
