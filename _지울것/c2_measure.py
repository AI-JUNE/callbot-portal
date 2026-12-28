# -*- coding: utf-8 -*-
import os, sys
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
import _engine as E
import _escalation as S

# (말, 정답) — 동의 정답은 True/False
AFFIRM_DEV = [
 ("네 그렇게 해 주세요", True), ("그렇게 진행해 주시면 감사하죠", True), ("음 네 그게 좋겠네요", True),
 ("예 맞아요 그 금액이면 됩니다", True), ("그 금액으로 환불 받을게요", True), ("네에 부탁드려요", True),
 ("응 그래 해줘", True), ("괜찮아요 그렇게 하세요", True), ("좋습니다 처리해 주세요", True),
 ("그걸로 할게요", True), ("네 동의합니다", True), ("그래도 되겠죠 진행하세요", True),
 ("오케이 그렇게 해요", True), ("네 알겠습니다 접수해 주세요", True), ("예 그렇게 부탁합니다", True),
 ("음 그러면 그렇게 하는 걸로 할게요", True), ("네 맞습니다 환불해 주세요", True), ("됐어요 그냥 환불해 주세요", False),
 ("아니요 안 할래요", False), ("환불은 괜찮고 교환할게요", False), ("글쎄요 좀 생각해 볼게요", False),
 ("그건 싫어요", False), ("잠깐만요 남편한테 물어볼게요", False), ("금액이 얼마라고요", False),
 ("네? 다시 한번 말씀해 주세요", False), ("아직 결정 못 했어요", False), ("나중에 다시 전화할게요", False),
 ("동의하지 않습니다", False), ("그 금액은 너무 적은데요", False), ("예전에 받은 거랑 다르네요", False),
 ("네이버에서 샀어요", False), ("응답이 없어서요", False), ("좋아하지 않아요 그런 건", False),
 ("안 돼요 그 금액은", False), ("됐고 상담원 바꿔요", False), ("환불 취소해 주세요", False),
 ("거절할게요", False), ("그렇게는 못 하겠어요", False), ("네 그런데 금액이 틀린 것 같은데요", False),
 ("네 근데 잠시만요", False), ("맞긴 한데 좀 더 알아볼게요", False), ("싫진 않은데 모르겠어요", False),
 ("그래요 진행하세요", True), ("네네 그렇게 해주세요", True), ("예 좋아요", True),
 ("네 부탁드립니다", True), ("넵 그렇게 해 주세요", True), ("응 맞아", True),
 ("해도 됩니다", True), ("그렇게 해 주셔도 돼요", True),
]
# (말, 기대 reason 또는 None)
ESC_DEV = [
 ("상담원 연결해 주세요", "request"), ("사람이랑 얘기하고 싶어요", "request"), ("담당자 바꿔 주세요", "request"),
 ("진짜 사람 없어요", "request"), ("로봇 말고 직원 불러 주세요", "request"), ("매니저 나오라고 해요", "request"),
 ("상 담 사 연결", "request"), ("책임자 좀 바꿔 주세요", "request"), ("사람 연결해 줘요", "request"),
 ("사람한테 말하고 싶은데요", "request"), ("기계 말고 사람이요", "request"), ("상담 직원분 계세요", "request"),
 ("고객센터 직원이랑 통화할게요", "request"), ("법적으로 대응하겠습니다", "sensitive"), ("소송 걸 거예요", "sensitive"),
 ("금감원에 민원 넣을 겁니다", "sensitive"), ("언론에 제보하겠어요", "sensitive"), ("고소하겠습니다", "sensitive"),
 ("소비자원에 신고할 거예요", "sensitive"), ("이 과자 고소해서 좋아요", None), ("방법이 있을까요", None),
 ("주문 확인해 주세요", None), ("배송이 언제 와요", None), ("환불 얼마나 돼요", None),
 ("택배가 누락됐어요", None), ("아이 직원 할인은 안 되나요", "request"), ("전화 상담은 처음이에요", None),
 ("사람이 많아서 늦었나요", None), ("두 번 시켰는데 하나만 왔어요", None), ("제가 직접 받았어요", None),
 ("상담 내용 문자로 보내 주세요", None), ("변호사를 알아보고 있어요", "sensitive"), ("경찰에 신고할게요", "sensitive"),
 ("소보원에 접수할 겁니다", "sensitive"), ("공정위에 제소하겠어요", "sensitive"), ("사람 살려", None),
 ("고소득자라서요", None), ("법적 조치 하겠어요", "sensitive"), ("사람이라고는 한 명도 없네요", None),
 ("상담원님 안녕하세요", "request"), ("여보세요 거기 상담센터죠", None), ("직원 실수 아닌가요", "request"),
]

def run():
    bad = []
    for t, exp in AFFIRM_DEV:
        got = E._affirm_hit(t)
        if got != exp: bad.append(("affirm", t, exp, got))
    pol = S.EscalationPolicy()
    for t, exp in ESC_DEV:
        r = pol.evaluate(text=t, confidence=1.0, fallback_streak=0)
        got = r["reason"] if r else None
        if got != exp: bad.append(("esc", t, exp, got))
    n = len(AFFIRM_DEV) + len(ESC_DEV)
    print("총", n, "틀림", len(bad))
    for b in bad: print(b)

run()
