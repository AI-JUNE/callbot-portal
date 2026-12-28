# -*- coding: utf-8 -*-
"""C27 테스트 통화 화면의 음성 인식 정확도 칸에 측정하지 않은 숫자를 그리지 않기.

실행: python -m pytest tests/test_console_stt_unmeasured.py -q
고치기 전: `updateAssist` 가 96~99% 무작위 값을, 녹음 두 경로(정밀 녹음, 통화 녹음)가 인식 결과를
받기도 전에 99% 를 그렸다. 측정한 값이 없으므로 「측정 안 함」으로 둔다.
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


def test_no_made_up_accuracy_is_written():
    s = _src()
    assert "96+Math.floor(Math.random()" not in s
    # aStt 칸에 숫자 % 를 넣는 코드가 없다
    assert not re.search(r"getElementById\('aStt'\)[^;]*;\s*if\(_se\)_se\.textContent='\d", s)
    assert not re.search(r"aSttBar'\)[^;]*;\s*if\(_sb\)_sb\.style\.width='[1-9]", s)
    assert s.count("sttUnmeasured();") == 3           # 테스트 통화 한 턴, 정밀 녹음, 통화 녹음


def test_initial_label_says_not_measured():
    s = _src()
    m = re.search(r'<span class="tag (\w+)" id="aStt">([^<]*)</span>', s)
    assert m and m.group(2) == "측정 안 함"
    assert m.group(1) != "pos"                         # 좋은 값처럼 초록으로 보이지 않게
    assert 'id="aSttBar" style="width:0%' in s


def test_helper_sets_text_and_empty_bar():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    s = _src()
    a = s.index("function sttUnmeasured(")
    b = s.index("\nfunction updateAssist(", a)
    js = ("const els={aStt:{textContent:'97%'},aSttBar:{style:{width:'97%'}}};"
          "const document={getElementById:(i)=>els[i]||null};" + s[a:b] +
          "\nsttUnmeasured();process.stdout.write(JSON.stringify([els.aStt.textContent,els.aSttBar.style.width]));"
          "\nels.aStt=null;els.aSttBar=null;sttUnmeasured();")   # 칸이 없는 화면에서도 오류 없음
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    assert json.loads(out.stdout.decode("utf-8")) == ["측정 안 함", "0%"]
