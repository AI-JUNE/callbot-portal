# -*- coding: utf-8 -*-
"""C41 운영 현황의 무작위 시연 통화를 실제 통화처럼 보이지 않기(12-29 작업자가 더함).

재현(고치기 전): 「현재 통화 현황」 표는 `monTick` 이 무작위로 만든 통화인데 「LIVE」, 「개인정보 자동 마스킹」으로
적혀 있었고, 「오늘 인입」 칸은 「실시간」이라 적힌 채 서버 값(`/api/ops_stats` 의 calls, data_source=demo)이나
샘플 값에 시연 통화가 생길 때마다 1씩 더해졌다(`monIn++`).

실행: python -m pytest tests/test_console_monitor_demo.py -q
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


def _cut(s, start, end_marker):
    a = s.index(start)
    b = s.index(end_marker, a)
    b = s.index("\n", b)
    return s[a:b] + "\n"


def test_demo_calls_do_not_raise_inbound_count():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    s = _src()
    code = _cut(s, "function monTick(", "renderMon();if(typeof updateActive")
    js = r"""
var monState=[],monIn=214,MON_NODES=['x'];var n=0;
Math.random=function(){return 0.01;};
function renderMon(){n++;}
""" + code + r"""
for(let i=0;i<50;i++)monTick();
process.stdout.write(JSON.stringify({monIn,len:monState.length,n}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    r = json.loads(out.stdout.decode("utf-8"))
    assert r["len"] > 0            # 시연 통화는 계속 생긴다(표는 그대로 움직인다)
    assert r["monIn"] == 214       # 인입 수는 그대로
    assert r["n"] == 50


def test_labels_say_demo_not_live():
    s = _src()
    a = s.index('<section id="view-monitor"')
    sec = s[a:s.index("</section>", a)]
    assert ">LIVE<" not in sec
    assert "개인정보 자동 마스킹, 2.5초 갱신" not in sec
    assert sec.count("시연 데이터(실제 통화 아님)") == 2
    assert '<div class="v" id="mIn">214</div><div class="s">샘플</div>' in sec


def test_agent_screen_says_demo():
    """C42: 상담사 화면의 무작위 콜 배정과 자동 답 메신저도 시연이라고 적는다."""
    s = _src()
    a = s.index('<section id="view-agents"')
    sec = s[a:s.index("</section>", a)]
    assert ">LIVE<" not in sec
    assert "시연 데이터(실제 통화 아님), 대기 콜을 대기 상담사에 자동 배정" in sec
    assert "관리자 메신저(시연, 상담사에게 실제로 보내지 않으며 답은 예시 문장)" in s


def test_no_live_badge_left_on_random_screens():
    """무작위로 움직이는 화면(운영 현황, 상담사)에 「LIVE」 표시가 남지 않는다."""
    s = _src()
    assert s.count('<span class="live">LIVE</span>') == 0


def test_agent_kpis_and_home_chart_not_called_realtime():
    """C42 다시 봄: 상담사 현황 KPI 는 시연 배정(agAssignTick)이 처리 건수와 상태를 무작위로 바꾸는데
    「실시간」, 「SLA 5분 이내」로 적혀 있었고, 홈의 시간대별 인입 그래프는 샘플 값을 사인파로 흔들면서
    「실시간 시각」 표시를 달았다. 시연, 샘플이라고 적는다."""
    s = _src()
    line = s[s.index("var sm=document.getElementById('agSummary')"):]
    line = line[:line.index("\n", line.index("sm.innerHTML="))]
    assert "실시간" not in line
    assert "SLA 5분 이내" not in line
    assert "샘플, 시연 배정 포함" in line
    assert "시연 배정 기준" in line
    home = s[s.index("function homeRefresh("):]
    home = home[:home.index("\n")]
    assert "textContent='실시간 '" not in home
    assert "textContent='샘플 '" in home


def test_agent_kpis_render_with_demo_labels():
    """상담사 KPI 를 실제로 그려 보고(가짜 DOM), 상담사가 모두 오프여도 0% 로 그려진다."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    s = _src()
    agents = s[s.index("const AGENTS=["):]
    agents = agents[:agents.index("\n")]
    code = _cut(s, "function renderAgents(", "sm.innerHTML=")
    js = r"""
var els={agrid:{innerHTML:''},agSummary:{innerHTML:''}};
var document={getElementById:function(i){return els[i]||null;}};
""" + agents.replace("const AGENTS", "var AGENTS") + "\n" + code + r"""
renderAgents();var a=els.agSummary.innerHTML;
AGENTS.forEach(function(x){x.s='off';});renderAgents();var b=els.agSummary.innerHTML;
process.stdout.write(JSON.stringify({a:a,b:b}));
"""
    out = subprocess.run([node, "-"], input=js.encode("utf-8"), capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    r = json.loads(out.stdout.decode("utf-8"))
    assert "시연 배정 기준" in r["a"] and "실시간" not in r["a"]
    assert ">0%<" in r["b"]


def test_bell_wait_count_says_demo():
    """C41 다시 봄: 종 알림의 대기 콜 수도 시연 표에서 센 값이라 그렇게 적는다."""
    s = _src()
    line = s[s.index("function _notiItems("):s.index("\n", s.index("function _notiItems("))]
    assert "건 발생'" not in line
    assert "(운영 현황 시연 표)" in line
