# -*- coding: utf-8 -*-
# ==========================================================================
# /api/health — 무인증 헬스체크 엔드포인트
# --------------------------------------------------------------------------
# 목적: 업타임 모니터/로드밸런서/배포 파이프라인이 서비스 생존 여부와 **의존성
#       상태·배포 버전**을 확인할 수 있도록 표준 헬스체크를 제공한다.
#       외부 모니터는 Origin/Referer 헤더 없이 호출하므로 _guard.check(오리진
#       검사)를 적용하지 않는다.
#
# 원칙(상용 필수 §/health 확장)
#   1) 민감정보 미노출 — 키·토큰·DSN·호스트 자격증명은 값이 아니라 "설정 여부"만.
#      커밋 해시/브랜치/배포 환경은 공개 저장소 식별자이므로 노출 허용.
#   2) 과금·부작용 없음 — LLM·CPaaS·STT/TTS 실호출을 하지 않는다. 기본은 순수
#      설정 점검(shallow)이며, 네트워크 도달성 점검(deep)은 HEALTH_DEEP=1 +
#      ?deep=1 두 조건이 모두 충족될 때만, 자격증명 없이 TCP 연결만 시도한다.
#   3) 절대 실패하지 않는다 — 개별 점검 예외는 해당 항목 status=error 로 격리.
#
# 응답 요약
#   status      healthy | degraded | unhealthy   (required 의존성 기준으로 산출)
#   version     build·commit·branch·env·region (민감정보 제외)
#   dependencies[] {name, kind, required, status, detail, checked, latency_ms}
# ==========================================================================
import os, sys, json, time, socket, platform
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse as _urlparse

_d = os.path.dirname(__file__)
if _d not in sys.path:
    sys.path.insert(0, _d)
try:
    import _errors  # 표준 에러 문구 공유 (부재해도 /health 는 동작해야 한다)
except Exception:   # pragma: no cover
    class _errors:  # type: ignore
        MESSAGE_BY_CODE = {"INTERNAL_ERROR": "일시적인 오류가 발생했습니다."}
try:
    import _log     # 접근로그 침묵 + 구조화 로그 (부재해도 /health 는 동작해야 한다)
except Exception:   # pragma: no cover
    class _log:     # type: ignore
        @staticmethod
        def suppress_access_log(self, fmt, *args):
            return

        @staticmethod
        def begin(*a, **kw):
            return None

        @staticmethod
        def attach(*a, **kw):
            return None

BUILD = os.environ.get("CALLBOT_BUILD", "dev")

# 의존성 status 값 (문자열 상수로 고정 — 모니터 알림 규칙이 이 값에 의존)
OK = "ok"                     # 정상 동작 가능
NOT_CONFIGURED = "not_configured"   # 미설정. required면 degraded 유발
MISCONFIGURED = "misconfigured"     # 설정이 서로 모순(예: http 백엔드인데 base URL 없음)
SIMULATED = "simulated"       # 실연동 대신 sim/데모로 동작 중(의도된 상태)
ERROR = "error"               # 점검 자체가 실패


def _bool_env(*names):
    for n in names:
        if (os.environ.get(n) or "").strip():
            return True
    return False


def _env_str(name, default=""):
    return (os.environ.get(name) or default).strip()


# --------------------------------------------------------------------------
# 버전 정보 — 배포 추적용. Vercel 시스템 환경변수를 우선 사용한다.
# 커밋 해시·브랜치·환경·리전은 비밀이 아니다(메시지 본문은 노출하지 않음).
# --------------------------------------------------------------------------
def _version():
    sha = _env_str("VERCEL_GIT_COMMIT_SHA") or _env_str("CALLBOT_COMMIT")
    return {
        "build": BUILD,
        "commit": sha or None,
        "commit_short": (sha[:7] if sha else None),
        "branch": _env_str("VERCEL_GIT_COMMIT_REF") or None,
        "env": _env_str("VERCEL_ENV") or "local",
        "region": _env_str("VERCEL_REGION") or None,
        "python": platform.python_version(),
    }


# --------------------------------------------------------------------------
# deep 점검 — 자격증명 없이 TCP 도달성만 확인. 기본 OFF.
# --------------------------------------------------------------------------
def _deep_allowed(query):
    return _env_str("HEALTH_DEEP") == "1" and ("deep=1" in (query or ""))


def _tcp_reachable(host, port=443, timeout=1.5):
    """호스트:포트 TCP 연결만 시도. 요청 본문·헤더·키를 전혀 보내지 않는다."""
    t0 = time.time()
    try:
        s = socket.create_connection((host, port), timeout)
        s.close()
        return True, int((time.time() - t0) * 1000), None
    except Exception as e:
        return False, int((time.time() - t0) * 1000), type(e).__name__


def _hostport_of(url):
    """URL -> (host, port). 포트 표기를 존중하고 없으면 스킴 기본값(https 443·http 80).

    예전에는 포트를 버리고 **항상 443** 으로 찔렀다 — `:8443` 이나 평문 http(80)로
    붙인 백엔드는 멀쩡해도 deep 점검이 「TCP 도달 실패」로 보고한다. 헬스가 거짓
    경보를 내면 아무도 헬스를 보지 않게 되므로 가짜 장애는 장애와 같다.
    판단이 불가능하면(호스트 없음·포트 표기 깨짐) `(None, None)` — 모르는 것을
    찔러 보지 않는다.
    """
    try:
        u = (url or "").strip()
        if not u:
            return None, None
        p = _urlparse(u if "://" in u else "https://" + u)
        host = (p.hostname or "").strip()      # 자격증명·대괄호(IPv6)는 여기서 떨어진다
        if not host:
            return None, None
        return host, (p.port or (80 if p.scheme == "http" else 443))
    except Exception:
        # 포트가 숫자가 아니거나 범위를 벗어나면 `p.port` 가 ValueError 를 낸다.
        return None, None


def _order_base_ok(base):
    """주문 백엔드 base URL 이 아웃바운드 가드를 통과하는가 — (ok, reason).

    판정은 `_order_backend.check_api_base` 한 곳이다. 헬스가 따로 판정하면
    「헬스는 정상인데 실제 호출만 막힌다」는 엇갈림이 생긴다(15차 음성 게이트와
    같은 결함 계열). 모듈을 못 불러오면 헬스를 죽이지 않고 판단을 보류한다.
    """
    try:
        import _order_backend
        return _order_backend.check_api_base(base)
    except Exception:                          # pragma: no cover - 엔진이 이미 못 뜬 상태
        return True, ""


def _dep(name, kind, required, status, detail, checked=False, latency_ms=None):
    d = {
        "name": name,
        "kind": kind,
        "required": bool(required),
        "status": status,
        "detail": detail,
        "checked": bool(checked),
    }
    if latency_ms is not None:
        d["latency_ms"] = latency_ms
    return d


# --- 개별 의존성 점검 ------------------------------------------------------
def _dep_llm(deep):
    """LLM(Gemini) — 키 설정 여부만. 실호출은 과금이므로 어떤 모드에서도 안 한다."""
    present = _bool_env("GOOGLE_API_KEY", "GEMINI_API_KEY")
    if not present:
        return _dep("llm", "external_api", True, NOT_CONFIGURED,
                    "GOOGLE_API_KEY/GEMINI_API_KEY 미설정 — 대화 응답 불가")
    if deep:
        okc, ms, err = _tcp_reachable("generativelanguage.googleapis.com")
        return _dep("llm", "external_api", True, OK if okc else ERROR,
                    "키 설정됨, TCP 도달성 확인" if okc else ("TCP 도달 실패: %s" % err),
                    checked=True, latency_ms=ms)
    return _dep("llm", "external_api", True, OK, "키 설정됨(실호출 미수행)")


def _dep_order(deep):
    """주문/환불 백엔드 — demo면 정상(시뮬), http면 base URL·쓰기 게이트 점검."""
    mode = _env_str("ORDER_BACKEND", "demo").lower() or "demo"
    if mode != "http":
        return _dep("order_backend", "backend", True, SIMULATED,
                    "ORDER_BACKEND=%s (데모 주문 데이터)" % mode)
    base = _env_str("ORDER_API_BASE")
    if not base:
        return _dep("order_backend", "backend", True, MISCONFIGURED,
                    "ORDER_BACKEND=http 이나 ORDER_API_BASE 미설정")
    # 주소가 아웃바운드 가드에서 거부되는 설정이면 실제 호출은 전부 실패한다 —
    # 그걸 OK 로 보고하면 헬스가 상태를 꾸미는 것이다. 사유에는 호스트 판정
    # 결과만 담기므로 자격증명·토큰이 섞이지 않는다(가드가 URL 을 되비추지 않는다).
    ok_url, why = _order_base_ok(base)
    if not ok_url:
        return _dep("order_backend", "backend", True, MISCONFIGURED,
                    "ORDER_API_BASE 거부: %s" % (why or "허용되지 않은 주소"))
    write = _env_str("ORDER_API_ALLOW_WRITE") == "1"
    detail = "http 연동(쓰기 %s)" % ("허용" if write else "dry-run")
    if deep:
        host, port = _hostport_of(base)
        if host and port:
            okc, ms, err = _tcp_reachable(host, port)
            return _dep("order_backend", "backend", True, OK if okc else ERROR,
                        detail + (", TCP 도달성 확인(:%d)" % port if okc
                                  else ", TCP 도달 실패(:%d): %s" % (port, err)),
                        checked=True, latency_ms=ms)
    return _dep("order_backend", "backend", True, OK, detail)


def _dep_speech(speech):
    """STT/TTS — SPEECH_LIVE=0이면 sim 강제. sim은 장애가 아니라 의도된 상태."""
    try:
        if not speech.get("speech_live"):
            return _dep("speech", "external_api", False, SIMULATED,
                        "SPEECH_LIVE OFF — STT/TTS sim 고정(실호출 차단)")
        stt = speech.get("stt", {}).get("active") or speech.get("stt", {}).get("requested")
        tts = speech.get("tts", {}).get("active") or speech.get("tts", {}).get("requested")
        return _dep("speech", "external_api", False, OK, "stt=%s, tts=%s" % (stt, tts))
    except Exception as e:
        return _dep("speech", "external_api", False, ERROR, "점검 실패: %s" % type(e).__name__)


def _dep_cpaas():
    """통신 회선(CPaaS) — 실발신 게이트는 승인 전까지 OFF가 정상."""
    live = _env_str("CPAAS_LIVE") == "1"
    provider = _env_str("CPAAS_PROVIDER", "sim") or "sim"
    if not live:
        # 값을 되비추지 않는다 — 읽은 것은 "게이트가 꺼져 있다"는 판정뿐이다.
        # 예전 문구(`CPAAS_LIVE=0`)는 `CPAAS_LIVE=true` 처럼 OFF 로 읽히는 다른
        # 값에서도 "0 이다"라고 단언했다(읽지 않은 값을 적는 것은 거짓 보고다).
        return _dep("cpaas", "external_api", False, SIMULATED,
                    "CPAAS_LIVE OFF — 실발신 차단(provider=%s)" % provider)
    return _dep("cpaas", "external_api", False, OK,
                "provider=%s, 웹훅 토큰 %s" % (provider, "설정됨" if _bool_env("CPAAS_WEBHOOK_TOKEN") else "미설정"))


def _dep_monitoring(mon):
    if mon.get("enabled"):
        return _dep("monitoring", "observability", False, OK,
                    "Sentry 전송 활성(env=%s)" % mon.get("environment"))
    # DSN 을 등록했는데 형식·아웃바운드 가드에서 거부된 경우를 「미설정」으로 뭉개면,
    # 운영자는 등록해 둔 DSN 으로 수집이 안 되는 이유를 헬스에서 알 수 없다.
    # 사유에는 호스트 판정 결과만 담긴다(가드는 DSN·키를 되비추지 않는다).
    why = mon.get("blocked_reason") or ""
    if mon.get("dsn_present") and why:
        return _dep("monitoring", "observability", False, MISCONFIGURED,
                    "SENTRY_DSN 거부: %s — 오류 수집 비활성" % why)
    return _dep("monitoring", "observability", False, NOT_CONFIGURED,
                "SENTRY_DSN 미설정 — 오류 수집 비활성(no-op)")


def _dep_storage():
    """저장소 — 통화 기록·고지 문구·티켓은 `_store`(C9), 녹취/감사는 프로세스 메모리.

    파일 모드(사무실 서버 배치)면 ok, 메모리 모드면 simulated(다시 켜면 사라짐),
    파일을 쓰다 메모리로 옮겼으면 error 로 실패 횟수를 드러낸다. 경로·예외 문구는
    싣지 않는다(무인증 공개 응답 — 예외 이름만).
    """
    try:
        import _store
        st = _store.STORE.status()
    except Exception as e:
        return _dep("storage", "storage", False, ERROR, "저장소 점검 실패: %s" % type(e).__name__)
    tail = " · 녹취/감사는 in-process(휘발성) [승인 필요]"
    # C26: 30일 지난 통화 지우기 — 켜짐·꺼짐과 지울 대상 건수만(경로·시각·지문은 싣지 않음)
    try:
        ps = _store.STORE.purge_status()
        tail = (" · 30일 지난 통화 지우기 %s(대상 %s건)"
                % ("켜짐" if ps["enabled"] else "꺼짐", "-" if ps["due"] is None else ps["due"])) + tail
    except Exception as e:
        tail = " · 30일 지난 통화 지우기 점검 실패(%s)" % type(e).__name__ + tail
    # C48: 180일 지난 상담사 연결 기록 지우기 — 같은 방식(켜짐·꺼짐과 대상 건수만)
    try:
        tp = _store.STORE.ticket_purge_status()
        tail = (" · 180일 지난 상담사 연결 기록 지우기 %s(대상 %s건)"
                % ("켜짐" if tp["enabled"] else "꺼짐", "-" if tp["due"] is None else tp["due"])) + tail
    except Exception as e:
        tail = " · 180일 지난 상담사 연결 기록 지우기 점검 실패(%s)" % type(e).__name__ + tail
    if st["mode"] == "file" and not st["errors"]:
        return _dep("storage", "storage", False, OK,
                    "통화 기록·고지·티켓 파일 저장(portal_data)" + tail)
    if st["configured_file"] or st["fell_back"]:
        return _dep("storage", "storage", False, ERROR,
                    "저장소 실패 %d회(%s) — 지금 %s 모드로 이어 가는 중%s"
                    % (st["errors"], st["last_error"] or "-",
                       "메모리" if st["mode"] == "memory" else "파일", tail))
    return _dep("storage", "storage", False, SIMULATED,
                "통화 기록·고지·티켓 메모리 저장(다시 켜면 사라짐, 파일 저장은 사무실 서버 배치에서만)"
                + tail)


def _dep_ratelimit(rl):
    """요청 제한 — 인스턴스 로컬 카운터라 정확한 클러스터 쿼터가 아님을 드러낸다."""
    if not rl.get("enabled"):
        return _dep("ratelimit", "protection", False, NOT_CONFIGURED,
                    "CALLBOT_RATE_LIMIT_OFF=1 — 요청 제한 비활성")
    return _dep("ratelimit", "protection", False, OK,
                "등급별 제한 활성(인스턴스 로컬, 추적키 %s)" % rl.get("tracked_keys"))


def _dep_audit(au):
    """접근·감사 로그 — 기록 여부와 '휘발성'이라는 한계를 함께 드러낸다."""
    if not au.get("enabled"):
        return _dep("audit", "compliance", False, NOT_CONFIGURED,
                    "CALLBOT_AUDIT=off — 관리 기능 접근 이력 미기록")
    return _dep("audit", "compliance", False, OK,
                "관리 기능 접근 기록 중(stdout+메모리 %d/%d) — 영속 감사 저장소 미배선 [승인 필요]"
                % (au.get("buffered") or 0, au.get("capacity") or 0))


def _dependencies(speech, mon, deep, rl=None, au=None):
    out = []
    rl = rl or {}
    au = au or {}
    for fn in (lambda: _dep_llm(deep), lambda: _dep_order(deep),
               lambda: _dep_speech(speech), _dep_cpaas,
               lambda: _dep_monitoring(mon), _dep_storage,
               lambda: _dep_ratelimit(rl), lambda: _dep_audit(au)):
        try:
            out.append(fn())
        except Exception as e:  # 개별 점검 실패가 헬스 전체를 죽이지 않도록 격리
            out.append(_dep("unknown", "unknown", False, ERROR, "점검 예외: %s" % type(e).__name__))
    return out


def _overall(deps):
    """required 의존성만 가용성 판정에 반영. sim/데모는 의도된 상태이므로 정상."""
    bad_required = [d for d in deps if d["required"] and d["status"] in (NOT_CONFIGURED, MISCONFIGURED, ERROR)]
    if bad_required:
        return "unhealthy" if any(d["status"] == ERROR for d in bad_required) else "degraded"
    if any(d["status"] == ERROR for d in deps):
        return "degraded"
    return "healthy"


def _speech():
    """STT/TTS 프로바이더 상태 요약 — 실호출·키 값 노출 없음 (P0-1 후속).

    - requested: env(CALLBOT_STT_PROVIDER/CALLBOT_TTS_PROVIDER) 기준 요청 값.
      미설정 시 기존 라이브 경로 기본값(stt=gemini, tts=edge).
    - delegated: speech_providers 팩토리로 위임되는지 여부.
    - active/forced_sim: 위임 시 실제 선택 결과. SPEECH_LIVE=0이면 비-sim 요청도
      sim 강제(실호출 원천 차단) → forced_sim=True 로 표시.
    - stt.gowon: 자체 학습 전화 STT(gowon)의 **설정 상태**. 위임 여부와 무관하게
      싣는다 — 운영자는 "지금 고를 수 있는가"를 먼저 알아야 한다(모델 이름만,
      주소·비밀값은 싣지 않는다).
    """
    stt_want = (os.environ.get("CALLBOT_STT_PROVIDER") or "").strip().lower()
    tts_want = (os.environ.get("CALLBOT_TTS_PROVIDER") or "").strip().lower()
    info = {
        "speech_live": (os.environ.get("SPEECH_LIVE") or "0").strip() == "1",
        "stt": {"requested": stt_want or "gemini", "delegated": bool(stt_want and stt_want != "gemini")},
        "tts": {"requested": tts_want or "edge", "delegated": bool(tts_want and tts_want != "edge")},
    }
    try:
        d = os.path.dirname(__file__)
        if d not in sys.path:
            sys.path.insert(0, d)
        import _speech_providers as sp
        # 판정은 `_speech_providers.gowon_health` 한 곳이다 — 헬스가 따로 판정하면
        # 「헬스는 ready 인데 전사만 거부된다」는 엇갈림이 생긴다(15차 음성 게이트와
        # 같은 결함 계열).
        g = sp.gowon_health(info["speech_live"])
        info["stt"]["gowon"] = {"status": g["status"], "ready": g["ok"],
                                "configured": g["configured"],
                                "blocked": g["blocked"], "model": g["model"]}
    except Exception as e:      # 헬스는 절대 실패하지 않도록 best-effort
        info["note"] = "speech_providers unavailable: %s" % type(e).__name__
    if info["stt"]["delegated"] or info["tts"]["delegated"]:
        try:
            d = os.path.dirname(__file__)
            if d not in sys.path:
                sys.path.insert(0, d)
            import _speech_providers as sp
            if info["stt"]["delegated"]:
                p, m = sp._pick(sp._STT, "CALLBOT_STT_PROVIDER")
                info["stt"]["active"] = p.name
                info["stt"]["forced_sim"] = bool(m.get("forced_sim"))
            if info["tts"]["delegated"]:
                p, m = sp._pick(sp._TTS, "CALLBOT_TTS_PROVIDER")
                info["tts"]["active"] = p.name
                info["tts"]["forced_sim"] = bool(m.get("forced_sim"))
        except Exception as e:  # 헬스는 절대 실패하지 않도록 best-effort
            # 예외 "문구"는 싣지 않는다 — /health 는 무인증 공개 응답이라
            # 내부 경로·설정값이 그대로 새면 누구나 읽는다(타입명만).
            info["note"] = "speech_providers unavailable: %s" % type(e).__name__
    return info


def _monitoring():
    """오류 모니터링 상태 — DSN 값은 노출하지 않고 설정 여부만."""
    try:
        d = os.path.dirname(__file__)
        if d not in sys.path:
            sys.path.insert(0, d)
        import _monitoring as monitoring
        return monitoring.status()
    except Exception as e:  # 헬스는 절대 실패하지 않는다
        # 예외 문구에 DSN·내부 경로가 섞일 수 있다 — 타입명만 노출한다.
        return {"enabled": False, "note": "monitoring unavailable: %s" % type(e).__name__}


def _ratelimit_status():
    """요청 제한 상태 — 호출자 IP 는 담지 않는다(개수만)."""
    try:
        d = os.path.dirname(__file__)
        if d not in sys.path:
            sys.path.insert(0, d)
        import _ratelimit
        return _ratelimit.snapshot()
    except Exception as e:  # 헬스는 절대 실패하지 않는다
        return {"enabled": False, "note": "ratelimit unavailable: %s" % type(e).__name__}


def _audit_status():
    """감사 로그 상태 — 개별 이벤트·식별자는 담지 않는다(개수만)."""
    try:
        d = os.path.dirname(__file__)
        if d not in sys.path:
            sys.path.insert(0, d)
        import _audit
        return _audit.snapshot()
    except Exception as e:  # 헬스는 절대 실패하지 않는다
        return {"enabled": False, "note": "audit unavailable: %s" % type(e).__name__}


def _payload(query=""):
    deep = _deep_allowed(query)
    speech = _speech()
    mon = _monitoring()
    rl = _ratelimit_status()
    au = _audit_status()
    deps = _dependencies(speech, mon, deep, rl, au)
    status = _overall(deps)
    return {
        # ok 는 "프로세스 생존" 신호 — LB/업타임 모니터 호환을 위해 항상 True.
        # 의존성 저하는 status/dependencies 로 판단한다.
        "ok": True,
        "service": "callbot-portal",
        "status": status,
        "ts": int(time.time()),
        "build": BUILD,          # 하위호환(기존 소비자)
        "version": _version(),
        "runtime": {
            "python": platform.python_version(),
        },
        "checks": {"mode": "deep" if deep else "shallow", "deep_available": _env_str("HEALTH_DEEP") == "1"},
        "dependencies": deps,
        # 설정 여부만 노출 (값 미노출)
        "config": {
            # C44: 엔진(_engine._call, chat._key, _stt._key)이 읽는 방식 그대로 — GOOGLE_API_KEY 가
            # 공백뿐이면 GEMINI_API_KEY 로 넘어가지 않고 키 없음이 된다. 콘솔 홈 배너가 이 값을 본다.
            "google_key_present": bool((os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()),
            "api_key_gate": _bool_env("CALLBOT_API_KEY"),
            "strict_mode": (os.environ.get("CALLBOT_STRICT") or "").strip() == "1",
            "cpaas_webhook": _bool_env("CPAAS_WEBHOOK_TOKEN"),
            "order_backend": (os.environ.get("ORDER_BACKEND") or "demo").strip(),  # order_backend.get_backend() 기본값(demo)과 일치
        },
        "speech": speech,
        "monitoring": mon,
        "ratelimit": rl,
        "audit": au,
    }


def _request_log_all():
    """shallow 성공까지 전량 기록할지 — 기본 OFF."""
    return _env_str("HEALTH_REQUEST_LOG") == "1"


def _begin(h, method):
    """요청 1건의 구조화 로그를 열고 `h._rq` 로 걸어 둔다(응답 헤더·로그 공통 키)."""
    rq = _log.begin(h.headers, "/api/health", method, h.path)
    try:
        h._rq = rq
    except Exception:          # pragma: no cover - 속성 설정이 막힌 대역
        pass
    return rq


def _close(rq, code, deep=False, **extra):
    """구조화 로그를 닫는다. 로깅 실패가 헬스체크를 죽이지 않는다.

    **shallow 성공은 기본적으로 남기지 않는다** — /health 는 업타임 모니터와
    로드밸런서가 수십 초마다 치는 경로라 요청 1건=1줄이면 실제 트래픽이 그
    한 줄들에 묻힌다(감사 스트림이 deep 점검만 기록하는 것과 같은 판단).
    실패(4xx·5xx)와 deep 점검은 **항상** 남기고, 전량이 필요하면
    `HEALTH_REQUEST_LOG=1` 로 켠다.
    """
    try:
        if rq is None:
            return
        if code < 400 and not deep and not _request_log_all():
            return
        rq.finish(code, mode="deep" if deep else "shallow", **extra)
    except Exception:
        pass


def _audit_deep(h, status):
    """deep 점검 1건을 감사 스트림에 남긴다 — **결과가 확정된 뒤** 실제 상태로.

    shallow 헬스체크(업타임 모니터·LB 의 대량 호출)는 기록하지 않는다 —
    요청 1건=1줄이면 실제 조사 대상이 그 줄들에 묻힌다.
    42차: 그 전에는 응답을 보내기 **전에** `allow/200` 을 적었다. 응답 조립이
    터져 500 이 나가도 감사에는 성공이 남는다(5차 결함의 모양).
    상태→라벨 판정은 `_audit.result_for` 한 곳에만 둔다.
    """
    try:
        import _audit
        _audit.record(h.headers, "ops.health.deep", _audit.result_for(status),
                      status=status, method="GET", path=h.path)
    except Exception:
        pass


class handler(BaseHTTPRequestHandler):
    # 기본 접근로그는 요청라인을 그대로 찍는다. /health 는 무인증 공개 경로라
    # 외부가 임의 쿼리를 붙여 부를 수 있다 — 그 문자열을 로그에 남기지 않는다.
    log_message = _log.suppress_access_log

    def _send(self, code, obj):
        d = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        _log.attach(self, getattr(self, "_rq", None))
        self.send_header("Access-Control-Allow-Origin", "*")
        # X-Request-Id 는 CORS 안전목록에 없다 — 노출하지 않으면 브라우저 기반
        # 모니터가 장애 신고에 붙일 추적 키를 읽지 못한다.
        self.send_header("Access-Control-Expose-Headers", "X-Request-Id")
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        rq = _begin(self, "GET")
        deep = False
        try:
            q = ""
            try:
                q = (self.path or "").split("?", 1)[1]
            except Exception:
                q = ""
            payload = _payload(q)
            deep = payload.get("checks", {}).get("mode") == "deep"
            self._send(200, payload)
            # 감사: deep 점검은 외부 도달성 시도를 유발하는 '관리 기능'이므로
            # 기록한다(결과가 확정된 뒤에 — `_audit_deep` 주석 참조).
            if deep:
                _audit_deep(self, 200)
            # 등급(healthy/degraded/unhealthy)은 PII 가 아니라 운영 신호다.
            _close(rq, 200, deep=deep, health=payload.get("status"))
        except Exception as e:
            # /health 는 status 키가 헬스 등급이므로 표준 봉투의 status(HTTP 코드)와
            # 충돌한다. 등급 의미를 지키되 code 를 붙이고 내부 문구는 노출하지 않는다.
            self._send(500, {"ok": False, "status": "error",
                             "code": "INTERNAL_ERROR",
                             "error": _errors.MESSAGE_BY_CODE["INTERNAL_ERROR"]})
            # deep 점검이 터진 것도 감사에 남긴다 — 성공만 남으면 "그때 무엇을
            # 찔렀는지"를 되짚을 수 없다(거부·오류가 조사 가치가 더 높다).
            if deep:
                _audit_deep(self, 500)
            # 헬스가 터진 것은 반드시 남긴다 — 응답 본문에 못 싣는 원인을
            # 여기서는 예외 '타입명'(error_code)으로 남긴다(문구는 기록하지 않는다).
            try:
                if rq is not None and not rq.done_flag:
                    rq.fail(e, 500, mode="deep" if deep else "shallow")
            except Exception:
                pass

    # HEAD 요청(일부 모니터)도 200으로 응답
    def do_HEAD(self):
        rq = _begin(self, "HEAD")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        _log.attach(self, rq)
        self.end_headers()
        _close(rq, 200)
