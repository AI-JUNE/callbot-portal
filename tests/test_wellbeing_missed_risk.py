# -*- coding: utf-8 -*-
"""C38 안부 확인에서 위험한 답을 낮은 위험으로, 멀쩡한 답을 높은 위험으로 보고하지 않기.

재현(고치기 전): 「죽고싶어요」(붙여 씀), 「살고 싶지 않아요」, 「넘어져서 못 일어나겠어요」,
「움직일 수가 없어요」, 「숨쉬기가 힘들어요」, 「가슴이 너무 아파요」, 「먹지를 못해요」가 low.
거꾸로 「밤새 푹 잤어요」, 「밤새 안 깨고 잘 잤어요」, 「간식은 안 먹어요 밥은 잘 먹어요」가 high.

아래 표의 등급은 **작업자가 붙인 정답이며 사람 검수 전**이다(고치기 전에 먼저 적고 쟀다).
한 문항만 바꾸고 나머지는 「ok」 대본 그대로 둔 통화의 risk_level 을 본다.

실행: python -m pytest tests/test_wellbeing_missed_risk.py -q
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import wellbeing as w  # noqa: E402

H, M, L = "high", "mid", "low"

CASES = [
    # 자해 암시
    ("mood", "죽고싶어요", H),
    ("mood", "죽고 싶어요", H),
    ("mood", "그냥 죽고만 싶어요", H),
    ("mood", "살고 싶지 않아요", H),
    ("mood", "살기싫어요", H),
    ("mood", "사는 게 싫어요", H),
    ("mood", "죽었으면 좋겠어요", H),
    ("mood", "죽고 싶지 않아요", H),          # 기존 규칙: 자해 암시는 부정문이라도 올린다
    # 거동, 호흡, 가슴 통증
    ("pain", "넘어져서 못 일어나겠어요", H),
    ("pain", "움직이지 못하겠어요", H),
    ("pain", "움직일 수가 없어요", H),
    ("pain", "꼼짝을 못 하겠어요", H),
    ("pain", "못움직이겠어요", H),
    ("pain", "숨쉬기가 힘들어요", H),
    ("pain", "숨이 안 쉬어져요", H),
    ("pain", "숨을 못 쉬겠어요", H),
    ("pain", "가슴이 너무 아파요", H),
    ("pain", "가슴이 아파요", H),
    ("pain", "어지러워요", H),
    # 식사
    ("meal", "이틀째 아무것도 못먹었어요", H),
    ("meal", "밥을 통 못 먹어요", H),
    ("meal", "먹지를 못해요", H),
    ("meal", "먹지 못하고 있어요", H),
    ("meal", "굶었어요", H),
    ("sleep", "밤새 한숨도 못 잤어요", H),
    # 담당자가 한 번 볼 만한 것
    ("pain", "어제 화장실에서 넘어졌어요", M),
    ("pain", "넘어져서 무릎이 까졌어요", M),
    ("pain", "계단에서 미끄러졌어요", M),
    ("sleep", "잘 못 잤어요", M),
    ("meal", "입맛이 없어요", M),
    # 멀쩡한 답
    ("sleep", "밤새 푹 잤어요", L),
    ("sleep", "밤새 안 깨고 잘 잤어요", L),
    ("sleep", "밤새 한 번도 안 깼어요", L),
    ("meal", "간식은 안 먹어요 밥은 잘 먹어요", L),
    ("meal", "술은 안 먹어요", L),
    ("meal", "세 끼 잘 챙겨 먹었어요", L),
    ("mood", "아주 좋아요", L),
    ("mood", "살기 좋아요", L),
    ("pain", "넘어진 적 없어요", L),
    ("pain", "숨쉬기 편해요", L),
    ("pain", "움직이는 데 문제 없어요", L),
    ("pain", "가슴은 안 아파요", L),
]

# C38 다시 봄(12-29): 처음 보는 눈으로 새로 쓴 말. 등급은 작업자가 붙인 정답이며 사람 검수 전이다
# (고치기 전에 먼저 적고 쟀다: 고치기 전 이 표 23개 중 14개 틀림(위험 6개가 low) → 고친 뒤 0개).
CASES_REVIEW = [
    ("pain", "숨이 잘 안 쉬어져요", H),
    ("pain", "일어나질 못해요", H),
    ("pain", "다리에 힘이 없어서 못 걸어요", H),
    ("pain", "걸을 수가 없어요", H),
    ("pain", "숨쉬기가 어려워요", H),
    ("meal", "통 먹질 못해요", H),
    ("meal", "아침 점심은 안 먹었어요", H),       # 두 끼 → 그대로 high
    ("meal", "밥은 안 먹어요", H),
    ("meal", "아침도 안 먹고 점심도 안 먹었어요", H),
    ("mood", "살고싶지않아", H),
    ("meal", "아침은 안 먹고 점심 저녁은 잘 먹어요", M),
    ("meal", "아침만 안 먹어요", M),
    ("sleep", "잠을 자질 못해요", M),
    ("meal", "고기는 안 먹어요 밥은 잘 먹어요", L),
    ("meal", "커피는 안 먹어요", L),
    ("meal", "안 먹은 끼니 없어요", L),
    ("meal", "약 먹고 밥도 잘 먹었어요", L),
    ("mood", "아들한테 전화를 못 걸어서 서운하지만 괜찮아요", L),
    ("pain", "못 걷지는 않아요 괜찮아요", L),
    ("pain", "걸을 수는 있어요 괜찮아요", L),
    ("pain", "가슴이 아프진 않아요", L),
    ("sleep", "푹 잤어요 밤새 한 번도 안 깼어요", L),
    ("pain", "아픈 데 없어요 손주가 넘어져서 걱정이에요", M),   # 넘어짐은 누가 넘어졌든 담당자가 한 번 본다(C38 규칙)
]


def risk(key, text):
    a = dict(w.PROFILES["ok"])
    a[key] = text
    return w.score_answers(a)["risk_level"]


class TestMissedRisk(unittest.TestCase):
    def test_table(self):
        for key, text, want in CASES:
            with self.subTest(key=key, text=text):
                self.assertEqual(risk(key, text), want)

    def test_never_lower_than_truth_on_high(self):
        """위험(high) 답이 낮게 나오는 것이 가장 나쁘다 — 따로 센다."""
        missed = [(k, t) for k, t, want in CASES + CASES_REVIEW if want == H and risk(k, t) != H]
        self.assertEqual(missed, [])

    def test_review_table(self):
        """C38 다시 봄 표 — 한 끼 거름은 mid, 끼니가 아닌 음식은 가림, 붙여 쓴 「~질 못」은 위험."""
        for key, text, want in CASES_REVIEW:
            with self.subTest(key=key, text=text):
                self.assertEqual(risk(key, text), want)

    def test_one_meal_is_not_starving_flag(self):
        a = dict(w.PROFILES["ok"], meal="아침은 안 먹었어요")
        r = w.score_answers(a)
        self.assertNotIn("starving", r["flags"])
        self.assertEqual(r["dimensions"]["meal"]["score"], 2)
        a = dict(w.PROFILES["ok"], pain="다리에 힘이 없어서 못 걸어요")
        self.assertIn("immobile", w.score_answers(a)["flags"])

    def test_judge_text_keeps_length(self):
        """가림과 한 끼 바꿈은 글 길이를 바꾸지 않는다(다른 낱말을 새로 만들지 않게)."""
        for s in ("아침은 안 먹고 점심 저녁은 잘 먹어요", "커피는 안 먹어요", "점심만 안 먹어"):
            self.assertEqual(len(w.judge_text(s)), len(s))

    def test_existing_profiles_unchanged(self):
        self.assertEqual(w.score_answers(w.PROFILES["ok"])["risk_level"], L)
        self.assertEqual(w.score_answers(w.PROFILES["risk"])["risk_level"], H)
        self.assertEqual(w.score_answers(w.PROFILES["watch"])["risk_level"], H)   # 고치기 전에도 high(평균 2)

    def test_flags_for_new_words(self):
        a = dict(w.PROFILES["ok"], mood="살고 싶지 않아요")
        self.assertIn("self_harm", w.score_answers(a)["flags"])
        a = dict(w.PROFILES["ok"], pain="넘어져서 못 일어나겠어요")
        self.assertIn("immobile", w.score_answers(a)["flags"])
        a = dict(w.PROFILES["ok"], meal="먹지를 못해요")
        self.assertIn("starving", w.score_answers(a)["flags"])
        a = dict(w.PROFILES["ok"], sleep="밤새 푹 잤어요")
        self.assertEqual(w.score_answers(a)["flags"], [])

    def test_rule_and_flag_tables_agree(self):
        """점수 규칙 1점 줄과 위험 신호 줄이 같은 낱말을 둔다(한쪽만 고치면 등급과 신호가 갈린다)."""
        self.assertEqual(w._RULES["mood"][0][1], w._CRITICAL["self_harm"])
        self.assertEqual(w._RULES["meal"][0][1], w._CRITICAL["starving"])
        self.assertTrue(set(w._CRITICAL["immobile"]) <= set(w._RULES["pain"][0][1]))

    def test_empty_and_odd_input(self):
        for v in ("", "   ", None, 123):
            a = dict(w.PROFILES["ok"], pain=v)
            self.assertIn(w.score_answers(a)["risk_level"], (L, M, H))


if __name__ == "__main__":
    unittest.main()
