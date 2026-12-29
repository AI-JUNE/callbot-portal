# -*- coding: utf-8 -*-
"""C48 180일 지난 상담사 연결 기록(접수, 상태 이력) 지우기 — 기본 꺼짐.

실행: python -m pytest tests/test_ticket_purge.py -q
시험용 임시 폴더의 sqlite 파일만 쓴다. 운영 portal_data 는 열지 않는다.
스위치(CALLBOT_TICKET_PURGE, CALLBOT_CALL_PURGE)는 이 시험 프로세스 안에서만 잠깐 바꾸고 되돌린다.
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
import health                # noqa: E402

DAY = 86400.0
NOW = 1_800_000_000.0
KEEP = 180 * DAY


class Base(unittest.TestCase):
    def setUp(self):
        _store.stop_purge_timer()
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self._tmp.name, "portal_data", "callbot.sqlite3")
        self._env = {k: os.environ.pop(k, None) for k in (_store.TICKET_PURGE_ENV, _store.PURGE_ENV)}
        self._timeout = _store.Store.timeout
        _store.STORE.open(self.path)
        self.S = _store.STORE
        _escalation.QUEUE.__init__()
        self.Q = _escalation.QUEUE
        # 다른 시험이 _escalation 을 새로 읽으면(모듈 사본) 알림 자리가 그 사본을 가리킨다.
        # 운영은 한 번만 읽으므로, 여기서는 이 시험이 보는 모듈로 다시 걸고 끝나면 되돌린다.
        self._listener = _store.on_tickets_purged(_escalation._forget_purged)

    def tearDown(self):
        _store.on_tickets_purged(self._listener)
        self.assertTrue(_store.stop_purge_timer())
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _store.Store.timeout = self._timeout
        _store.STORE.timeout = self._timeout
        _store.STORE.open(None)
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        _escalation.QUEUE.__init__()
        cm.reset()
        self._tmp.cleanup()

    def on(self):
        os.environ[_store.TICKET_PURGE_ENV] = "1"

    def put(self, num, ts, state="resolved"):
        tid = "ESC-%04d" % num
        self.assertTrue(self.S.write([
            ("INSERT INTO tickets(id, num, ts, state) VALUES (?, ?, ?, ?)", (tid, num, ts, state)),
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, NULL, 'queued')",
             (tid, ts if isinstance(ts, float) else 0.0)),
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, 'queued', ?)",
             (tid, ts if isinstance(ts, float) else 0.0, state))]))
        return tid

    def ids(self):
        return sorted(r[0] for r in self.S.read("SELECT id FROM tickets"))

    def hist(self):
        return sorted(set(r[0] for r in self.S.read("SELECT ticket FROM ticket_history")))

    def fill(self):
        self.put(1, NOW - 200 * DAY)
        self.put(2, NOW - KEEP - 1)                 # 180일 하고 1초 — 지움
        self.put(3, NOW - KEEP)                     # 정확히 180일 — 남김
        self.put(4, NOW - 10 * DAY)
        self.put(5, NOW + DAY)                      # 앞날 — 남김
        self.put(6, "", state="resolved")           # 숫자가 아닌 시각 — 남김
        self.put(7, 0.0)                            # 0 — 남김


class TestOff(Base):
    def test_every_off_value_deletes_nothing(self):
        self.fill()
        before = (self.ids(), self.hist())
        for v in (None, "", "0", "true", "yes", " 1", "1 ", "01"):
            with self.subTest(value=v):
                if v is None:
                    os.environ.pop(_store.TICKET_PURGE_ENV, None)
                else:
                    os.environ[_store.TICKET_PURGE_ENV] = v
                self.assertFalse(_store.ticket_purge_enabled())
                r = self.S.tickets_purge(NOW)
                self.assertEqual((r["enabled"], r["deleted"], r["skipped"]), (False, 0, "off"))
                self.assertEqual(self.S.daily_purge(NOW)["tickets"]["skipped"], "off")
                self.assertFalse(_store.start_purge_timer(first=0.01, every=0.01))
        self.assertEqual((self.ids(), self.hist()), before)
        self.assertIsNone(self.S.read("SELECT v FROM meta WHERE k=?", (_store.TICKET_PURGE_AT,), one=True))

    def test_call_switch_alone_does_not_touch_tickets(self):
        self.fill()
        os.environ[_store.PURGE_ENV] = "1"
        r = self.S.daily_purge(NOW)
        self.assertEqual(r["tickets"]["skipped"], "off")
        self.assertEqual(len(self.ids()), 7)

    def test_preview_counts_without_deleting(self):
        self.fill()
        self.assertEqual(self.S.tickets_purge_preview(NOW), 2)
        self.assertEqual(self.S.tickets_purge_preview(NOW), 2)
        self.assertEqual(len(self.ids()), 7)

    def test_health_says_off_and_count(self):
        self.fill()
        due = self.S.tickets_purge_preview()                       # 헬스는 지금 시각 기준
        self.assertIn("180일 지난 상담사 연결 기록 지우기 꺼짐(대상 %d건)" % due, health._dep_storage()["detail"])
        self.assertEqual(len(self.ids()), 7)                       # 세기만 한다


class TestOn(Base):
    def test_only_older_than_180_days_with_history(self):
        self.fill()
        self.on()
        r = self.S.tickets_purge(NOW)
        self.assertEqual((r["enabled"], r["deleted"], r["skipped"]), (True, 2, ""))
        left = ["ESC-0003", "ESC-0004", "ESC-0005", "ESC-0006", "ESC-0007"]
        self.assertEqual(self.ids(), left)
        self.assertEqual(self.hist(), left)                       # 이력도 한 묶음으로
        self.assertEqual(self.S.tickets_purge_preview(NOW), 0)

    def test_number_not_reused_after_all_deleted(self):
        # 재현: 예전 ticket_max 는 MAX(num) 만 봐서 다 지우면 0 → 새 접수가 ESC-0001 을 다시 씀
        self.put(1, NOW - 300 * DAY)
        self.put(2, NOW - 200 * DAY)
        self.assertEqual(self.S.ticket_max(), 2)
        self.on()
        self.assertEqual(self.S.tickets_purge(NOW)["deleted"], 2)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.S.read("SELECT MAX(num) FROM tickets", one=True)[0], None)
        self.assertEqual(self.S.ticket_max(), 2)                  # 지운 번호를 기억한다
        self.S.open(self.path)                                     # 다시 켜도
        _escalation.QUEUE.__init__()
        tk = self.Q.enqueue("call-abc123", "request")
        self.assertEqual(tk["id"], "ESC-0003")

    def test_floor_never_goes_down(self):
        self.put(9, NOW - 300 * DAY)
        self.on()
        self.S.tickets_purge(NOW)
        self.put(3, NOW - 200 * DAY)                               # 더 작은 번호가 남아 있다가 지워져도
        self.S.tickets_purge(NOW + DAY)
        self.assertEqual(self.S.ticket_max(), 9)

    def test_once_a_day_and_separate_from_calls(self):
        self.fill()
        self.on()
        os.environ[_store.PURGE_ENV] = "1"
        self.S.calls_purge(NOW)                                    # 통화 쪽 하루 한 번 표시
        self.assertEqual(self.S.tickets_purge(NOW)["deleted"], 2)  # 접수 쪽은 따로
        self.put(8, NOW - 400 * DAY)
        r = self.S.tickets_purge(NOW + 3600)
        self.assertEqual((r["deleted"], r["skipped"]), (0, "today"))
        self.S.open(self.path)                                     # 다시 켜도 하루 한 번
        self.assertEqual(self.S.tickets_purge(NOW + 7200)["skipped"], "today")
        self.assertIn("ESC-0008", self.ids())
        self.assertEqual(self.S.tickets_purge(NOW + DAY)["deleted"], 2)   # 8, 하루 지나 180일을 넘긴 3
        meta = dict(self.S.read("SELECT k, v FROM meta"))
        self.assertEqual(meta[_store.TICKET_PURGE_DELETED], "2")

    def test_memory_list_and_audit_also_drop(self):
        self.on()
        old = self.Q.enqueue("call-old111", "request")
        new = self.Q.enqueue("call-new222", "request")
        self.Q.transition(old["id"], "assigned")
        # 오래된 접수로 만든다(메모리와 저장소 둘 다)
        self.Q._tickets[old["id"]]["ts"] = NOW - 200 * DAY
        self.assertTrue(self.S.write([("UPDATE tickets SET ts=? WHERE id=?", (NOW - 200 * DAY, old["id"]))]))
        self.Q._tickets[new["id"]]["ts"] = NOW - DAY
        self.assertTrue(self.S.write([("UPDATE tickets SET ts=? WHERE id=?", (NOW - DAY, new["id"]))]))
        self.assertEqual(self.S.tickets_purge(NOW)["deleted"], 1)
        self.assertNotIn(old["id"], self.Q._tickets)
        self.assertIn(new["id"], self.Q._tickets)
        self.assertNotIn(old["id"], [e["ticket"] for e in self.Q.audit_log()])
        self.assertIn(new["id"], [e["ticket"] for e in self.Q.audit_log()])
        nxt = self.Q.enqueue("call-next333", "request")
        self.assertEqual(nxt["id"], "ESC-0003")

    def test_memory_only_ticket_older_than_cut_also_drops(self):
        self.on()
        tk = self.Q.enqueue("call-mem444", "request")
        self.assertTrue(self.S.write([("DELETE FROM tickets", ()), ("DELETE FROM ticket_history", ())]))
        self.Q._tickets[tk["id"]]["ts"] = NOW - 181 * DAY        # 저장에 실패해 메모리에만 있던 접수
        self.S.tickets_purge(NOW)
        self.assertNotIn(tk["id"], self.Q._tickets)

    def test_bad_listener_does_not_break(self):
        self.fill()
        self.on()

        def bad(ids, cut):
            raise RuntimeError("boom")
        prev = _store.on_tickets_purged(bad)
        try:
            r = self.S.tickets_purge(NOW)
        finally:
            _store.on_tickets_purged(prev)
        self.assertIs(_store._ticket_listener, _escalation._forget_purged)
        self.assertEqual(r["deleted"], 2)
        self.assertGreater(self.S.errors, 0)

    def test_timer_purges_tickets_without_calls(self):
        now = time.time()
        self.put(1, now - 200 * DAY)
        self.put(2, now - DAY)
        self.on()
        self.assertTrue(_store.start_purge_timer(first=0.01, every=0.01))
        end = time.time() + 5
        while time.time() < end and "ESC-0001" in self.ids():
            time.sleep(0.02)
        self.assertEqual(self.ids(), ["ESC-0002"])

    def test_health_says_on(self):
        self.fill()
        self.on()
        due = self.S.tickets_purge_preview()
        self.assertIn("180일 지난 상담사 연결 기록 지우기 켜짐(대상 %d건)" % due, health._dep_storage()["detail"])
        self.assertEqual(len(self.ids()), 7)                       # 헬스를 읽어도 지우지 않는다


class TestLocked(Base):
    def test_lock_deletes_nothing_console_keeps_working(self):
        self.fill()
        _store.STORE.timeout = 0.2
        self.S.open(self.path)
        self.on()
        other = sqlite3.connect(self.path, timeout=0.2, isolation_level=None)
        try:
            other.execute("BEGIN IMMEDIATE")
            r = self.S.tickets_purge(NOW)
            self.assertEqual((r["deleted"], r["skipped"], r["at"]), (0, "error", None))
            self.assertIsInstance(self.Q.list(), list)             # 콘솔 목록은 그대로 열린다
        finally:
            other.execute("ROLLBACK")
            other.close()
        self.assertIn("ESC-0001", self.ids())
        self.assertIsNone(self.S.read("SELECT v FROM meta WHERE k=?", (_store.TICKET_PURGE_AT,), one=True))
        self.assertEqual(self.S.tickets_purge(NOW)["deleted"], 2)  # 풀린 뒤 다시 하면 된다

    def test_broken_time_row_does_not_break_queue(self):
        # 함께 찾음: 시각이 숫자가 아닌 줄 하나가 있으면 다시 켠 뒤 목록(_hydrate)이 ValueError 로 열리지 않았다
        self.put(1, NOW - DAY, state="queued")
        self.put(2, "", state="queued")
        self.S.open(self.path)
        _escalation.QUEUE.__init__()
        ids = [t["id"] for t in self.Q.list()]
        self.assertIn("ESC-0001", ids)
        self.assertNotIn("ESC-0002", ids)
        self.assertEqual(self.Q.enqueue("call-zz9", "request")["id"], "ESC-0003")

    def test_open_failure_returns_error(self):
        self.fill()
        self.on()
        orig = self.S._ensure

        def boom():
            raise sqlite3.OperationalError("unable to open database file")
        self.S._ensure = boom
        try:
            r = self.S.tickets_purge(NOW)
        finally:
            self.S._ensure = orig
        self.assertEqual((r["deleted"], r["skipped"]), (0, "error"))
        self.assertEqual(len(self.ids()), 7)


if __name__ == "__main__":
    unittest.main()
