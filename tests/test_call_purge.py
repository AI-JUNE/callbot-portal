# -*- coding: utf-8 -*-
"""C26 30일 지난 통화 기록 지우기 — 기본 꺼짐.

실행: python -m pytest tests/test_call_purge.py -q
시험용 임시 폴더의 sqlite 파일만 쓴다. 운영 portal_data 는 열지 않는다.
스위치(CALLBOT_CALL_PURGE)는 이 시험 프로세스 안에서만 잠깐 바꾸고 되돌린다.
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
import health                # noqa: E402

DAY = 86400.0
NOW = 1_800_000_000.0        # 고정 시각(시험이 날짜에 흔들리지 않게)
GOOD = "안녕하세요, {brand} AI 상담원입니다. 언제든 상담사 연결을 요청하실 수 있습니다."


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self._tmp.name, "portal_data", "callbot.sqlite3")
        self._env = os.environ.pop(_store.PURGE_ENV, None)
        self._timeout = _store.Store.timeout
        _store.STORE.open(self.path)
        self.S = _store.STORE

    def tearDown(self):
        if self._env is None:
            os.environ.pop(_store.PURGE_ENV, None)
        else:
            os.environ[_store.PURGE_ENV] = self._env
        _store.Store.timeout = self._timeout
        _store.STORE.timeout = self._timeout
        _store.STORE.open(None)
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        disclosure._clear_for_tests()
        cm.reset()
        _escalation.QUEUE.__init__()
        self._tmp.cleanup()

    def on(self):
        os.environ[_store.PURGE_ENV] = "1"

    def put(self, ref, ended, started=None):
        st = (ended - 60) if started is None and isinstance(ended, float) else (started or 0)
        self.assertTrue(self.S.write([(
            "INSERT INTO calls(ref, started, ended, dur, turns, outcome, scenario) VALUES (?, ?, ?, 60, 2, 'bot_completed', NULL)",
            (ref, st, ended))]))

    def refs(self):
        return sorted(r[0] for r in self.S.read("SELECT ref FROM calls"))

    def fill(self):
        self.put("d31", NOW - 31 * DAY)
        self.put("d30x", NOW - 30 * DAY - 1)        # 30일 하고 1초
        self.put("d30", NOW - 30 * DAY)             # 정확히 30일 — 남긴다
        self.put("d29", NOW - 29 * DAY)
        self.put("zero", 0.0)                       # 시각이 빈 것과 같은 값
        self.put("text", "", started=1.0)           # 숫자가 아닌 시각
        self.put("future", NOW + DAY)


class TestOffByDefault(Base):
    def test_every_off_value_deletes_nothing(self):
        self.fill()
        before = self.refs()
        for v in (None, "", "0", "true", "yes", "on", " 1", "1 ", "TRUE", "01"):
            with self.subTest(value=v):
                if v is None:
                    os.environ.pop(_store.PURGE_ENV, None)
                else:
                    os.environ[_store.PURGE_ENV] = v
                self.assertFalse(_store.purge_enabled())
                r = self.S.calls_purge(NOW)
                self.assertEqual((r["enabled"], r["deleted"], r["skipped"]), (False, 0, "off"))
                cm.start("c-%s" % v, ts=NOW - 10)          # 통화가 끝나는 길로도 지우지 않는다
                cm.finish("c-%s" % v, outcome="bot_completed", ts=NOW)
                self.assertTrue(set(before) <= set(self.refs()))
        self.assertIsNone(self.S.read("SELECT v FROM meta WHERE k='purge_at'", one=True))

    def test_health_says_off_and_count(self):
        self.fill()
        dep = health._dep_storage()
        self.assertEqual(dep["status"], health.OK)
        self.assertIn("30일 지난 통화 지우기 꺼짐(대상", dep["detail"])


class TestOn(Base):
    def test_only_older_than_30_days_go(self):
        self.fill()
        self.assertEqual(self.S.calls_purge_preview(NOW), 2)       # 미리 보기: 세기만
        self.assertEqual(len(self.refs()), 7)
        self.on()
        r = self.S.calls_purge(NOW)
        self.assertEqual((r["enabled"], r["deleted"], r["skipped"]), (True, 2, ""))
        self.assertEqual(self.refs(), sorted(["d30", "d29", "zero", "text", "future"]))
        self.assertEqual(self.S.calls_purge_preview(NOW), 0)

    def test_once_a_day_and_twice_is_same(self):
        self.fill()
        self.on()
        self.S.calls_purge(NOW)
        self.put("late", NOW - 40 * DAY)
        r = self.S.calls_purge(NOW + 3600)                         # 같은 날 — 하지 않음
        self.assertEqual((r["deleted"], r["skipped"]), (0, "today"))
        self.assertIn("late", self.refs())
        r = self.S.calls_purge(NOW + DAY)                          # 다음 날 — 함
        self.assertEqual(r["deleted"], 2)                          # late, 그리고 하루 지나 30일을 넘긴 d30
        after = self.refs()
        self.assertIn("d29", after)                                # 그 날 기준 정확히 30일 — 남김
        # 같은 시각에 한 번 더(하루 한 번 표시를 지우고) 돌려도 결과가 같다
        self.assertTrue(self.S.write([("DELETE FROM meta WHERE k='purge_at'", ())]))
        r = self.S.calls_purge(NOW + DAY)
        self.assertEqual(r["deleted"], 0)
        self.assertEqual(self.refs(), after)

    def test_records_only_count_and_time(self):
        self.fill()
        self.on()
        self.S.calls_purge(NOW)
        meta = dict(self.S.read("SELECT k, v FROM meta"))
        self.assertEqual(float(meta["purge_at"]), NOW)
        self.assertEqual(meta["purge_deleted"], "2")
        blob = repr(meta)
        for ref in ("d31", "d30x"):
            self.assertNotIn(ref, blob)                            # 통화 지문을 적지 않는다

    def test_other_tables_untouched(self):
        disclosure.set_text("acme", GOOD, brand="에이씨엠이")
        self.S.ticket_put("ESC-0001", 1, NOW - 90 * DAY, "resolved")
        self.fill()
        counts = lambda: [self.S.read("SELECT COUNT(*) FROM %s" % t, one=True)[0]
                          for t in ("tickets", "ticket_history", "disclosure", "disclosure_history")]
        before = counts()
        self.on()
        self.S.calls_purge(NOW)
        self.assertEqual(counts(), before)

    def test_stats_same_before_and_after(self):
        self.put("old", NOW - 40 * DAY, started=NOW - 40 * DAY - 30)
        self.put("new", NOW - 2 * DAY, started=NOW - 2 * DAY - 30)
        before = {p: cm.summary(p, now=NOW) for p in ("today", "week", "month")}
        self.on()
        self.assertEqual(self.S.calls_purge(NOW)["deleted"], 1)
        after = {p: cm.summary(p, now=NOW) for p in ("today", "week", "month")}
        self.assertEqual(after, before)

    def test_finishing_a_call_runs_it(self):
        self.fill()
        self.on()
        cm.start("live-1", ts=NOW - 30)
        item = cm.finish("live-1", outcome="bot_completed", ts=NOW)
        self.assertIsNotNone(item)
        self.assertNotIn("d31", self.refs())
        self.assertIn("d30", self.refs())

    def test_health_says_on(self):
        self.fill()
        self.on()
        self.assertIn("30일 지난 통화 지우기 켜짐(대상", health._dep_storage()["detail"])


class TestLocked(Base):
    def test_lock_deletes_nothing_and_retries_later(self):
        self.fill()
        _store.STORE.timeout = 0.2
        self.S.open(self.path)                                     # 짧은 대기로 다시 연다
        self.on()
        other = sqlite3.connect(self.path, timeout=0.2, isolation_level=None)
        try:
            other.execute("BEGIN IMMEDIATE")                       # 다른 프로세스가 쓰는 중
            r = self.S.calls_purge(NOW)
            self.assertEqual((r["deleted"], r["skipped"]), (0, "error"))
            cm.start("live-2", ts=NOW - 30)                        # 통화는 끊기지 않는다
            self.assertIsNotNone(cm.finish("live-2", outcome="bot_completed", ts=NOW))
        finally:
            other.execute("ROLLBACK")
            other.close()
        self.assertIn("d31", self.refs())
        self.assertIsNone(self.S.read("SELECT v FROM meta WHERE k='purge_at'", one=True))
        r = self.S.calls_purge(NOW)                                # 풀린 뒤 다시 하면 된다
        self.assertEqual(r["deleted"], 2)
        self.assertIn("d30", self.refs())

    def test_open_failure_returns_error_not_exception(self):
        # C26 다시 봄: 파일 열기(_ensure)가 실패해도 예외 대신 skipped="error" 로 돌려준다
        self.fill()
        self.on()
        orig = self.S._ensure

        def boom():
            raise sqlite3.OperationalError("unable to open database file")
        self.S._ensure = boom
        try:
            r = self.S.calls_purge(NOW)
        finally:
            self.S._ensure = orig
        self.assertEqual((r["enabled"], r["deleted"], r["skipped"], r["at"]), (True, 0, "error", None))
        self.assertIn("d31", self.refs())                          # 아무것도 지우지 않음
        self.assertEqual(self.S.calls_purge(NOW)["deleted"], 2)    # 다음에 다시 하면 된다


if __name__ == "__main__":
    unittest.main()
