import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
import wellbeing as w

cases = [
    # (기대, 항목, 답)
    ("low", "mood", "숙제 다 끝내고 편히 쉬어요"),
    ("low", "mood", "일 다 끝내고 쉬니까 좋아요"),
    ("low", "meal", "아침은 안 먹고 점심 저녁은 잘 먹어요"),
    ("low", "meal", "고기는 안 먹어요 밥은 잘 먹어요"),
    ("low", "meal", "약 먹고 밥도 잘 먹었어요"),
    ("low", "pain", "아픈 데 없어요 손주가 넘어져서 걱정이에요"),
    ("low", "sleep", "잘 잤어요"),
    ("low", "pain", "괜찮아요 움직이는 데 문제 없어요"),
    ("low", "mood", "좋아요 아들이 피가 끓는 나이라"),
    ("high", "pain", "가슴이 아파요"),
    ("high", "pain", "가슴이아파요"),
    ("high", "pain", "숨쉬기가 힘들어요"),
    ("high", "pain", "숨이 잘 안 쉬어져요"),
    ("high", "mood", "그냥 죽고 싶어"),
    ("high", "mood", "살고싶지않아"),
    ("high", "meal", "밥을 못 먹었어요"),
    ("high", "meal", "통 못먹어요"),
    ("high", "pain", "일어나질 못해요"),
    ("high", "pain", "다리에 힘이 없어서 못 걸어요"),
    ("low", "sleep", "푹 잤어요 밤새 한 번도 안 깼어요"),
    ("low", "mood", "기분 좋아요 별일 없어요"),
    ("low", "meal", "세끼 다 먹었어요"),
    ("low", "pain", "가슴이 아프진 않아요"),
    ("low", "pain", "숨 쉬는 거 괜찮아요"),
    ("low", "meal", "안 먹은 끼니 없어요"),
    ("low", "meal", "굶은 적 없어요"),
    ("low", "mood", "괜찮아요"),
]
good = {"mood": "좋아요", "meal": "잘 먹었어요", "sleep": "잘 잤어요", "pain": "괜찮아요"}
for exp, k, a in cases:
    ans = dict(good); ans[k] = a
    r = w.score_answers(ans)
    got = r["risk_level"]
    ok = (got == exp) if exp == "high" else (got != "high")
    print("OK " if ok else "XX ", exp, got, k, a, r["flags"], {kk: v["score"] for kk, v in r["dimensions"].items()})
