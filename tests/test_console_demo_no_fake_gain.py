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


def test_nlu_numbers_do_not_change(run):
    assert run["perf"] == [91, 88, 85]
    assert run["acc"] == [90, 0, 97]
    assert "성능 향상" not in " ".join(run["toasts"])
    assert "재학습 절차 시연을 마쳤습니다. 이 화면에서는 실제 학습을 하지 않아 성능 지표는 바뀌지 않습니다." in run["toasts"]


def test_rag_numbers_do_not_change(run):
    assert run["rag"] == {"docs": 1284, "recall": 92, "prec": 89, "ms": 180}
    assert run["st"] == "시연 완료"
    assert run["toasts"][-1] == "재색인 절차 시연을 마쳤습니다. 이 화면에서는 실제 색인을 하지 않아 문서 수와 지표는 바뀌지 않습니다."
    assert run["drawn"] >= 3                           # 화면은 그대로 다시 그린다
