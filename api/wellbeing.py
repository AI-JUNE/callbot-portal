# -*- coding: utf-8 -*-
"""안부 콜봇 — 이음 2R 연동 엔드포인트 (`/api/wellbeing`).

목적: 담당자 현황판의 「안부 전화」 버튼 하나로 안부 시나리오를 돌리고,
통화가 끝나면 결과를 이음이 지정한 `callback_url` 로 웹훅 POST 한다.

**실전화 없이 동작한다.** 기본 경로는 전화망을 거치지 않는 시뮬레이션이며
(CPaaS 미호출·통신비 0원), 실회선 발신은 `CPAAS_LIVE=1` + 사람 승인이 있어야
한다(3R 과제). 승인 전에는 live 요청이 501 로 거부된다.

설계 원칙
 - **판정은 규칙 기반**: mood_score·risk_level 은 LLM 문장이 아니라 답변 키워드
   규칙(`score_answers`)으로 산출한다. 같은 답변이면 항상 같은 점수가 나오고
   근거(`dimensions`)를 함께 돌려주므로 담당자가 검증할 수 있다.
   키워드는 부분 일치이므로 **부정문**을 반대로 읽지 않게 따로 막는다
   (「잘 자지 못해요」가 '수면 양호'로 읽히던 결함 — `_negated`, 33차).
 - **개인정보 미포함**: `transcript_summary` 는 원문 발화가 아니라 4개 항목의
   판정 라벨로 조립하고, 마지막에 `monitoring.scrub()` 을 한 번 더 통과시킨다.
   성명·연락처는 페이로드 어디에도 담기지 않는다(`senior_id` 는 이음이 준 익명 키).
 - **오류를 삼키지 않는다**: 웹훅 전송 실패는 응답 `delivery.delivered=false` 와
   사유로 그대로 드러낸다(200 으로 위장하지 않는다).
 - **SSRF 방어**: `callback_url` 은 https(개발 시 http 허용) + 사설/루프백/메타데이터
   주소 차단(규칙은 `api/_urlguard.py` — 녹음 다운로드와 공용).
   `WELLBEING_CALLBACK_HOSTS` 로 화이트리스트를 걸 수 있고, 리다이렉트로 검증
   범위를 벗어나면 전송 성공으로 보고하지 않는다(`delivered=false` + 사유).

환경변수
  CALLBACK_SECRET            웹훅 HMAC 서명 키. 미설정 시 서명 생략(로컬)
  WELLBEING_CALLBACK_HOSTS   콜백 허용 호스트(콤마). 미설정 시 공개 https 전부 허용
  WELLBEING_ALLOW_INSECURE   1이면 http·로컬호스트 콜백 허용(로컬 개발 전용)
  WELLBEING_WEBHOOK_RETRIES  웹훅 총 시도 횟수(1~5, 기본 3). 재시도는 5xx·타임아웃만
  CPAAS_LIVE                 1이 아니면 항상 시뮬레이션(기본). 실발신은 [승인 필요]

셀프테스트:  python3 api/wellbeing.py
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

_d = os.path.dirname(__file__)
if _d not in sys.path:
    sys.path.insert(0, _d)

try:
    from _monitoring import scrub as _scrub
except Exception:  # 모니터링 모듈이 없어도 동작해야 한다
    def _scrub(v):
        return v if isinstance(v, str) else str(v)

# SSRF 가드는 보안 통제라 폴백을 두지 않는다 — 모듈을 못 불러오면 검증 없이
# 나가는 것보다 import 시점에 드러나는 편이 안전하다(fail-closed).
import _urlguard  # noqa: E402

SCHEMA = "wellbeing.result.v1"
EVENT = "wellbeing.result"
SIGNATURE_HEADER = "X-Callbot-Signature"
TIMESTAMP_HEADER = "X-Callbot-Timestamp"
WEBHOOK_TIMEOUT = 8.0          # 초 — 전체 처리는 30초 예산 안에 든다
SIGNATURE_TOLERANCE = 300      # 초 — 재전송(replay) 허용 시차
WEBHOOK_ATTEMPTS = 3           # 첫 시도 포함 총 시도 횟수
WEBHOOK_BACKOFF = 0.5          # 초 — 재시도 대기(0.5s -> 1.0s, 지수)
WEBHOOK_BACKOFF_MAX = 4.0
WEBHOOK_BUDGET = 24.0          # 초 — 재시도 전체 예산(서버리스 30초 한도 안)
RETRYABLE_STATUS = (408, 425, 429, 500, 502, 503, 504)

RISK_LOW, RISK_MID, RISK_HIGH, RISK_UNKNOWN = "low", "mid", "high", "unknown"


def live_mode():
    """실회선 발신 여부. 기본 False(시뮬레이션) — 켜는 것은 [승인 필요]."""
    return (os.environ.get("CPAAS_LIVE") or "").strip() == "1"


# --------------------------------------------------------------------------
# 1) 안부 시나리오 — 기분·식사·수면·통증 4문항
# --------------------------------------------------------------------------
QUESTIONS = [
    {"key": "mood",  "text": "요즘 기분은 어떠세요?"},
    {"key": "meal",  "text": "식사는 잘 챙겨 드시고 계세요?"},
    {"key": "sleep", "text": "밤에 잠은 잘 주무세요?"},
    {"key": "pain",  "text": "어디 아프신 데는 없으세요?"},
]
QUESTION_KEYS = [q["key"] for q in QUESTIONS]

# 시연용 응답 프로필(전화망 미경유). 실제 통화 전사가 아니라 고정 대본이다.
PROFILES = {
    "ok":      {"mood": "그냥 좋아요, 오늘 산책도 했어요",
                "meal": "세 끼 잘 챙겨 먹었어요",
                "sleep": "푹 잘 잤어요",
                "pain": "아픈 데 없어요"},
    "watch":   {"mood": "그럭저럭이요, 좀 심심해요",
                "meal": "입맛이 없어서 한 끼만 먹었어요",
                "sleep": "자주 깨요",
                "pain": "무릎이 좀 쑤셔요"},
    "risk":    {"mood": "요즘 너무 외롭고 우울해요",
                "meal": "며칠째 제대로 못 먹었어요",
                "sleep": "밤새 한숨도 못 잤어요",
                "pain": "어지러워서 잘 못 움직이겠어요"},
    "no_answer": {},
}

# 항목별 판정 규칙: (점수, [키워드]) — 위에서부터 먼저 맞는 규칙을 쓴다.
# C38(12-29): 키워드는 **띄어쓰기를 지운 글에도** 맞춘다(`_hit`). 「죽고싶어요」, 「못먹었어요」처럼
# 붙여 쓴 위험한 답이 low 로 나갔다. 새 낱말은 어미와 꼴이 달라 놓치던 것이고, `_CRITICAL` 의
# 같은 신호 줄과 같은 낱말을 둔다(`tests/test_wellbeing_missed_risk.py` 가 둘이 같은지 본다).
_RULES = {
    "mood": [
        (1, ["죽고 싶", "죽고만 싶", "죽었으면", "살기 싫", "살기가 싫", "사는 게 싫",
             "살고 싶지 않", "살고 싶은 마음이 없", "다 끝내"]),
        # 「좋지 않아요」·「안 좋아요」는 '좋아'(긍정 키워드)가 아예 없어서 어느
        # 규칙에도 걸리지 않고 3(보통)으로 읽혔다(33차).
        (2, ["우울", "외롭", "외로", "힘들", "눈물", "좋지 않", "안 좋",
             "answer_no_will"]),
        (3, ["그럭저럭", "심심", "그저 그", "별로"]),
        (5, ["아주 좋", "행복", "기분 좋"]),
        (4, ["좋아", "괜찮", "편안"]),
    ],
    "meal": [
        # 「며칠째」는 **기간 부사**다(38차). 홀로 두면 「며칠째 잘 챙겨 먹고
        # 있어요」가 1점(식사 거의 못 함)으로 읽혔다 — 먹는 말과 붙은 꼴만 본다.
        (1, ["며칠째 못", "며칠째 제대로", "며칠째 아무것도", "며칠째 굶",
             "굶", "못 먹", "안 먹", "먹지 못", "먹지를 못", "먹질 못", "아무것도 못"]),
        (2, ["입맛이 없", "한 끼", "거르"]),
        (5, ["세 끼", "잘 챙겨"]),
        (4, ["잘 먹", "챙겨 먹", "먹었어"]),
    ],
    "sleep": [
        # C38: 「밤새」 홀로는 「밤새 푹 잤어요」도 1점(수면 거의 못 함)으로 읽었다 — 못 잔 꼴만 본다.
        (1, ["한숨도 못", "밤새 못", "밤새 잠을 못", "밤새 잠이 안", "밤새 뒤척", "뜬눈", "며칠째 못 자"]),
        # 「잘 못 잤어요」는 '못 자'(현재형)에 걸리지 않아 3(보통)으로 읽혔다(33차).
        (2, ["못 자", "못 잤", "자질 못", "잠이 안", "새벽에 깨", "자주 깨"]),
        (5, ["푹 잘", "푹 자"]),
        (4, ["잘 자", "잘 잤"]),
    ],
    "pain": [
        (1, ["못 움직", "움직이지 못", "움직이질 못", "움직일 수 없", "움직일 수가 없", "꼼짝 못", "꼼짝을 못",
             "못 일어나", "일어나지 못", "일어나질 못", "일어날 수 없", "일어날 수가 없", "쓰러",
             "못 걷", "못 걸어", "걷지 못", "걷질 못", "걸을 수 없", "걸을 수가 없",
             "숨이 차", "숨쉬기가 힘들", "숨쉬기 힘들", "숨 쉬기가 힘들", "숨이 안 쉬어",
             "숨이 잘 안 쉬어", "숨쉬기가 어려", "숨쉬기 어려", "숨 쉬기가 어려", "숨이 가빠",
             "호흡이 곤란", "호흡이 힘들", "숨을 못 쉬", "숨이 막",
             "피가", "가슴이 답답", "가슴이 아파", "가슴이 너무 아파", "가슴이 많이 아파"]),
        # C38: 넘어진 일은 다친 데가 없어 보여도 담당자가 한 번 본다(low 로 두지 않음).
        (2, ["어지럽", "어지러", "많이 아파", "계속 아파", "열이", "넘어졌", "넘어져", "미끄러졌", "미끄러져"]),
        (3, ["쑤시", "결려", "뻐근", "좀 아파", "허리", "무릎"]),
        (5, ["아픈 데 없", "아무렇지"]),
        (4, ["괜찮", "견딜 만"]),
    ],
}
# 점수와 무관하게 즉시 위험으로 올리는 신호
_CRITICAL = {
    "self_harm": ["죽고 싶", "죽고만 싶", "죽었으면", "살기 싫", "살기가 싫", "사는 게 싫",
                  "살고 싶지 않", "살고 싶은 마음이 없", "다 끝내"],
    # C38 다시 봄(12-29): 「일어나질 못해요」, 「못 걸어요」, 「숨이 잘 안 쉬어져요」가 low 였다.
    "immobile": ["못 움직", "움직이지 못", "움직이질 못", "움직일 수 없", "움직일 수가 없", "꼼짝 못", "꼼짝을 못",
                 "못 일어나", "일어나지 못", "일어나질 못", "일어날 수 없", "일어날 수가 없", "쓰러",
                 "못 걷", "못 걸어", "걷지 못", "걷질 못", "걸을 수 없", "걸을 수가 없",
                 "숨이 차", "숨쉬기가 힘들", "숨쉬기 힘들", "숨 쉬기가 힘들", "숨이 안 쉬어",
                 "숨이 잘 안 쉬어", "숨쉬기가 어려", "숨쉬기 어려", "숨 쉬기가 어려", "숨이 가빠",
                 "호흡이 곤란", "호흡이 힘들", "숨을 못 쉬", "숨이 막"],
    # `_RULES["meal"]` 과 같은 이유로 「며칠째」 단독을 뺀다(38차).
    "starving": ["며칠째 못", "며칠째 제대로", "며칠째 아무것도", "며칠째 굶",
                 "굶", "못 먹", "안 먹", "먹지 못", "먹지를 못", "먹질 못", "아무것도 못"],
    "dizzy": ["어지럽", "어지러"],
}
# 부정을 보지 **않는** 위험신호 — 자해 암시는 「죽고 싶지 않아요」라도 올린다.
# 과소보고는 되돌릴 수 없고, 과대보고는 담당자가 한 번 더 확인하면 끝난다.
# (나머지 신호는 `_DENIAL` 로 '없다고 말한 증상'을 가린다 — 아래 참조)
CRITICAL_NO_DENIAL = ("self_harm",)
_LABEL = {
    "mood": {1: "기분 매우 저조", 2: "기분 저조", 3: "기분 보통", 4: "기분 양호", 5: "기분 좋음"},
    "meal": {1: "식사 거의 못 함", 2: "식사 부족", 3: "식사 보통", 4: "식사 양호", 5: "식사 규칙적"},
    "sleep": {1: "수면 거의 못 함", 2: "수면 부족", 3: "수면 보통", 4: "수면 양호", 5: "수면 충분"},
    "pain": {1: "거동 곤란", 2: "통증 있음", 3: "경미한 통증", 4: "통증 거의 없음", 5: "통증 없음"},
}


# ── 부정문 처리(33차) ─────────────────────────────────────────────────────
# 규칙은 키워드 **부분 일치**다. 한국어의 부정은 동사 **뒤**에 오거나(…지 않다/
# …지 못하다) 앞에 떨어져 온다(안/못). 그래서 긍정 키워드가 부정문 안에서
# 그대로 걸렸다:
#   「잘 자지 못해요」      → sleep 4(수면 양호)   ← '잘 자'
#   「잘 챙겨 먹지 못해요」 → meal 5(식사 규칙적)  ← '잘 챙겨'
#   「하나도 안 좋아요」    → mood 4(기분 양호)    ← '좋아'
#   「안 괜찮아요」         → pain 4(통증 거의 없음) ← '괜찮'
# 낮은 점수 규칙이 먼저 걸리는 표현(「못 자」·「못 먹」)만 회귀에 있었기 때문에
# 침묵했다. 이 경로의 목적은 **위험을 담당자에게 올리는 것**인데, 위 네 문장은
# risk_level 을 낮춰 이음이 follow_up 을 만들지 않게 한다 — 통제가 반대로 돈다.
#
# → 긍정 규칙(4·5점)이 걸렸을 때만 부정을 보고, 부정이면 **2점(부족)** 으로 읽는다.
#   낮은 점수 규칙(1·2·3)은 손대지 않는다 — 그쪽은 이미 위험 쪽으로 읽으므로
#   건드리면 fail-open 이 된다(범위를 좁힌다: 30~32차 게이트와 같은 이유).
POSITIVE_SCORE = 4        # 이 점수 이상이 '긍정' 규칙 — 부정문에서는 적용하지 않는다
NEGATED_SCORE = 2         # 긍정 표현이 부정된 답변의 점수(= 해당 항목 '부족')

# 부정형이지만 **긍정 의미**인 관용구 — 부정 탐지 전에 가린다.
# (「아무렇지 않아요」는 '괜찮다'는 뜻이다. 이걸 가리지 않고 `지 않`만 보면
#  멀쩡한 어르신이 전부 '통증 있음'으로 올라가 알림이 무의미해진다.)
_POS_IDIOM = re.compile("아무렇지\\s*(?:도\\s*)?않|나쁘지\\s*않|별일\\s*없|"
                        "별\\s*일\\s*없|문제\\s*없|걱정\\s*없|이상\\s*없|"
                        # C38 「밤새 안 깨고 잘 잤어요」는 잘 잔 것이다(「안」이 부정으로 읽혀 2점이 됐다).
                        "(?<![가-힣])안\\s*깨고|한\\s*번도\\s*안\\s*깨")
# 부정 표현. `안`·`못` 은 1글자라 어절 경계를 본다(「편**안**해요」 제외).
# `없` 은 넣지 않는다 — 「아픈 데 없어요」는 긍정 답변이다.
_NEG = re.compile("지\\s*(?:를\\s*)?않|지\\s*(?:를\\s*)?못|"
                  "(?<![가-힣])안\\s+[가-힣]|(?<![가-힣])안(?=좋|괜찮|먹|자|되|돼|해)|"
                  "(?<![가-힣])못\\s*[가-힣]|하나도|전혀|도저히")


# ── 오탐 가림(38차) ───────────────────────────────────────────────────────
# 34차가 `_eum_request` 에서 고친 결함이 **이 파일에 그대로 남아 있었다**:
# 키워드가 부분 일치라 다른 낱말 안에서 걸린다.
#   「커**피가** 식었어요」  → pain 1(거동 곤란)·risk high   ← `피가`(출혈)
#   「며칠째 잘 챙겨 먹어요」 → meal 1 + starving·risk high   ← `며칠째`(기간 부사)
# 위험을 올리는 쪽이라 괜찮다고 볼 수 없다 — 안부 전화 한 통이 멀쩡한 어르신을
# `high` 로 올리면 담당자는 이 채널의 `high` 를 믿지 않게 된다(34차와 같은 이유).
# 「한숨」은 넣지 않는다 — 34차가 `_eum_request` 에서 가린 낱말이지만 이 파일의
# `_RULES["sleep"]` 은 「한숨도 못」을 **제대로** 쓰고 있다. 남의 오탐 목록을
# 그대로 베끼면 멀쩡한 규칙이 죽는다(가림은 파일마다 근거가 있어야 한다).
_DECOY = ("커피", "열이틀", "열이레")

# **증상이 없다고 명시한 말**. 33차 부정 처리는 긍정 규칙(4·5점)에만 걸었다 —
# 낮은 점수 규칙을 건드리면 위험을 낮추는 쪽으로 틀릴 수 있어서였다. 그 결과
# 어르신이 **아니라고 말한 것**이 그대로 위험으로 올라갔다:
#   「어지럽지 않아요」   → pain 2 + dizzy·risk high
#   「숨이 차지 않아요」  → pain 1(거동 곤란)·risk high
#   「굶지 않았어요」     → meal 1 + starving·risk high
# 답변 전체에 부정 판정을 거는 것은 지금도 위험하다(「어지러워서 움직이지
# 못해요」가 지워진다). 그래서 **증상 낱말에 부정이 바로 붙은 어구**만, 그
# 어구만큼만 가린다. 가린 뒤에 규칙이 하나도 걸리지 않으면 3(보통)이다.
# 자해 암시(`CRITICAL_NO_DENIAL`)는 이 표에 넣지 않는다.
_DENIAL = re.compile("|".join([
    "못\\s*움직이지\\s*(?:는\\s*)?않", "못\\s*움직이는\\s*건\\s*아니",
    "못\\s*움직일\\s*정도는\\s*아니",
    "쓰러지지\\s*(?:는\\s*)?않", "쓰러진\\s*적\\s*(?:은\\s*)?없",
    "숨이\\s*차지\\s*(?:는\\s*)?않", "숨\\s*(?:은\\s*|이\\s*)?안\\s*차",
    "어지럽지\\s*(?:는\\s*)?않", "어지럽진\\s*않", "어지러운\\s*건\\s*아니",
    "어지럼\\s*(?:증\\s*)?(?:은\\s*|이\\s*)?없", "안\\s*어지러",
    "굶지\\s*(?:는\\s*)?않", "굶은\\s*적\\s*(?:은\\s*)?없",
    "못\\s*먹지\\s*(?:는\\s*)?않", "못\\s*먹은\\s*적\\s*(?:은\\s*)?없",
    "안\\s*먹은\\s*적\\s*(?:은\\s*)?없",
    "피가\\s*나지\\s*(?:는\\s*)?않", "피\\s*(?:는\\s*)?안\\s*나",
    "가슴이\\s*답답하지\\s*(?:는\\s*)?않",
    "열이\\s*나지\\s*(?:는\\s*)?않", "열\\s*(?:은\\s*|이\\s*)?안\\s*나",
    "열은\\s*없", "열\\s*없",
    # C38 끼니가 아닌 것을 안 먹는다는 말(「간식은 안 먹어요 밥은 잘 먹어요」가 high 였다).
    # C38 다시 봄: 「고기는 안 먹어요」, 「커피는 안 먹어요」도 high 였다(음식 이름을 더함).
    "(?:간식|군것질|야식|술|담배|라면|과자|단\\s*것|기름진\\s*것|고기|생선|우유|빵|떡|과일|"
    "커피|음료수?|탄산|회|매운\\s*것|짠\\s*것|찬\\s*것|밀가루)"
    "\\s*(?:은|는|도)?\\s*(?:잘\\s*)?안\\s*먹",
    "넘어지지\\s*(?:는\\s*)?않", "넘어진\\s*적\\s*(?:은\\s*)?없",
    "움직일\\s*수\\s*(?:는\\s*)?있", "일어나지\\s*못하는\\s*건\\s*아니",
    "숨쉬기\\s*(?:가\\s*)?힘들지\\s*(?:는\\s*)?않",
    "가슴이\\s*아프지\\s*(?:는\\s*)?않", "먹지\\s*못하는\\s*건\\s*아니",
    # C38 다시 봄: 「안 먹은 끼니 없어요」가 high, 「전화를 못 걸어요」가 거동 곤란으로 읽히지 않게.
    "(?:안\\s*먹은|거른|굶은)\\s*끼니\\s*(?:는\\s*)?없",
    "못\\s*걷지\\s*(?:는\\s*)?않", "걸을\\s*수\\s*(?:는\\s*)?있", "못\\s*걷는\\s*건\\s*아니",
    "전화\\s*(?:를|도|는)?\\s*(?:잘\\s*)?못\\s*걸",
]))

# C38 다시 봄: 한 끼만 거른 말(「아침은 안 먹고 점심 저녁은 잘 먹어요」)이 「안 먹」으로 식사 거의 못 함,
# high 로 나갔다. 끼니 이름에 은·는·만이 붙어 그 끼니만 말한 꼴은 「한 끼 거름」(2점, 담당자가 한 번 봄)으로
# 읽는다. 「아침 점심은 안 먹었어요」처럼 앞에 다른 끼니가 붙으면 바꾸지 않는다(그대로 high).
_ONE_MEAL = re.compile("(?<!(?:아침|점심|저녁)[\\s,·와과])(?<!(?:아침|점심|저녁)[와과랑]\\s)"
                       "(?:아침|점심|저녁)\\s*(?:은|는|만)\\s*(?:잘\\s*)?안\\s*먹")
_ONE_MEAL_AS = "끼니 거르"


def _one_meal(m):
    n = len(m.group(0))
    return (_ONE_MEAL_AS + " " * n)[:n]


def _blank(m):
    """길이를 보존해 가린다 — 가림이 다른 낱말을 새로 만들지 않게."""
    return " " * len(m.group(0))


def judge_text(text, denial=True):
    """판정용 텍스트 — 오탐 낱말과 '증상 없다'는 어구를 공백으로 가린다.

    **담당자가 읽는 글은 바뀌지 않는다.** `transcript_summary` 는 원문이 아니라
    판정 라벨로 조립하고, 원문 발화는 애초에 페이로드에 실리지 않는다.
    `denial=False` 는 자해 암시 검사용(부정문이라도 올린다).
    """
    s = text or ""
    if denial:
        # 부정 어구를 오탐 가림보다 먼저 본다(C38 다시 봄) — 가림이 「커피」를 먼저 지우면
        # 「커피는 안 먹어요」의 남은 「안 먹」이 식사 거의 못 함으로 읽혔다.
        s = _ONE_MEAL.sub(_one_meal, _DENIAL.sub(_blank, s))
    for w in _DECOY:
        if w in s:
            s = s.replace(w, " " * len(w))
    return s


_WS = re.compile(r"\s+")


def _hit(w, t, tc):
    """키워드가 글에 있는가 — 원래 글 또는 띄어쓰기를 지운 글(`tc`)에서(C38)."""
    return w in t or _WS.sub("", w) in tc


def _as_text(v):
    """답변 값 → 글. 문자열이 아닌 값(숫자 등)에서 예외로 멈추지 않게 한다(C38)."""
    if v is None:
        return ""
    return v if isinstance(v, str) else str(v)


def _negated(text):
    """부정 표현이 있는가 — 긍정 규칙에만 적용한다(답변 단위 판정)."""
    return bool(_NEG.search(_POS_IDIOM.sub(" ", text or "")))


def score_detail(key, text):
    """항목 1개 채점 → (점수, 부정반영여부). 규칙 미적중 시 3(보통). 항상 1~5.

    규칙 대조와 부정 판정 모두 `judge_text()` 로 가린 글을 본다 — 가림이
    `_NEG` 에도 반영되어야 「어지럽지 않고 잘 자요」가 '수면 부족'으로
    뒤집히지 않는다(부정은 가려진 증상 낱말에 붙은 것이었다).
    """
    text = _as_text(text)
    if not text.strip():
        return 3, False
    t = judge_text(text)
    if not t.strip():
        return 3, False                # 가리고 나니 판정할 말이 없다 → 보통
    tc = _WS.sub("", t)
    for score, words in _RULES.get(key, []):
        for w in words:
            if _hit(w, t, tc):
                if score >= POSITIVE_SCORE and _negated(t):
                    return NEGATED_SCORE, True
                return score, False
    return 3, False


def score_one(key, text):
    """항목 1개 채점 — 규칙 미적중 시 3(보통). 항상 1~5."""
    return score_detail(key, text)[0]


def score_answers(answers):
    """4문항 답변 -> {dimensions, mood_score, risk_level, flags}.

    mood_score 는 4개 항목 평균의 반올림(1~5). risk_level 은 평균만으로 정하지
    않는다 — 한 항목이라도 1점이거나 위험 신호가 있으면 high 로 올린다.
    (평균에 묻혀 '거동 곤란'이 low 로 보고되는 일을 막는다)
    """
    answers = answers if isinstance(answers, dict) else {}
    dims, flags = {}, []
    for k in QUESTION_KEYS:
        # `negated` 는 **판정 근거**다 — 긍정 표현이 부정문 안에서 걸려 점수를
        # 내린 경우를 담당자가 되짚을 수 있게 함께 보낸다(부가 키, 무시 가능).
        s, neg = score_detail(k, answers.get(k))
        dims[k] = {"score": s, "label": _LABEL[k][s], "negated": neg}
    # 위험신호는 **네 답변 전체**를 본다 — 어르신은 통증을 기분 답변에 섞어
    # 말한다(문항별로 쪼개면 놓친다). 가림은 답변 단위로 해야 하므로
    # (부정 어구는 그 답변 안에서만 뜻이 있다) 가린 뒤에 잇는다.
    joined = " ".join(judge_text(str(answers.get(k) or "")) for k in QUESTION_KEYS)
    joined_raw = " ".join(judge_text(str(answers.get(k) or ""), denial=False)
                          for k in QUESTION_KEYS)
    # 띄어쓰기를 지운 글은 답변마다 지우고 「|」로 잇는다 — 두 답변의 끝과 머리가 붙어
    # 없던 낱말이 생기지 않게(C38).
    sq = lambda raw: "|".join(_WS.sub("", judge_text(str(answers.get(k) or ""), denial=not raw))
                              for k in QUESTION_KEYS)
    joined_c, joined_raw_c = sq(False), sq(True)
    for flag, words in _CRITICAL.items():
        nod = flag in CRITICAL_NO_DENIAL
        hay, hay_c = (joined_raw, joined_raw_c) if nod else (joined, joined_c)
        if any(_hit(w, hay, hay_c) for w in words):
            flags.append(flag)
    scores = [dims[k]["score"] for k in QUESTION_KEYS]
    avg = sum(scores) / float(len(scores))
    mood_score = int(round(avg))
    mood_score = 1 if mood_score < 1 else (5 if mood_score > 5 else mood_score)
    if flags or min(scores) <= 1 or mood_score <= 2:
        risk = RISK_HIGH
    elif mood_score <= 3 or min(scores) <= 2:
        risk = RISK_MID
    else:
        risk = RISK_LOW
    return {"dimensions": dims, "mood_score": mood_score, "risk_level": risk, "flags": flags}


def summarize(dims, flags, answered=True):
    """통화 요약 — 원문 발화가 아니라 판정 라벨로 조립한다(성명·연락처 미포함)."""
    if not answered:
        return "통화 미응답 — 안부 확인 못 함"
    parts = [dims[k]["label"] for k in QUESTION_KEYS if k in dims]
    text = ", ".join(parts)
    if flags:
        text += " / 주의신호: " + ", ".join(flags)
    return _scrub(text)[:300]


# --------------------------------------------------------------------------
# 2) 웹훅 페이로드 · HMAC 서명
# --------------------------------------------------------------------------
def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def new_ref():
    """통화 참조키 — 개인정보가 섞이지 않는 불투명 식별자."""
    return "wb_" + uuid.uuid4().hex[:12]


def build_payload(senior_id, answered=True, answers=None, raw_ref=None, mode="simulation"):
    """이음 연동 규격 페이로드. 미응답이면 mood_score=null·risk_level=unknown."""
    ref = raw_ref or new_ref()
    if not answered:
        return {
            "schema": SCHEMA, "scenario": "wellbeing", "mode": mode,
            "senior_id": senior_id, "answered": False,
            "mood_score": None, "risk_level": RISK_UNKNOWN,
            "transcript_summary": summarize({}, [], answered=False),
            "raw_ref": ref, "dimensions": {}, "flags": ["no_answer"], "ts": _now_iso(),
        }
    sc = score_answers(answers)
    return {
        "schema": SCHEMA, "scenario": "wellbeing", "mode": mode,
        "senior_id": senior_id, "answered": True,
        "mood_score": sc["mood_score"], "risk_level": sc["risk_level"],
        "transcript_summary": summarize(sc["dimensions"], sc["flags"]),
        "raw_ref": ref, "dimensions": sc["dimensions"], "flags": sc["flags"],
        "ts": _now_iso(),
    }


def _secret():
    return (os.environ.get("CALLBACK_SECRET") or "").strip()


def sign(body, secret, ts=None):
    """HMAC-SHA256 서명. 서명 대상은 `<ts>.<body>` — 본문 재사용(replay)을 막는다.

    반환: (timestamp, "sha256=<hex>"). secret 이 없으면 (ts, "") — 서명 생략.
    """
    ts = str(ts if ts is not None else int(time.time()))
    if not secret:
        return ts, ""
    if isinstance(body, str):
        body = body.encode("utf-8")
    msg = ts.encode("ascii") + b"." + body
    mac = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return ts, "sha256=" + mac


def verify_signature(body, secret, ts, signature, tolerance=SIGNATURE_TOLERANCE, now=None):
    """수신측(이음) 검증용 — 서명 규약을 문서가 아니라 코드로 남긴다."""
    if not secret:
        return False
    try:
        ts_i = int(str(ts).strip())
    except Exception:
        return False
    now = int(now if now is not None else time.time())
    if tolerance is not None and abs(now - ts_i) > int(tolerance):
        return False
    _, expected = sign(body, secret, ts_i)
    return hmac.compare_digest(expected, str(signature or ""))


# --------------------------------------------------------------------------
# 3) 콜백 URL 검증 (SSRF 방어)
# --------------------------------------------------------------------------
_BLOCKED_HOSTS = _urlguard.BLOCKED_HOSTS     # 하위호환 별칭(구현은 _urlguard 하나)


def _allow_insecure():
    return _urlguard.env_flag("WELLBEING_ALLOW_INSECURE")


def _host_allowlist():
    return _urlguard.env_hosts("WELLBEING_CALLBACK_HOSTS")


def check_callback_url(url):
    """(ok, reason). 사설망·루프백·메타데이터 주소로의 웹훅을 막는다.

    판정 규칙은 `api/_urlguard.py` 한 곳에만 있다 — 녹음 다운로드(`voice`)도
    같은 함수를 쓰므로 한쪽만 고쳐지는 일이 생기지 않는다.
    한계(DNS rebinding)와 우회 표기 처리는 그 모듈 주석에 적어 두었고,
    엄격히 잠그려면 `WELLBEING_CALLBACK_HOSTS` 화이트리스트를 쓴다.
    """
    return _urlguard.check(url, label="callback_url",
                           allow_insecure=_allow_insecure(),
                           allowlist=_host_allowlist())


# --------------------------------------------------------------------------
# 4) 웹훅 발송
# --------------------------------------------------------------------------
def _redirect_escape(resp, url):
    """리다이렉트로 검증 범위를 벗어났으면 사유 문구, 아니면 "".

    `urlopen` 은 리다이렉트를 따라가므로 최종 주소를 다시 검증해야 가드가
    무력화되지 않는다(`voice._fetch_recording` 과 같은 규약). 사유에는 호스트
    판정 결과만 담고 URL 은 담지 않는다.
    """
    try:
        final = resp.geturl() or ""
    except Exception:
        return ""                      # 최종 주소를 못 읽으면 판단 재료가 없다
    if not final or final == url:
        return ""
    ok, reason = check_callback_url(final)
    return "" if ok else "리다이렉트 이탈: " + reason


def deliver(url, payload, timeout=WEBHOOK_TIMEOUT, secret=None):
    """결과 웹훅 POST. 실패를 삼키지 않고 사유를 그대로 반환한다."""
    secret = _secret() if secret is None else secret
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ts, sig = sign(body, secret)
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "callbot-wellbeing/1",
        "X-Callbot-Event": EVENT,
        TIMESTAMP_HEADER: ts,
    }
    if sig:
        headers[SIGNATURE_HEADER] = sig
    out = {"delivered": False, "signed": bool(sig), "status": None,
           "error": None, "attempted_at": _now_iso()}
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            out["status"] = int(getattr(resp, "status", 0) or resp.getcode() or 0)
            escaped = _redirect_escape(resp, url)
            if escaped:
                # 검증을 통과한 콜백이 302 로 내부·타 호스트를 가리키면 urllib 이
                # 따라가 버린다(POST 는 GET 으로 바뀌어 본문은 안 가지만, 내부
                # 주소로의 요청은 실제로 나간다). 그 응답을 '보냈다'고 보고하면
                # 거짓이므로 전송 실패로 돌린다 — 다시 보내도 같은 곳으로 간다.
                out["error"] = escaped
            else:
                out["delivered"] = 200 <= out["status"] < 300
                if not out["delivered"]:
                    out["error"] = "콜백이 %d 로 응답했습니다" % out["status"]
    except urllib.error.HTTPError as e:
        out["status"] = int(getattr(e, "code", 0) or 0)
        out["error"] = "콜백이 %s 로 응답했습니다" % (out["status"] or "오류")
    except Exception as e:
        # 예외 문구에 URL·자격정보가 섞일 수 있어 타입명만 남긴다
        out["error"] = "콜백 전송 실패(%s)" % type(e).__name__
    out["duration_ms"] = int((time.time() - t0) * 1000)
    return out


FAILED = []            # 최종 전송 실패 보관(개인정보·URL 경로 없음)
_MAX_FAILED = 50


def _attempts_setting():
    v = (os.environ.get("WELLBEING_WEBHOOK_RETRIES") or "").strip()
    if not v:
        return WEBHOOK_ATTEMPTS
    try:
        n = int(v)
    except ValueError:
        return WEBHOOK_ATTEMPTS
    return 1 if n < 1 else (5 if n > 5 else n)


def is_retryable(out):
    """재시도 대상인가.

    타임아웃·연결오류(status=None)와 5xx·429·408 만 다시 보낸다. 4xx 는 다시
    보내도 같은 답이 오므로(잘못된 URL·인증 실패 등) 즉시 포기한다 — 상대
    서버를 의미 없이 두드리지 않기 위함.
    """
    if not isinstance(out, dict) or out.get("delivered"):
        return False
    if out.get("retryable") is False:
        # 보내지 **않은** 실패(서명할 비밀이 없는 경우 등)는 다시 보내도 같다.
        # 발송 함수가 그렇게 말했으면 그 말을 믿는다(상대 서버를 두드리지 않는다).
        return False
    st = out.get("status")
    if st is None:
        return True
    try:
        st = int(st)
    except (TypeError, ValueError):
        return False
    return st >= 500 or st in RETRYABLE_STATUS


RECORD_KINDS = ("wellbeing.result", "eum.request", "unknown")


def record_kind(payload):
    """실패 보관 기록의 **종류** — 이 보관함을 쓰는 발송 경로가 둘이기 때문이다.

    `deliver_with_retry` 는 안부 결과 웹훅과 이음 3R 현장요청(`_eum_request.run`)
    **양쪽**의 재시도·실패 보관을 맡는다. 그런데 기록은 안부 페이로드의 칸
    (`raw_ref`·`senior_id`)만 적고 있었다 — 이음 요청 페이로드에는 그 칸이
    없으므로 전송이 실패하면 `raw_ref=null, senior_id=null` 짝만 쌓이고
    `?op=failures` 를 보는 담당자는 **무엇이 실패했는지 알 수 없다**(두 경로가
    같은 50건 버퍼를 나눠 쓰므로 서로를 밀어내기까지 한다).
    페이로드 칸으로 종류를 가린다 — 호출부가 늘어도 한 곳만 본다.
    """
    pl = payload if isinstance(payload, dict) else {}
    if "raw_ref" in pl or "senior_id" in pl:
        return RECORD_KINDS[0]
    if "kind_label" in pl or "participant_id" in pl:
        return RECORD_KINDS[1]
    return RECORD_KINDS[2]


def failure_kinds():
    """보관된 실패를 종류별로 센다(실측값 — 꾸민 수치가 아니다)."""
    out = {}
    for rec in FAILED:
        k = rec.get("kind") or RECORD_KINDS[2]
        out[k] = out.get(k, 0) + 1
    return out


# 상한 초과로 버린 실패 기록 수(종류별). 조용한 삭제 금지 — `?op=failures` 로
# 드러난다. 값이 든 리터럴이라 `mem_caps` 대상이 아니고 자라지도 않는다(키 3개).
FAILED_DROPPED = {"wellbeing.result": 0, "eum.request": 0, "unknown": 0}


def failure_dropped():
    """버려진 실패 기록 수(종류별 + 합계). 실측값이다."""
    out = dict(FAILED_DROPPED)
    out["total"] = sum(FAILED_DROPPED.values())
    return out


def _callback_host(url):
    """실패 기록용 — 경로·쿼리(토큰이 실릴 수 있다)를 버리고 호스트만 남긴다."""
    try:
        return (urlparse(str(url or "")).hostname or "").lower()
    except Exception:
        return ""


def _remember_failure(entry):
    """실패를 보관한다. 상한을 넘으면 **가장 많이 차지한 종류**부터 버린다.

    34차가 한계 ④로 적어 둔 자리다. 보관함은 50칸 하나뿐인데 쓰는 경로가
    둘이다(안부 결과 웹훅 · 이음 3R 현장요청). 예전처럼 꼬리를 잘라 내면
    한쪽의 실패 폭주가 **다른 쪽 기록을 전부 밀어낸다** — 이음 콜백이 50번
    연속 실패하는 동안 안부 웹훅 실패는 흔적도 없이 사라지고, 담당자는
    「안부는 잘 나갔구나」로 읽는다. 실패를 드러내려고 만든 장치가 실패를
    가리는 모양이고, 그건 34차가 `kind` 칸으로 고친 결함과 같은 뿌리다.

    그래서 종류별 몫을 지킨다: 버릴 때마다 지금 **가장 많은 종류**의 가장
    오래된 기록을 고른다. 한 종류만 쌓이면 예전과 똑같이 오래된 것부터
    버리고, 섞여 있으면 자연히 반반으로 수렴한다(상수 하나 더 두지 않는다).
    버린 건수는 종류별로 세어 `?op=failures` 에 드러낸다 — 조용히 지우지 않는다.
    """
    FAILED.insert(0, entry)
    while len(FAILED) > _MAX_FAILED:
        counts = failure_kinds()
        # 동률이면 이름 순 — 같은 입력이면 같은 것을 버린다(판정이 흔들리지 않게).
        victim_kind = min(counts, key=lambda k: (-counts[k], k))
        for i in range(len(FAILED) - 1, -1, -1):
            if (FAILED[i].get("kind") or RECORD_KINDS[2]) == victim_kind:
                del FAILED[i]
                break
        else:                                   # pragma: no cover - counts 가 FAILED 에서 나온다
            del FAILED[-1]
        FAILED_DROPPED[victim_kind] = FAILED_DROPPED.get(victim_kind, 0) + 1


def deliver_with_retry(url, payload, timeout=WEBHOOK_TIMEOUT, secret=None,
                       attempts=None, deliver_fn=None, sleep_fn=None, now_fn=None):
    """결과 웹훅 발송 + 지수 백오프 재시도.

    - 재시도 대상은 `is_retryable` 이 참인 경우뿐(타임아웃·5xx·429).
    - 남은 시간이 `WEBHOOK_BUDGET` 을 넘길 것 같으면 재시도를 접고 그대로
      실패를 보고한다. 30초 한도 안에서 반드시 응답을 돌려주기 위함이며,
      중단 사유는 `retries[-1].gave_up` 으로 드러낸다(조용히 삼키지 않는다).
    - 최종 실패는 `FAILED` 에 보관한다(콜백 **호스트만** — 경로·토큰 제외).
    """
    if deliver_fn is None:
        def fn(u, pl):
            return deliver(u, pl, timeout=timeout, secret=secret)
    else:
        fn = deliver_fn
    sleep = sleep_fn or time.sleep
    clock = now_fn or time.time
    n = int(attempts if attempts is not None else _attempts_setting())
    n = 1 if n < 1 else n
    started = clock()
    history = []
    out = {}
    gave_up = None
    for i in range(n):
        out = dict(fn(url, payload) or {})
        history.append({"attempt": i + 1, "status": out.get("status"),
                        "error": out.get("error"),
                        "duration_ms": out.get("duration_ms")})
        if out.get("delivered") or not is_retryable(out):
            break
        if i == n - 1:
            break
        wait = min(WEBHOOK_BACKOFF * (2 ** i), WEBHOOK_BACKOFF_MAX)
        if (clock() - started) + wait + timeout > WEBHOOK_BUDGET:
            gave_up = "시간 예산 초과로 재시도 중단(남은 시도 %d회)" % (n - i - 1)
            history[-1]["gave_up"] = gave_up
            break
        sleep(wait)
    out["attempts"] = len(history)
    out["retries"] = history[1:]
    out["retryable"] = is_retryable(out)
    if gave_up:
        out["gave_up"] = gave_up          # 중단 사유를 조용히 삼키지 않는다
    if not out.get("delivered"):
        _remember_failure({
            "ts": _now_iso(),
            "kind": record_kind(payload),
            # 종류와 무관한 추적 키 — 안부는 `raw_ref`, 이음 요청은 `ref` 를 쓴다.
            # 이음에 보낸 본문에도 같은 값이 실리므로 양쪽 장부를 맞출 수 있다.
            "ref": (payload or {}).get("raw_ref") or (payload or {}).get("ref"),
            "raw_ref": (payload or {}).get("raw_ref"),
            "senior_id": (payload or {}).get("senior_id"),
            "callback_host": _callback_host(url),
            "status": out.get("status"),
            "error": out.get("error"),
            "attempts": out["attempts"],
            "retryable": out["retryable"],
            "gave_up": gave_up,
        })
    return out


# --------------------------------------------------------------------------
# 5) 시뮬레이션 실행 (전화망 미경유)
# --------------------------------------------------------------------------
RECENT = []          # 최근 실행 메타(개인정보 없음) — 콘솔 확인용
_MAX_RECENT = 50

RESULTS = {}         # raw_ref -> 판정 근거(읽기 전용 이력). 개인정보 없음
_RESULT_ORDER = []
_MAX_RESULTS = 200


def _remember(entry):
    RECENT.insert(0, entry)
    del RECENT[_MAX_RECENT:]


def _remember_result(payload, delivery=None, callback_host=""):
    """`raw_ref` 로 판정 근거를 되짚을 수 있게 보관.

    보관 대상은 웹훅으로 이미 나간 페이로드(라벨·점수)뿐이며 원문 발화·성명·
    연락처는 애초에 들어 있지 않다. 인스턴스 메모리라 배포·스케일아웃 시
    사라진다 — 영속 보관은 이음 쪽 저장소 몫이다(우리는 대조용 사본).
    """
    ref = (payload or {}).get("raw_ref")
    if not ref:
        return
    keep = ("delivered", "status", "error", "attempts", "signed", "attempted_at",
            "skipped", "reason")
    RESULTS[ref] = {
        "raw_ref": ref,
        "ts": payload.get("ts"),
        "senior_id": payload.get("senior_id"),
        "questions": QUESTIONS,
        "payload": payload,
        "delivery": {k: v for k, v in (delivery or {}).items() if k in keep},
        "callback_host": callback_host,
    }
    _RESULT_ORDER.append(ref)
    while len(_RESULT_ORDER) > _MAX_RESULTS:
        RESULTS.pop(_RESULT_ORDER.pop(0), None)


def get_result(ref):
    """읽기 전용 이력 조회. 없으면 None."""
    return RESULTS.get(str(ref or "").strip())


def _clean_senior_id(v):
    s = str(v or "").strip()
    if not s:
        raise ValueError("senior_id 가 필요합니다")
    if len(s) > 64:
        raise ValueError("senior_id 는 64자 이하여야 합니다")
    if not all(c.isalnum() or c in "-_:." for c in s):
        raise ValueError("senior_id 는 영숫자와 -_:. 만 허용합니다")
    return s


def run_wellbeing(senior_id, callback_url=None, profile="ok", answers=None,
                  mode="simulation", deliver_fn=None):
    """안부 통화 1건을 시뮬레이션하고 결과 웹훅을 보낸다.

    - `answers` 를 주면 그 답변으로 채점(연동 테스트용), 없으면 `profile` 대본 사용.
    - `callback_url` 이 없으면 페이로드만 만들어 돌려준다(dry-run).
    - 실회선(live)은 이 함수에서 다루지 않는다 — 핸들러가 501 로 막는다.
    """
    sid = _clean_senior_id(senior_id)
    if answers is None:
        if profile not in PROFILES:
            raise ValueError("알 수 없는 profile: %s (%s)" % (profile, "/".join(PROFILES)))
        answers = PROFILES[profile]
    if not isinstance(answers, dict):
        raise ValueError("answers 는 객체여야 합니다")
    answers = {k: str(answers.get(k) or "")[:500] for k in QUESTION_KEYS}
    answered = any(answers.get(k) for k in QUESTION_KEYS)
    ref = new_ref()
    payload = build_payload(sid, answered=answered, answers=answers, raw_ref=ref, mode=mode)
    result = {"ok": True, "mode": mode, "billing": "0원(전화망 미경유)",
              "questions": QUESTIONS, "payload": payload, "delivery": None}
    if callback_url:
        ok, reason = check_callback_url(callback_url)
        if not ok:
            raise ValueError(reason)
        result["delivery"] = deliver_with_retry(callback_url, payload,
                                                deliver_fn=deliver_fn)
        result["ok"] = bool(result["delivery"].get("delivered"))
    else:
        result["delivery"] = {"delivered": False, "skipped": True,
                              "reason": "callback_url 미지정 — 페이로드만 생성(dry-run)"}
    _remember({"ts": payload["ts"], "raw_ref": ref, "senior_id": sid,
               "answered": answered, "risk_level": payload["risk_level"],
               "delivered": bool((result["delivery"] or {}).get("delivered"))})
    _remember_result(payload, result["delivery"],
                     callback_host=_callback_host(callback_url))
    return result


# --------------------------------------------------------------------------
# 6) HTTP 핸들러
# --------------------------------------------------------------------------
import _guard      # noqa: E402
import _errors     # noqa: E402
import _log        # noqa: E402

try:
    import _audit
except Exception:  # pragma: no cover
    _audit = None

MAX_BODY = 64 * 1024


def _audit_ev(headers, path, method, result, status, **extra):
    if _audit is None:
        return None
    try:
        return _audit.record_request(headers, path, method, result, status, **extra)
    except Exception:
        return None


def _audit_result(status):
    """상태코드 → 감사 결과 라벨. 판정은 `_audit.result_for` 한 곳에만 둔다.

    감사 모듈이 없으면 기록 자체가 남지 않으므로(`_audit_ev` 가 None) 라벨은
    쓰이지 않는다 — 그래도 성공으로 단정하지 않는다.
    """
    if _audit is None:
        return "error"
    try:
        return _audit.result_for(status)
    except Exception:                      # pragma: no cover - 판정 장애 격리
        return "error"


def _status_of(env, default=500):
    """오류 봉투에서 실제 응답 상태를 읽는다(감사·집계용)."""
    try:
        return int((env or {}).get("status") or default)
    except Exception:                      # pragma: no cover - 봉투 모양 방어
        return default


def _op_from_path(path):
    """`/api/wellbeing/call` 과 `/api/wellbeing?op=call` 을 모두 받는다.

    Vercel 은 `api/wellbeing.py` 를 `/api/wellbeing` 하나로만 노출하므로
    하위경로는 vercel.json 의 rewrite 로 `?op=` 로 넘어온다. 로컬에서는
    하위경로가 그대로 들어오므로 두 경로 모두 해석한다.
    """
    try:
        u = urlparse(path)
    except Exception:
        return ""
    seg = [x for x in (u.path or "").strip("/").split("/") if x]
    if len(seg) >= 3:
        return seg[2].lower()
    try:
        return (parse_qs(u.query).get("op", [""])[0] or "").strip().lower()
    except Exception:
        return ""


# 로그 보조필드는 **아는 값만** 남긴다. op 는 외부가 보내는 값이라 그대로 담으면
# 임의 문자열(대상자 식별자 포함)이 로그에 섞인다.
_OPS = ("call", "recent", "result", "failures", "info", "request")


def _op_label(op):
    op = (op or "").strip().lower()
    if not op:
        return "info"
    return op if op in _OPS else "other"


def _begin(h, method):
    """요청 1건 = 구조화 로그 1줄.

    `h._rq` 로 걸어 두면 `_guard.deny`·`_errors.send/handle` 이 request_id 를
    승계해 거부(401/403/429)·501·오류까지 한 줄씩 남는다. 경로는
    `_log.safe_path` 가 쿼리를 잘라내므로 `?ref=`·`?op=` 값은 로그에 남지 않는다.
    """
    rq = _log.begin(h.headers, "/api/wellbeing", method, h.path)
    try:
        h._rq = rq
    except Exception:          # pragma: no cover - 속성 설정이 막힌 대역
        pass
    return rq


def _close(rq, code, **extra):
    """구조화 로그를 닫는다. 로깅 실패가 안부 호출을 죽이지 않는다."""
    try:
        if rq is not None:
            rq.finish(code, **extra)
    except Exception:
        pass


class handler(BaseHTTPRequestHandler):
    # 기본 접근로그는 쿼리스트링을 그대로 찍는다(`?ref=`·`?op=` 와 함께 대상자
    # 식별자가 섞일 수 있다). 구조화 로그가 경로만 PII 없이 남긴다.
    log_message = _log.suppress_access_log

    def _send(self, obj, code=200):
        """응답을 보내고 **그 상태코드를 돌려준다** — 감사 기록이 응답과 같은
        말을 하려면 호출부가 '무엇으로 끝났는지'를 알아야 한다(42차)."""
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        rq = getattr(self, "_rq", None)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        _log.attach(self, rq)
        self.send_header("Access-Control-Allow-Origin", _guard.allow_origin_header(self.headers))
        # X-Request-Id 는 CORS 안전목록에 없다 — 이음 무대처럼 허용된 다른
        # 오리진에서 호출하면 노출하지 않으면 읽히지 않는다(오류 응답과 같은 규약).
        self.send_header("Access-Control-Expose-Headers", _errors.EXPOSE_HEADERS)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
        _close(rq, code)
        return code

    def _outcome(self, method, status, **extra):
        """관리 감사 기록 — **결과가 확정된 뒤** 실제 상태로 남긴다.

        5차가 `ops_stats` 에서 고친 결함이 이 라우트에 그대로 남아 있었다:
        가드를 통과한 직후 `allow/200` 을 적었으므로 **실발신 차단(501)**·
        콜백 전송 실패(502)·입력오류(400)·미보관 조회(404)·내부오류(500)가
        감사 스트림에서 전부 성공으로 보였다. 이 장부(`call.wellbeing`)는
        「누가 외부로 안부 결과를 보냈나 · 누가 실발신을 시도했나」의 근거다.
        `op` 를 함께 적는다 — 같은 경로가 안부 실행·최근 이력·**판정 근거 열람**
        을 모두 맡으므로 액션명만으로는 무엇을 했는지 가려낼 수 없다
        (`ops_stats` 가 전환 티켓 목록에 `op` 를 적는 것과 같은 이유).
        """
        _audit_ev(self.headers, self.path, method, _audit_result(status), status, **extra)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", _guard.allow_origin_header(self.headers))
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, X-Webhook-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        rq = _begin(self, "GET")
        ok, code, msg = _guard.check(self.headers, self.path, allow_webhook=True)
        if not ok:
            _audit_ev(self.headers, self.path, "GET", "deny", code)
            return _guard.deny(self, code, msg, rq)
        op = _op_from_path(self.path)
        try:
            q = parse_qs(urlparse(self.path).query)
            op = (op or q.get("op", [""])[0] or "").strip().lower()
            rq.set(op=_op_label(op))
            status = self._get(q, op, rq)
        except Exception as e:
            # 조회 경로도 표준 봉투로 끝낸다 — 예외가 핸들러를 뚫고 나가면
            # 응답도 감사 기록도 남지 않는다(조용한 실패 금지).
            status = _status_of(_errors.handle(self, e, route="/api/wellbeing",
                                               method="GET", rq=rq))
        self._outcome("GET", status, op=_op_label(op))

    def _get(self, q, op, rq):
        """조회 동작 — 응답을 보내고 그 상태코드를 돌려준다(감사 기록용)."""
        if op == "recent":
            return self._send({"ok": True, "recent": RECENT})
        if op == "failures":
            return self._send({
                "ok": True, "failures": FAILED, "kinds": failure_kinds(),
                "dropped": failure_dropped(),
                "note": "전송 최종 실패 보관(최근 %d건, 인스턴스 메모리). 안부 결과 웹훅"
                        "(wellbeing.result)과 이음 3R 현장요청(eum.request)이 같은 보관함을 "
                        "쓰므로 `kind` 로 구분하며, 상한을 넘으면 그때 가장 많은 종류부터 "
                        "버립니다(한쪽이 다른 쪽을 밀어내지 않도록). 버린 건수는 `dropped` "
                        "입니다. 호스트만 남기며 경로·토큰은 기록하지 않습니다." % _MAX_FAILED})
        if op == "result":
            ref = (q.get("ref", [""])[0] or "").strip()
            # 오류 봉투는 손으로 조립하지 않고 _errors.send 를 거친다 — 그래야
            # request_id·details[].field 가 다른 라우트와 같은 모양으로 나간다
            # (code 값은 기존 소비자를 위해 그대로 유지한다).
            if not ref:
                return _status_of(_errors.send(
                    self, status=400, code="VALIDATION_ERROR", rq=rq,
                    message="ref 파라미터가 필요합니다(raw_ref)",
                    details=[{"field": "ref", "reason": "필수 항목입니다"}]), 400)
            rec = get_result(ref)
            if rec is None:
                return _status_of(_errors.send(
                    self, status=404, code="NOT_FOUND", rq=rq,
                    message="해당 raw_ref 의 결과가 없습니다(최근 %d건만 보관)" % _MAX_RESULTS,
                    details=[{"field": "ref", "reason": "보관된 결과가 없습니다"}]), 404)
            return self._send({"ok": True, "result": rec})
        return self._send({
            "ok": True, "endpoint": "wellbeing", "scenario": "안부",
            "live": live_mode(),
            "mode": "live" if live_mode() else "simulation",
            "note": "실전화 미경유 시뮬레이션. 실회선 발신은 [승인 필요]",
            "questions": QUESTIONS,
            "profiles": sorted(PROFILES),
            "ops": {"call": "POST /api/wellbeing/call — 안부 1건 실행",
                    "recent": "GET ?op=recent — 최근 실행 메타",
                    "result": "GET ?op=result&ref=<raw_ref> — 판정 근거 이력",
                    "failures": "GET ?op=failures — 전송 최종 실패 보관(kind 로 구분)"},
            "webhook_retry": {"attempts": _attempts_setting(),
                              "retry_on": "타임아웃·5xx·429", "backoff": "지수(0.5s→4s)"},
            "signature": {"header": SIGNATURE_HEADER, "timestamp_header": TIMESTAMP_HEADER,
                          "algorithm": "HMAC-SHA256(`<ts>.<body>`)",
                          "enabled": bool(_secret())},
            "result_schema": SCHEMA,
            "sample": build_payload("SR-0001", answered=True, answers=PROFILES["watch"],
                                    raw_ref="wb_sample"),
        })

    def do_POST(self):
        rq = _begin(self, "POST")
        ok, code, msg = _guard.check(self.headers, self.path, allow_webhook=True)
        if not ok:
            _audit_ev(self.headers, self.path, "POST", "deny", code)
            return _guard.deny(self, code, msg, rq)
        op = _op_from_path(self.path)
        try:
            body = _errors.read_json(self, max_bytes=MAX_BODY, required=True)
            op = op or str(body.get("op") or "call").lower()
            rq.set(op=_op_label(op))
            if op == "request":
                status = self._eum_request(body, rq)
            elif op in ("call", ""):
                status = self._call(body, rq)
            else:
                raise _errors.ValidationError.field("op", "지원하지 않는 동작입니다(call)")
        except Exception as e:
            status = _status_of(_errors.handle(self, e, route="/api/wellbeing",
                                               method="POST", rq=rq))
        # 감사는 결과가 확정된 뒤에 — 501(실발신 차단)·502(전송 실패)·400 을
        # 성공으로 적지 않는다. `live` 는 그 순간의 게이트 상태다.
        self._outcome("POST", status, op=_op_label(op), live=live_mode())

    def _call(self, body, rq):
        """안부 1건 실행 — 응답을 보내고 그 상태코드를 돌려준다(감사 기록용)."""
        if live_mode() or str(body.get("mode") or "").lower() == "live":
            # 실발신은 코드가 아니라 사람 승인으로만 열린다.
            return _status_of(_errors.send(
                self, status=501, code="NOT_IMPLEMENTED", rq=rq,
                message="실회선 발신은 승인 후 활성화됩니다([승인 필요]). "
                        "현재는 전화망 미경유 시뮬레이션만 제공합니다."), 501)
        senior_id = _errors.as_str(body, "senior_id", required=True, max_len=64,
                                   allow_empty=False)
        callback_url = _errors.as_str(body, "callback_url", default="", max_len=2048)
        profile = _errors.as_choice(body, "profile", sorted(PROFILES), default="ok")
        answers = body.get("answers")
        if answers is not None and not isinstance(answers, dict):
            raise _errors.ValidationError.field("answers", "객체여야 합니다")
        try:
            out = run_wellbeing(senior_id, callback_url or None, profile=profile,
                                answers=answers)
        except ValueError as e:
            raise _errors.ValidationError.field("request", str(e))
        # 판정 결과·전송 성공 여부만 남긴다 — 대상자 ID·콜백 URL 은 담지 않는다.
        rq.set(risk=(out.get("payload") or {}).get("risk_level"),
               delivered=bool((out.get("delivery") or {}).get("delivered")))
        # 웹훅 전송 실패는 502 로 드러낸다 — 성공으로 위장하지 않는다.
        d = out.get("delivery") or {}
        if callback_url and not d.get("delivered"):
            return self._send({**out, "ok": False,
                               "error": d.get("error") or "콜백 전송 실패",
                               "code": "CALLBACK_DELIVERY_FAILED"}, code=502)
        return self._send(out)

    def _eum_request(self, body, rq):
        """이음 3R 현장 음성 요청 — `POST /api/wellbeing/request`.

        함수 한도(Vercel Hobby 12개) 때문에 새 파일을 만들지 않고 이 라우트의 하위 동작으로 둔다.
        전화를 걸지 않으므로 실발신 차단(501)과 무관하다. 규칙은 `_eum_request.py` 한 곳이다.
        본문: {participant_id, transcript, ref?, send?} — transcript 는 STT 결과 글(원문은 로그에 남기지 않는다).
        """
        import _eum_request as er
        pid = _errors.as_str(body, "participant_id", required=True, max_len=64, allow_empty=False)
        transcript = _errors.as_str(body, "transcript", required=True, max_len=4000, allow_empty=False)
        ref = _errors.as_str(body, "ref", default="", max_len=64)
        send = body.get("send") is True
        try:
            out = er.run(pid, transcript, ref=ref or None, send=send, retry_fn=deliver_with_retry)
        except ValueError as e:
            raise _errors.ValidationError.field("request", str(e))
        rq.set(kind=(out.get("payload") or {}).get("kind_label"), mode=out.get("mode"),
               delivered=bool((out.get("delivery") or {}).get("delivered")))
        if out.get("mode") == "sent" and not out.get("ok"):
            d = out.get("delivery") or {}
            return self._send({**out, "ok": False, "error": d.get("error") or "이음 전송 실패",
                               "code": "EUM_DELIVERY_FAILED"}, code=502)
        return self._send(out)


# --------------------------------------------------------------------------
# 셀프테스트 (네트워크 미사용)
# --------------------------------------------------------------------------
if __name__ == "__main__":     # pragma: no cover
    a = score_answers(PROFILES["ok"])
    assert a["risk_level"] == RISK_LOW, a
    assert a["mood_score"] >= 4, a
    b = score_answers(PROFILES["risk"])
    assert b["risk_level"] == RISK_HIGH, b
    assert "starving" in b["flags"], b
    c = score_answers(PROFILES["watch"])
    assert c["risk_level"] in (RISK_MID, RISK_HIGH), c

    p = build_payload("SR-1", answered=False, raw_ref="wb_x")
    assert p["mood_score"] is None and p["risk_level"] == RISK_UNKNOWN

    ts, sg = sign(b'{"a":1}', "secret", 1000)
    assert verify_signature(b'{"a":1}', "secret", ts, sg, now=1000)
    assert not verify_signature(b'{"a":2}', "secret", ts, sg, now=1000)
    assert not verify_signature(b'{"a":1}', "secret", ts, sg, now=99999)
    assert sign(b"x", "")[1] == ""

    assert not check_callback_url("http://127.0.0.1/cb")[0]
    assert not check_callback_url("https://192.168.0.5/cb")[0]
    assert not check_callback_url("ftp://x/cb")[0]
    assert check_callback_url("https://eum.example.org/hook")[0]

    calls = []
    r = run_wellbeing("SR-9", "https://eum.example.org/hook", profile="risk",
                      deliver_fn=lambda u, pl: (calls.append((u, pl)),
                                                {"delivered": True, "status": 200})[1])
    assert r["ok"] and calls and calls[0][1]["risk_level"] == RISK_HIGH
    assert "010" not in json.dumps(r, ensure_ascii=False)
    assert get_result(r["payload"]["raw_ref"])["payload"]["risk_level"] == RISK_HIGH

    assert is_retryable({"status": 503}) and is_retryable({"status": None})
    assert not is_retryable({"status": 400}) and not is_retryable({"delivered": True})
    tries = []
    d = deliver_with_retry("https://eum.example.org/hook", {"raw_ref": "wb_r"},
                           attempts=3, sleep_fn=lambda s: None,
                           deliver_fn=lambda u, pl: (tries.append(1),
                                                     {"delivered": False, "status": 503})[1])
    assert len(tries) == 3 and d["attempts"] == 3 and len(d["retries"]) == 2, d
    assert FAILED and FAILED[0]["callback_host"] == "eum.example.org"
    tries2 = []
    deliver_with_retry("https://eum.example.org/h?token=abc", {"raw_ref": "wb_p"},
                       attempts=3, sleep_fn=lambda s: None,
                       deliver_fn=lambda u, pl: (tries2.append(1),
                                                 {"delivered": False, "status": 400})[1])
    assert len(tries2) == 1, "4xx 는 재시도하지 않는다"
    assert "token=abc" not in json.dumps(FAILED, ensure_ascii=False)

    # 종류별 몫 — 한 경로의 실패 폭주가 다른 경로의 기록을 밀어내지 않는다
    del FAILED[:]
    _remember_failure({"kind": "wellbeing.result", "ref": "wb_keep"})
    for i in range(_MAX_FAILED * 2):
        _remember_failure({"kind": "eum.request", "ref": "er_%d" % i})
    assert len(FAILED) == _MAX_FAILED
    assert any(f["ref"] == "wb_keep" for f in FAILED), "안부 실패가 밀려났다"
    assert failure_dropped()["total"] == _MAX_FAILED + 1, failure_dropped()
    assert failure_dropped()["wellbeing.result"] == 0, failure_dropped()
    print("SELF-TEST OK:", json.dumps(r["payload"], ensure_ascii=False)[:160])
