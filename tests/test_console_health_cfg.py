# -*- coding: utf-8 -*-
"""C44 홈 상태 배너가 서버 설정(대화 모델 키 있음 여부)을 본다.

실행: python -m pytest tests/test_console_health_cfg.py -q
admin.html 의 _healthCfgLoad, renderHealth 를 노드로 가짜 /api/health 응답과 함께 돌린다
(tests/console_health_cfg_harness.js). 서버와 모델은 부르지 않는다.
키가 없다고 확인된 때만 한 줄을 보이고, 못 읽거나 값이 애매하면 아무것도 단정하지 않는다.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
sys.path.insert(0, os.path.join(ROOT, "api"))


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 배너 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_health_cfg_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_home_entry_reads_health(runs):
    assert runs["nav"] is True
    assert runs["absent"]["urls"][0] == ["/api/health", "no-store"]


def test_key_absent_shows_one_line_and_keeps_pills(runs):
    a = runs["absent"]
    assert a["has"] and a["count"] == 1      # 주기 갱신으로 다시 그려도 한 줄만
    assert a["pills"] == 6                   # 기존 다섯 칸은 그대로
    assert a["calls"] == 1                   # 홈에 세 번 들어와도 한 번만 읽는다


def test_key_present_shows_nothing(runs):
    p = runs["present"]
    assert not p["has"] and p["pills"] == 5 and p["calls"] == 1


@pytest.mark.parametrize("case", ["missing_value", "string_false", "no_config", "not_ok_body",
                                  "http_500", "not_json", "offline", "null_body", "array_body"])
def test_unreadable_or_unclear_health_asserts_nothing(runs, case):
    r = runs[case]
    assert not r["has"] and r["pills"] == 5


def test_failed_read_retries_on_next_home_entry(runs):
    for case in ("http_500", "not_json", "offline"):
        assert runs[case]["state"] == ""     # 다음 홈 진입에 다시 읽는다
    r = runs["retry"]
    assert r["calls"] == 2 and r["has"] and r["state"] == "done"


def test_overlapping_home_entries_fetch_once(runs):
    assert runs["overlap"] == {"during": 1, "after": 1, "has": True}


def test_line_has_no_env_name_or_retry_words():
    with open(ADMIN, encoding="utf-8") as f:
        h = f.read()
    a = h.index("/* C44:")
    b = h.index("function renderMonGauge", a)
    seg = h[a:b]
    line = "대화 모델이 설정되지 않아 테스트 통화와 AI 분석이 동작하지 않습니다"
    assert line in seg
    for bad in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "다시 시도"):
        assert bad not in seg


def test_health_payload_contract(monkeypatch):
    """콘솔이 기대는 모양: config.google_key_present 가 bool, ok 는 True."""
    import health
    for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    p = health._payload("")
    assert p["ok"] is True and p["config"]["google_key_present"] is False
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert health._payload("")["config"]["google_key_present"] is True


def test_health_key_flag_matches_engine(monkeypatch):
    """GOOGLE_API_KEY 가 공백뿐이고 GEMINI_API_KEY 가 있으면 엔진은 키 없음(503)이다.
    예전 헬스는 이때 있음(True)이라 배너가 아무 말도 하지 않았다."""
    import health
    import _engine
    cases = [("", ""), ("  ", "x"), ("x", ""), ("", "x"), ("  ", ""), ("", "  ")]
    for g, m in cases:
        monkeypatch.setenv("GOOGLE_API_KEY", g)
        monkeypatch.setenv("GEMINI_API_KEY", m)
        flag = health._payload("")["config"]["google_key_present"]
        try:
            with pytest.MonkeyPatch.context() as mp:
                # 실제 요청은 보내지 않는다: 키 검사를 지나면 urlopen 에서 멈춘다
                mp.setattr(_engine.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("no net")))
                _engine._call("m", {})
            engine_has = True
        except _engine.ModelNotConfigured:
            engine_has = False
        except Exception:
            engine_has = True
        assert flag is engine_has, (g, m)
