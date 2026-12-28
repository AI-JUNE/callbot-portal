# -*- coding: utf-8 -*-
"""C19 콘솔 지식 관리의 엑셀/CSV 올리기가 줄을 말없이 버리지 않고 결과를 사실대로 알리기.

실행: python -m pytest tests/test_console_kb_upload.py -q
admin.html 의 kbImport, _kbParse, _kbRows, ensureXLSX 를 노드로 가짜 파일 읽기와 가짜 XLSX 로
돌린다(tests/console_kb_upload_harness.js). 실제 라이브러리 내려받기와 서버 호출은 없다.

고치기 전에는 질문에 「질문」, 「제목」이 든 줄(「제목 바꾸는 방법」)을 머리줄로 보고 모두 버렸고,
0건이어도 「0건 지식 업로드 완료」, 같은 파일을 다시 올리면 두 번 쌓였으며, 답이 빈 줄은
「(내용 미입력)」으로 들어갔고, 읽기 오류는 「파일 파싱 실패: <영문>」, 라이브러리 내려받기가
한 번 실패하면 새로고침 전까지 다시 올릴 수 없었다.
"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")
FMT = "A열에 질문, B열에 답변을 적은 엑셀(.xlsx, .xls) 또는 CSV 파일인지 확인해 주세요."
KEEP = "이 화면 목록에만 추가되며 새로고침하면 사라집니다."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 지식 올리기 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_kb_upload_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_rows_with_header_words_are_kept_and_file_order_is_kept(runs):
    n = runs["normal"]
    qs = [k[0] for k in n["kb"]]
    assert qs[:5] == ["환불 기간", "제목 바꾸는 방법", "질문이 있으면 어디로", "123", "여러 칸 공백"]
    assert qs[5] == "배송 안내" and len(qs) == 6               # 원래 있던 것 그대로 뒤에
    assert n["kb"][4] == ["여러 칸 공백", "답"]


def test_skipped_rows_are_counted_and_storage_is_stated(runs):
    t = runs["normal"]["toast"]
    assert t == "5건을 지식 목록에 추가했습니다(질문이나 답변이 빈 줄 2건, 이미 있는 질문 2건 건너뜀). " + KEEP
    assert "(내용 미입력)" not in json.dumps(runs["normal"]["kb"], ensure_ascii=False)
    assert runs["normal"]["filtered"] == 1 and runs["normal"]["inputCleared"] == ""


def test_same_file_twice_does_not_duplicate(runs):
    a = runs["again"]
    assert a["kbLen"] == 6
    assert a["toast"].startswith("새로 추가한 지식이 없습니다(")
    assert a["toast"].endswith("이미 목록에 있는 질문은 다시 넣지 않습니다.")
    assert FMT not in a["toast"]


def test_object_builtin_names_are_not_duplicates(runs):
    # C22 다시 봄: 「constructor」 같은 질문을 이미 있는 질문으로 잘못 보아 빠뜨리지 않는다
    p = runs["protoq"]
    qs = [k[0] for k in p["kb"]]
    for q in ("constructor", "toString", "__proto__", "hasOwnProperty"):
        assert q in qs
    assert p["toast"].startswith("4건을 지식 목록에 추가했습니다")


def test_header_is_only_the_first_row(runs):
    kb = runs["noheader"]["kb"]
    assert ["교환 방법", "마이페이지에서 신청합니다."] in kb
    assert ["질문", "이 줄은 둘째 줄이라 머리줄이 아님"] in kb


@pytest.mark.parametrize("case", ["headeronly", "empty", "NOSHEET"])
def test_zero_rows_says_what_to_check(runs, case):
    r = runs[case]
    assert r["toast"] == "추가한 지식이 없습니다. " + FMT
    assert len(r["kb"]) == 1 and r["filtered"] == 0


def test_all_bad_rows(runs):
    assert runs["allbad"]["toast"].startswith("새로 추가한 지식이 없습니다(질문이나 답변이 빈 줄 1건, 이미 있는 질문 1건 건너뜀)")
    assert len(runs["allbad"]["kb"]) == 1


@pytest.mark.parametrize("case", ["BROKEN", "readfail"])
def test_unreadable_file_is_korean(runs, case):
    t = runs[case]["toast"]
    assert t == "파일을 읽지 못했습니다. " + FMT
    assert "Unsupported" not in t and "파싱" not in t


def test_no_file_selected_does_nothing(runs):
    assert runs["nofile"]["toasts"] == 0


def test_list_escapes_uploaded_text(runs):
    h = runs["draw"]["evil"]
    assert "<img" not in h
    assert "&lt;img src=x onerror=alert(1)&gt;" in h
    assert "가격 &lt;10만원 &amp; &quot;할인&quot;" in h
    assert "<b>123</b>" in h                                 # 숫자 칸도 깨지지 않는다
    assert "검색 결과 없음. 검색어를 줄이거나 지워 보세요." in runs["draw"]["none"]
    assert "등록된 지식이 없습니다." in runs["draw"]["empty"]


def test_library_load_failure_can_be_retried(runs):
    r = runs["libretry"]
    assert r["failToast"] == "파일을 읽는 프로그램을 불러오지 못했습니다. 인터넷 연결을 확인한 뒤 다시 올려 주세요."
    assert r["tries"] == 2 and r["removed"] is True           # 실패한 약속을 붙들고 있지 않다
    assert r["kbLen"] == 6 and r["last"].startswith("5건을 지식 목록에 추가했습니다")


# ---- C22: CSV 한글 글자 풀기(CP949, BOM 없는 UTF-8, BOM 있는 UTF-8, UTF-16) ----

@pytest.mark.parametrize("case", ["cp949", "utf8", "utf8bom", "utf16", "texttype"])
def test_text_files_decode_korean(runs, case):
    t = runs["text"]
    r = t[case]
    assert r["reads"] == ["string"]                       # 바이트를 직접 풀어 글로 넘긴다
    first = ["환불 기간", "받은 날부터 7일 안에 신청할 수 있습니다."]
    if case in ("cp949", "texttype"):
        # 시험을 돌리는 Node 의 euc-kr 풀이기는 확장 한글(똠, 뷁, 쀏 같은 CP949 확장 글자)을 풀지 못한다.
        # 브라우저의 euc-kr 은 표준(WHATWG)상 CP949 확장까지 풀지만 여기서는 확인할 수 없어 기본 한글 줄만 본다.
        lines = r["decoded"].split("\r\n")
        assert lines[:2] == t["expect"].split("\r\n")[:2], case
        assert r["kb"][0] == first
    else:
        assert r["decoded"] == t["expect"], case          # 확장 한글(똠, 뷁, 쀏)까지 같음
        assert r["kb"] == [first, ["똠방각하 뷁", "확장 한글 쀏"]]
        assert r["toast"].startswith("2건을 지식 목록에 추가했습니다")


def test_excel_files_still_read_as_binary(runs):
    x = runs["text"]["xlsx"]
    assert x["reads"] == ["binary"] and x["kbLen"] == 6
