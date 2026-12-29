"""C49 재현: /api/chat 에 이력 101개, 8001자 말을 보내면 어떤 봉투가 오는지(모델 호출 없음)."""
import io, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.pop("GOOGLE_API_KEY", None); os.environ.pop("GEMINI_API_KEY", None)
import chat


class H(chat.handler):
    def __init__(self, body):
        raw = json.dumps(body).encode()
        self.rfile = io.BytesIO(raw); self.wfile = io.BytesIO()
        self.headers = {"Content-Length": str(len(raw)), "Content-Type": "application/json"}
        self.path = "/api/chat"; self.command = "POST"; self.request_version = "HTTP/1.1"
        self.client_address = ("127.0.0.1", 0); self.requestline = "POST /api/chat HTTP/1.1"
        self.code = None
    def send_response(self, code, msg=None): self.code = code
    def send_header(self, *a): pass
    def end_headers(self): pass


def run(body):
    h = H(body); h.do_POST()
    out = h.wfile.getvalue().decode("utf-8", "replace")
    print(h.code, out[:400])


hist = []
for i in range(50):
    hist += [{"role": "user", "content": "말 %d" % i}, {"role": "assistant", "content": "답 %d" % i}]
run({"messages": hist + [{"role": "user", "content": "다음 말"}]})
run({"messages": [{"role": "user", "content": "가" * 8001}]})
