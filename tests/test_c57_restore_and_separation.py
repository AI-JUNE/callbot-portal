# -*- coding: utf-8 -*-
"""C57 상용 기준 확인 — 되살린 사본의 내용이 표마다 같은지, 설치 두 벌이 서로 섞이지 않는지.

실행: python -m unittest tests/test_c57_restore_and_separation.py
네트워크·유료 호출·전화 회선 없음. 파일은 시험용 임시 폴더에만 만든다.

통화와 접수 기록에는 고객사를 적는 칸이 없다. 그래서 고객사 분리는 「고객사마다 따로 설치
(앱 폴더와 저장 파일이 따로)」일 때를 본다. 서버 한 대를 두 고객사가 나눠 쓰는 것은 다루지 않는다.
"""
import os
import sqlite3
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import _call_metrics as cm   # noqa: E402
import _escalation           # noqa: E402
import _store                # noqa: E402
import disclosure            # noqa: E402

GOOD = "안녕하세요, {brand} AI 상담원입니다. 언제든 상담사 연결을 요청하실 수 있습니다."
TABLES = ("meta", "calls", "disclosure", "disclosure_history", "tickets", "ticket_history")


def _rows(path):
    """저장 파일의 표마다 모든 줄."""
    c = sqlite3.connect(path)
    try:
        return {t: sorted(c.execute("SELECT * FROM %s" % t).fetchall(), key=repr) for t in TABLES}
    finally:
        c.close()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)

    def tearDown(self):
        _store.STORE.open(None)
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        disclosure._clear_for_tests()
        cm.reset()
        _escalation.QUEUE.__init__()
        self._tmp.cleanup()

    def start_server(self, path):
        """그 저장 파일로 서버를 새로 켠 것과 같게."""
        disclosure._clear_for_tests()
        _store.STORE.open(path)
        cm.reset()
        _escalation.QUEUE.__init__()

    def use(self, path, tenant, brand, calls):
        """모의 통화 `calls` 건과 접수 1건, 고지 문구 1건."""
        self.start_server(path)
        disclosure.set_text(tenant, GOOD, brand=brand)
        for i in range(calls):
            cid = "%s-%d" % (tenant, i)
            cm.start(cid, ts=time.time() - 30)
            cm.mark_turn(cid)
            cm.finish(cid, outcome="bot_completed")
        t = _escalation.QUEUE.enqueue(tenant, "request", "연결 요청")
        _escalation.QUEUE.transition(t["id"], "assigned")
        return t


class TestRestoreSameContent(Base):
    def test_every_table_same_after_restore(self):
        path = os.path.join(self._tmp.name, "a", "portal_data", "callbot.sqlite3")
        self.use(path, "gaon", "가온", 3)
        bak = os.path.join(self._tmp.name, "backup", "copy.sqlite3")
        self.assertTrue(_store.STORE.backup_to(bak))
        before = _rows(path)
        self.assertEqual(len(before["calls"]), 3)
        self.assertEqual(len(before["tickets"]), 1)
        self.assertEqual(len(before["ticket_history"]), 2)
        self.assertEqual(len(before["disclosure"]), 1)

        # 원본을 잃었다고 보고(다른 이름으로 치움) 사본으로 켠다
        _store.STORE.open(None)
        os.replace(path, path + ".lost")
        self.start_server(bak)
        self.assertEqual(_store.STORE.status()["mode"], "file")
        after = _rows(bak)
        for t in TABLES:
            self.assertEqual(after[t], before[t], t)


class TestTwoInstalls(Base):
    def test_two_customers_on_separate_installs_do_not_mix(self):
        a = os.path.join(self._tmp.name, "a", "portal_data", "callbot.sqlite3")
        b = os.path.join(self._tmp.name, "b", "portal_data", "callbot.sqlite3")
        self.use(a, "gaon", "가온", 3)
        self.use(b, "naru", "나루", 1)

        self.start_server(b)
        self.assertEqual(cm.summary("today")["sample_size"], 1)
        self.assertEqual(len(_escalation.QUEUE.list()), 1)
        self.assertEqual(disclosure.effective("gaon")["source"], "default")
        self.assertNotIn("가온", repr(_rows(b)))
        self.assertNotIn("gaon", repr(_rows(b)))

        self.start_server(a)
        self.assertEqual(cm.summary("today")["sample_size"], 3)
        self.assertEqual(disclosure.effective("naru")["source"], "default")
        self.assertNotIn("나루", repr(_rows(a)))
        self.assertNotIn("naru", repr(_rows(a)))


if __name__ == "__main__":
    unittest.main()
