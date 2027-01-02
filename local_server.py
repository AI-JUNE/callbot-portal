"""로컬에서 포털을 그대로 테스트(배포 전 확인용). 추가 설치 불필요.

    set GOOGLE_API_KEY=...        # Windows PowerShell: $env:GOOGLE_API_KEY="..."
    python local_server.py
    → http://localhost:8000
"""
import http.server, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "api"))
from _engine import run_turn

PUBLIC = os.path.join(os.path.dirname(__file__), "public")

# 화면이 쓰는 바깥 주소만 연다. 화면에 인라인 스크립트가 있어 'unsafe-inline' 을 둔다.
# connect-src 의 글꼴, 라이브러리 주소는 sw.js 가 그 파일을 fetch 로 다시 받기 때문이다.
CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
    "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com",
    "img-src 'self' data:",
    "media-src 'self' blob:",
    "connect-src 'self' https://www.gowon.co.kr https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com https://fonts.gstatic.com",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'self'",
))

# vercel.json 의 headers 와 같은 값(시험이 둘을 견준다).
SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("Content-Security-Policy", CSP),
)


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=PUBLIC, **k)

    def end_headers(self):
        # 파일, API 답, 오류 답이 모두 여기를 지난다.
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        super().end_headers()

    def do_POST(self):
        if self.path.startswith("/api/chat"):
            n = int(self.headers.get("content-length", 0))
            try:
                body = json.loads(self.rfile.read(n) or "{}")
                out = run_turn(body.get("messages", []), body.get("phone", "01012345678"))
                code = 200
            except Exception as e:
                out, code = {"error": str(e)}, 500
            data = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_error(404)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Callbot 포털 로컬 실행 → http://localhost:{port}")
    http.server.HTTPServer(("", port), H).serve_forever()
