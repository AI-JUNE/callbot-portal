# -*- coding: utf-8 -*-
"""C47 30일 지난 통화 지우기를 통화가 없는 날에도 하루 한 번 — 기본 꺼짐 그대로.

실행: python -m pytest tests/test_call_purge_daily.py -q
시험용 임시 폴더의 sqlite 파일만 쓴다. 운영 portal_data 는 열지 않는다.
스위치(CALLBOT_CALL_PURGE)는 이 시험 프로세스 안에서만 잠깐 바꾸고 되돌린다.
뒤에서 도는 실은 짧은 간격으로 띄우고 시험마다 멈춘다.
"""
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import _call_metrics as cm   # noqa: E402
import _store                # noqa: E402

DAY = 86400.0


class Base(unittest.TestCase):
    def setUp(self):
        _store.stop_purge_timer()
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self._tmp.name, "portal_data", "callbot.sqlite3")
        self._env = os.environ.pop(_store.PURGE_ENV, None)
        self._timeout = _store.Store.timeout
        _store.STORE.open(self.path)
        self.S = _store.STORE
        self.now = time.time()

    def tearDown(self):
        self.assertTrue(_store.stop_purge_timer())
        if self._env is None:
            os.environ.pop(_store.PURGE_ENV, None)
        else:
            os.environ[_store.PURGE_ENV] = self._env
        _store.Store.timeout = self._timeout
        _store.STORE.timeout = self._timeout
        _store.STORE.open(None)
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        cm.reset()
        self._tmp.cleanup()

    def on(self):
        os.environ[_store.PURGE_ENV] = "1"

    def put(self, ref, ended):
        self.assertTrue(self.S.write([(
            "INSERT INTO calls(ref, started, ended, dur, turns, outcome, scenario)"
            " VALUES (?, ?, ?, 60, 2, 'bot_completed', NULL)", (ref, ended - 60, ended))]))

    def refs(self):
        return sorted(r[0] for r in self.S.read("SELECT ref FROM calls"))

    def fill(self):
        self.put("d31", self.now - 31 * DAY)
        self.put("d30", self.now - 30 * DAY + 600)   # 30일이 되려면 10분 남음 — 남긴다
        self.put("d2", self.now - 2 * DAY)

    def wait_for(self, cond, limit=5.0):
        end = time.time() + limit
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.02)
        return cond()


class TestReproAndDaily(Base):
    def test_without_calls_old_rows_used_to_stay(self):
        # 재현: 통화가 끝나지 않으면 아무도 calls_purge 를 부르지 않는다(실을 띄우지 않은 상태)
        self.fill()
        self.on()
        time.sleep(0.1)
        self.assertIn("d31", self.refs())
        self.assertFalse(_store.purge_timer_running())

    def test_timer_purges_without_any_call(self):
        self.fill()
        self.on()
        self.assertTrue(_store.start_purge_timer(first=0.01, every=0.01))
        self.assertTrue(self.wait_for(lambda: "d31" not in self.refs()))
        self.assertEqual(self.refs(), ["d2", "d30"])               # 30일이 안 된 줄은 남김
        meta = dict(self.S.read("SELECT k, v FROM meta"))
        self.assertEqual(meta["purge_deleted"], "1")

    def test_timer_runs_at_most_once_a_day(self):
        self.on()
        self.assertTrue(_store.start_purge_timer(first=0.01, every=0.01))
        self.assertTrue(self.wait_for(
            lambda: self.S.read("SELECT v FROM meta WHERE k='purge_at'", one=True) is not None))
        at = self.S.read("SELECT v FROM meta WHERE k='purge_at'", one=True)[0]
        self.put("late", self.now - 40 * DAY)                      # 오늘 이미 했다 — 남는다
        time.sleep(0.2)                                            # 실이 여러 번 돈다
        self.assertIn("late", self.refs())
        self.assertEqual(self.S.read("SELECT v FROM meta WHERE k='purge_at'", one=True)[0], at)

    def test_only_one_thread_and_daemon(self):
        self.on()
        self.assertTrue(_store.start_purge_timer(first=10, every=10))
        self.assertFalse(_store.start_purge_timer(first=10, every=10))   # 두 번째는 띄우지 않음
        names = [t for t in threading.enumerate() if t.name == "callbot-call-purge"]
        self.assertEqual(len(names), 1)
        self.assertTrue(names[0].daemon)                           # 서버가 꺼질 때 붙잡지 않음
        t0 = time.time()
        self.assertTrue(_store.stop_purge_timer())                 # 긴 대기 중에도 바로 멈춘다
        self.assertLess(time.time() - t0, 2.0)
        self.assertFalse(_store.purge_timer_running())


class TestOff(Base):
    def test_off_values_start_nothing_and_delete_nothing(self):
        self.fill()
        for v in (None, "", "0", "true", " 1", "01"):
            with self.subTest(value=v):
                if v is None:
                    os.environ.pop(_store.PURGE_ENV, None)
                else:
                    os.environ[_store.PURGE_ENV] = v
                self.assertFalse(_store.start_purge_timer(first=0.01, every=0.01))
                self.assertFalse(_store.purge_timer_running())
        self.assertIn("d31", self.refs())

    def test_switched_off_while_running_deletes_nothing(self):
        self.fill()
        self.on()
        self.assertTrue(_store.start_purge_timer(first=0.2, every=0.01))
        os.environ[_store.PURGE_ENV] = "0"                         # 첫 확인 전에 끔
        time.sleep(0.4)
        self.assertIn("d31", self.refs())
        self.assertIsNone(self.S.read("SELECT v FROM meta WHERE k='purge_at'", one=True))


class TestRestartAndOverlap(Base):
    def test_restart_does_not_purge_twice_a_day(self):
        self.fill()
        self.on()
        self.assertEqual(self.S.calls_purge(self.now)["deleted"], 1)
        self.put("late", self.now - 40 * DAY)
        self.S.open(self.path)                                     # 서버를 다시 켠 것과 같다
        r = self.S.calls_purge(self.now + 3600)
        self.assertEqual((r["deleted"], r["skipped"]), (0, "today"))
        self.assertIn("late", self.refs())
        self.assertEqual(self.S.calls_purge(self.now + DAY)["deleted"], 2)   # late, 하루 지나 30일을 넘긴 d30
        self.assertEqual(self.refs(), ["d2"])

    def test_call_end_and_timer_together_once(self):
        self.fill()
        self.on()
        results = []

        def tick():
            results.append(self.S.calls_purge(self.now))
        ths = [threading.Thread(target=tick) for _ in range(4)]
        for t in ths:
            t.start()
        cm.start("live-1", ts=self.now - 30)
        self.assertIsNotNone(cm.finish("live-1", outcome="bot_completed", ts=self.now))
        for t in ths:
            t.join(5)
        done = [r for r in results if r["skipped"] == ""]
        self.assertLessEqual(len(done), 1)
        self.assertNotIn("d31", self.refs())

    def test_other_process_finished_first_is_seen_inside_lock(self):
        # 바깥에서 본 뒤 잠금을 쥐기 전에 다른 프로세스가 먼저 했다 — 다시 하지 않는다
        self.fill()
        self.on()
        orig = _store._purged_today
        calls = {"n": 0}
        path, now = self.path, self.now

        def racing(conn, t):
            calls["n"] += 1
            if calls["n"] == 1:
                other = sqlite3.connect(path, isolation_level=None)
                try:
                    other.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('purge_at', ?)", (repr(now - 10),))
                finally:
                    other.close()
                return None
            return orig(conn, t)
        _store._purged_today = racing
        try:
            r = self.S.calls_purge(now)
        finally:
            _store._purged_today = orig
        self.assertEqual((r["deleted"], r["skipped"]), (0, "today"))
        self.assertIn("d31", self.refs())
        self.assertEqual(calls["n"], 2)


class TestLocked(Base):
    def test_lock_keeps_timer_alive_and_retries(self):
        self.fill()
        _store.STORE.timeout = 0.05
        self.S.open(self.path)
        self.on()
        other = sqlite3.connect(self.path, timeout=0.05, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")                           # 다른 프로세스가 쓰는 중
        try:
            self.assertTrue(_store.start_purge_timer(first=0.01, every=0.05))
            self.assertTrue(self.wait_for(lambda: self.S.errors > 0))
            self.assertTrue(_store.purge_timer_running())          # 실은 멈추지 않는다
        finally:
            other.execute("ROLLBACK")
            other.close()
        self.assertTrue(self.wait_for(lambda: "d31" not in self.refs()))   # 풀린 뒤 다음에 다시
        self.assertEqual(_store.timer_errors, 0)


if __name__ == "__main__":
    unittest.main()
