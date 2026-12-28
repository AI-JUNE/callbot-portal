# -*- coding: utf-8 -*-
"""C37 같은 통화에서 이미 환불한 주문을 다시 환불, 재배달 접수하지 않기.

재현(고치기 전): 전액 환불 뒤 「그거 환불해 주세요」, 「네」면 159,000원 2건, 전액 환불 뒤
재배달도 접수, 같은 턴 재배달 두 번이면 2건, 조회하지 않은 주문 OTHER-1 의 없는 상품
99개 재배달도 허용.

실행: python -m pytest tests/test_same_order_twice.py -q
가짜 모델만 쓴다(네트워크·유료 호출 없음).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_first_visit_journey import Base  # noqa: E402

import _engine            # noqa: E402
import _order_backend     # noqa: E402

ITEM = "[생방송] 한우 1++ 선물세트 1.6kg"
O = "SSG-20260630-10042"


def _fc(*cs):
    return {"candidates": [{"content": {"parts": [{"functionCall": {"name": n, "args": a}} for n, a in cs]}}]}


def _say(t):
    return {"candidates": [{"content": {"parts": [{"text": t}]}}]}


LOOK = ("lookup_recent_order", {"phone": "01012345678"})
POL = ("get_refund_policy", {"order_id": O, "issue_type": "변심"})


def QUO(name=ITEM, qty=1):
    return ("quote_refund", {"order_id": O, "missing_items": [{"name": name, "qty": qty}]})


def CON(amount=159000):
    return ("confirm_refund", {"order_id": O, "refund_amount": amount, "user_confirmed": True})


def RED(oid=O, name=ITEM, qty=1):
    return ("request_redelivery", {"order_id": oid, "items": [{"name": name, "qty": qty}]})


class Seq(object):
    def __init__(self, items):
        self.items = list(items)

    def __call__(self, model, payload):
        if not self.items:
            raise AssertionError("가짜 모델 응답 소진")
        return self.items.pop(0)


class _Talk(Base):
    order = None

    def setUp(self):
        super().setUp()
        self.n = n = {"refund": 0, "redelivery": 0}

        class B(_order_backend.DemoOrderBackend):
            def confirm_refund(self, i):
                n["refund"] += 1
                return super().confirm_refund(i)

            def request_redelivery(self, i):
                n["redelivery"] += 1
                return super().request_redelivery(i)

        self._gb = _engine.get_backend
        b = B(self.order)
        _engine.get_backend = lambda: b

    def tearDown(self):
        _engine.get_backend = self._gb
        super().tearDown()

    def talk(self, turns, seq):
        _engine._call = Seq(seq)
        msgs, audit, last = [], [], None
        for t in turns:
            msgs.append({"role": "user", "content": t})
            last = _engine.run_turn(msgs, scenario="refund")
            msgs = last["messages"]
            audit += last["audit"]
        return audit, last

    FULL = [_fc(POL), _fc(QUO()), _say("159,000원입니다. 진행할까요?"), _fc(CON()), _say("접수했습니다.")]


class TestRefundTwice(_Talk):
    def test_full_refund_then_new_quote_and_confirm_is_blocked(self):
        audit, r = self.talk(["환불해 주세요", "네", "그거 환불해 주세요", "네"],
                             self.FULL + [_fc(QUO()), _say("159,000원입니다"), _fc(CON()), _say("x")])
        self.assertEqual(self.n["refund"], 1)
        self.assertEqual([a["decision"] for a in audit], ["allow", "block"])
        self.assertIn("이미 159000원 환불 접수됨", audit[1]["reason"])
        self.assertFalse(r["transferred"])          # 넘기지 않고 까닭을 말한다

    def test_plain_yes_again_is_duplicate_not_transfer(self):
        audit, r = self.talk(["환불해 주세요", "네", "네"], self.FULL + [_fc(CON()), _say("이미 접수되었습니다.")])
        self.assertEqual(self.n["refund"], 1)
        self.assertIn("중복 확정", audit[1]["reason"])
        self.assertFalse(r["transferred"])

    def test_first_refund_is_unchanged(self):
        audit, r = self.talk(["환불해 주세요", "네"], self.FULL)
        self.assertEqual(self.n["refund"], 1)
        self.assertEqual([a["decision"] for a in audit], ["allow"])


class TestSplitRefund(_Talk):
    order = {"order_id": O, "items": [{"name": "A", "qty": 1, "price": 100000},
                                      {"name": "B", "qty": 1, "price": 59000}]}

    def test_split_refund_within_limit_then_over(self):
        audit, r = self.talk(
            ["A 환불해 주세요", "네", "B 도 환불해 주세요", "네", "A 한 번 더요", "네"],
            [_fc(POL), _fc(QUO("A")), _say("100,000원입니다"), _fc(CON(100000)), _say("접수"),
             _fc(QUO("B")), _say("59,000원입니다"), _fc(CON(59000)), _say("접수"),
             _fc(QUO("A")), _say("100,000원입니다"), _fc(CON(100000)), _say("x")])
        self.assertEqual(self.n["refund"], 2)
        self.assertEqual([a["decision"] for a in audit], ["allow", "allow", "block"])
        self.assertIn("한도", audit[2]["reason"])

    def test_partial_refund_then_redelivery_goes_to_agent(self):
        audit, r = self.talk(["A 환불해 주세요", "네", "B 는 다시 보내 주세요 네"],
                             [_fc(LOOK), _fc(POL), _fc(QUO("A")), _say("100,000원입니다"),
                              _fc(CON(100000)), _say("접수"), _fc(RED(name="B")), _say("상담사 연결")])
        self.assertEqual(self.n["redelivery"], 0)
        self.assertTrue(r["transferred"])


class TestRedelivery(_Talk):
    def test_redelivery_after_full_refund_is_blocked(self):
        audit, r = self.talk(["환불해 주세요", "네", "네 그거 다시 보내는 것도 해 주세요"],
                             [_fc(LOOK)] + self.FULL + [_fc(RED()), _say("x")])
        self.assertEqual(self.n["redelivery"], 0)
        self.assertIn("전액", audit[-1]["reason"])

    def test_same_turn_twice_is_one(self):
        audit, r = self.talk(["배달이 안 왔어요", "네 재배달 해 주세요"],
                             [_fc(LOOK), _say("주문을 찾았습니다"), _fc(RED(), RED()), _say("접수했습니다")])
        self.assertEqual(self.n["redelivery"], 1)
        self.assertEqual([a["decision"] for a in audit], ["allow", "block"])

    def test_next_turn_again_is_one(self):
        audit, r = self.talk(["배달이 안 왔어요", "네 재배달 해 주세요", "네"],
                             [_fc(LOOK), _say("주문을 찾았습니다"), _fc(RED()), _say("접수"), _fc(RED()), _say("x")])
        self.assertEqual(self.n["redelivery"], 1)
        self.assertIn("이미 재배달", audit[-1]["reason"])

    def test_unlooked_order_and_unknown_items_are_blocked(self):
        cases = [RED(oid="OTHER-1", name="없는 상품", qty=99),
                 RED(name="없는 상품"), RED(qty=99), RED(qty=0),
                 ("request_redelivery", {"order_id": O, "items": []})]
        for c in cases:
            with self.subTest(c=c):
                self.n["redelivery"] = 0
                seq = [_fc(c), _say("x")]
                if c[1]["order_id"] == O:
                    seq = [_fc(LOOK), _say("찾았습니다")] + seq
                    turns = ["배달이 안 왔어요", "네 재배달 해 주세요"]
                else:
                    turns = ["네 재배달 해 주세요"]
                audit, r = self.talk(turns, seq)
                self.assertEqual(self.n["redelivery"], 0)
                self.assertEqual(audit[-1]["decision"], "block")
                self.assertFalse(r["transferred"])

    def test_normal_redelivery_is_one(self):
        audit, r = self.talk(["배달이 안 왔어요", "네 재배달 해 주세요"],
                             [_fc(LOOK), _say("찾았습니다"), _fc(RED()), _say("접수했습니다")])
        self.assertEqual(self.n["redelivery"], 1)
        self.assertEqual(r["reply"], "접수했습니다")


class TestFoldedMemory(_Talk):
    def test_folded_memory_keeps_refunds(self):
        audit, r = self.talk(["환불해 주세요", "네"], [_fc(LOOK)] + self.FULL)
        full = r["messages"]
        for cut in range(1, len(full)):
            folded = _engine._mem(full[:cut])
            self.assertEqual(_engine._mem(full[cut:], prior=folded), _engine._mem(full), cut)
        self.assertEqual(_engine._mem(full)["refunded"], {O: 159000})
        self.assertEqual(list(_engine._mem(full)["orders"]), [O])

    def test_unreadable_folded_refunds_block_confirm(self):
        m = _engine._mem_prior({"refunded": "망가짐"})
        self.assertTrue(m.get("lost"))
        ok, reason, esc = _engine._guard("confirm_refund", {"order_id": O, "refund_amount": 1,
                                                           "user_confirmed": True}, m)
        self.assertFalse(ok)

    def test_prior_dict_is_not_mutated(self):
        prior = {"refunded": {O: 1000}, "redelivered": [], "orders": {}}
        m = _engine._mem_prior(prior)
        m["refunded"][O] = 5
        m["redelivered"].append("X")
        self.assertEqual(prior, {"refunded": {O: 1000}, "redelivered": [], "orders": {}})

    def test_old_folded_memory_without_new_fields_is_fine(self):
        m = _engine._mem_prior({"awaiting": True, "quoted_amount": 1})
        self.assertFalse(m.get("lost"))
        self.assertEqual(m["refunded"], {})


if __name__ == "__main__":
    unittest.main()
