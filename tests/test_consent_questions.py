# -*- coding: utf-8 -*-
"""C24 되묻는 말과 이의를 환불 동의로 읽지 않는다.

재현(고치기 전): 「네 얼마라고요?」, 「네 배송비는요?」가 `_affirm_hit` 에서 참이 되어
환불 확정 앞의 두 번째 확인(`_guard` 의 명시 동의)이 열렸다. 앞의 「네」는 「들었어요」라는
맞장구이지 동의가 아니다.

아래 QUESTIONS 는 규칙을 고치기 전에, 결과를 보지 않고 쓴 되묻기와 이의 말이다.
틀리는 방향: 동의를 놓치면 봇이 한 번 더 묻고(회복 가능), 되묻기를 동의로 읽으면 환불이 나간다.

「환불해 주실래요?」의 뜻: 손님이 환불을 부탁하는 말이지만 물음꼴이라 이 판정은 동의로 보지
않는다. 봇이 「환불을 진행할까요?」로 한 번 더 묻고 「네」를 받으면 진행한다. 물음표 없이
「환불해 주실래요」로 들어와도 동의가 아니다(「주실」은 동의 표현 「해 주시」와 글자가 달라
고치기 전에도 동의가 아니었다. 뜻은 바뀌지 않음).

실행: python -m pytest tests/test_consent_questions.py -q
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import _engine as engine  # noqa: E402

# 과제에 적힌 다섯 문장
TASK = ("네 얼마라고요?", "네 배송비는요?", "네 근데 금액이 다른데요",
        "네, 그런데 언제 들어와요?", "응 그건 됐고 상담사")

# 결과를 보기 전에 새로 쓴 되묻기와 이의 말(물음표 없는 말도 섞음, 전화 받아쓰기는 물음표를 자주 뺀다)
QUESTIONS = (
    "네 언제 입금돼요", "예 그러면 수수료는 있나요", "네 그게 무슨 말이에요",
    "네 몇 일 걸려요", "응 어디로 들어오는데요", "네 카드로 받으면 어떻게 돼요",
    "예 왜 그 금액이에요", "네 하지만 아직 상품을 못 받았는데요",
    "네 그렇지만 부분 환불은 싫은데", "네 그 금액이 이상한데요",
    "네 저는 금액을 다르게 들었어요", "응 근데 쿠폰은요", "네 그거 전액 맞아요?",
    "네 누가 처리하는데요", "예 그 전에 하나만 여쭤볼게요", "네 환불이요?",
    "네 그럼 포인트는 어떻게 되나요", "응 상담사 바꿔 줘", "네 영수증은 어디서 봐요",
    "네 그건 아는데 금액은요", "네 궁금한 게 있는데요", "네 얼마나 걸려요",
    "네 담당 직원분이랑 얘기할게요", "예 그럼 배송비도 돌려주나요",
    "네？ 환불 금액이요", "네 해 주세요?", "환불해 주실래요?",
)

# 계속 동의여야 하는 말
STILL_YES = ("네", "네 해 주세요", "네 맞아요 진행해 주세요", "네, 환불해 주세요",
             "네 그 금액으로 해 주세요", "예 좋습니다 진행하세요", "응 그렇게 해 줘",
             "네 그렇게 해 주셔도 됩니다", "네 이상 없어요 진행해 주세요",
             "네 언제든 괜찮아요 진행하세요")


class TestRefundQuestionMeaning(unittest.TestCase):
    def test_would_you_refund_is_asked_again(self):
        """「환불해 주실래요(?)」는 부탁이지만 물음꼴 — 동의로 보지 않고 한 번 더 묻는다."""
        self.assertFalse(engine._affirm_hit("환불해 주실래요?"))
        self.assertFalse(engine._affirm_hit("환불해 주실래요"))


class TestQuestionsAreNotConsent(unittest.TestCase):
    def test_task_sentences(self):
        for s in TASK:
            with self.subTest(utterance=s):
                self.assertFalse(engine._affirm_hit(s))

    def test_new_questions_and_objections(self):
        self.assertGreaterEqual(len(QUESTIONS), 20)
        bad = [s for s in QUESTIONS if engine._affirm_hit(s)]
        self.assertEqual(bad, [])

    def test_plain_consent_still_counts(self):
        bad = [s for s in STILL_YES if not engine._affirm_hit(s)]
        self.assertEqual(bad, [])


class TestReview(unittest.TestCase):
    """다시 봄(C24): 동의 뒤에 물음이 붙으면 물음이 이긴다. 비슷한 낱말이 든 동의는 그대로."""

    def test_consent_then_question_is_asked_again(self):
        for s in ("네 환불해 주세요 언제 들어와요?", "네 진행해 주세요 근데 수수료는요",
                  "네 해 주세요 그런데 얼마예요"):
            with self.subTest(utterance=s):
                self.assertFalse(engine._affirm_hit(s))

    def test_lookalike_words_do_not_block_consent(self):
        # 「이상 없어요」는 이의가 아니고, 「어디든」·「언제든」은 묻는 말이 아니다
        for s in ("네 이상 없습니다 진행해 주세요", "네 어디든 괜찮아요 진행하세요",
                  "네 그렇게 해 주세요 감사합니다", "응 그래 해줘"):
            with self.subTest(utterance=s):
                self.assertTrue(engine._affirm_hit(s))


class TestGuardStaysClosedOnQuestion(unittest.TestCase):
    """판정이 `_mem` → `_guard` 의 환불 확정까지 이어지는지(금액이 맞아도 막힘)."""

    def confirm(self, utterance, amount=1000):
        m = engine._mem([{"role": "user", "content": utterance}])
        m.update(awaiting=True, quoted_amount=amount, max_refund=amount,
                 quoted_order="A-1", policy=True)   # C32 견적 주문번호·정책 결과
        return engine._guard("confirm_refund",
                             {"order_id": "A-1", "refund_amount": amount,
                              "user_confirmed": True}, m)

    def test_question_blocks_refund(self):
        for s in ("네 얼마라고요?", "네 배송비는요?"):
            with self.subTest(utterance=s):
                ok, reason, esc = self.confirm(s)
                self.assertFalse(ok)
                self.assertIn("명시 동의", reason)
                self.assertFalse(esc)

    def test_consent_still_opens(self):
        ok, reason, _e = self.confirm("네, 환불해 주세요")
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
