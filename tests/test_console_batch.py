# -*- coding: utf-8 -*-
"""C15 콘솔 일괄 시험(배치)의 통과 수와 답을 못 받은 건 바로 세기, 파일 이름 한국 날짜.

실행: python -m pytest tests/test_console_batch.py -q
admin.html 의 runBatch, batchCsv, _bvBatchLine, _kstDate 를 노드로 가짜 응답과 함께 돌린다
(tests/console_batch_harness.js). 모델은 부르지 않는다.
"""
import csv
import io
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN = os.path.join(ROOT, "public", "admin.html")


def _read():
    with open(ADMIN, encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음 — 배치 시험을 돌릴 수 없다")
    out = subprocess.run([node, os.path.join(ROOT, "tests", "console_batch_harness.js"), ADMIN],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))


def test_failed_reply_containing_pass_word_is_not_counted(runs):
    m = runs["mixed"]
    assert m["rows"][0] == {"ok": False, "unk": False, "err": ""}
    assert m["toast"].startswith("배치 테스트 0/5 통과")


def test_no_reply_cases_are_unconfirmed_not_failed(runs):
    m = runs["mixed"]
    assert [r["unk"] for r in m["rows"]] == [False, True, True, True, True]
    assert [r["err"] for r in m["rows"][1:]] == [
        "요청이 많아 잠시 막혔습니다.", "일시적인 오류입니다.", "서버에 연결하지 못했습니다.", "봇 답이 비어 있습니다."]
    assert m["toast"] == "배치 테스트 0/5 통과, 실패 1건, 확인 못 함 4건(답을 받지 못함, 다시 실행해 주세요)"
    assert m["body"].count("확인 못 함") == 4 and m["body"].count(">실패<") == 1
    assert "답을 받지 못한 4건은 판정하지 않았습니다" in m["body"]
    assert m["panel"] and m["panel"][0].startswith(m["toast"])
    for bad in ("Unexpected token", "Failed to fetch"):
        assert bad not in m["body"] and bad not in m["toast"]


def test_json_not_ok_200_is_unconfirmed_in_korean(runs):
    assert runs["not_json_200"] == ["응답 형식이 올바르지 않습니다."] * 5


def test_all_unreachable_says_nothing_received(runs):
    assert runs["none"]["toast"] == "배치 테스트, 답을 하나도 받지 못했습니다(5건 확인 못 함). 잠시 뒤 다시 실행해 주세요."
    assert runs["none"]["btn"] is False


def test_model_not_configured_says_so_not_retry(runs):
    """C43: 503 MODEL_NOT_CONFIGURED 만으로 못 받았으면 「잠시 뒤 다시」 대신 설정을 요청하라고 적는다."""
    o = runs["not_configured"]
    assert o["toast"] == ("배치 테스트, 대화 모델이 설정되지 않아 5건을 판정하지 못했습니다. "
                          "운영 관리자에게 대화 모델 설정을 요청해 주세요.")
    assert "다시 실행해 주세요" not in o["toast"] and "다시 실행해 주세요" not in o["body"]
    assert "답을 받지 못한 5건은 판정하지 않았습니다. 대화 모델이 설정되지 않았습니다." in o["body"]
    assert runs["not_configured_part"]["toast"] == (
        "배치 테스트, 대화 모델이 설정되지 않아 4건을 판정하지 못했습니다(1/5 통과). "
        "운영 관리자에게 대화 모델 설정을 요청해 주세요.")


def test_model_not_configured_mixed_with_network_still_says_retry(runs):
    o = runs["not_configured_mixed"]
    assert o["toast"] == "배치 테스트, 답을 하나도 받지 못했습니다(5건 확인 못 함). 잠시 뒤 다시 실행해 주세요."
    assert "잠시 뒤 배치를 다시 실행해 주세요" in o["body"]


def test_button_comes_back(runs):
    assert runs["mixed"]["btn"] == {"d": False, "t": "배치 실행"}


def test_csv_matches_table(runs):
    m = runs["mixed"]
    rows = list(csv.reader(io.StringIO(m["csv"].lstrip("﻿"))))
    assert rows[0][8] == "결과"
    assert [r[8] for r in rows[1:]] == ["실패", "확인 못 함", "확인 못 함", "확인 못 함", "확인 못 함"]
    assert [r[7] for r in rows[1:]] == [""] + [r["err"] for r in m["rows"][1:]]
    assert m["csvName"].startswith("batch_refund_") and m["csvName"].endswith(".csv")


def test_all_pass_and_edited_keyword_kept(runs):
    a = runs["allok"]
    assert a["toast"] == "배치 테스트 5/5 통과"
    assert "판정하지 않았습니다" not in a["body"]
    assert json.loads(a["store"]) == {"refund": {"배송 언제 와요": {"kw": "택배", "hard": 1}}}
    assert a["auto"]["kw"] == "택배" and a["auto"]["mode"] == "엄격" and a["auto"]["ok"] is True
    assert 'value="택배"' in a["body"] and "checked" in a["body"]


def test_second_run_while_running_does_not_start(runs):
    """다시 봄(12-29): 「검증+배치」는 단추를 거치지 않아 실행 중에 또 돌면 요청이 두 배, 표가 섞였다."""
    o = runs["overlap"]
    assert o["busyToast"] == "배치 테스트가 실행 중입니다. 끝난 뒤 다시 눌러 주세요."
    assert o["callsAfter"] == 5
    assert o["callsAgain"] == 10 and o["last"] == "배치 테스트 5/5 통과" and o["rows"] == 5


def test_stopped_midway_says_so_and_recovers(runs):
    s = runs["stopped"]
    assert "건 남음" not in s["body"]
    assert "배치 테스트가 2/5건에서 멈췄습니다. 다시 실행해 주세요." in s["body"]
    assert s["toast"] == "배치 테스트가 2/5건에서 멈췄습니다. 다시 실행해 주세요."
    assert s["btn"] is False
    assert s["again"] == "배치 테스트 5/5 통과"


def test_file_dates_are_korean(runs):
    assert runs["kst_early"] == "2026-12-29"
    assert runs["kst_late"] == "2026-12-28"
    h = _read()
    assert "toISOString().slice(0,10))+'.csv'" not in h
    assert "'voice-studio_'+_kstDate()" in h and "'batch_'+_bcCur.scn+'_'+_kstDate()" in h


# ---- C21: CSV 두 곳(batchCsv, tableCsv)의 수식 막기 ----

def test_guard_rule(runs):
    assert runs["guard"] == ["'=a", "'+a", "'-a", "'@a", "'\ta", "'\ra",
                             "-5", "-3.2%", "+3", "1,234", "-", "", "", "안녕", "'=", "'=a",
                             # C21 다시 봄: 빈 값 표시 「-」 한 글자만 그대로(엑셀에서 수식이 아님)
                             "'--", "'-=1", "'+", " -", "'- "]


def test_batch_csv_replies_are_not_formulas(runs):
    c = runs["csv_guard"]
    assert c["csv"].startswith("﻿")
    rows = list(csv.reader(io.StringIO(c["csv"].lstrip("﻿"))))
    replies = [r[6] for r in rows[1:]]
    assert replies == ["'=HYPERLINK(\"http://x\",\"a\")", "-5", "'@SUM(A1)", "'\t=cmd", "-3.2%"]
    assert all(len(r) == 10 for r in rows)                 # 쉼표·따옴표가 칸을 나누지 않음
    assert not any(c.startswith("'-") and len(c) == 2 for r in rows for c in r)  # 빈 값 「-」에 ' 가 붙지 않음
    assert c["name"].startswith("batch_refund_")           # 파일 이름(C15) 그대로


def test_table_csv_cells_are_not_formulas(runs):
    t = runs["table_csv"]
    assert t["csv"].startswith("﻿")
    rows = list(csv.reader(io.StringIO(t["csv"].lstrip("﻿"))))
    assert rows == [["이름", "증감", "메모"],
                    ["'=1+1", "-3.2%", "'+cmd|calc"],
                    ["'@SUM(A1)", "-5", 'a,b "q"'],
                    ["'-x", "1,234", "'- 앞 빈칸"]]           # 숨긴 행, 결과 없음 줄은 빠짐
    assert t["name"] == "calls_filtered.csv"
    assert "1행 제외" in t["toast"]
