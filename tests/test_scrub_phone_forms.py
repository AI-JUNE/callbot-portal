# -*- coding: utf-8 -*-
"""C25 통화 기록에 남는 전화번호와 외국인등록번호 꼴 가리기.

재현(고치기 전): 010.1234.5678, +821012345678, 0507-1419-0185, 031 123 4567,
900101-5234567 이 `scrub` 를 지나도 원문 그대로 나왔다. 첫 화면은 「마스킹해 보관」이라고 적는다.
같은 규칙을 쓰는 세 곳(`_monitoring.scrub`, `voice._mask_text`, `_escalation._summary`)을 함께 본다.

실행: python -m pytest tests/test_scrub_phone_forms.py -q
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import _monitoring as monitoring  # noqa: E402
import voice  # noqa: E402
import _escalation as escalation  # noqa: E402

FNS = (("scrub", monitoring.scrub), ("voice._mask_text", voice._mask_text),
       ("_escalation._summary", escalation._summary))

# (적힌 꼴, 남으면 안 되는 뒷자리)
LEAKS = (
    ("010.1234.5678", "5678"), ("+821012345678", "5678"), ("0507-1419-0185", "0185"),
    ("031 123 4567", "4567"), ("900101-5234567", "234567"), ("02 1234 5678", "5678"),
    ("(02)1234-5678", "5678"), ("82-10-1234-5678", "5678"), ("０１０－１２３４－５６７８", "5678"),
    ("9001015234567", "234567"), ("+82 2-123-4567", "4567"), ("0082-10-9876-5432", "5432"),
    ("050714190185", "0185"), ("070-1234-5678", "5678"), ("+82 (0)10-1234-5678", "5678"),
    ("010 1234 5678", "5678"), ("031-123-4567", "4567"), ("900101-6234567", "234567"),
)

KEEP = ("SSG-20260630-10042", "159,000원", "2026-12-29", "14:30", "오후 2시 30분",
        "공일공 일이삼사 오육칠팔", "서울시 강남구 테헤란로 123", "홍길동", "1,234,567원",
        "주문 3건", "2026.12.29")


class TestPhoneFormsAreMasked(unittest.TestCase):
    def test_every_form_hides_the_tail(self):
        for name, fn in FNS:
            for raw, tail in LEAKS:
                for text in (raw, "제 번호는 %s이에요" % raw, "%s로 연락 주세요" % raw):
                    with self.subTest(fn=name, text=text):
                        out = fn(text)
                        self.assertNotIn(tail, out)
                        # 주민·외국인등록번호는 예전 모양대로 앞 6자리(생년월일)만 남기고 뒤를 가린다
                        rest = out.replace("900101-*******", "")
                        self.assertIsNone(re.search(r"\d{4}", rest), out)

    def test_mobile_and_rrn_masks_keep_their_old_shape(self):
        self.assertEqual(monitoring.scrub("010.1234.5678"), "01*-****-****")
        self.assertEqual(monitoring.scrub("900101-5234567"), "900101-*******")
        self.assertEqual(monitoring.scrub("9001015234567"), "900101-*******")
        self.assertEqual(monitoring.scrub("0507-1419-0185"), "050*-****-****")
        self.assertEqual(monitoring.scrub("(02)1234-5678"), "0**-****-****")
        self.assertEqual(monitoring.scrub("+821012345678"), "+82-**-****-****")


class TestOtherNumbersStay(unittest.TestCase):
    def test_order_amount_date_time_names_unchanged(self):
        for name, fn in FNS:
            for text in KEEP:
                with self.subTest(fn=name, text=text):
                    self.assertEqual(fn(text), text)
            s = "주문번호 SSG-20260630-10042 환불 159,000원 2026-12-29 14:30 접수"
            with self.subTest(fn=name, text=s):
                self.assertEqual(fn(s), s)

    def test_mixed_sentence_masks_only_the_phone(self):
        s = "SSG-20260630-10042 주문 159,000원 환불, 연락처 010.1234.5678"
        self.assertEqual(monitoring.scrub(s),
                         "SSG-20260630-10042 주문 159,000원 환불, 연락처 01*-****-****")

    def test_blank_and_non_string(self):
        self.assertEqual(monitoring.scrub(""), "")
        self.assertEqual(monitoring.scrub(None), "None")
        self.assertEqual(voice._mask_text(""), "")
        self.assertEqual(escalation._summary(None), "")


class TestReviewForms(unittest.TestCase):
    """C25 다시 봄(2026-12-29): 줄표 앞뒤 빈칸, 다른 줄표 글자, 괄호 친 국가 번호, 긴 낱말 속도."""

    SPACED = (
        ("010 - 1234 - 5678", "5678"), ("010  1234  5678", "5678"), ("02 - 123 - 4567", "4567"),
        ("900101 - 1234567", "234567"), ("900101 -5234567", "234567"),
        ("010–1234–5678", "5678"), ("010‐1234‐5678", "5678"),
        ("010‑1234‑5678", "5678"), ("010−1234−5678", "5678"),
        ("900101–1234567", "234567"), ("(+82) 10 1234 5678", "5678"),
        ("(+82)10-1234-5678", "5678"), ("+82 10 - 1234 - 5678", "5678"),
    )

    def test_spaced_and_other_dashes_hide_the_tail(self):
        for name, fn in FNS:
            for raw, tail in self.SPACED:
                for text in (raw, "번호는 %s 입니다" % raw):
                    with self.subTest(fn=name, text=text):
                        self.assertNotIn(tail, fn(text))

    def test_rrn_with_spaces_keeps_old_shape(self):
        self.assertEqual(monitoring.scrub("900101 - 1234567"), "900101-*******")
        self.assertEqual(monitoring.scrub("010 - 1234 - 5678"), "01*-****-****")

    def test_short_number_ranges_and_long_dash_stay(self):
        for text in ("3 - 5일", "2026 - 12 - 29", "총 2 - 3건", "가능합니다 — 확인 부탁",
                     "1588-1234", "오전 10 - 11시", "포인트 1,000 - 500"):
            with self.subTest(text=text):
                self.assertEqual(monitoring.scrub(text), text)

    def test_email_same_result_and_long_word_is_fast(self):
        import time
        self.assertEqual(monitoring.scrub("메일 a.b+c@ex-ample.co.kr 로"), "메일 ***@*** 로")
        self.assertEqual(monitoring.scrub("가나a@b.com"), "***@***")
        for s in ("a" * 50000, "가" * 50000, "1" * 50000, ("x" * 50000) + "@y.com"):
            t = time.time()
            monitoring.scrub(s)
            self.assertLess(time.time() - t, 2.0)


if __name__ == "__main__":
    unittest.main()
