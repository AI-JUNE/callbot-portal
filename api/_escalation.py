"""상담원 에스컬레이션(폴백) 큐 — 백로그 P0-4.

원칙: build now, activate on approval.
- 순수 모듈(핸들러 없음) → Vercel 함수로 노출되지 않음. 실개인정보 저장 없음.
- 트리거: (1) 고객의 상담원 연결 요청 키워드 (2) 낮은 신뢰도 (3) 연속 폴백 (4) 금지·민감 주제.
- engine.py 의 escalate_to_agent 툴 결과·sim_call 의 handoff 시나리오와 정합.
- 큐는 in-memory. 실제 상담원 배정·CTI 연동은 [승인 필요] — 여기서는 상태 전이만.

2026-10-11(26차) 보강 — 이 파일이 적어 둔 두 문장("실개인정보 저장 없음",
감사 기록은 "메타만")이 **사실이 아니었다**:
  (1) `summary` 는 LLM 이 만든 자유 문장이고 시스템 프롬프트에 발신번호가 들어
      있다 — 번호·성명이 그대로 섞여 들어올 수 있는데 200자로 **자르기만** 했다.
      이제 `_monitoring.scrub()` 으로 마스킹한 뒤에 자르고, 마스킹이 불가능하면
      요약을 싣지 않는다(가릴 수 없는 것은 보관하지 않는다 · `summary_dropped`).
  (2) 티켓 사전·감사 목록에 **상한이 없었다**. 웜 인스턴스가 전환을 처리할수록
      메모리가 자라서 결국 **진행 중인 통화**가 죽는다. 상한을 두고, 버린 것은
      `dropped`(그중 대기·배정 중이던 것은 `dropped_waiting`)로 **센다** —
      조용히 사라지는 쪽이 더 나쁘다(`_call_metrics`·`_audit` 와 같은 규약).
또한 `stats()` 가 **휘발성을 말한다**(`scope="instance"`·`volatile=True`) —
숫자만 내보내면 소비자가 영속 큐로 오해한다. 2026-12-28(C9)부터 모듈 전역 `QUEUE`
의 티켓 번호·시각·상태·상태 이력은 `_store` 에 적는다 — 사무실 서버 배치(파일)에서는
다시 켜도 남아 큐로 다시 읽히고(`volatile=False`, 요약은 저장하지 않아 빈 칸),
그 밖(메모리)에서는 재시작하면 사라진다(`volatile=True`).

2026-10-26(39차) 결함 수정 — **대기 중 티켓에 시간 만료가 없었다.**
`queued`/`assigned` 를 벗어나게 하는 것은 `transition()` 뿐이고, 그것을 부르는
배선은 **아직 없다**(실 상담원 배정·CTI 는 [승인 필요]). 그래서 이 인스턴스가
사는 동안 만들어진 **모든** 전환 티켓이 `queued` 로 남았고, `stats().queued` 는
단조 증가했다. 그 값이 콘솔 「상담원 연결 큐 · 대기」 타일과 36차가 만든 티켓
목록에 **「지금 기다리는 고객」** 으로 그려진다 — 통화는 길어도 30분이면 끝나므로
(`voice.SESSION_TTL`) 그보다 오래된 `queued` 티켓의 고객은 이미 전화를 끊었다.
없는 대기열을 보여주면 운영자는 사람을 잘못 배치하고, 그 화면을 믿지 않게 된다.
→ `OPEN_TTL_SEC` 을 넘긴 미처리 티켓은 **이 모듈의 제 어휘로** `abandoned` 로
  전이한다(새 상태를 만들지 않는다 — `_VALID_NEXT` 가 이미 허용하는 전이다).
  티켓을 지우지 않으므로 장부에서 사라지지 않고, 전이 기록의 actor 가
  `timeout` 이라 **사람이 이탈 처리한 것과 구별된다**. 건수는 `expired` 로 센다.

사용:
  from _escalation import EscalationPolicy, EscalationQueue
  pol = EscalationPolicy()
  hit = pol.evaluate(text="상담사 바꿔 주세요", confidence=0.9, fallback_streak=0)
  if hit: ticket = QUEUE.enqueue(session_id="s1", reason=hit["reason"], summary="...")

셀프테스트:
  python api/_escalation.py
"""
import os
import re
import sys
import time
import itertools

_d = os.path.dirname(os.path.abspath(__file__))
if _d not in sys.path:                     # 다른 모듈(_log·_audit)과 같은 자립 부트스트랩
    sys.path.insert(0, _d)

try:
    from _monitoring import scrub as _scrub
except Exception:                          # pragma: no cover - 모듈 부재 폴백
    # 폴백에서 원문을 통과시키면 **조용한 강등**이다(마스킹한다고 적힌 자리에
    # 원문이 남는다). 가릴 수 없으면 아예 싣지 않는다 — `_summary()` 참조.
    _scrub = None

try:
    import _store          # C9: 티켓 번호·시각·상태·상태 이력만 저장(요약·사유 원문은 저장 안 함)
except Exception:          # pragma: no cover - 저장소 부재여도 큐는 동작한다
    _store = None

# 상담원 연결 요청으로 간주할 키워드(공백 제거 후 부분 일치)
HANDOFF_KEYWORDS = [
    "상담원", "상담사", "사람이랑", "사람과", "직원", "사람연결", "사람바꿔",
    "매니저", "책임자", "진짜사람",
    # C2(12-28) 추가 — 돌려 말하는 꼴. 공백을 지운 글에서 본다.
    "담당자바꿔", "담당자연결", "담당자랑", "사람한테", "말고사람", "사람불러",
]
# 자동응대를 중단하고 즉시 전환할 민감 주제(콜봇 응대 범위 밖)
SENSITIVE_KEYWORDS = ["법적", "소송", "고소", "언론", "신고할", "금감원",
                      "변호사", "소보원", "공정위", "제소"]

# 민감 주제 판정 **직전에만** 가리는 오탐 낱말(34·38차와 같은 규약).
# 가리는 것은 판정 입력뿐이고 티켓에 남는 글(`detail`)은 손대지 않는다.
# 띄어쓰기를 건너뛰고 대조한다 — 전사는 「고장 신고」를 「고장신고」로도 적는다.
_DECOY = (
    # 「법적」 이 다른 낱말 안에서 걸린다. 「법적으로 하겠다」는 그대로 남는다.
    "합법적", "불법적", "위법적", "편법적", "방법",
    # 「고소」 — 맛(고소한 맛)·소득·공포증. 「고소하겠다」·「고소할」 은 가리지 않는다.
    "고소한", "고소하고", "고소해서", "고소하네", "고소함", "고소득", "고소공포",
    # 「신고할」 — 고장·분실 접수는 민감 주제가 아니다(CS 의 일상 용건이다).
    "고장 신고", "분실 신고", "파손 신고", "변경 신고", "오배송 신고",
)
# 띄어쓰기를 건너뛰는 대조식 — 낱말의 공백은 버리고 글자 사이에 `\s*` 를 둔다
# (「고장 신고」와 「고장신고」를 같은 것으로 본다). 모듈 전역
# `re.compile("…|…")` 리터럴이 아니므로 14단계 `speech_rules` 등록부의 대상이
# 아니다(판정 방향이 없는 가림표다).
_RX_DECOY = tuple(
    re.compile(r"\s*".join(re.escape(c) for c in w if not c.isspace()))
    for w in _DECOY)


def _blank(m):
    return " " * len(m.group(0))


def _squash(text):
    """전사 띄어쓰기 보정 — **낱말이 글자로 쪼개진 자리만** 붙인다.

    예전에는 공백을 전부 지웠다(`text.replace(" ", "")`). 전사 띄어쓰기가
    불안정해서였고 그 전제 자체는 맞다 — 「상 담 사」는 한 낱말이다.
    그런데 공백을 전부 지우면 **원래 문장에 없던 낱말이 만들어진다**:
      「주문 방법 적어 주세요」  → 방법적어   → `법적`
      「주소 송파구예요」        → 주소송파구 → `소송`
      「그거 말고 소포로 보내요」→ 말고소포   → `고소`
      「전화하고 소식이 없어요」 → 하고소식   → `고소`
      「취소 송금해 주세요」     → 취소송금   → `소송`
    민감 주제는 **자동응대를 중단하고 즉시 전환**하는 판정이고, 티켓 장부에
    「민감 주제 키워드: 고소」가 사유로 남는다 — 과자가 고소하다고 말한 고객이
    법적 분쟁 건으로 적힌다. 놓치는 쪽만 위험한 것이 아니다: 이 사유가 일상
    대화로 울리면 운영자는 `sensitive` 티켓을 믿지 않게 된다(21·38차와 같은 판단).

    그래서 공백은 **짧은 쪽이 한 글자일 때만** 지운다 — 전사가 낱말을 글자로
    쪼갠 모양이다(「상 담 사」·「사 람 이 랑」). 두 쪽이 모두 두 글자 이상이면
    원래 두 낱말이고, 붙여서 얻은 일치는 가짜다.

    상담원 요청 표(`HANDOFF_KEYWORDS`)에는 쓰지 않는다 — 그 표는 두 낱말에
    걸치는 꼴(「진짜사람」·「사람연결」·「사람바꿔」)을 일부러 쓰고, 걸리면
    사람에게 넘기는 **안전한 방향**이다. 좁히는 것은 전환을 멈추는 쪽이 아니라
    고객을 분쟁 당사자로 적는 쪽뿐이다.
    """
    parts = (text or "").split()
    if not parts:
        return ""
    out = [parts[0]]
    for p in parts[1:]:
        if min(len(out[-1]), len(p)) == 1:
            out[-1] += p
        else:
            out.append(p)
    return " ".join(out)


def _mask_decoys(text):
    """오탐 낱말을 공백으로 가린다(길이를 보존해 다른 경계를 만들지 않는다)."""
    s = text or ""
    for rx in _RX_DECOY:
        s = rx.sub(_blank, s)
    return s


def sensitive_text(text):
    """민감 주제 판정에 **실제로 들어가는 글**. 게이트·회귀가 이 함수를 본다."""
    return _mask_decoys(_squash(text))

CONF_THRESHOLD = 0.55   # 이 미만이면 저신뢰
FALLBACK_LIMIT = 2      # 연속 폴백 허용 횟수(초과 시 전환)

# 보관 상한 — 인스턴스 메모리다(`_call_metrics.MAX_RECORDS` 와 같은 눈금 규약).
MAX_TICKETS = 500       # 티켓 사전 상한(초과 시 종결된 것부터 버린다)
MAX_AUDIT = 2000        # 상태 전이 기록 상한
MAX_SUMMARY = 200       # 요약 길이 상한(마스킹 후 측정)
MAX_LABEL = 64          # 라벨류(세션·사유·시나리오·메모) 길이 상한

# 아직 사람이 집어가지 않은 상태 — 이 티켓이 사라지면 '기다리는 고객'이 사라진다.
OPEN_STATES = ("queued", "assigned")

# 미처리 티켓 만료(초). `voice.SESSION_TTL`·`_call_metrics.OPEN_TTL_SEC` 과 **같은
# 눈금** — 통화가 그보다 오래 이어지지 않으므로, 그 시간을 넘긴 대기 티켓의
# 고객은 이미 끊었다. 전이 배선(실 CTI)이 붙으면 그쪽이 먼저 집어간다.
OPEN_TTL_SEC = 1800.0
# 만료 전이의 actor — 사람이 이탈 처리한 것과 구별하기 위한 고정 라벨.
TIMEOUT_ACTOR = "timeout"


def open_ttl():
    """미처리 티켓 만료 한도. **호출 시점에** 읽는다(배포 후 조정이 반영된다).

    잘못된 값으로 만료가 **사라지는** 쪽으로 실패하지 않는다 — 해석 불가·0 이하는
    기본값으로 되돌린다(`voice._session_limit`·`_call_metrics.open_ttl` 과 같은 규약).
    """
    try:
        v = float((os.environ.get("CALLBOT_ESC_OPEN_TTL") or "").strip())
        return v if v > 0 else OPEN_TTL_SEC
    except Exception:
        return OPEN_TTL_SEC


def _label(v):
    """라벨류 한 칸 — 마스킹 + 길이 상한. 어떤 입력에도 예외를 내지 않는다."""
    if v is None:
        return ""
    try:
        s = v if isinstance(v, str) else str(v)
    except Exception:                      # pragma: no cover - str() 자체가 실패
        return "-"
    if _scrub is not None:
        try:
            s = _scrub(s)
        except Exception:                  # pragma: no cover - 마스킹 장애
            return "-"
    return s[:MAX_LABEL]


def _summary(v):
    """요약 한 칸 — **마스킹한 뒤에** 자른다.

    요약은 LLM 이 만든 자유 문장이다(시스템 프롬프트에 발신번호가 들어 있어
    번호·성명이 섞일 수 있다). 자르고 나서 마스킹하면 경계에서 잘린 번호를
    패턴으로 알아볼 수 없으므로 순서가 중요하다. 마스킹 자체가 불가능하면
    요약을 버린다 — 가릴 수 없는 것은 보관하지 않는다.
    """
    if v is None:
        return ""
    if _scrub is None:
        return None                        # 호출부가 summary_dropped 로 센다
    try:
        s = _scrub(v)
    except Exception:
        return None
    return s[:MAX_SUMMARY]

# 티켓 상태 전이: queued → assigned → resolved / abandoned
_VALID_NEXT = {
    "queued": ("assigned", "abandoned"),
    "assigned": ("resolved", "abandoned"),
    "resolved": (),
    "abandoned": (),
}


class EscalationPolicy:
    """규칙 기반 에스컬레이션 판단. 반환: None 또는 {reason, detail}."""

    def __init__(self, conf_threshold=CONF_THRESHOLD, fallback_limit=FALLBACK_LIMIT):
        self.conf_threshold = conf_threshold
        self.fallback_limit = fallback_limit

    def evaluate(self, text="", confidence=1.0, fallback_streak=0):
        # 두 표는 **다른 글**을 본다(44차). 민감 주제는 즉시 전환 + 장부에 사유를
        # 적는 판정이라 과대보고의 값이 비싸므로 띄어쓰기 보정을 좁게 하고 오탐
        # 낱말을 가린다. 상담원 요청은 종전대로 공백을 전부 지운 글을 본다 —
        # 표가 두 낱말에 걸치는 꼴을 쓰고, 넓게 걸리는 쪽이 안전하다.
        sens = sensitive_text(text)
        want = (text or "").replace(" ", "")
        for kw in SENSITIVE_KEYWORDS:
            if kw in sens:
                return {"reason": "sensitive", "detail": "민감 주제 키워드: %s" % kw}
        for kw in HANDOFF_KEYWORDS:
            if kw in want:
                return {"reason": "request", "detail": "상담원 요청 키워드: %s" % kw}
        if confidence is not None and confidence < self.conf_threshold:
            return {"reason": "low_confidence", "detail": "신뢰도 %.2f < %.2f" % (confidence, self.conf_threshold)}
        if fallback_streak > self.fallback_limit:
            return {"reason": "repeated_fallback", "detail": "연속 폴백 %d회 초과" % self.fallback_limit}
        return None


class EscalationQueue:
    """in-memory 에스컬레이션 큐. 실배정/CTI 연동 없음(상태 전이만). [승인 필요] 전까지 sim."""

    def __init__(self):
        self._seq = itertools.count(1)
        self._tickets = {}      # id -> ticket dict
        self._audit = []        # 상태 전이 감사 기록(마스킹된 메타만)
        self._t0 = time.time()  # 이 인스턴스가 장부를 시작한 시각
        self.dropped = 0            # 상한으로 버린 티켓 수
        self.dropped_waiting = 0    # 그중 아직 처리되지 않았던 티켓(대기·배정)
        self.audit_dropped = 0      # 상한으로 버린 전이 기록 수
        self.summary_dropped = 0    # 마스킹 불가로 싣지 않은 요약 수
        self.record_errors = 0      # 호출부가 기록을 실패한 횟수(note_failure)
        self.last_error = ""        # 마지막 실패 사유(예외 타입명 등, 원문 아님)
        self.expired = 0            # 만료로 이탈 처리한 미처리 티켓 수
        # 시험·자가점검이 `QUEUE.__init__()` 으로 큐를 비울 때 메모리 저장소의 티켓도
        # 함께 비운다. 파일 저장소는 `clear_memory` 가 거절한다(파일에서 지우는 길은
        # 180일 지난 접수를 지우는 `tickets_purge` 하나뿐이며 기본 꺼짐, C48).
        if self._persisted():
            self._safe_store(_store.STORE.clear_memory, ("tickets", "ticket_history"))
        self._hydrated = False      # 저장소의 티켓을 큐로 한 번 다시 읽었는가(C9)

    def _hydrate(self):
        """다시 켠 뒤 저장된 티켓을 큐로 한 번 읽어 온다(번호·시각·상태만 — 요약은 저장하지 않았다).

        읽어 온 대기 티켓은 바로 다음 `sweep()` 이 만료 규칙대로 `abandoned` 로 옮기고
        그 바뀜도 저장소에 남는다. 못 읽으면 빈 큐로 이어 간다.
        """
        if getattr(self, "_hydrated", True) or not self._persisted():
            return
        self._hydrated = True
        # 메모리 저장소는 이 프로세스 안의 것뿐이라 되살릴 것이 없다(큐가 이미 갖고 있다).
        if self._safe_store(lambda: _store.STORE.status()["mode"]) != "file":
            return
        rows = self._safe_store(_store.STORE.ticket_recent, MAX_TICKETS - 1) or []
        top = 0
        for tid, num, ts, state in rows:
            top = max(top, int(num))
            if tid in self._tickets or state not in _VALID_NEXT:
                continue
            try:
                ts = float(ts)
            except (TypeError, ValueError):
                continue           # C48: 시각이 깨진 한 줄 때문에 목록 전체가 열리지 않으면 안 된다
            self._tickets[tid] = {"id": tid, "session_id": "", "reason": "", "summary": "",
                                  "summary_dropped": False, "scenario": "",
                                  "state": state, "ts": ts}
        if top:
            self._seq = itertools.count(top + 1)

    def sweep(self, now=None):
        """미처리 티켓 만료 — 대기 숫자가 **지금 기다리는 사람**을 말하게 한다.

        티켓을 지우지 않는다(장부에서 사라지면 전환이 있었던 사실도 사라진다).
        상태만 `abandoned` 로 옮기고, 전이 기록에 actor `timeout` 을 남겨
        **사람이 이탈 처리한 것과 구별**한다. 전이 규칙(`_VALID_NEXT`)을
        우회하지 않는다 — 허용되지 않는 상태는 건드리지 않는다.
        """
        self._hydrate()
        now = time.time() if now is None else now
        ttl = open_ttl()
        n = 0
        for tk in list(self._tickets.values()):
            if tk.get("state") not in OPEN_STATES:
                continue
            try:
                age = now - float(tk.get("ts") or 0)
            except Exception:          # pragma: no cover - 외부가 넣은 값 방어
                continue
            if age <= ttl:
                continue
            if "abandoned" not in _VALID_NEXT.get(tk["state"], ()):
                continue               # pragma: no cover - 방어(미처리 상태는 둘 다 허용)
            old = tk["state"]
            tk["state"] = "abandoned"
            self.expired += 1
            n += 1
            self._log(tk["id"], old, "abandoned",
                      "%s:미처리 %d초 초과" % (TIMEOUT_ACTOR, int(ttl)))
        return n

    def enqueue(self, session_id, reason, summary="", scenario=""):
        # 만료분을 먼저 걷는다 — 오래전에 끝난 통화의 티켓이 '대기 중'으로
        # 남은 채 상한 자리를 지키지 않게 한다(`_evict` 는 종결분부터 버린다).
        self.sweep()
        self._evict()
        num = next(self._seq)
        if self._persisted():
            # C9: 다시 켜도 번호가 겹치지 않게 저장된 가장 큰 번호에서 잇는다.
            floor = self._safe_store(_store.STORE.ticket_max) or 0
            if num <= floor:
                num = floor + 1
                self._seq = itertools.count(num + 1)
        tid = "ESC-%04d" % num
        s = _summary(summary)
        # 36차: 버린 사실을 **그 티켓에도** 적는다. 집계(`summary_dropped`)만
        # 있으면 장부를 보는 사람은 "요약이 빈 티켓"이 (a) 모델이 요약을 주지
        # 않은 것인지 (b) 가릴 수 없어 우리가 버린 것인지 구별하지 못한다.
        # 빈 칸이 두 가지 뜻을 가지면 그 칸은 읽을 수 없다.
        dropped = s is None
        if dropped:
            self.summary_dropped += 1
            s = ""
        tk = {
            "id": tid, "session_id": _label(session_id), "reason": _label(reason),
            "summary": s, "summary_dropped": dropped, "scenario": _label(scenario),
            "state": "queued", "ts": time.time(),
        }
        self._tickets[tid] = tk
        if self._persisted():
            self._safe_store(_store.STORE.ticket_put, tid, num, tk["ts"], "queued")
        self._log(tid, None, "queued", reason)
        return dict(tk)

    def _persisted(self):
        """모듈 전역 큐(`QUEUE`)만 저장소에 적는다 — 시험·도구가 따로 만든 큐는 적지 않는다."""
        return _store is not None and globals().get("QUEUE") is self

    @staticmethod
    def _safe_store(fn, *a):
        """저장 실패가 통화를 끊지 않는다(실패 횟수는 저장소 상태에 남는다)."""
        try:
            return fn(*a)
        except Exception:
            return None

    def note_failure(self, reason=""):
        """큐 기록이 실패했다는 **사실 자체**를 센다.

        호출부(`_engine._esc_enqueue`)는 통화를 끊지 않기 위해 예외를 삼킨다 —
        그래서 아무도 세지 않으면 "고객에게 상담사 연결을 약속했는데 티켓이
        없다"가 흔적 없이 지나간다. 집계는 `stats().record_errors` 로 드러난다.
        """
        try:
            self.record_errors += 1
            self.last_error = _label(reason)
        except Exception:                  # pragma: no cover - 집계가 통화를 죽이지 않는다
            pass

    def _evict(self):
        """상한 초과 시 오래된 것부터 버린다 — **종결된 티켓이 먼저**.

        대기·배정 중인 티켓을 먼저 버리면 기다리는 고객이 장부에서 사라진다.
        종결분이 하나도 없으면 가장 오래된 것을 버리되 `dropped_waiting` 으로
        따로 센다(그 숫자가 0 이 아니면 큐 용량이 실제로 모자란다는 뜻이다).
        """
        while len(self._tickets) >= MAX_TICKETS:
            victim = min(self._tickets.values(),
                         key=lambda t: (t["state"] in OPEN_STATES, t["ts"]))
            del self._tickets[victim["id"]]
            self.dropped += 1
            if victim["state"] in OPEN_STATES:
                self.dropped_waiting += 1

    def transition(self, tid, new_state, actor="system"):
        self._hydrate()
        tk = self._tickets.get(tid)
        if not tk:
            raise KeyError("ticket not found: %s" % tid)
        if new_state not in _VALID_NEXT.get(tk["state"], ()):
            raise ValueError("invalid transition %s -> %s" % (tk["state"], new_state))
        old = tk["state"]
        tk["state"] = new_state
        self._log(tid, old, new_state, actor)
        return dict(tk)

    def close_session(self, session_id, note):
        """C11 남은 것(2026-12-29): 한 통화의 미처리(대기·배정) 티켓을 이탈로 닫는다. 닫은 수.

        상담사가 안 받거나 통화 중이면 손님은 봇에게 돌아오는데, 그 티켓이 30분 만료까지
        「대기」로 남아 운영 화면에 기다리는 손님이 있는 것처럼 보였다. 다시 상담사를 찾으면
        엔진이 새 티켓을 만든다. 통화 참조가 비었거나 지문이 없는 공용 값(`call-unknown`,
        `sim-` 으로 시작)이면 다른 통화의 티켓까지 닫을 수 있으므로 아무것도 하지 않는다.
        """
        self._hydrate()
        key = _label(session_id)
        if not key or key == "-" or key == "call-unknown" or key.startswith("sim-"):
            return 0
        n = 0
        for tk in list(self._tickets.values()):
            if tk.get("session_id") != key or tk.get("state") not in OPEN_STATES:
                continue
            if "abandoned" not in _VALID_NEXT.get(tk["state"], ()):
                continue               # pragma: no cover - 방어(미처리 상태는 둘 다 허용)
            old = tk["state"]
            tk["state"] = "abandoned"
            n += 1
            self._log(tk["id"], old, "abandoned", note)
        return n

    def list(self, state=None):
        # 조회도 만료를 반영한다 — 목록과 집계가 서로 다른 말을 하면 안 된다.
        self.sweep()
        out = [dict(t) for t in self._tickets.values() if state is None or t["state"] == state]
        return sorted(out, key=lambda t: t["ts"])

    def stats(self):
        """현황 + **이 장부의 성질**.

        숫자만 내보내면 소비자는 영속 큐로 읽는다. `scope`·`volatile` 로
        "인스턴스 메모리이고 재시작하면 대기 티켓이 사라진다"를 함께 말한다
        (`_call_metrics.summary().collector.scope` 와 같은 규약).
        """
        self.sweep()                 # 대기 숫자는 만료를 반영한 값이어야 한다
        s = {"queued": 0, "assigned": 0, "resolved": 0, "abandoned": 0}
        for t in self._tickets.values():
            s[t["state"]] = s.get(t["state"], 0) + 1
        s["total"] = len(self._tickets)
        s["dropped"] = self.dropped
        s["dropped_waiting"] = self.dropped_waiting
        s["audit_dropped"] = self.audit_dropped
        s["summary_dropped"] = self.summary_dropped
        s["record_errors"] = self.record_errors
        # 만료로 이탈 처리한 미처리 티켓 — 0 이 아니면 그만큼이 **아무도 집어가지
        # 않은 채** 끝났다는 뜻이다(배정 배선이 없으면 전부 여기로 간다).
        s["expired"] = self.expired
        s["capacity"] = MAX_TICKETS
        s["open_ttl_sec"] = int(open_ttl())
        s["scope"] = "instance"      # 클러스터 합산 아님
        # 메모리 저장이면 다시 켤 때 티켓이 사라진다. 파일 저장(사무실 서버 배치, C9)이면
        # 번호·시각·상태가 남는다(요약은 저장하지 않으므로 다시 켠 뒤에는 빈 칸).
        s["volatile"] = not (self._persisted()
                             and self._safe_store(lambda: _store.STORE.status()["mode"]) == "file")
        s["started_ts"] = int(self._t0)
        return s

    def audit_log(self):
        # 항목까지 복사한다 — 호출자가 반환값을 고쳐도 감사 기록 원본은 불변.
        return [dict(e) for e in self._audit]

    def _log(self, tid, old, new, note):
        # note 는 사유·actor 라벨이다 — 원문이 섞일 수 있으므로 마스킹을 거친다.
        ts = time.time()
        self._audit.append({"ts": ts, "ticket": tid, "from": old,
                            "to": new, "note": _label(note)})
        # C9: 상태 바뀜은 저장소에도(시각·이전·다음만, note 는 싣지 않는다).
        # 처음 접수(old=None)는 enqueue 가 ticket_put 으로 이미 적었다.
        if old is not None and self._persisted():
            self._safe_store(_store.STORE.ticket_state, tid, old, new, ts)
        if len(self._audit) > MAX_AUDIT:
            # append-only 는 유지하되 상한은 둔다(무한 성장은 통화를 죽인다).
            # 버린 사실은 `audit_dropped` 로 드러난다.
            cut = len(self._audit) - MAX_AUDIT
            del self._audit[:cut]
            self.audit_dropped += cut


    def forget(self, ids, cut):
        """C48: 저장소에서 180일이 지나 지운 접수를 메모리 목록과 전이 기록에서도 뺀다. 뺀 수.

        지운 번호(`ids`)와, 저장에 실패해 메모리에만 있던 같은 기준(접수 시각이 `cut` 보다
        이르고 0 보다 큰 것)의 접수를 뺀다. 번호(`_seq`)는 되돌리지 않는다.
        """
        gone = set(ids or ())
        for tk in list(self._tickets.values()):   # 다른 실이 접수를 더해도 깨지지 않게 사본으로
            ts = tk.get("ts")
            if isinstance(ts, (int, float)) and not isinstance(ts, bool) and 0 < ts < cut:
                gone.add(tk["id"])
        n = 0
        for tid in gone:
            if self._tickets.pop(tid, None) is not None:
                n += 1
        if gone:
            self._audit = [e for e in self._audit if e.get("ticket") not in gone]
        return n


QUEUE = EscalationQueue()  # 모듈 전역(프로세스 단위 sim 큐)


def _forget_purged(ids, cut):
    """저장소가 180일 지난 접수를 지운 뒤 부른다(C48). 지금 모듈 전역 큐에서 뺀다."""
    return QUEUE.forget(ids, cut)


if _store is not None:
    _store.on_tickets_purged(_forget_purged)


if __name__ == "__main__":     # pragma: no cover
    pol = EscalationPolicy()
    assert pol.evaluate("상담사 바꿔 주세요")["reason"] == "request"
    assert pol.evaluate("그냥 사람이랑 얘기할게요")["reason"] == "request"
    assert pol.evaluate("소송할 거예요")["reason"] == "sensitive"
    assert pol.evaluate("주문 조회요", confidence=0.3)["reason"] == "low_confidence"
    assert pol.evaluate("음...", confidence=0.9, fallback_streak=3)["reason"] == "repeated_fallback"
    assert pol.evaluate("주문 조회요", confidence=0.9, fallback_streak=0) is None

    # 44차: 평범한 발화가 '민감 주제'로 올라가지 않는다
    for q in ("주문 방법 적어서 보내 주세요", "주소 송파구 123번지예요",
              "그거 말고 소포로 보내 주세요", "전화하고 소식이 없어요",
              "그거 합법적인가요", "이 과자 고소하고 맛있어요",
              "고소득자라서요", "고장 신고할게요"):
        assert pol.evaluate(q) is None, q
    # 진짜 신호는 그대로 걸린다(전사가 글자를 쪼개도)
    for s in ("법적으로 대응하겠습니다", "고소하겠습니다", "소 송 할 거예요"):
        assert pol.evaluate(s)["reason"] == "sensitive", s
    # 상담원 요청 표는 좁히지 않았다 — 두 낱말에 걸치는 꼴을 그대로 쓴다
    assert pol.evaluate("진짜 사람 좀 바꿔요")["reason"] == "request"

    q = EscalationQueue()
    t = q.enqueue("sess-1", "request", "고객이 상담원 연결 요청")
    assert t["state"] == "queued"
    t = q.transition(t["id"], "assigned", actor="agent-01")
    t = q.transition(t["id"], "resolved", actor="agent-01")
    assert t["state"] == "resolved"
    try:
        q.transition(t["id"], "assigned")
        print("FAIL: invalid transition allowed")
    except ValueError:
        pass
    assert q.stats()["resolved"] == 1
    assert len(q.audit_log()) == 3

    # 요약은 마스킹된 뒤에 보관된다(원문 번호가 남으면 '메타만'이 거짓이 된다)
    q2 = EscalationQueue()
    t2 = q2.enqueue("sess-2", "request", "고객 010-1234-5678 환불 요청")
    assert "010-1234-5678" not in t2["summary"], t2["summary"]
    assert q2.stats()["scope"] == "instance" and q2.stats()["volatile"] is True

    # 상한을 넘기면 종결분부터 버리고, 버린 사실을 센다
    q3 = EscalationQueue()
    for i in range(MAX_TICKETS + 5):
        tk = q3.enqueue("s", "request")
        if i % 2 == 0:                     # 절반은 종결 처리
            q3.transition(tk["id"], "abandoned")
    s3 = q3.stats()
    assert s3["total"] <= MAX_TICKETS and s3["dropped"] > 0, s3
    assert s3["dropped_waiting"] == 0, s3   # 대기 중인 티켓은 버리지 않았다
    q3.note_failure("RuntimeError")
    assert q3.stats()["record_errors"] == 1

    # 39차: 아무도 집어가지 않은 티켓은 영원히 '대기 중'이 아니다
    q4 = EscalationQueue()
    t4 = q4.enqueue("sess-4", "request", "연결 요청")
    t4["ts"] = 0                                   # 반환값은 사본 — 장부는 안 바뀐다
    assert q4.stats()["queued"] == 1
    q4._tickets[t4["id"]]["ts"] = time.time() - OPEN_TTL_SEC - 1
    s4 = q4.stats()
    assert s4["queued"] == 0 and s4["abandoned"] == 1 and s4["expired"] == 1, s4
    assert s4["total"] == 1                        # 티켓을 지우지는 않는다
    last = q4.audit_log()[-1]
    assert last["to"] == "abandoned" and TIMEOUT_ACTOR in last["note"], last
    # 종결된 티켓은 다시 세지 않는다(만료가 되풀이되지 않는다)
    assert q4.stats()["expired"] == 1
    print("SELF-TEST OK:", q.stats())
