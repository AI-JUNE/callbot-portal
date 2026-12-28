# -*- coding: utf-8 -*-
"""실측 통화 지표 수집기 — 운영 대시보드 '실데이터 연결 준비'.

## 왜 별도 모듈인가
`ops_stats` 가 내보내는 수치는 전부 **데모 기준선**이다(`data_source="demo"`).
실 CTI 연동은 [승인 필요]지만, 그 전에 **우리 서버가 실제로 처리한 통화**는
지금도 사실로 존재한다. 이 모듈은 그 사실만 세어 둔다. 데모 수치와 **섞지 않고**
별도 블록(`measured`)으로 내보내, 보는 사람이 어느 쪽이 실측인지 구분할 수 있게 한다.

## 절대 하지 않는 것
- **없는 수치를 만들지 않는다.** 표본이 0건이면 비율은 `null` 이다 — 0.0 으로 내리거나
  데모 값으로 대신 채우지 않는다(0% 자동처리도 '주장'이다).
- **원문을 담지 않는다.** 전화번호·발화·성명·통화ID 원문 모두 저장하지 않는다.
  통화ID 는 중복 집계 방지용 지문(HMAC 앞 12자)으로만 쓰고 밖으로 내보내지 않는다.
- **보관 창보다 넓은 기간을 채워 넣지 않는다.** 2시간치로 '월간'을 만들면 거짓말이다.
  요청 기간이 실제 관측 창보다 넓으면 `partial=true` 와 `window_sec` 를 함께 실어
  소비자가 '부분 표본'임을 알 수 있게 한다.
- **오류를 삼키지 않는다.** 호출부는 수집 실패로 통화를 끊으면 안 되므로 예외를
  전파하지 않지만, 삼킨 횟수를 `collector_errors` 로 드러낸다.

## 한계 (정직하게)
- 끝난 통화는 `_store`(C9)에도 적는다. 사무실 서버 배치에서만 파일이라 다시 켜도 남고,
  그 밖(서버리스)은 메모리라 인스턴스가 재활용되면 표본이 사라진다. 진행 중 통화는 늘
  메모리다. 여러 인스턴스의 수치는 합쳐지지 않는다. 그래서 이 값은 **회계·SLA 근거가
  아니라 관측치**다. 공유 저장소·실 CTI 집계는 [승인 필요].

2026-10-26(39차) 결함 수정 — **진행 중 관측치에 시간 만료가 없었다.**
`finish()` 는 CPaaS 종료 웹훅이 와야 불린다. 그 웹훅이 유실되거나(네트워크·
재시도 실패) 통화 도중 인스턴스가 바뀌면 그 관측치는 `_open` 에 **영구히**
남았다 — 상한(`MAX_OPEN`) 축출만 있었고 그것도 500건을 다 채운 뒤의 일이다.
그래서 `calls.in_progress` 는 웜 인스턴스가 사는 동안 **단조 증가**했고,
콘솔 「진행 중」 타일은 그 값을 **지금 통화 중인 건수**로 그렸다(수 시간 전에
끝난 통화가 거기 섞여 있다). 운영자가 동시 통화량을 보는 자리에서 틀리면
회선·상담 인력 판단이 틀어진다 — 31차가 `voice._Session` 에 `SESSION_TTL` 을
준 것과 같은 결함이고, 같은 눈금을 쓰는 이쪽만 받지 못했다(37차 보고서가
다음 후보로 적어 둔 자리다).
→ `OPEN_TTL_SEC`(마지막 접촉 후) 만료. 만료분을 **종료 통화로 옮기지 않는다** —
  지속시간·종료사유를 지어내야 하기 때문이다(`orphan_finishes` 와 같은 판단:
  모르는 것은 세기만 한다). 버린 사실은 `stale_opens` 로 드러낸다.

사용:
    import _call_metrics as cm
    cm.start("call-1", scenario="refund")
    cm.mark_turn("call-1")
    cm.finish("call-1", outcome="bot_completed")
    cm.summary("today")

셀프테스트:
    python3 api/call_metrics.py
"""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time

# 통화 종료 사유 — 화이트리스트. 미지 값은 조용히 '기타'로 바꾸지 않고 거부한다.
OUTCOMES = ("bot_completed", "transferred", "abandoned", "failed")

# 기간 정의(초). ops_stats.PERIODS 와 같은 이름을 쓴다(드리프트 회귀로 강제).
PERIOD_SEC = {"today": 86400, "week": 7 * 86400, "month": 30 * 86400}

MAX_RECORDS = 2000          # 메모리 상한(오래된 것부터 버린다)
MAX_OPEN = 500              # 진행 중 통화 상한(종료 이벤트 유실 대비)
RETENTION_SEC = 30 * 86400  # 보관 상한 — 이보다 오래된 관측치는 버린다
MAX_TURNS = 500             # 턴 카운터 상한(비정상 루프 방어)
# 진행 중 관측치 만료(초, 마지막 접촉 기준). `voice.SESSION_TTL` 과 **같은 눈금** —
# 통화는 이보다 길지 않고, 세션이 이미 만료된 통화를 '진행 중'으로 셀 수는 없다.
OPEN_TTL_SEC = 1800.0


def _now():
    return time.time()


def open_ttl():
    """진행 중 관측치 만료 한도. **호출 시점에** 읽는다(배포 후 조정이 반영된다).

    잘못된 값으로 만료가 **사라지는** 쪽으로 실패하지 않는다 — 해석 불가·0 이하는
    기본값으로 되돌린다(`voice._session_limit` 와 같은 규약).
    """
    try:
        v = float((os.environ.get("CALLBOT_METRICS_OPEN_TTL") or "").strip())
        return v if v > 0 else OPEN_TTL_SEC
    except Exception:
        return OPEN_TTL_SEC


def _salt():
    """통화ID 지문용 키.

    순서: 환경변수 > 저장소에 한 번 만들어 둔 값(C9, 다시 켜도 같은 지문) >
    프로세스 임시값(저장소를 못 쓸 때 — 인스턴스 밖에서 대조 불가).
    """
    v = os.environ.get("CALLBOT_METRICS_SALT")
    if v:
        return str(v).encode("utf-8")
    if _store is not None:
        try:
            s = _store.STORE.salt()
            if s:
                return s.encode("utf-8")
        except Exception:
            pass
    return _EPHEMERAL_SALT


_EPHEMERAL_SALT = os.urandom(16)

try:
    import _store          # C9 서버 저장소(없거나 실패해도 메모리로 돈다)
except Exception:          # pragma: no cover
    _store = None


def digest(call_id):
    """통화ID → 지문. 원문은 어디에도 남기지 않는다(역산 불가·외부 미노출).

    통화ID 는 CPaaS 가 주는 외부 식별자다. 형식이 보장되지 않으므로 번호 같은 값이
    섞여 들어와도 저장소에 원문이 남지 않도록 항상 해시해서 키로 쓴다.
    """
    if not isinstance(call_id, str) or not call_id.strip():
        raise ValueError("call_id 는 비어 있지 않은 문자열이어야 합니다")
    return hmac.new(_salt(), call_id.strip().encode("utf-8"),
                    hashlib.sha256).hexdigest()[:12]


def _label(v, limit=32):
    """시나리오·테넌트 라벨 정규화. 숫자 나열(번호류)은 라벨로 받지 않는다."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s:
        return None
    s = s[:limit]
    digits = sum(ch.isdigit() for ch in s)
    if digits >= 7:          # 전화번호·주민번호가 라벨 자리에 들어오는 것을 막는다
        return None
    return s


class _Store(object):
    """관측 저장소. 인스턴스 메모리 · 락으로 보호."""

    def __init__(self):
        # 재진입 락 — `summary()` 가 락 안에서 `stats()` 를 부른다(카운터를
        # 내보내는 자리를 한 곳으로 모으기 위해). 일반 Lock 이면 자기 자신에
        # 걸려 멈춘다.
        self._lock = threading.RLock()
        self._open = {}        # ref -> 진행 중 통화
        self._done = []        # 종료된 통화(오래된 것이 앞)
        self._since = None     # 첫 관측 시각(관측 창 계산용)
        self.errors = 0        # 수집 중 삼킨 예외 수(드러낸다)
        self.orphan_finishes = 0   # start 없이 도착한 종료 이벤트
        self.dropped = 0       # 상한·보관기간으로 버린 관측치
        self.stale_opens = 0   # 종료 이벤트가 오지 않아 만료시킨 진행 중 관측치

    # -- 기록 -------------------------------------------------------------
    def _sweep_open(self, now):
        """만료된 진행 중 관측치 정리. **락을 들고 있는 상태에서** 부른다.

        종료 통화(`_done`)로 옮기지 않는다 — 종료 시각·사유·지속시간을 지어내야
        하기 때문이다(시작을 못 본 종료를 세지 않는 `orphan_finishes` 와 같은
        판단: 모르는 것은 집계가 아니라 카운터로 남긴다).
        """
        ttl = open_ttl()
        for ref in [k for k, r in self._open.items()
                    if now - self._seen(r) > ttl]:
            self._open.pop(ref, None)
            self.stale_opens += 1

    @staticmethod
    def _seen(rec):
        """마지막 접촉 시각. 옛 레코드(seen 없음)는 시작 시각으로 본다."""
        try:
            return float(rec.get("seen", rec.get("started")) or 0.0)
        except Exception:              # pragma: no cover - 외부가 넣은 값 방어
            return 0.0

    def start(self, call_id, scenario=None, tenant=None, ts=None):
        ref = digest(call_id)
        t = float(ts if ts is not None else _now())
        with self._lock:
            if self._since is None or t < self._since:
                self._since = t
            # 만료분을 먼저 걷는다 — 끝난 지 오래된 관측치가 상한 자리를 차지한
            # 채 **방금 걸려 온 통화**를 축출하지 않게 한다.
            self._sweep_open(t)
            cur = self._open.get(ref)
            if cur is not None:
                # answered 재배달 — 새 통화로 세지 않는다(중복 집계 금지).
                cur["seen"] = t
                return ref
            if len(self._open) >= MAX_OPEN:
                oldest = min(self._open, key=lambda k: self._open[k]["started"])
                self._open.pop(oldest, None)
                self.dropped += 1
            self._open[ref] = {"started": t, "seen": t, "turns": 0, "outcome": None,
                               "scenario": _label(scenario), "tenant": _label(tenant)}
        return ref

    def mark_turn(self, call_id, ts=None):
        ref = digest(call_id)
        t = float(ts if ts is not None else _now())
        with self._lock:
            rec = self._open.get(ref)
            if rec is None:
                return False
            if rec["turns"] < MAX_TURNS:
                rec["turns"] += 1
            # 말이 오가는 동안은 진행 중이다 — 긴 통화를 만료시키지 않는다.
            rec["seen"] = t
            return True

    def mark_outcome(self, call_id, outcome, ts=None):
        """종료 전에 확정되는 사유(예: 상담사 전환)를 미리 못 박는다."""
        if outcome not in OUTCOMES:
            raise ValueError("미지의 outcome: %r" % (outcome,))
        ref = digest(call_id)
        t = float(ts if ts is not None else _now())
        with self._lock:
            rec = self._open.get(ref)
            if rec is None:
                return False
            rec["outcome"] = outcome
            rec["seen"] = t
            return True

    def clear_outcome(self, call_id, ts=None):
        """미리 못 박은 사유를 푼다 — 상담사 연결이 실패했을 때(C11). 넘김 성공으로 세지 않게."""
        ref = digest(call_id)
        t = float(ts if ts is not None else _now())
        with self._lock:
            rec = self._open.get(ref)
            if rec is None:
                return False
            rec["outcome"] = None
            rec["seen"] = t
            return True

    def finish(self, call_id, outcome=None, ts=None):
        if outcome is not None and outcome not in OUTCOMES:
            raise ValueError("미지의 outcome: %r" % (outcome,))
        ref = digest(call_id)
        t = float(ts if ts is not None else _now())
        with self._lock:
            rec = self._open.pop(ref, None)
            if rec is None:
                # 종료만 도착 — 시작을 못 본 통화는 '있었던 것으로' 세지 않는다.
                # (지속시간·턴수를 지어내야 하기 때문). 사실은 카운터로 남긴다.
                self.orphan_finishes += 1
                return None
            # 종료 사유를 못 받았을 때의 판정 규칙(지어내지 않고 **관측으로만** 정한다):
            #   상담사 전환이 찍혀 있으면 transferred,
            #   봇이 한 턴이라도 응대하고 끝났으면 bot_completed(= 연결 없이 종료),
            #   응대 턴이 0이면 abandoned(대화가 성립하지 않았다).
            # '봇 자동완결'을 봇의 성공으로 부풀리지 않으려면 이 정의를 소비자도 알아야
            # 하므로 ops_stats 응답에 `definition` 으로 함께 싣는다.
            final = outcome or rec["outcome"] or (
                "bot_completed" if rec["turns"] > 0 else "abandoned")
            dur = t - rec["started"]
            if dur < 0:
                dur = 0.0
            item = {"ended": t, "started": rec["started"], "dur": dur,
                    "turns": rec["turns"], "outcome": final,
                    "scenario": rec["scenario"], "tenant": rec["tenant"]}
            self._done.append(item)
            if len(self._done) > MAX_RECORDS:
                del self._done[:len(self._done) - MAX_RECORDS]
                self.dropped += 1
            # C9: 끝난 통화를 저장소에도 바로 적는다(지문·시각·길이·턴·결과·시나리오만).
            # 실패해도 통화는 이어지고, 실패 횟수는 저장소 상태(/api/health)에 남는다.
            if _store is not None:
                try:
                    _store.STORE.call_put(ref, item)
                except Exception:
                    self.errors += 1
                # C26: 30일 지난 통화 지우기(기본 꺼짐, 하루 한 번). 실패해도 통화는 이어진다.
                try:
                    _store.STORE.calls_purge(t)
                except Exception:
                    self.errors += 1
            return dict(item)

    # -- 조회 -------------------------------------------------------------
    def _prune(self, now):
        cut = now - RETENTION_SEC
        if self._done and self._done[0]["ended"] < cut:
            keep = [r for r in self._done if r["ended"] >= cut]
            self.dropped += len(self._done) - len(keep)
            self._done = keep

    def stats(self):
        """수집기 카운터 — **세어 둔 것을 내보내는 한 자리**.

        노출 목록은 `ops_stats.MEASURED_COLLECTOR_KEYS` 이고, 둘이 어긋나면
        릴리스 게이트 `counter_exposure` 가 실패한다(세어 두고 보여주지 않으면
        센 것이 아니다 — 26·31·35·36차가 같은 자리에서 반복한 규약).
        """
        with self._lock:
            return {
                "errors": self.errors,              # 삼킨 수집 예외 — 0 이 아니면 조사 대상
                "orphan_finishes": self.orphan_finishes,  # 시작을 못 본 종료 이벤트
                "dropped": self.dropped,            # 상한·보관기간으로 버린 관측치
                # 종료 이벤트가 오지 않아 만료시킨 진행 중 관측치 — 0 이 아니면
                # 그만큼의 통화가 종료 표본에서 빠졌다(집계가 실제보다 적다).
                "stale_opens": self.stale_opens,
                "retention_sec": RETENTION_SEC,
                "open_ttl_sec": int(open_ttl()),
                "scope": "instance",                # 인스턴스 메모리 — 클러스터 합산 아님
            }

    def summary(self, period="today", now=None):
        t = float(now if now is not None else _now())
        span = PERIOD_SEC.get(period if isinstance(period, str) else "", PERIOD_SEC["today"])
        with self._lock:
            self._prune(t)
            # 종료 이벤트를 못 받은 관측치는 '진행 중'이 아니다 — 조회 시점에
            # 만료분을 걷어야 `in_progress` 가 지금 통화 중인 건수를 말한다.
            self._sweep_open(t)
            rows = [r for r in self._done if r["ended"] >= t - span]
            since = self._since
            open_n = len(self._open)
            collector = self.stats()
        n = len(rows)
        counts = {k: 0 for k in OUTCOMES}
        for r in rows:
            counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
        dur_sum = sum(r["dur"] for r in rows)
        turn_sum = sum(r["turns"] for r in rows)
        # C9: 저장소를 읽을 수 있으면 그쪽이 기준이다(다시 켠 뒤에도 남은 통화).
        # 보관 한도(30일)·건수 상한(MAX_RECORDS)은 메모리와 같은 눈금으로 읽기만 하고
        # 지우지 않는다. 못 읽으면 위의 메모리 표본을 그대로 쓴다.
        db = None
        if _store is not None:
            try:
                db = _store.STORE.calls_summary(max(t - span, t - RETENTION_SEC), MAX_RECORDS)
            except Exception:
                db = None
        if db is not None:
            n = db["n"]
            counts = {k: int(db["counts"].get(k, 0)) for k in OUTCOMES}
            dur_sum, turn_sum = db["dur"], db["turns"]
            if db["first"] is not None and (since is None or db["first"] < since):
                since = db["first"]
        # 관측 창: 첫 관측부터 지금까지. 요청 기간보다 짧으면 부분 표본이다.
        window = 0.0 if since is None else max(0.0, t - since)
        window = min(window, float(span))
        payload = {
            "data_source": "measured",   # 데모와 섞이지 않는 표식
            "period": period if isinstance(period, str) and period in PERIOD_SEC else "today",
            "sample_size": n,
            "window_sec": int(window),
            # 관측 창이 요청 기간을 못 채웠으면 부분 표본 — 기간 값으로 읽히면 안 된다.
            "partial": bool(n == 0 or window < span - 1),
            "calls": {
                "total": n,
                "bot_completed": counts["bot_completed"],
                "transferred": counts["transferred"],
                "abandoned": counts["abandoned"],
                "failed": counts["failed"],
                "in_progress": open_n,
            },
            # 표본이 없으면 비율·평균은 null. 0 으로 내리지 않는다(0도 주장이다).
            "auto_rate": (round(counts["bot_completed"] / n, 3) if n else None),
            "transfer_rate": (round(counts["transferred"] / n, 3) if n else None),
            "avg_duration_sec": (round(dur_sum / n, 1) if n else None),
            "avg_turns": (round(turn_sum / n, 2) if n else None),
            "collector": collector,
        }
        return payload

    def reset(self):
        with self._lock:
            # 시험 격리용. 저장소는 **메모리 모드일 때만** 비운다(파일은 지우는 길이 없다).
            if _store is not None:
                try:
                    _store.STORE.clear_memory(("calls",))
                except Exception:
                    pass
            self._open.clear()
            self._done = []
            self._since = None
            self.errors = 0
            self.orphan_finishes = 0
            self.dropped = 0
            self.stale_opens = 0


SINK = _Store()   # 교체점: 영속 집계·실 CTI 배선 시 여기만 갈아 끼운다 [승인 필요]


# -- 호출부용 안전 래퍼 ----------------------------------------------------
# 통화 처리 경로에서 쓰인다. 수집 실패가 통화를 끊으면 안 되므로 예외를 전파하지
# 않되, **삼킨 사실은 카운터로 드러낸다**(조용한 실패 금지).
def _safe(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception:
        try:
            SINK.errors += 1
        except Exception:
            pass
        return None


def start(call_id, scenario=None, tenant=None, ts=None):
    return _safe(SINK.start, call_id, scenario=scenario, tenant=tenant, ts=ts)


def mark_turn(call_id, ts=None):
    return _safe(SINK.mark_turn, call_id, ts=ts)


def mark_outcome(call_id, outcome, ts=None):
    return _safe(SINK.mark_outcome, call_id, outcome, ts=ts)


def clear_outcome(call_id, ts=None):
    return _safe(SINK.clear_outcome, call_id, ts=ts)


def finish(call_id, outcome=None, ts=None):
    return _safe(SINK.finish, call_id, outcome=outcome, ts=ts)


def summary(period="today", now=None):
    """집계 조회. 조회 자체는 실패를 숨기지 않는다(호출부가 ops_stats 한 곳)."""
    return SINK.summary(period=period, now=now)


def stats():
    """수집기 카운터만. 조회는 실패를 숨기지 않는다(`summary` 와 같은 규약)."""
    return SINK.stats()


def reset():
    SINK.reset()


if __name__ == "__main__":     # pragma: no cover
    import json as _json

    reset()
    s = summary()
    assert s["sample_size"] == 0 and s["auto_rate"] is None, s
    assert s["partial"] is True and s["data_source"] == "measured"
    assert s["calls"]["total"] == 0 and s["calls"]["in_progress"] == 0

    t0 = 1_000_000.0
    start("c1", scenario="refund", ts=t0)
    mark_turn("c1"); mark_turn("c1")
    finish("c1", outcome="bot_completed", ts=t0 + 40)
    start("c2", scenario="refund", ts=t0 + 1)
    mark_outcome("c2", "transferred")
    finish("c2", ts=t0 + 61)
    s = summary(now=t0 + 100)
    assert s["sample_size"] == 2, s
    assert s["calls"]["bot_completed"] == 1 and s["calls"]["transferred"] == 1
    assert s["auto_rate"] == 0.5 and s["transfer_rate"] == 0.5
    assert s["avg_duration_sec"] == 50.0 and s["avg_turns"] == 1.0

    # 사유 없는 종료: 응대 턴이 있으면 bot_completed, 없으면 abandoned
    start("c9", ts=t0 + 1); mark_turn("c9"); finish("c9", ts=t0 + 9)
    assert summary(now=t0 + 100)["calls"]["bot_completed"] == 2

    # 중복 answered 는 새 통화가 아니다
    start("c3", ts=t0 + 2); start("c3", ts=t0 + 3)
    assert summary(now=t0 + 100)["calls"]["in_progress"] == 1
    finish("c3", ts=t0 + 10)
    assert summary(now=t0 + 100)["sample_size"] == 4
    assert summary(now=t0 + 100)["calls"]["abandoned"] == 1

    # 시작을 못 본 종료는 세지 않고 카운터로 드러낸다
    assert finish("never-started") is None
    assert summary()["collector"]["orphan_finishes"] == 1

    # 미지 outcome 은 거부(조용히 바꾸지 않는다) — 래퍼는 삼키되 카운터가 오른다
    try:
        SINK.mark_outcome("c1", "weird")
        raise AssertionError("미지 outcome 이 통과했다")
    except ValueError:
        pass
    before = summary()["collector"]["errors"]
    mark_outcome("cX", "weird")
    assert summary()["collector"]["errors"] == before + 1

    # 통화ID 원문은 저장되지 않는다
    reset()
    start("01012345678", ts=t0)
    finish("01012345678", outcome="failed", ts=t0 + 5)
    blob = _json.dumps(SINK._done, ensure_ascii=False)
    assert "01012345678" not in blob and "1234" not in blob, blob
    assert digest("a") != digest("b") and len(digest("a")) == 12

    # 번호형 라벨은 라벨로 받지 않는다
    assert _label("01012345678") is None and _label("refund") == "refund"

    # 종료 이벤트가 오지 않은 통화는 영구히 '진행 중'이 아니다(39차)
    reset()
    start("lost", ts=t0)
    assert summary(now=t0 + 10)["calls"]["in_progress"] == 1
    s = summary(now=t0 + OPEN_TTL_SEC + 1)
    assert s["calls"]["in_progress"] == 0, s
    assert s["collector"]["stale_opens"] == 1, s
    assert s["sample_size"] == 0, s        # 지속시간·사유를 지어내지 않는다

    # 말이 오가는 동안은 만료되지 않는다(긴 통화)
    reset()
    start("long", ts=t0)
    mark_turn("long", ts=t0 + OPEN_TTL_SEC - 1)
    assert summary(now=t0 + OPEN_TTL_SEC + 1)["calls"]["in_progress"] == 1

    reset()
    print("call_metrics selftest OK:", _json.dumps(summary(), ensure_ascii=False)[:140], "...")
