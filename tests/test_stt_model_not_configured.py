# -*- coding: utf-8 -*-
"""C43 다시 봄(12-29): 음성 인식(/api/stt, /api/speech)도 키가 없으면 설정 문제로 알린다.

실행: python -m pytest tests/test_stt_model_not_configured.py -q
예전에는 `_stt.transcribe` 가 그냥 RuntimeError 라 500 「일시적인 오류가 발생했습니다. 잠시 후 다시
시도해 주세요」였고, 콘솔 음성 통화(VAD 녹음)는 말할 때마다 「STT 오류: …」를 띄우고 다시 녹음해
끝없이 같은 오류를 보였다. 이제 503 MODEL_NOT_CONFIGURED 이고 콘솔은 한 번 알리고 통화를 마친다.
실제 모델은 부르지 않는다(키가 있는 경우는 urlopen 대역).
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import _engine   # noqa: E402
import _errors   # noqa: E402
import _stt      # noqa: E402
import speech    # noqa: E402
from test_chat_assist import Recorder, SAME_ORIGIN   # noqa: E402

ADMIN = os.path.join(ROOT, "public", "admin.html")
BODY = json.dumps({"audio": "AAAA", "mime": "audio/webm"}).encode("utf-8")


def _post(module, path):
    hdrs = dict(SAME_ORIGIN)
    hdrs["content-length"] = str(len(BODY))
    h = Recorder(hdrs, BODY)
    inst = module.handler.__new__(module.handler)
    inst.headers, inst.wfile, inst.rfile, inst.path = h.headers, h.wfile, h.rfile, path
    inst.send_response, inst.send_header, inst.end_headers = h.send_response, h.send_header, h.end_headers
    inst.do_POST()
    return h


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for n in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "CALLBOT_STT_PROVIDER", "CALLBOT_API_KEY", "CALLBOT_STRICT"):
        monkeypatch.delenv(n, raising=False)
    try:
        import _ratelimit
        _ratelimit.reset()
    except Exception:
        pass


def test_transcribe_without_key_is_model_not_configured():
    with pytest.raises(_engine.ModelNotConfigured) as ei:
        _stt.transcribe("AAAA", "audio/webm")
    assert isinstance(ei.value, RuntimeError)          # voice.py 통화 경로 처리 그대로
    assert _errors.classify(ei.value) == (503, "MODEL_NOT_CONFIGURED")


@pytest.mark.parametrize("module,path", [(_stt, "/api/stt"), (speech, "/api/speech?op=stt")])
def test_stt_endpoint_without_key_is_503_with_settings_message(module, path):
    h = _post(module, path)
    assert h.status == 503, h.text()
    b = h.body()
    assert b["ok"] is False and b["code"] == "MODEL_NOT_CONFIGURED"
    assert "설정" in b["error"]
    for bad in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "잠시 후 다시"):
        assert bad not in h.text()


def test_blank_key_is_also_not_configured(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "   ")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    with pytest.raises(_engine.ModelNotConfigured):
        _stt.transcribe("AAAA", "audio/webm")


def test_with_key_network_failure_is_not_reported_as_settings(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    import urllib.error

    def boom(*a, **k):
        raise urllib.error.URLError(ConnectionRefusedError())
    monkeypatch.setattr(_stt.urllib.request, "urlopen", boom)
    h = _post(_stt, "/api/stt")
    assert h.status == 502 and h.body()["code"] != "MODEL_NOT_CONFIGURED"


@pytest.fixture(scope="module")
def loop_runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 콘솔 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_stt_loop_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_console_voice_call_ends_once_on_model_not_configured(loop_runs):
    r = loop_runs["not_configured"]
    assert r["ended"] == 1 and r["rerecord"] == 0 and r["turns"] == []
    assert r["toasts"] == []
    assert r["tr"] == ["[오류] 대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다. 운영 관리자에게 대화 모델 설정을 요청해 주세요. 통화를 마칩니다."]
    assert r["orb"] == ["", "통화 종료", "대화 모델 설정 필요", ""]
    n = loop_runs["not_configured_no_text"]      # 서버 글이 없어도 빈 「[오류]  」가 아님
    assert n["ended"] == 1 and n["rerecord"] == 0
    assert n["tr"] == ["[오류] 대화 모델이 설정되지 않았습니다. 통화를 마칩니다."]


def test_console_voice_call_other_paths_unchanged(loop_runs):
    o = loop_runs["other_error"]
    assert o["ended"] == 0 and o["rerecord"] == 1 and o["toasts"] == ["STT 오류: 일시적인 오류가 발생했습니다."]
    t = loop_runs["text"]
    assert t["turns"] == ["환불해 주세요"] and t["rerecord"] == 0 and t["ended"] == 0
    e = loop_runs["empty"]
    assert e["rerecord"] == 1 and e["turns"] == [] and e["ended"] == 0
    nb = loop_runs["null_body"]
    assert nb["rerecord"] == 1 and nb["toasts"] == [] and nb["ended"] == 0
    # 이미 끊은 통화라면 다시 녹음하지 않는다(예전 그대로)
    assert loop_runs["after_hangup"]["rerecord"] == 0
    assert loop_runs["after_hangup"]["ended"] == 0
