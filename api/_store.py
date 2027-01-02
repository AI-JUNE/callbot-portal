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
  - 통화는 30일 지난 것을 읽지 않는다. 지우는 길(C26)은 **기본 꺼짐**이다(아래).

## 30일 지난 통화 기록 지우기(C26, 기본 꺼짐)
  켜는 방법: 서버 환경 값 `CALLBOT_CALL_PURGE=1` (정확히 "1" 만 켜짐. 값 없음, 빈 값,
  true·yes·0 같은 다른 값은 모두 꺼짐). **켜는 것은 대표 승인 뒤에 한다.**
  켜기 전에: 서버를 멈추지 않고 `STORE.backup_to("portal_data/callbot-YYYYMMDD.sqlite3")`
  로 사본을 만든다. **지운 줄은 되돌릴 수 없다**(사본에서만 살릴 수 있다).
  지우는 것: `calls` 표에서 끝난 시각이 지금보다 30일 넘게 지난 줄만. 정확히 30일인 줄과
  그보다 새 줄, 끝난 시각이 비었거나 숫자가 아니거나 미래인 줄은 남긴다.
  `tickets`, `ticket_history` 는 아래 C48 스위치만 지운다. `disclosure`, `disclosure_history` 는
  건드리지 않는다(보관 기간 미정).
  언제: 하루에 한 번만. 통화가 끝날 때와, 통화가 없어도 서버 안에서 한 시간마다 보는
  실(C47, 스위치가 켜진 채 서버가 떴을 때만 뜸)이 부른다. 하루 한 번은 `meta.purge_at` 으로
  지키므로 서버를 다시 켜도, 둘이 겹쳐도 넘지 않는다. 지운 건수와 시각만 `meta` 에 적는다
  (통화 지문은 적지 않음). 잠김이나 실패면 아무것도 지우지 않고(되감기) 시각도 적지 않아
  다음 통화 끝이나 다음 시간에 다시 한다. 서버를 끌 때 붙잡지 않는다(데몬 실).
  통계: 지우기 전 가장 이른 시작 시각을 `meta` 에 남겨 관측 창(window)이 전후로 같다.
  끄는 방법: 환경 값을 지우거나 "1" 이 아닌 값으로 바꾼다. 이미 지운 줄은 돌아오지 않는다.

## 180일 지난 상담사 연결 기록 지우기(C48, 기본 꺼짐)
  켜는 방법: 서버 환경 값 `CALLBOT_TICKET_PURGE=1` (정확히 "1" 만 켜짐). **켜는 것은 대표 승인 뒤.**
  켜기 전에 위와 같이 `backup_to` 로 사본을 만든다. 지운 줄은 되돌릴 수 없다.
  지우는 것: 접수 시각(`tickets.ts`)이 지금보다 180일 넘게 지난 접수와 그 상태 이력(`ticket_history`)을
  한 거래로. 정확히 180일, 그보다 새 줄, 앞날, 숫자가 아니거나 0 인 시각은 남긴다.
  언제: 위 C47 의 하루 한 번 도는 실(통화 지우기와 따로 하루 한 번, `meta.ticket_purge_at`).
  번호: 지우기 전 가장 큰 번호를 `meta.ticket_num_floor` 에 남겨 다 지워져도 새 접수는 그 다음 번호.
  메모리: 지운 번호는 상담사 연결 큐(`_escalation.QUEUE`)의 목록과 전이 기록에서도 뺀다.
  세기만: `tickets_purge_preview()`(/api/health 의 storage 항목에 켜짐·꺼짐과 대상 건수).

되돌리기: 이 파일을 쓰는 네 곳(`_call_metrics`, `_escalation`, `disclosure`,
`health`)이 저장소를 못 쓰면 메모리로 도는 길을 이미 갖고 있으므로, 서버에서
`portal_data/callbot.sqlite3` 를 다른 이름으로 옮기면 빈 저장소로 새로 시작한다.
코드까지 되돌리려면 이 기능을 넣은 커밋을 `git revert` 한다.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time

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


PURGE_ENV = "CALLBOT_CALL_PURGE"
PURGE_AFTER_SEC = 30 * 86400      # _call_metrics.RETENTION_SEC 과 같은 값(읽지 않는 기간 = 지우는 기간)
PURGE_EVERY_SEC = 86400           # 하루 한 번
# 지울 줄: 시각이 숫자이고 0보다 크며, 기준(지금-30일)보다 엄격히 이르고, 지금보다 늦지 않은 것
_PURGE_WHERE = ("typeof(ended) IN ('integer', 'real') AND ended > 0"
                " AND ended < ? AND ended <= ?")


def purge_enabled():
    """30일 지난 통화 지우기 스위치. 정확히 "1" 일 때만 참(그 밖은 모두 꺼짐)."""
    return os.environ.get(PURGE_ENV) == "1"


TICKET_PURGE_ENV = "CALLBOT_TICKET_PURGE"
TICKET_PURGE_AFTER_SEC = 180 * 86400   # 대표가 정한 상담사 연결 기록 보관 기간(12-29)
TICKET_PURGE_AT = "ticket_purge_at"
TICKET_PURGE_DELETED = "ticket_purge_deleted"
TICKET_FLOOR = "ticket_num_floor"      # 지우기 전 가장 큰 접수 번호(옛 번호를 다시 쓰지 않게)
_TICKET_WHERE = ("typeof(ts) IN ('integer', 'real') AND ts > 0"
                 " AND ts < ? AND ts <= ?")
_ticket_listener = None                # 지운 뒤 부를 함수 하나(번호 목록, 기준 시각) — 메모리 목록 정리용


def ticket_purge_enabled():
    """180일 지난 상담사 연결 기록 지우기 스위치. 정확히 "1" 일 때만 참."""
    return os.environ.get(TICKET_PURGE_ENV) == "1"


def on_tickets_purged(fn):
    """지운 뒤 알림을 받을 함수를 둔다(자리 하나 — 다시 부르면 바꾼다, 쌓이지 않음). 앞의 것을 돌려준다."""
    global _ticket_listener
    prev, _ticket_listener = _ticket_listener, fn
    return prev


def _meta_int(conn, key):
    row = conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
    try:
        return max(0, int(row[0])) if row else 0
    except (TypeError, ValueError):
        return 0


def _purged_today(conn, t, key="purge_at"):
    """오늘(마지막 지우기에서 하루 안) 이미 했으면 그 시각, 아니면 None.

    시각이 숫자가 아니거나 앞날(시계가 뒤로 감)이면 안 한 것으로 본다(예전과 같은 판단).
    """
    last = conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
    if not last:
        return None
    try:
        at = float(last[0])
    except (TypeError, ValueError):
        return None
    gap = t - at
    return at if 0 <= gap < PURGE_EVERY_SEC else None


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
        self._open_failed = False  # 파일을 열지 못해 빈 메모리로 연 상태인가(백업 거부)

    # -- 열기 ---------------------------------------------------------------
    def open(self, path=None):
        """`path` 가 있으면 파일, 없으면 메모리. 파일이 안 되면 메모리로 연다."""
        with self._lock:
            self._close()
            self.path = path
            self.fell_back = False
            self._open_failed = False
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
                    self.fell_back = self._open_failed = True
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
        저장 파일을 열지 못해 빈 메모리로 도는 중이면 False(빈 사본을 성공으로 알리지 않는다).
        쓰다가 실패하면 만들다 만 파일을 지우고 False(다음에 같은 이름으로 다시 할 수 있다).
        """
        with self._lock:
            self._ensure()
            if self._open_failed or os.path.exists(dest):
                return False
            out = None
            done = False
            try:
                os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
                out = sqlite3.connect(dest)
                self._conn.backup(out)
                done = True
            except Exception as e:
                self._note(e)
            finally:
                if out is not None:
                    out.close()
                    if not done:
                        try:
                            os.remove(dest)
                        except OSError:
                            pass
            return done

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
        kept = self.read("SELECT v FROM meta WHERE k='first_started'", one=True)
        if rows is None or first is None:
            return None
        # C26: 지우기 전 가장 이른 시작 시각이 남아 있으면 그쪽(관측 창이 지우기 전후로 같게)
        try:
            if kept and (first[0] is None or float(kept[0]) < float(first[0])):
                first = (float(kept[0]),)
        except (TypeError, ValueError):
            pass
        counts, n, dur, turns = {}, 0, 0.0, 0
        for outcome, c, d, t in rows:
            counts[outcome] = int(c)
            n += int(c)
            dur += float(d or 0)
            turns += int(t or 0)
        return {"n": n, "counts": counts, "dur": dur, "turns": turns, "first": first[0]}

    # -- 통화 기록 지우기(C26, 기본 꺼짐) ------------------------------------
    def calls_purge_preview(self, now=None):
        """지울 대상 건수(지우지 않고 세기만). 스위치와 상관없이 센다. 실패면 None."""
        t = float(now if now is not None else time.time())
        row = self.read("SELECT COUNT(*) FROM calls WHERE " + _PURGE_WHERE,
                        (t - PURGE_AFTER_SEC, t), one=True)
        return None if row is None else int(row[0])

    def calls_purge(self, now=None):
        """스위치가 켜져 있고 오늘 아직 안 했으면 30일 지난 통화를 지운다.

        반환 {"enabled", "deleted", "skipped"(off|today|error|""), "at"}. 예외를 내지 않는다.
        """
        if not purge_enabled():
            return {"enabled": False, "deleted": 0, "skipped": "off", "at": None}
        t = float(now if now is not None else time.time())
        with self._lock:
            try:
                # C26 다시 봄: 파일 열기 실패도 아래 except 로(예전엔 try 밖이라 예외가 그대로 나갔다)
                self._ensure()
                c = self._conn
                done = _purged_today(c, t)
                if done is not None:
                    return {"enabled": True, "deleted": 0, "skipped": "today", "at": done}
                c.execute("BEGIN IMMEDIATE")
                try:
                    # C47: 잠금을 쥔 뒤 한 번 더 본다. 같은 파일을 쓰는 다른 프로세스(또는 하루 한 번
                    # 도는 길)가 그 사이에 먼저 했으면 여기서 멈춘다(하루 한 번을 넘지 않는다).
                    done = _purged_today(c, t)
                    if done is not None:
                        c.execute("COMMIT")
                        return {"enabled": True, "deleted": 0, "skipped": "today", "at": done}
                    first = c.execute("SELECT MIN(started) FROM calls"
                                      " WHERE typeof(started) IN ('integer', 'real')").fetchone()[0]
                    kept = c.execute("SELECT v FROM meta WHERE k='first_started'").fetchone()
                    n = c.execute("DELETE FROM calls WHERE " + _PURGE_WHERE,
                                  (t - PURGE_AFTER_SEC, t)).rowcount
                    if n and first is not None:
                        try:
                            keep = min(float(kept[0]), float(first)) if kept else float(first)
                        except (TypeError, ValueError):
                            keep = float(first)
                        c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('first_started', ?)", (repr(keep),))
                    c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('purge_at', ?)", (repr(t),))
                    c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('purge_deleted', ?)", (str(int(n)),))
                    c.execute("COMMIT")
                except Exception:
                    try:
                        c.execute("ROLLBACK")
                    except Exception:
                        pass
                    raise
                return {"enabled": True, "deleted": int(n), "skipped": "", "at": t}
            except Exception as e:
                # 잠김·파일 고장: 아무것도 지우지 않았다(되감음). 시각을 적지 않았으니 다음에 다시 한다.
                self._note(e)
                return {"enabled": True, "deleted": 0, "skipped": "error", "at": None}

    def purge_status(self, now=None):
        """/api/health 용 — 켜짐·꺼짐과 지울 대상 건수만."""
        return {"enabled": purge_enabled(), "due": self.calls_purge_preview(now)}

    # -- 상담사 연결 기록 지우기(C48, 기본 꺼짐) -----------------------------
    def tickets_purge_preview(self, now=None):
        """지울 접수 건수(지우지 않고 세기만). 스위치와 상관없이 센다. 실패면 None."""
        t = float(now if now is not None else time.time())
        row = self.read("SELECT COUNT(*) FROM tickets WHERE " + _TICKET_WHERE,
                        (t - TICKET_PURGE_AFTER_SEC, t), one=True)
        return None if row is None else int(row[0])

    def tickets_purge(self, now=None):
        """스위치가 켜져 있고 오늘 아직 안 했으면 180일 지난 접수와 그 이력을 한 묶음으로 지운다.

        지우기 전 가장 큰 번호를 `meta.ticket_num_floor` 에 남겨, 다 지워져도 새 접수가
        옛 번호를 다시 쓰지 않게 한다(`ticket_max`). 지운 뒤 `_ticket_listener` 에
        지운 번호를 알려 메모리 목록에서도 뺀다. 접수 줄 없이 남은 180일 지난 이력도 지운다.
        반환 {"enabled", "deleted"(지운 접수 수), "skipped"(off|today|error|""), "at"}, 지운 날에는
        "history_orphans"(접수 줄 없이 지운 이력 수)도. 예외를 내지 않는다.
        """
        if not ticket_purge_enabled():
            return {"enabled": False, "deleted": 0, "skipped": "off", "at": None}
        t = float(now if now is not None else time.time())
        cut = t - TICKET_PURGE_AFTER_SEC
        with self._lock:
            try:
                self._ensure()
                c = self._conn
                done = _purged_today(c, t, TICKET_PURGE_AT)
                if done is not None:
                    return {"enabled": True, "deleted": 0, "skipped": "today", "at": done}
                c.execute("BEGIN IMMEDIATE")
                try:
                    done = _purged_today(c, t, TICKET_PURGE_AT)
                    if done is not None:
                        c.execute("COMMIT")
                        return {"enabled": True, "deleted": 0, "skipped": "today", "at": done}
                    ids = [r[0] for r in c.execute("SELECT id FROM tickets WHERE " + _TICKET_WHERE,
                                                   (cut, t)).fetchall()]
                    if ids:
                        top = c.execute("SELECT MAX(num) FROM tickets").fetchone()[0]
                        floor = _meta_int(c, TICKET_FLOOR)
                        keep = max(int(top or 0), floor)
                        c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES (?, ?)", (TICKET_FLOOR, str(keep)))
                        c.execute("DELETE FROM ticket_history WHERE ticket IN"
                                  " (SELECT id FROM tickets WHERE " + _TICKET_WHERE + ")", (cut, t))
                        c.execute("DELETE FROM tickets WHERE " + _TICKET_WHERE, (cut, t))
                    # C48 다시 봄: 접수 저장이 실패하고 상태 바뀜만 저장되면 접수 줄 없는 이력이 남는다.
                    # 그 이력은 이력 시각으로 같은 기준(180일 넘음, 앞날·0·숫자 아님은 남김)을 본다.
                    # 남아 있는 접수의 이력은 이력 시각이 오래돼도 건드리지 않는다.
                    orphans = c.execute(
                        "DELETE FROM ticket_history WHERE ticket NOT IN (SELECT id FROM tickets WHERE id IS NOT NULL) AND "
                        + _TICKET_WHERE, (cut, t)).rowcount
                    c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES (?, ?)", (TICKET_PURGE_AT, repr(t)))
                    c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES (?, ?)",
                              (TICKET_PURGE_DELETED, str(len(ids))))
                    c.execute("COMMIT")
                except Exception:
                    try:
                        c.execute("ROLLBACK")
                    except Exception:
                        pass
                    raise
            except Exception as e:
                # 잠김·파일 고장: 아무것도 지우지 않았다(되감음). 시각을 적지 않았으니 다음에 다시 한다.
                self._note(e)
                return {"enabled": True, "deleted": 0, "skipped": "error", "at": None}
        # 저장소 잠금 밖에서 알린다(듣는 쪽이 저장소를 다시 불러도 엉키지 않게).
        fn = _ticket_listener
        if fn is not None:
            try:
                fn(list(ids), cut)
            except Exception as e:
                self._note(e)
        return {"enabled": True, "deleted": len(ids), "skipped": "", "at": t,
                "history_orphans": int(orphans)}

    def ticket_purge_status(self, now=None):
        """/api/health 용 — 켜짐·꺼짐과 지울 대상 건수만."""
        return {"enabled": ticket_purge_enabled(), "due": self.tickets_purge_preview(now)}

    def daily_purge(self, now=None):
        """하루 한 번 도는 길(C47·C48). 통화와 접수를 따로 판단한다(하나가 실패해도 다른 하나는 한다)."""
        return {"calls": self.calls_purge(now), "tickets": self.tickets_purge(now)}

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
        """지금까지 쓴 가장 큰 접수 번호. C48: 지운 접수의 번호(`meta.ticket_num_floor`)도 본다."""
        row = self.read("SELECT MAX(num) FROM tickets", one=True)
        floor = self.read("SELECT v FROM meta WHERE k=?", (TICKET_FLOOR,), one=True)
        top = int(row[0]) if row and row[0] is not None else 0
        try:
            top = max(top, int(floor[0])) if floor else top
        except (TypeError, ValueError):
            pass
        return top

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
        """**메모리 모드에서만** 비운다(시험 격리용). 파일 저장소는 이 길로 지우지 않는다
        (30일 지난 통화만 `calls_purge` 가 지우며 기본 꺼짐)."""
        with self._lock:
            self._ensure()
            if self.mode != "memory":
                return False
            for t in tables:
                self._conn.execute("DELETE FROM %s" % t)
            if "calls" in tables:                      # C26 지우기 기록도 함께(시험 격리)
                self._conn.execute("DELETE FROM meta WHERE k IN ('first_started', 'purge_at', 'purge_deleted')")
            if "tickets" in tables:                    # C48 지우기 기록도 함께(시험 격리)
                self._conn.execute("DELETE FROM meta WHERE k IN (?, ?, ?)",
                                   (TICKET_PURGE_AT, TICKET_PURGE_DELETED, TICKET_FLOOR))
            return True


STORE = Store()
STORE.open(default_path())


# -- C47: 통화가 없는 날에도 하루 한 번(기본 꺼짐) ------------------------------
# 예전엔 통화가 끝날 때만 `calls_purge` 를 불러, 새 통화가 없으면 30일 지난 줄이 계속 남았다.
# 스위치가 켜진 채로 서버가 뜨면 뒤에서 도는 실 하나가 한 시간마다 `calls_purge` 를 부른다.
# 하루 한 번은 `meta.purge_at` 이 지키므로(파일에 남음) 서버를 다시 켜도, 통화 끝과 겹쳐도
# 하루 한 번을 넘지 않는다. 데몬 실이라 서버가 꺼질 때 붙잡지 않는다.
PURGE_TICK_SEC = 3600             # 한 시간마다 「오늘 했나」를 본다(실제 지우기는 하루 한 번)
PURGE_FIRST_SEC = 60              # 서버가 뜨고 1분 뒤 첫 확인(뜨는 동안 잠금 다툼을 피한다)

_timer_lock = threading.Lock()
_timer = None                     # (실, 멈춤 신호)
timer_errors = 0                  # 실 안에서 난 예외 수(삼키지 않고 센다)


def _purge_loop(stop, first, every, store):
    global timer_errors
    delay = first
    while not stop.wait(delay):
        delay = every
        # 스위치는 매번 다시 본다(꺼지면 그쪽은 한 줄도 지우지 않음, calls_purge·tickets_purge 도 다시 본다)
        if not (purge_enabled() or ticket_purge_enabled()):
            continue
        try:
            store.daily_purge()           # 잠김·실패는 skipped="error" 로 돌아오고 다음 시간에 다시
        except Exception as e:            # pragma: no cover — 두 지우기는 예외를 내지 않는다
            timer_errors += 1
            store._note(e)


def start_purge_timer(first=PURGE_FIRST_SEC, every=PURGE_TICK_SEC, store=None):
    """스위치(통화 C47, 접수 C48) 중 하나라도 켜져 있으면 하루 한 번 지우는 실을 하나만 띄운다."""
    global _timer
    if not (purge_enabled() or ticket_purge_enabled()):
        return False
    with _timer_lock:
        if _timer is not None and _timer[0].is_alive():
            return False
        stop = threading.Event()
        th = threading.Thread(target=_purge_loop, args=(stop, float(first), float(every), store or STORE),
                              name="callbot-call-purge", daemon=True)
        th.start()
        _timer = (th, stop)
        return True


def stop_purge_timer(timeout=5.0):
    """실을 멈춘다(시험과 정리용). 멈췄거나 없었으면 True."""
    global _timer
    with _timer_lock:
        cur, _timer = _timer, None
    if cur is None:
        return True
    cur[1].set()
    cur[0].join(timeout)
    return not cur[0].is_alive()


def purge_timer_running():
    with _timer_lock:
        return _timer is not None and _timer[0].is_alive()


start_purge_timer()
