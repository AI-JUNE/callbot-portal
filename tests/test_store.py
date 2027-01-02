# -*- coding: utf-8 -*-
"""C9 서버 저장소 — 통화 기록·고지 문구·티켓이 다시 켠 뒤에도 남는가.

실행: python -m pytest tests/test_store.py -q
네트워크·유료 호출 없음. 파일은 시험용 임시 폴더에만 만든다.
"""
import importlib.util
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.path.join(ROOT, "api")
sys.path.insert(0, API)

import _call_metrics as cm   # noqa: E402
import _escalation           # noqa: E402
import _store                # noqa: E402
import disclosure            # noqa: E402
import health                # noqa: E402
import voice                 # noqa: E402

GOOD = "안녕하세요, {brand} AI 상담원입니다. 언제든 상담사 연결을 요청하실 수 있습니다."


def _load_as(name):
    """서버가 엔드포인트 파일을 띄우는 방식 그대로 — 파일 경로로 다른 이름의 모듈을 만든다."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(API, "disclosure.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _dump(path):
    """저장 파일의 모든 표를 글로 — 개인정보가 남았는지 본다."""
    c = sqlite3.connect(path)
    try:
        out = []
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            out.extend(repr(r) for r in c.execute("SELECT * FROM %s" % t))
        return "\n".join(out)
    finally:
        c.close()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self._tmp.name, "portal_data", "callbot.sqlite3")
        self._env = os.environ.pop("CALLBOT_METRICS_SALT", None)
        self._old_q = _escalation.QUEUE

    def tearDown(self):
        _store.STORE.open(None)                     # 메모리로 되돌리고 파일을 닫는다
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        disclosure._clear_for_tests()
        cm.reset()
        _escalation.QUEUE = self._old_q
        _escalation.QUEUE.__init__()
        if self._env is not None:
            os.environ["CALLBOT_METRICS_SALT"] = self._env
        self._tmp.cleanup()

    def restart(self):
        """서버를 다시 켠 것과 같게 — 저장소를 다시 열고 메모리 자료를 비운다."""
        _store.STORE.open(self.path)
        cm.reset()                                  # 파일 모드에서는 메모리 표본만 비운다
        _escalation.QUEUE.__init__()
        return _store.STORE


class TestPath(unittest.TestCase):
    def test_file_only_for_portal_app_folder(self):
        p = _store.default_path(os.path.join("D:", os.sep, "srv", "portal"))
        self.assertEqual(p, os.path.join("D:", os.sep, "srv", "portal_data", "callbot.sqlite3"))
        self.assertIsNone(_store.default_path(os.path.join("D:", os.sep, "srv", "callbot-portal")))

    def test_this_checkout_runs_in_memory(self):
        self.assertEqual(_store.STORE.status()["mode"], "memory")


class TestRestart(Base):
    def test_everything_survives_restart(self):
        _store.STORE.open(self.path)
        self.assertEqual(_store.STORE.status()["mode"], "file")
        disclosure.set_text("acme", GOOD, brand="에이씨엠이")
        cm.start("call-1", scenario="refund", ts=time.time() - 30)
        cm.mark_turn("call-1")
        cm.finish("call-1", outcome="bot_completed")
        d1 = cm.digest("call-1")
        t1 = _escalation.QUEUE.enqueue("s1", "request", "연결 요청")
        _escalation.QUEUE.transition(t1["id"], "assigned")

        self.restart()
        eff = disclosure.effective("acme")
        self.assertEqual(eff["source"], "tenant")
        self.assertIn("에이씨엠이 AI 상담원", eff["text"])
        self.assertEqual(disclosure.history_stats()["count"], 1)
        s = cm.summary("today")
        self.assertEqual(s["sample_size"], 1)
        self.assertEqual(s["calls"]["bot_completed"], 1)
        self.assertEqual(s["avg_turns"], 1.0)
        self.assertEqual(cm.digest("call-1"), d1)           # 소금이 저장소에 남아 같은 지문
        back = {t["id"]: t for t in _escalation.QUEUE.list()}
        self.assertEqual(back[t1["id"]]["state"], "assigned")   # 다시 켠 뒤 목록에 그대로
        self.assertEqual(back[t1["id"]]["summary"], "")         # 요약은 저장하지 않았다
        t2 = _escalation.QUEUE.enqueue("s2", "request", "연결 요청")
        self.assertGreater(int(t2["id"][4:]), int(t1["id"][4:]))   # 번호가 겹치지 않는다
        rows = _store.STORE.read("SELECT from_state, to_state FROM ticket_history WHERE ticket=?"
                                 " ORDER BY seq", (t1["id"],))
        self.assertEqual(rows, [(None, "queued"), ("queued", "assigned")])

    def test_restored_waiting_ticket_expires_by_rule(self):
        """오래 대기한 티켓은 다시 켠 뒤 만료 규칙대로 이탈로 바뀌고 그 바뀜도 남는다."""
        _store.STORE.open(self.path)
        _store.STORE.ticket_put("ESC-0007", 7, time.time() - 3 * 3600, "queued")
        self.restart()
        st = _escalation.QUEUE.stats()
        self.assertEqual((st["queued"], st["abandoned"]), (0, 1))
        self.assertEqual(_store.STORE.read("SELECT state FROM tickets WHERE id='ESC-0007'",
                                           one=True)[0], "abandoned")
        self.assertEqual(_escalation.QUEUE.enqueue("s", "request")["id"], "ESC-0008")

    def test_volatile_flag_and_health_follow_mode(self):
        self.assertIs(_escalation.QUEUE.stats()["volatile"], True)
        self.assertEqual(health._dep_storage()["status"], health.SIMULATED)
        _store.STORE.open(self.path)
        self.assertIs(_escalation.QUEUE.stats()["volatile"], False)
        self.assertEqual(health._dep_storage()["status"], health.OK)
        self.assertIn("다시 켜도 남음", disclosure.persistence())

    def test_old_calls_are_not_read_but_kept(self):
        _store.STORE.open(self.path)
        old = time.time() - 31 * 86400
        cm.start("old", ts=old)
        cm.finish("old", outcome="failed", ts=old + 5)
        self.restart()
        self.assertEqual(cm.summary("month")["sample_size"], 0)
        self.assertEqual(_store.STORE.read("SELECT COUNT(*) FROM calls", one=True)[0], 1)
        self.assertFalse(_store.STORE.clear_memory())       # 파일은 지우는 길이 없다

    def test_no_personal_data_in_file(self):
        _store.STORE.open(self.path)
        cm.start("01012345678", ts=time.time() - 5)
        cm.finish("01012345678", outcome="transferred")
        _escalation.QUEUE.enqueue("01098765432", "request",
                                  "홍길동 고객 010-9876-5432 서울시 강남구 환불 요청")
        blob = _dump(self.path)
        # 12-29: 시각(실수, 예: 1798517376.9876816)과 소금·지문(따옴표 안 12자 이상 16진수)의 우연한 숫자가
        # 「9876」, 「5678」과 겹쳐 가끔 실패했다. 이 둘만 지우고 본다. 전화번호는 소수점이 없고 11자리라 그대로 잡힌다.
        blob = re.sub(r"\d+\.\d+|'[0-9a-f]{12,}'", "", blob)
        self.assertIn("ESC-0001", blob)                   # 지우기가 표 전체를 날리지 않았는지
        for bad in ("01012345678", "01098765432", "5678", "9876", "홍길동", "강남구", "환불 요청"):
            self.assertNotIn(bad, blob)


class TestFailures(Base):
    def test_unwritable_folder_runs_in_memory(self):
        blocker = os.path.join(self._tmp.name, "file.txt")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        _store.STORE.open(os.path.join(blocker, "sub", "callbot.sqlite3"))
        st = _store.STORE.status()
        self.assertEqual(st["mode"], "memory")
        self.assertTrue(st["fell_back"])
        self.assertGreaterEqual(st["errors"], 1)
        disclosure.set_text("acme", GOOD)                    # 통화·설정은 이어진다
        self.assertEqual(disclosure.effective("acme")["source"], "tenant")
        dep = health._dep_storage()
        self.assertEqual(dep["status"], health.ERROR)
        self.assertNotIn(self._tmp.name, json.dumps(dep, ensure_ascii=False))   # 경로를 싣지 않는다

    def test_broken_file_is_left_alone(self):
        os.makedirs(os.path.dirname(self.path))
        junk = b"this is not a database" * 50
        with open(self.path, "wb") as f:
            f.write(junk)
        _store.STORE.open(self.path)
        self.assertEqual(_store.STORE.status()["mode"], "memory")
        self.assertEqual(_store.STORE.status()["last_error"], "DatabaseError")
        cm.start("c", ts=time.time() - 3)
        self.assertIsNotNone(cm.finish("c"))
        _store.STORE.open(None)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), junk)                 # 지우거나 덮지 않는다

    def test_write_failure_moves_to_memory_and_keeps_data(self):
        _store.STORE.open(self.path)
        disclosure.set_text("acme", GOOD)
        orig = _store.Store._run

        def broken(self, statements):
            if self.mode == "file":
                raise sqlite3.OperationalError("disk I/O error")
            return orig(self, statements)
        _store.Store._run = broken
        try:
            cm.start("c2", ts=time.time() - 3)
            cm.finish("c2", outcome="bot_completed")
        finally:
            _store.Store._run = orig
        st = _store.STORE.status()
        self.assertEqual((st["mode"], st["fell_back"]), ("memory", True))
        self.assertEqual(disclosure.effective("acme")["source"], "tenant")   # 앞 자료도 옮겨 감
        self.assertEqual(cm.summary()["sample_size"], 1)

    def test_other_process_lock_does_not_split_data(self):
        """다른 프로세스가 잠깐 잠그면 메모리로 넘어가지 않는다(자료가 두 갈래가 되지 않게)."""
        _store.STORE.timeout = 0.1
        try:
            _store.STORE.open(self.path)
            other = sqlite3.connect(self.path, timeout=0.1, isolation_level=None)
            other.execute("BEGIN IMMEDIATE")
            try:
                self.assertFalse(_store.STORE.call_put("x1", {"started": 1, "ended": 2, "dur": 1,
                                                             "turns": 0, "outcome": "failed"}))
                st = _store.STORE.status()
                self.assertEqual((st["mode"], st["fell_back"]), ("file", False))
                self.assertGreaterEqual(st["errors"], 1)
            finally:
                other.execute("ROLLBACK")
                other.close()
            self.assertTrue(_store.STORE.call_put("x2", {"started": 1, "ended": 2, "dur": 1,
                                                        "turns": 0, "outcome": "failed"}))
        finally:
            del _store.STORE.timeout

    def test_call_fingerprint_stable_when_read_fails(self):
        _store.STORE.open(self.path)
        d1 = cm.digest("same-call")
        orig = _store.Store.read
        _store.Store.read = lambda self, *a, **k: None       # 읽기가 잠깐 실패해도
        try:
            self.assertEqual(cm.digest("same-call"), d1)     # 같은 통화는 같은 지문
        finally:
            _store.Store.read = orig

    def test_concurrent_writes(self):
        _store.STORE.open(self.path)
        now = time.time()

        def work(k):
            for i in range(25):
                cid = "t%d-%d" % (k, i)
                cm.start(cid, ts=now - 10)
                cm.finish(cid, outcome="bot_completed", ts=now)
        th = [threading.Thread(target=work, args=(k,)) for k in range(8)]
        for t in th:
            t.start()
        for t in th:
            t.join()
        self.assertEqual(_store.STORE.read("SELECT COUNT(*) FROM calls", one=True)[0], 200)
        self.assertEqual(_store.STORE.status()["errors"], 0)

    def test_same_event_twice_is_one_row(self):
        _store.STORE.open(self.path)
        now = time.time()
        cm.start("dup", ts=now - 5)
        cm.start("dup", ts=now - 4)                          # answered 재배달
        cm.finish("dup", outcome="bot_completed", ts=now)
        cm.finish("dup", outcome="bot_completed", ts=now)    # 종료 재배달
        ref = cm.digest("dup")
        _store.STORE.call_put(ref, {"started": 1, "ended": 2, "dur": 1, "turns": 0,
                                    "outcome": "failed", "scenario": None})
        self.assertEqual(_store.STORE.read("SELECT COUNT(*) FROM calls", one=True)[0], 1)
        self.assertTrue(_store.STORE.ticket_put("ESC-0042", 42, now, "queued"))
        _store.STORE.ticket_put("ESC-0042", 42, now, "queued")
        self.assertEqual(_store.STORE.read("SELECT COUNT(*) FROM tickets", one=True)[0], 1)


class TestBackupRestore(Base):
    """C5 남은 항목 — 백업에서 되살리기를 시험용 사본으로 해 본다."""

    def _fill(self):
        _store.STORE.open(self.path)
        disclosure.set_text("acme", GOOD, brand="에이씨엠이")
        cm.start("b1", ts=time.time() - 20)
        cm.finish("b1", outcome="bot_completed")
        return _escalation.QUEUE.enqueue("s", "request", "연결 요청")

    def test_restore_from_online_backup_copy(self):
        tk = self._fill()
        bak = os.path.join(self._tmp.name, "backup", "callbot-copy.sqlite3")
        self.assertTrue(_store.STORE.backup_to(bak))
        # 백업 뒤에 생긴 변경은 사본에 없다(백업 시점의 자료만 되살아난다)
        disclosure.reset("acme")
        # 원본을 잃었다고 보고 사본으로 연다
        self.path = bak
        self.restart()
        self.assertEqual(disclosure.effective("acme")["source"], "tenant")
        self.assertEqual(cm.summary()["sample_size"], 1)
        self.assertIn(tk["id"], [t["id"] for t in _escalation.QUEUE.list()])
        self.assertEqual(_store.STORE.status()["mode"], "file")

    def test_backup_never_overwrites(self):
        self._fill()
        bak = os.path.join(self._tmp.name, "b.sqlite3")
        with open(bak, "wb") as f:
            f.write(b"older backup")
        self.assertFalse(_store.STORE.backup_to(bak))
        with open(bak, "rb") as f:
            self.assertEqual(f.read(), b"older backup")

    def test_unopened_store_file_is_not_backed_up_as_empty(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "wb") as f:
            f.write(b"broken file " * 64)
        _store.STORE.open(self.path)
        bak = os.path.join(self._tmp.name, "empty.sqlite3")
        self.assertFalse(_store.STORE.backup_to(bak))
        self.assertFalse(os.path.exists(bak))

    def test_failed_backup_leaves_no_half_file(self):
        self._fill()

        class Broken(object):
            def __init__(self, conn):
                self.conn = conn

            def backup(self, out):
                out.execute("CREATE TABLE half (x)")
                raise sqlite3.OperationalError("disk is full")

            def close(self):
                self.conn.close()

        real = _store.STORE._conn
        bak = os.path.join(self._tmp.name, "half.sqlite3")
        _store.STORE._conn = Broken(real)
        try:
            self.assertFalse(_store.STORE.backup_to(bak))
        finally:
            _store.STORE._conn = real
        self.assertFalse(os.path.exists(bak))
        self.assertTrue(_store.STORE.backup_to(bak))

    def test_copy_of_stopped_file_also_restores(self):
        """RUNBOOK 의 「서버를 멈추고 파일을 복사」 방법."""
        import shutil
        self._fill()
        _store.STORE.open(None)                              # 서버를 멈춘 것과 같게 파일을 닫는다
        bak = os.path.join(self._tmp.name, "plain-copy.sqlite3")
        shutil.copyfile(self.path, bak)
        self.path = bak
        self.restart()
        self.assertEqual(disclosure.effective("acme")["source"], "tenant")
        self.assertEqual(cm.summary()["sample_size"], 1)


class TestDisclosureTwoCopies(Base):
    def test_console_copy_reaches_call_greeting(self):
        """서버가 `api_disclosure` 로 띄운 모듈에서 바꾼 문구가 voice 의 `disclosure` 에 닿는다."""
        api_disclosure = _load_as("api_disclosure")
        self.assertIsNot(api_disclosure, disclosure)
        api_disclosure.set_text("acme", GOOD, brand="에이씨엠이")
        self.assertIn("에이씨엠이 AI 상담원", voice.greeting("acme"))
        api_disclosure.reset("acme")
        self.assertEqual(disclosure.effective("acme")["source"], "default")

    def test_same_with_file_store(self):
        _store.STORE.open(self.path)
        api_disclosure = _load_as("api_disclosure_f")
        api_disclosure.set_text("acme", GOOD, brand="에이씨엠이")
        self.restart()
        self.assertIn("에이씨엠이 AI 상담원", voice.greeting("acme"))

    def test_stored_text_without_notice_gets_notice(self):
        """저장 파일을 손으로 고쳐 AI·상담사 안내가 빠져도 인사말에는 붙는다."""
        _store.STORE.open(self.path)
        rec = {"tenant_id": "acme", "brand": "에이씨엠이", "text": "에이씨엠이입니다. 무엇을 도와드릴까요?",
               "version": 1, "updated_at": "t", "warnings": []}
        _store.STORE.disclosure_save(rec, {"ts": "t", "tenant_id": "acme", "op": "set",
                                           "version": 1, "from_version": 0})
        g = voice.greeting("acme")
        self.assertIn("인공지능", g)
        self.assertIn("상담사", g)

    def test_save_failure_is_reported_not_swallowed(self):
        orig = _store.Store.write
        _store.Store.write = lambda self, st: False
        try:
            with self.assertRaises(RuntimeError):
                disclosure.set_text("acme", GOOD)
        finally:
            _store.Store.write = orig
        self.assertEqual(disclosure.effective("acme")["source"], "default")


if __name__ == "__main__":
    unittest.main()
