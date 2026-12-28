# -*- coding: utf-8 -*-
"""공개 첫 화면(GOWON AICC) 브랜드 회귀 테스트.

배포 주소 "/" 는 저장소 루트 index.html 을, 로컬 서버(local_server.py)는 public/index.html 을 쓴다.
두 파일이 어긋나면 운영과 로컬 화면이 달라지므로 같은 내용인지 확인한다.
"""
import io
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*p):
    return io.open(os.path.join(ROOT, *p), encoding="utf-8").read()


def test_root_and_public_landing_identical():
    a = io.open(os.path.join(ROOT, "index.html"), "rb").read()
    b = io.open(os.path.join(ROOT, "public", "index.html"), "rb").read()
    assert b"\x00" not in a, "루트 index.html 에 NUL 바이트가 섞였다"
    assert a == b, "루트 index.html 과 public/index.html 이 다르다. 한쪽을 고쳤으면 다른 쪽에 복사한다"


def test_landing_uses_gowon_brand():
    s = _read("public", "index.html")
    assert "GOWON<span>AICC</span>" in s
    assert "/brand/gowon-mark.png" in s
    for name in ("콜봇", "상담 어시스트", "지식 검색", "품질 분석", "통합 허브", "챗봇", "보이는 ARS"):
        assert name in s, name
    for host in ("callbot", "assist", "kms", "qa", "aihub", "chat", "dars"):
        assert "https://%s.gowon.co.kr" % host in s, host


def test_contact_first_path_is_hub_form_and_mail_is_secondary():
    s = _read("public", "index.html")
    sec = s[s.index('id="contact"'):]
    sec = sec[:sec.index("</section>")]
    assert '<form class="inq" id="inq"' in sec
    for name in ("name", "shop", "tel", "mail", "plan", "msg", "website", "consent"):
        assert 'name="%s"' % name in sec, name
    assert "https://www.gowon.co.kr/privacy/" in sec
    assert 'href="mailto:info@gowon.co.kr' in sec
    assert "tel:050714190185" in sec


def test_inquiry_script_posts_to_lead_server_and_never_fakes_success():
    s = _read("public", "index.html")
    js = s[s.index("var fm=document.getElementById('inq')"):]
    js = js[:js.index("var rv=")]
    assert "https://www.gowon.co.kr/api/lead" in js
    assert "service:'aicc'" in js and "consent:true" in js
    assert "src:'aicc.gowon.co.kr'" in js
    assert "8000" in js                     # 8초 제한
    assert "j.ok===true" in js              # 서버가 ok:true 를 줄 때만 접수 안내
    assert "info@gowon.co.kr" in js and "0507-1419-0185" in js   # 실패 때 메일·전화 보임
    assert "fgo.disabled=true" in js        # 두 번 누르기 방지


def test_landing_has_no_old_brand_or_orange():
    s = _read("public", "index.html")
    for word in ("CallBot", "멈추지 않는", "혁신", "24/7", "고원 챗봇", "CAAS", "CaaS"):
        assert word not in s, word
    for hexv in ("#be5535", "#c2542f", "#e0693a", "#9f4226", "#fbe9e1"):
        assert hexv not in s.lower(), hexv


def test_landing_copy_has_no_middle_dot():
    s = _read("public", "index.html")
    body = s[s.index("<body"):]
    text = re.sub(r"<script.*?</script>", "", body, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    assert "·" not in text and "ㆍ" not in text


def test_landing_has_no_link_to_admin_only_pages():
    """운영에서 /admin 은 관리자 보호(403)라 손님 화면에서 보내지 않는다."""
    s = _read("public", "index.html")
    assert not re.search(r'href="/(admin|console|dashboard)', s)
    assert s.count('href="https://callbot.gowon.co.kr/console"') == 4
