# -*- coding: utf-8 -*-
"""AI 하루 호출 상한, 관리 화면의 esc, 지난 점검 공지, 보안 머리.

의존성 0. urlopen 은 항상 대역이라 밖으로 나가는 호출이 없다.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
import urllib.request
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
sys.path.insert(0, ROOT)
import _engine
import _errors


def _read(*p):
    with io.open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class DailyLimit(unittest.TestCase):
    def setUp(self):
        self.sent = []

        def fake(req, timeout=None):
            self.sent.append(req)
            return _Resp(b"{}")

        self.saved = dict(_engine._DAILY)
        _engine._DAILY.update(day="", calls=0)
        p1 = mock.patch.object(urllib.request, "urlopen", fake)
        p2 = mock.patch.dict(os.environ, {"GOOGLE_API_KEY": "test-key", "CALLBOT_LLM_DAILY_LIMIT": "2"})
        p1.start(), p2.start()
        self.addCleanup(p1.stop), self.addCleanup(p2.stop)
        self.addCleanup(lambda: _engine._DAILY.update(self.saved))

    def test_over_limit_does_not_call(self):
        _engine._call("m", {})
        _engine._call("m", {})
        with self.assertRaises(_engine.ModelDailyLimit) as c:
            _engine._call("m", {})
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(_errors.classify(c.exception), (429, "MODEL_DAILY_LIMIT"))
        self.assertIn("상담사", _errors.payload(status=429, code="MODEL_DAILY_LIMIT")["error"])

    def test_zero_blocks_and_bad_value_falls_back_to_default(self):
        os.environ["CALLBOT_LLM_DAILY_LIMIT"] = "0"
        with self.assertRaises(_engine.ModelDailyLimit):
            _engine._call("m", {})
        self.assertEqual(self.sent, [])
        for v in ("", "-3", "abc"):
            os.environ["CALLBOT_LLM_DAILY_LIMIT"] = v
            self.assertEqual(_engine.daily_limit(), _engine.DAILY_LIMIT_DEFAULT, v)

    def test_counts_again_on_next_korean_day(self):
        before = datetime(2027, 1, 2, 14, 59, tzinfo=timezone.utc)   # 한국 23:59
        after = datetime(2027, 1, 2, 15, 1, tzinfo=timezone.utc)     # 한국 다음 날 00:01
        self.assertTrue(_engine._reserve_daily(before))
        self.assertTrue(_engine._reserve_daily(before))
        self.assertFalse(_engine._reserve_daily(before))
        self.assertTrue(_engine._reserve_daily(after))

    def test_no_key_is_not_counted(self):
        os.environ["GOOGLE_API_KEY"] = ""
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with self.assertRaises(_engine.ModelNotConfigured):
                _engine._call("m", {})
        self.assertEqual(_engine._DAILY["calls"], 0)


class Console(unittest.TestCase):
    def test_esc_replaces_all_five(self):
        h = _read("public", "admin.html")
        line = next(x for x in h.splitlines() if x.startswith("function esc(s)"))
        node = shutil.which("node")
        if not node:
            for ent in ("&amp;", "&lt;", "&gt;", "&quot;", "&#39;"):
                self.assertIn(ent, line)
            return
        js = line + "\nprocess.stdout.write(JSON.stringify([esc('a&<>\"\\''), esc(null), esc(3)]));"
        out = subprocess.run([node, "-e", js], capture_output=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(out), ["a&amp;&lt;&gt;&quot;&#39;", "", "3"])

    def test_old_maintenance_notice_is_gone(self):
        self.assertNotIn("정기 점검 예정", _read("public", "admin.html"))

    def test_daily_limit_is_not_told_to_resend(self):
        self.assertEqual(_read("public", "admin.html").count("code==='MODEL_DAILY_LIMIT'"), 2)


def _directives(csp):
    return {p.split()[0]: p.split()[1:] for p in csp.split(";") if p.strip()}


class Headers(unittest.TestCase):
    def test_outside_addresses_used_by_pages_are_allowed(self):
        import local_server
        csp = _directives(local_server.CSP)
        seen = set()
        pages = [os.path.join(d, n) for d in ("", "public") for n in os.listdir(os.path.join(ROOT, d)) if n.endswith(".html")]
        for page in pages:
            h = _read(page)
            found = [("script-src", u) for u in re.findall(r'<script\b[^>]*\bsrc="(https://[^/"]+)', h)]
            found += [("style-src", u) for tag in re.findall(r"<link\b[^>]*>", h) if 'rel="stylesheet"' in tag
                      or tag.endswith('rel="stylesheet">') for u in re.findall(r'href="(https://[^/"]+)', tag)]
            found += [("script-src", u) for u in re.findall(r"\.src='(https://[^/']+)", h)]
            found += [("connect-src", u) for u in re.findall(r"fetch\('(https://[^/']+)", h)]
            for name, host in found:
                self.assertIn(host, csp[name], "%s: %s" % (page, host))
                seen.add(host)
                # sw.js 가 같은 파일을 fetch 로 다시 받으므로 connect-src 에도 있어야 한다.
                self.assertIn(host, csp["connect-src"], "%s: %s" % (page, host))
        for host in ("https://cdn.jsdelivr.net", "https://cdnjs.cloudflare.com",
                     "https://fonts.googleapis.com", "https://www.gowon.co.kr"):
            self.assertIn(host, seen)

    def test_vercel_and_local_server_send_the_same_headers(self):
        import local_server
        block = json.loads(_read("vercel.json"))["headers"]
        self.assertEqual(block[0]["source"], "/(.*)")
        got = {h["key"]: h["value"] for h in block[0]["headers"]}
        self.assertEqual(got, dict(local_server.SECURITY_HEADERS))
        self.assertEqual(got["X-Content-Type-Options"], "nosniff")
        csp = _directives(got["Content-Security-Policy"])
        for name, value in (("default-src", ["'self'"]), ("object-src", ["'none'"]), ("base-uri", ["'self'"]),
                            ("form-action", ["'self'"]), ("frame-ancestors", ["'self'"])):
            self.assertEqual(csp[name], value, name)
        self.assertNotIn("'unsafe-eval'", got["Content-Security-Policy"])
        self.assertNotIn("Strict-Transport-Security", got)

        srv = local_server.http.server.HTTPServer(("127.0.0.1", 0), local_server.H)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        with mock.patch.object(local_server.H, "log_message", lambda *a: None):
            t.start()
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open("http://127.0.0.1:%d/admin.html" % srv.server_address[1], timeout=10) as r:
                    for k, v in local_server.SECURITY_HEADERS:
                        self.assertEqual(r.headers.get_all(k), [v], k)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
