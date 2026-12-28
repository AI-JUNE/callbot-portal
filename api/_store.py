# -*- coding: utf-8 -*-
"""서버 저장소 — 통화 기록·AI 고지 문구·상담사 넘김 티켓(C9, 2026-12-28 대표 승인).

파이썬 표준 `sqlite3` 하나만 쓴다(새 라이브러리·새 환경 값 없음).

## 파일 자리
앱 폴더(이 파일의 부모의 부모) 이름이 `portal` 일 때만(사무실 서버 배치) 그 옆
`portal_data/callbot.sqlite3` 에 둔다. 앱 폴더 안은 배포 때 지워지고 주소로
내려받힐 수 있어서 두지 않는다. 그 밖(Vercel·개발 PC·시험)은 **메모리 DB** 로
돈다 — 같은 코드 경로를 쓰고, 다시 켜면 사라진다.

## 저장하는 것 / 저장하지 않는 것
  통화:  지문(HMAC 앞 12자), 시작, 끝, 길이, 턴 수, 결과, 시나리오
  고지:  지금 문구(고객사별)와 변경 이력
  티켓:  번호, 시각, 상태, 상태 이력(시각·이전·다음)
  하지 않는 것: 손님 말, 전화번호, 티켓 요약·사유 원문(가리기가 이름·주소·
  한글로 읽은 번호를 다 거르지 못한다).

## 안전
  - 사건마다 바로 커밋한다(autocommit). 강제 종료돼도 앞선 사건은 남는다.
  - 연결 하나를 재진입 락으로 감싸 여러 스레드가 함께 써도 안전하다.
  - 파일을 못 열거나(쓸 수 없는 폴더·깨진 파일) 쓰다가 실패하면 **통화를 끊지
    않고** 메모리 DB 로 옮겨 이어 간다. 옮길 때 읽을 수 있는 자료는 복사해 간다.
    깨진 파일은 지우거나 덮지 않는다(사람이 보고 판단).
    실패 횟수와 지금 모드는 `/api/health` 의 storage 항목에 보인다.
  - 같은 사건이 두 번 와도 한 번만 남는다(통화 지문·티켓 번호가 기본 키).
  - 통화는 30일 지난 것을 읽지 않지만 **지우는 길은 없다**(보관 기간은 대표 결정).

되돌리기: 이 파일을 쓰는 네 곳(`_call_metrics`, `_escalation`, `disclosure`,
`health`)이 저장소를 못 쓰면 메모리로 도는 길을 이미 갖고 있으므로, 서버에서
`portal_data/callbot.sqlite3` 를 다른 이름으로 옮기면 빈 저장소로 새로 시작한다.
코드까지 되돌리려면 이 기능을 넣은 커밋을 `git revert` 한다.
"""
from __future__ import annotations

import os
import sqlite3
import threading

APP_DIR_NAME = "portal"
DATA_DIR_NAME = "portal_data"
DB_NAME = "callbot.sqlite3"
SCHEMA_VERSION = 1

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS calls (ref TEXT PRIMARY KEY, started REAL NOT NULL,"
    " ended REAL NOT NULL, dur REAL NOT NULL, turns INTEGER NOT NULL,"
    " outcome TEXT NOT NULL, scenario TEXT)",
    "CREATE INDEX IF NOT EXISTS calls_ended ON calls(ended)",
    "CREATE TABLE IF NOT EXISTS disclosure (tenant_id TEXT PRIMARY KEY, brand TEXT NOT NULL,"
    " text TEXT NOT NULL, version INTEGER NOT NULL, updated_at TEXT NOT NULL,"
    " warnings TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS disclosure_history (seq INTEGER PRIMARY KEY AUTOINCREMENT,"
    " ts TEXT NOT NULL, tenant_id TEXT NOT NULL, op TEXT NOT NULL, version INTEGER NOT NULL,"
    " from_version INTEGER NOT NULL, actor TEXT NOT NULL DEFAULT '', text TEXT, brand TEXT)",
    "CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, num INTEGER NOT NULL,"
    " ts REAL NOT NULL, state TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ticket_history (seq INTEGER PRIMARY KEY AUTOINCREMENT,"
    " ticket TEXT NOT NULL, ts REAL NOT NULL, from_state TEXT, to_state TEXT NOT NULL)",
)


def _is_busy(e):
    """다른 연결이 잠금을 쥔 일시적 실패인가(파일 고장이 아니다)."""
    msg = str(e).lower()
    return isinstance(e, sqlite3.OperationalError) and ("locked" in msg or "busy" in msg)


def default_path(app_dir=None):
    """사무실 서버 배치(앱 폴더 이름 `portal`)일 때만 파일 경로, 아니면 None(메모리)."""
    app = os.path.abspath(app_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.basename(app).lower() != APP_DIR_NAME:
        return None
    return os.path.join(os.path.dirname(app), DATA_DIR_NAME, DB_NAME)


class Store(object):
    def __init__(self):
        self._lock = threading.RLock()
        self._conn = None
        self.path = None          # 요청한 파일 경로(None = 메모리 요청)
        self.mode = "memory"      # file | memory
        self.errors = 0           # 열기·쓰기·읽기 실패 횟수(삼키지 않고 센다)
        self.last_error = ""      # 마지막 실패의 예외 이름(문구·경로는 싣지 않는다)
        self.fell_back = False    # 파일을 쓰다가 메모리로 옮겼는가

    # -- 열기 ---------------------------------------------------------------
    def open(self, path=None):
        """`path` 가 있으면 파일, 없으면 메모리. 파일이 안 되면 메모리로 연다."""
        with self._lock:
            self._close()
            self.path = path
            self.fell_back = False
            self._salt_cache = None
            if path:
                try:
                    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
                    conn = self._connect(path)
                    self._init(conn)
                    self._conn, self.mode = conn, "file"
                    return self
                except Exception as e:
                    self._note(e)
                    self.fell_back = True
            conn = self._connect(":memory:")
            self._init(conn)
            self._conn, self.mode = conn, "memory"
            return self

    timeout = 5.0             # 다른 프로세스의 잠금을 기다리는 초(시험은 짧게 바꾼다)

    def _connect(self, target):
        conn = sqlite3.connect(target, timeout=self.timeout, isolation_level=None,
                               check_same_thread=False)
        return conn

    @staticmethod
    def _init(conn):
        for sql in _SCHEMA:
            conn.execute(sql)
        row = conn.execute("PRAGMA quick_check").fetchone()
        if not row or row[0] != "ok":
            raise sqlite3.DatabaseError("quick_check failed")
        conn.execute("INSERT OR IGNORE INTO meta(k, v) VALUES ('schema', ?)", (str(SCHEMA_VERSION),))

    def _close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def _note(self, e):
        self.errors += 1
        self.last_error = type(e).__name__

    def _ensure(self):
        if self._conn is None:
            self.open(default_path())

    def _fallback(self):
        """파일 쓰기가 실패했다 — 읽을 수 있는 자료를 메모리 DB 로 옮겨 이어 간다."""
        mem = self._connect(":memory:")
        try:
            if self._conn is not None:
                self._conn.backup(mem)
            self._init(mem)
        except Exception as e:
            self._note(e)
            mem.close()
            mem = self._connect(":memory:")
            self._init(mem)
        self._close()
        self._conn, self.mode, self.fell_back = mem, "memory", True

    # -- 실행 ---------------------------------------------------------------
    def write(self, statements):
        """[(sql, params)] 를 한 거래로 적는다. 성공 True.

        파일에서 실패하면 메모리로 옮겨 **한 번 더** 적는다(통화는 이어진다).
        """
        with self._lock:
            self._ensure()
            for attempt in (0, 1):
                try:
                    self._run(statements)
                    return True
                except Exception as e:
                    self._note(e)
                    if self.mode == "file" and _is_busy(e):
                        # 다른 프로세스가 잠깐 잡고 있는 것 — 메모리로 넘어가면 자료가
                        # 두 갈래로 나뉜다. 한 번 더 기다려 보고, 그래도 안 되면 이 사건만
                        # 못 적은 것으로 센다(파일 모드 유지).
                        if attempt == 0:
                            continue
                        return False
                    if attempt == 0 and self.mode == "file":
                        self._fallback()
                        continue
                    return False
            return False                       # pragma: no cover

    def _run(self, statements):
        c = self._conn
        c.execute("BEGIN IMMEDIATE")
        try:
            for sql, params in statements:
                c.execute(sql, params)
            c.execute("COMMIT")
        except Exception:
            try:
                c.execute("ROLLBACK")
            except Exception:
                pass
            raise

    def read(self, sql, params=(), one=False):
        """읽기. 실패면 None(호출부가 메모리 사본으로 대신한다)."""
        with self._lock:
            self._ensure()
            try:
                cur = self._conn.execute(sql, params)
                return cur.fetchone() if one else cur.fetchall()
            except Exception as e:
                self._note(e)
                return None

    def backup_to(self, dest):
        """돌고 있는 저장소를 `dest` 파일로 복사한다(sqlite 온라인 백업, 서버를 멈추지 않아도 됨).

        `dest` 가 이미 있으면 덮지 않고 False — 앞선 백업을 지우는 길을 만들지 않는다.
        """
        with self._lock:
            self._ensure()
            if os.path.exists(dest):
                return False
            out = None
            try:
                os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
                out = sqlite3.connect(dest)
                self._conn.backup(out)
                return True
            except Exception as e:
                self._note(e)
                return False
            finally:
                if out is not None:
                    out.close()

    def status(self):
        with self._lock:
            return {"mode": self.mode, "configured_file": bool(self.path),
                    "fell_back": self.fell_back, "errors": self.errors,
                    "last_error": self.last_error}

    # -- 메타 ---------------------------------------------------------------
    def salt(self):
        """통화 지문 소금 — 저장소에 한 번 만들어 두고 계속 쓴다. 실패면 None."""
        with self._lock:
            # 한 번 읽은 값은 기억한다 — 사건마다 읽다가 잠깐 실패하면 같은 통화의
            # 지문이 달라져 시작과 끝이 이어지지 않는다. 다시 열면(open) 새로 읽는다.
            if getattr(self, "_salt_cache", None):
                return self._salt_cache
            row = self.read("SELECT v FROM meta WHERE k='call_salt'", one=True)
            if not row:
                v = os.urandom(16).hex()
                if not self.write([("INSERT OR IGNORE INTO meta(k, v) VALUES ('call_salt', ?)", (v,))]):
                    return None
                row = self.read("SELECT v FROM meta WHERE k='call_salt'", one=True)
            self._salt_cache = row[0] if row else None
            return self._salt_cache

    # -- 통화 ---------------------------------------------------------------
    def call_put(self, ref, item):
        return self.write([(
            "INSERT OR IGNORE INTO calls(ref, started, ended, dur, turns, outcome, scenario)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ref, float(item["started"]), float(item["ended"]), float(item["dur"]),
             int(item["turns"]), item["outcome"], item.get("scenario")))])

    def calls_summary(self, since, limit):
        """`since` 뒤에 끝난 통화 중 최근 `limit` 건의 합계. 실패면 None.

        반환 {"n", "counts": {결과: 건수}, "dur", "turns", "first"}
        """
        rows = self.read(
            "SELECT outcome, COUNT(*), SUM(dur), SUM(turns) FROM ("
            " SELECT outcome, dur, turns FROM calls WHERE ended >= ?"
            " ORDER BY ended DESC LIMIT ?) GROUP BY outcome", (float(since), int(limit)))
        first = self.read("SELECT MIN(started) FROM calls", one=True)
        if rows is None or first is None:
            return None
        counts, n, dur, turns = {}, 0, 0.0, 0
        for outcome, c, d, t in rows:
            counts[outcome] = int(c)
            n += int(c)
            dur += float(d or 0)
            turns += int(t or 0)
        return {"n": n, "counts": counts, "dur": dur, "turns": turns, "first": first[0]}

    # -- 고지 ---------------------------------------------------------------
    def disclosure_save(self, rec, hist):
        return self.write([
            ("INSERT OR REPLACE INTO disclosure(tenant_id, brand, text, version, updated_at, warnings)"
             " VALUES (?, ?, ?, ?, ?, ?)",
             (rec["tenant_id"], rec["brand"], rec["text"], int(rec["version"]),
              rec["updated_at"], ",".join(rec.get("warnings") or ()))),
            self._hist_stmt(hist)])

    def disclosure_hist(self, hist):
        return self.write([self._hist_stmt(hist)])

    def disclosure_reset(self, tenant_id, hist):
        return self.write([("DELETE FROM disclosure WHERE tenant_id = ?", (tenant_id,)),
                           self._hist_stmt(hist)])

    @staticmethod
    def _hist_stmt(h):
        return ("INSERT INTO disclosure_history(ts, tenant_id, op, version, from_version, actor, text, brand)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (h["ts"], h["tenant_id"], h["op"], int(h["version"]), int(h["from_version"]),
                 h.get("actor") or "", h.get("text"), h.get("brand")))

    def disclosure_load(self, hist_limit):
        """(고객사별 문구 dict, 최근 이력 list, 이력 전체 건수). 실패면 None."""
        with self._lock:
            rows = self.read("SELECT tenant_id, brand, text, version, updated_at, warnings"
                             " FROM disclosure ORDER BY tenant_id")
            hist = self.read("SELECT ts, tenant_id, op, version, from_version, actor, text, brand"
                             " FROM disclosure_history ORDER BY seq DESC LIMIT ?", (int(hist_limit),))
            total = self.read("SELECT COUNT(*) FROM disclosure_history", one=True)
        if rows is None or hist is None or total is None:
            return None
        tenants = {}
        for tid, brand, text, ver, upd, warn in rows:
            tenants[tid] = {"tenant_id": tid, "brand": brand, "text": text, "version": int(ver),
                            "updated_at": upd, "warnings": [w for w in (warn or "").split(",") if w]}
        out = []
        for ts, tid, op, ver, frm, actor, text, brand in reversed(hist):
            h = {"ts": ts, "tenant_id": tid, "op": op, "version": int(ver),
                 "from_version": int(frm), "actor": actor or ""}
            if op == "set":
                h["text"], h["brand"] = text, brand
            out.append(h)
        return tenants, out, int(total[0])

    # -- 티켓 ---------------------------------------------------------------
    def ticket_max(self):
        row = self.read("SELECT MAX(num) FROM tickets", one=True)
        if not row or row[0] is None:
            return 0
        return int(row[0])

    def ticket_recent(self, limit):
        """최근 티켓 [(번호 문자열, 번호, 시각, 상태)] — 다시 켠 뒤 큐를 채울 때. 실패면 None."""
        return self.read("SELECT id, num, ts, state FROM tickets ORDER BY num DESC LIMIT ?",
                         (int(limit),))

    def ticket_put(self, tid, num, ts, state):
        return self.write([
            ("INSERT OR IGNORE INTO tickets(id, num, ts, state) VALUES (?, ?, ?, ?)",
             (tid, int(num), float(ts), state)),
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, NULL, ?)",
             (tid, float(ts), state))])

    def ticket_state(self, tid, old, new, ts):
        return self.write([
            ("UPDATE tickets SET state = ? WHERE id = ?", (new, tid)),
            ("INSERT INTO ticket_history(ticket, ts, from_state, to_state) VALUES (?, ?, ?, ?)",
             (tid, float(ts), old, new))])

    # -- 시험용 ---------------------------------------------------------------
    def clear_memory(self, tables=("calls", "disclosure", "disclosure_history",
                                   "tickets", "ticket_history")):
        """**메모리 모드에서만** 비운다(시험 격리용). 파일 저장소는 지우는 길이 없다."""
        with self._lock:
            self._ensure()
            if self.mode != "memory":
                return False
            for t in tables:
                self._conn.execute("DELETE FROM %s" % t)
            return True


STORE = Store()
STORE.open(default_path())
