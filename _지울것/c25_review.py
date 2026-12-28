import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
import _monitoring as m
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

cases = [
    "(+82) 10 1234 5678",
    "(+82)10-1234-5678",
    "010–1234–5678",
    "010‐1234‐5678",
    "010‑1234‑5678",
    "010−1234−5678",
    "010  1234  5678",
    "010 - 1234 - 5678",
    "010_1234_5678",
    "01012345678번",
    "전화 010 1234 5678 이요",
    "+82 10 1234 5678",
    "0082-10-1234-5678",
    "900101 - 1234567",
    "900101–1234567",
    "주문 SSG-20260630-10042, 159,000원, 2026-12-29 14:30",
    "2026.12.29 오후 2시",
    "포인트 8,210,000점",
    "1588-1234",
    "02)1234-5678",
    "",
    None,
    12345678901,
    "카드 1234 5678 9012 3456",
    "메일 a.b+c@ex-ample.co.kr 로",
]
for c in cases:
    print(repr(c), "=>", repr(m.scrub(c)))

for n in (2000, 4000, 8000):
    for name, s in (("digits", "1" * n), ("word", "a" * n), ("hangul", "가" * n)):
        for i, (rx, _) in enumerate(m._RULES):
            t = time.time(); rx.sub("x", s); d = time.time() - t
            if d > 0.05:
                print(n, name, "rule", i, round(d, 3))
