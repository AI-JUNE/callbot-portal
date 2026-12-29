# -*- coding: utf-8 -*-
"""C48 다시 봄(12-29 저녁): 접수 줄 없이 남은 상태 이력도 180일이 지나면 지운다.

접수 저장(`ticket_put`)이 잠김 등으로 실패하고 뒤의 상태 바뀜(`ticket_state`)만 저장되면
ticket_history 에 접수 줄이 없는 이력이 남는다. 예전 `tickets_purge` 는 tickets 에 있는
번호의 이력만 지워, 이런 줄은 180일이 지나도 영영 남았다.

실행: python -m pytest tests/test_ticket_purge_review.py -q
시험용 임시 폴더의 sqlite 파일만 쓴다. 스위치는 이 프로세스 안에서만 바꾸고 되돌린다.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

import _escalation           # noqa: E402
import _store                # noqa: E402

DAY = 86400.0
NOW = 1_800_000_000.0
KEEP = 180 * DAY


class Base(unittest.TestCase):
    def setUp(self):
        _store.stop_purge_timer()
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self._tmp.name, "portal_data", "callbot.sqlite3")
        self._env = {k: os.environ.pop(k, None) for k in (_store.TICKET_PURGE_ENV, _store.PURGE_ENV)}
        _store.STORE.open(self.path)
        self.S = _store.STORE
        _escalation.QUEUE.__init__()
        self._listener = _store.on_tickets_purged(_escalation._forget_purged)

    def tearDown(self):
        _store.on_tickets_purged(self._listener)
        self.assertTrue(_store.stop_purge_timer())
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _store.STORE.open(None)
        _store.STORE.errors, _store.STORE.last_error = 0, ""
        _escalation.QUEUE.__init__()
        self._tmp.cleanup()

    def on(self):
        os.environ[_store.TICKET_PURGE_ENV] = "1"

    def ticket(self, num, ts):
        tid = "ESC-%04d" % num
        self.assertTrue(self.S.write([
            ("INSERT INTO tickets(id, num, ts, state) VALUES (?, ?, ?, 'resolved')", (tid, num, ts)),
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, NULL, 'queued')",
             (tid, ts if isinstance(ts, float) else 0.0))]))
        return tid

    def orphan(self, tid, ts):
        """접수 줄 없이 상태 바뀜만 저장된 이력(접수 저장 실패 뒤 상태 바뀜만 적힘)."""
        self.assertTrue(self.S.write([
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, 'queued', 'abandoned')",
             (tid, ts))]))

    def hist(self):
        return sorted(set(r[0] for r in self.S.read("SELECT ticket FROM ticket_history")))


class TestOrphanHistory(Base):
    def test_old_orphan_history_is_deleted(self):
        """재현: 고치기 전에는 ESC-0090 의 이력이 남았다."""
        self.orphan("ESC-0090", NOW - 200 * DAY)
        self.on()
        r = self.S.tickets_purge(NOW)
        self.assertEqual(r["skipped"], "")
        self.assertEqual(self.hist(), [])

    def test_orphan_boundaries_kept(self):
        """정확히 180일, 앞날, 0, 숫자가 아닌 시각의 이력은 남긴다(접수와 같은 기준)."""
        self.orphan("ESC-0091", NOW - KEEP)
        self.orphan("ESC-0092", NOW + DAY)
        self.orphan("ESC-0093", 0.0)
        self.orphan("ESC-0094", "깨짐")
        self.orphan("ESC-0095", NOW - 10 * DAY)
        self.orphan("ESC-0096", NOW - KEEP - 1)    # 180일 하고 1초 — 지움
        self.on()
        self.S.tickets_purge(NOW)
        self.assertEqual(self.hist(), ["ESC-0091", "ESC-0092", "ESC-0093", "ESC-0094", "ESC-0095"])

    def test_kept_ticket_history_untouched_even_if_old(self):
        """남는 접수(시각이 깨졌거나 180일 안)의 이력은 이력 시각이 오래돼도 지우지 않는다."""
        self.ticket(1, "")                   # 시각이 깨진 접수 — 남김, 이력 시각 0
        self.ticket(2, NOW - 10 * DAY)
        self.assertTrue(self.S.write([
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, 'queued', 'resolved')",
             ("ESC-0002", NOW - 300 * DAY))]))   # 시계가 틀렸던 이력
        self.ticket(3, NOW - 200 * DAY)      # 지움
        self.on()
        r = self.S.tickets_purge(NOW)
        self.assertEqual(r["deleted"], 1)
        self.assertEqual(self.hist(), ["ESC-0001", "ESC-0002"])
        self.assertEqual(len(self.S.read("SELECT seq FROM ticket_history WHERE ticket='ESC-0002'")), 2)

    def test_off_keeps_orphans(self):
        self.orphan("ESC-0090", NOW - 200 * DAY)
        for v in (None, "0", "true"):
            with self.subTest(value=v):
                if v is not None:
                    os.environ[_store.TICKET_PURGE_ENV] = v
                self.assertEqual(self.S.tickets_purge(NOW)["skipped"], "off")
        self.assertEqual(self.hist(), ["ESC-0090"])

    def test_orphans_only_once_a_day_and_count_reported(self):
        """접수가 없어도 이력만 지우고, 지운 이력 수를 따로 알리며 하루 한 번을 지킨다."""
        self.orphan("ESC-0090", NOW - 200 * DAY)
        self.orphan("ESC-0090", NOW - 199 * DAY)
        self.on()
        r = self.S.tickets_purge(NOW)
        self.assertEqual((r["deleted"], r.get("history_orphans")), (0, 2))
        self.orphan("ESC-0097", NOW - 200 * DAY)
        r2 = self.S.tickets_purge(NOW + 3600)
        self.assertEqual(r2["skipped"], "today")
        self.assertEqual(self.hist(), ["ESC-0097"])
        r3 = self.S.tickets_purge(NOW + DAY)
        self.assertEqual(r3["skipped"], "")
        self.assertEqual(self.hist(), [])

    def test_orphan_delete_with_tickets_keeps_number_floor(self):
        """이력만 지운 날에는 번호 바닥을 건드리지 않고, 접수와 함께 지우면 예전처럼 남긴다."""
        self.orphan("ESC-0090", NOW - 200 * DAY)
        self.on()
        self.S.tickets_purge(NOW)
        self.assertIsNone(self.S.read("SELECT v FROM meta WHERE k=?", (_store.TICKET_FLOOR,), one=True))
        self.ticket(5, NOW + 2 * DAY - 200 * DAY)
        self.S.tickets_purge(NOW + 2 * DAY)
        self.assertEqual(self.S.ticket_max(), 5)


if __name__ == "__main__":
    unittest.main()
