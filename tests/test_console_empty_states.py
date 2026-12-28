# -*- coding: utf-8 -*-
"""C4 빈 화면 안내 — 결과가 없을 때 다음에 할 일을 보이고, 좁은 화면에서 표가 가로로 밀린다.

브라우저 없이 admin.html 원문으로 확인한다(화면 폭 실측은 못 함).
"""
import io
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = io.open(os.path.join(ROOT, "public", "admin.html"), encoding="utf-8").read()


def _fn(name):
    i = HTML.index("function %s(" % name)
    j = HTML.find("\nfunction ", i + 10)
    return HTML[i:j]


def test_empty_rows_say_what_to_do_next():
    for fn, hint in (("renderCalls", "기간을 늘리거나"), ("renderHistLog", "기간을 늘리거나"),
                     ("renderKms", "문서를 등록"), ("renderLogs", "검색어를 지워"),
                     ("renderMmhist", "검색어를 지워"), ("renderRules", "키워드를 적고")):
        assert hint in _fn(fn), fn


def test_calls_list_has_empty_branch_before_render():
    body = _fn("renderCalls")
    assert body.index("if(!rows.length)") < body.index("el.innerHTML=rows.map")


def test_tables_scroll_sideways_on_narrow_screens():
    media = re.findall(r"@media\(max-width:820px\)\{.*?\n\}", HTML, flags=re.S)
    css = "\n".join(media) + HTML
    assert ".card table{display:block;overflow-x:auto" in css
