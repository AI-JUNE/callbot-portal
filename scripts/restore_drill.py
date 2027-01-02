#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""복구 리허설(restore drill) — 백업본에서 실제로 되살아나는지 검증한다.

문서만 있는 백업 절차는 검증된 절차가 아니다. 이 스크립트는 저장소를 번들로
백업하고, 그 번들만으로 빈 디렉터리에 복원한 뒤, 복원본이 배포 가능한
상태인지(핵심 파일 존재·파이썬 컴파일·HTML 파싱)까지 확인한다.

안전: 읽기 전용. 원본 저장소를 수정하지 않고, 네트워크를 쓰지 않으며,
작업 산출물은 임시 디렉터리에만 만들고 종료 시 지운다. --keep 로 보존 가능.

`--data` 는 코드가 아니라 **저장 파일**(통화 기록, 고지 문구, 접수)의 리허설이다. 임시 폴더에
설치를 두 벌(원본, 빈 곳) 만들고 지어낸 자료를 넣어 `backup_to` 로 사본을 뜬 뒤, 빈 곳에 되살려
표마다 대조하고 30일 지난 통화 지우기까지 돌린다. 지우기 스위치는 이 리허설의 자식 프로세스에만
준다. 실제 저장 파일은 읽지도 쓰지도 않는다.

사용:
    python3 scripts/restore_drill.py            # 리허설 실행
    python3 scripts/restore_drill.py --data     # 저장 파일 리허설
    python3 scripts/restore_drill.py --json     # 기계 판독용 결과
    python3 scripts/restore_drill.py --keep     # 복원본 남기기(수동 확인용)

종료코드 0=성공, 1=실패.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from html.parser import HTMLParser

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 복원본에 반드시 있어야 하는 파일 — 없으면 배포가 불가능한 것들.
CRITICAL = [
    "public/index.html",   # 라이브 /
    "public/admin.html",   # 라이브 /admin
    "api/health.py",
    "vercel.json",
    "COMMERCIAL_READINESS.md",
]


def _run(args, cwd=None):
    """서브프로세스 실행. (returncode, stdout+stderr) 반환."""
    p = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()


class _Sink(HTMLParser):
    """파싱만 하고 버리는 싱크 — 예외 없이 끝까지 읽히는지가 관심사."""
    def error(self, message):  # py3.9 이하 호환
        raise AssertionError(message)


class Drill:
    def __init__(self):
        self.steps = []
        self.t0 = time.time()

    def step(self, name, ok, detail=""):
        self.steps.append({"step": name, "ok": bool(ok), "detail": detail})
        return ok

    @property
    def ok(self):
        return all(s["ok"] for s in self.steps)

    @property
    def elapsed(self):
        return round(time.time() - self.t0, 1)


def drill(keep=False):
    d = Drill()
    work = tempfile.mkdtemp(prefix="callbot-restore-drill-")
    bundle = os.path.join(work, "callbot-portal.bundle")
    restored = os.path.join(work, "restored")

    try:
        # 1) 백업 — 저장소 전체를 단일 번들 파일로. 원본은 건드리지 않는다.
        rc, out = _run(["git", "bundle", "create", bundle, "--all"], cwd=REPO)
        size = os.path.getsize(bundle) if os.path.exists(bundle) else 0
        if not d.step("backup", rc == 0 and size > 0,
                      "번들 %.1f MiB" % (size / 1048576.0) if size else out[-400:]):
            return d, work

        # 2) 번들 무결성 — 복원 전에 백업본 자체가 성한지 먼저 본다.
        # (git bundle verify 는 저장소 안에서만 동작하므로 원본을 cwd 로 쓴다 — 읽기 전용)
        rc, out = _run(["git", "bundle", "verify", bundle], cwd=REPO)
        if not d.step("verify_bundle", rc == 0, out.splitlines()[-1] if out else ""):
            return d, work

        # 3) 복원 — 번들만으로 빈 디렉터리에 클론(원본 경로 참조 없음).
        # 지금 작업 중인 자리(HEAD)를 꺼낸다. main 만 꺼내면 다른 가지나 분리 상태에서 늘 어긋난다.
        rc, out = _run(["git", "clone", "--no-checkout", bundle, restored], cwd=work)
        if rc == 0:
            rc, out = _run(["git", "fetch", "--quiet", bundle, "HEAD"], cwd=restored)
        if rc == 0:
            rc, out = _run(["git", "checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=restored)
        if not d.step("restore", rc == 0, out[-400:] if rc else "clone 완료"):
            return d, work

        # 4) 커밋 일치 — 복원본 HEAD 가 원본 HEAD 와 같은가.
        _, src_head = _run(["git", "rev-parse", "HEAD"], cwd=REPO)
        _, dst_head = _run(["git", "rev-parse", "HEAD"], cwd=restored)
        d.step("head_match", src_head == dst_head and len(dst_head) == 40,
               "%s == %s" % (src_head[:8], dst_head[:8]))

        # 5) 핵심 파일 존재 — 배포에 필요한 것이 실제로 딸려왔는가.
        missing = [p for p in CRITICAL
                   if not os.path.isfile(os.path.join(restored, p))]
        d.step("critical_files", not missing,
               "누락 없음(%d개 확인)" % len(CRITICAL) if not missing
               else "누락: " + ", ".join(missing))

        # 6) 파이썬 컴파일 — 복원본 API 가 문법적으로 온전한가.
        api = os.path.join(restored, "api")
        pys = sorted(f for f in os.listdir(api) if f.endswith(".py")) \
            if os.path.isdir(api) else []
        rc, out = _run([sys.executable, "-m", "py_compile"]
                       + [os.path.join(api, f) for f in pys]) if pys else (1, "api/*.py 없음")
        d.step("py_compile", rc == 0, "%d개 컴파일" % len(pys) if rc == 0 else out[-400:])

        # 7) HTML 파싱 — 라이브로 나가는 public/*.html 이 끝까지 읽히는가.
        pub = os.path.join(restored, "public")
        htmls = sorted(f for f in os.listdir(pub) if f.endswith(".html")) \
            if os.path.isdir(pub) else []
        bad = []
        for f in htmls:
            try:
                with open(os.path.join(pub, f), encoding="utf-8") as fh:
                    p = _Sink(convert_charrefs=True)
                    p.feed(fh.read())
                    p.close()
            except Exception as e:               # noqa: BLE001 — 어떤 파싱 실패든 기록
                bad.append("%s(%s)" % (f, type(e).__name__))
        d.step("html_parse", htmls and not bad,
               "%d개 파싱" % len(htmls) if not bad else "실패: " + ", ".join(bad))

        return d, work
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


# -- 저장 파일 리허설(--data) ----------------------------------------------
TABLES = ("meta", "calls", "disclosure", "disclosure_history", "tickets", "ticket_history")

# 설치 폴더(portal)에서 도는 짧은 코드. 저장 파일 자리는 코드의 `default_path()` 가 정한다.
_HEAD = "import json, os, sys, time; sys.path.insert(0, 'api'); import _store; s = _store.STORE\n"

_FILL = _HEAD + """
import _call_metrics as cm, _escalation, disclosure
now = time.time()
for i in range(4):      # 40일 전 통화(지어낸 값)
    at = now - 40 * 86400 - i
    s.call_put("old-%d" % i, {"started": at - 60, "ended": at, "dur": 60, "turns": 2, "outcome": "bot_completed"})
for i in range(3):      # 오늘 통화
    cm.start("drill-%d" % i, ts=now - 30); cm.mark_turn("drill-%d" % i); cm.finish("drill-%d" % i, outcome="bot_completed")
disclosure.set_text("drill", "안녕하세요, {brand} AI 상담원입니다. 언제든 상담사 연결을 요청하실 수 있습니다.", brand="모의상점")
for i in range(2):
    t = _escalation.QUEUE.enqueue("drill-%d" % i, "request", "연결 요청")
_escalation.QUEUE.transition(t["id"], "assigned")
print(json.dumps({"mode": s.status()["mode"], "errors": s.status()["errors"]}))
"""

# RUNBOOK 2-3 의 백업 명령과 같은 코드(파일 이름만 받는다).
BACKUP_CODE = ("import os, sys; sys.path.insert(0, 'api'); import _store; s = _store.STORE; "
               "print(s.status()['mode'] == 'file' and s.backup_to(os.path.join('..', 'portal_data', sys.argv[1])))")

_READ = _HEAD + """
import _call_metrics as cm, _escalation, disclosure
print(json.dumps({"mode": s.status()["mode"], "calls": cm.summary("today")["sample_size"],
                  "tickets": sorted([t["id"], t["state"]] for t in _escalation.QUEUE.list()),
                  "notice": disclosure.effective("drill")["source"]}))
"""

_PURGE = _HEAD + """
due = s.purge_status()["due"]
_store.stop_purge_timer()
ran = _store.start_purge_timer(first=0.05, every=0.05)
end = time.time() + 10
while ran and time.time() < end and s.purge_status()["due"]:
    time.sleep(0.05)
_store.stop_purge_timer()
print(json.dumps({"due": due, "timer": ran, "left": s.purge_status()["due"]}))
"""


def _install(root):
    """빈 설치 한 벌(`root/portal` 에 api 만). 저장 파일 자리를 돌려준다."""
    shutil.copytree(os.path.join(REPO, "api"), os.path.join(root, "portal", "api"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(root, "portal_data"))
    return os.path.join(root, "portal_data", "callbot.sqlite3")


def _py(root, code, args=(), purge=False):
    """설치 폴더에서 파이썬 한 번(서버를 한 번 켰다 끄는 것과 같다). 마지막 줄을 돌려준다."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CALLBOT_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if purge:
        env["CALLBOT_CALL_PURGE"] = "1"
    p = subprocess.run([sys.executable, "-c", code] + list(args), cwd=os.path.join(root, "portal"),
                       env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8", "replace")[-400:])
    return p.stdout.decode("utf-8", "replace").strip().splitlines()[-1]


def _rows(path):
    c = sqlite3.connect(path)
    try:
        return {t: sorted(c.execute("SELECT * FROM %s" % t).fetchall(), key=repr) for t in TABLES}
    finally:
        c.close()


def _counts(rows):
    return ", ".join("%s %d" % (t, len(rows[t])) for t in TABLES)


def data_drill(keep=False):
    d = Drill()
    work = tempfile.mkdtemp(prefix="callbot-data-drill-")
    src, dst = os.path.join(work, "server"), os.path.join(work, "empty")
    try:
        src_db, dst_db = _install(src), _install(dst)

        filled = json.loads(_py(src, _FILL))
        if not d.step("fill", filled == {"mode": "file", "errors": 0} and os.path.isfile(src_db),
                      "저장 파일에 지어낸 자료"):
            return d, work

        # 백업: RUNBOOK 에 적은 명령 그대로. 같은 이름이 있으면 덮지 않는다.
        name = "callbot-drill-backup.sqlite3"
        bak = os.path.join(src, "portal_data", name)
        first, second = _py(src, BACKUP_CODE, [name]), _py(src, BACKUP_CODE, [name])
        if not d.step("backup_to", first == "True" and second == "False" and os.path.isfile(bak),
                      "첫 번째 %s, 같은 이름 다시 %s" % (first, second)):
            return d, work
        before, copied = _rows(src_db), _rows(bak)
        d.step("backup_rows", before == copied and len(before["calls"]) == 7, _counts(copied))

        # 되살리기: 빈 설치의 저장 파일 자리에 사본을 두고 켠다.
        shutil.copyfile(bak, dst_db)
        seen = json.loads(_py(dst, _READ))
        after = _rows(dst_db)
        diff = [t for t in TABLES if after[t] != before[t]]
        d.step("restore_rows", not diff, "표 %d개 같음" % len(TABLES) if not diff else "다름: " + ", ".join(diff))
        d.step("restore_app", seen["mode"] == "file" and seen["calls"] == 3 and len(seen["tickets"]) == 2
               and seen["notice"] == "tenant",
               "통화(30일 안) %d, 접수 %d, 고지 %s" % (seen["calls"], len(seen["tickets"]), seen["notice"]))

        # 30일 지난 통화: 스위치가 없으면 그대로, 켜면 서버의 타이머가 지운다.
        _py(dst, _READ)
        d.step("purge_off", len(_rows(dst_db)["calls"]) == 7, "스위치 꺼짐: 통화 7건 그대로")
        purged = json.loads(_py(dst, _PURGE, purge=True))
        left = _rows(dst_db)
        refs = sorted(r[0] for r in left["calls"])
        same = [t for t in ("disclosure", "disclosure_history", "tickets", "ticket_history") if left[t] != before[t]]
        d.step("purge_30d", purged == {"due": 4, "timer": True, "left": 0} and len(refs) == 3
               and not any(r.startswith("old-") for r in refs) and not same,
               "대상 %d, 남은 대상 %d, 남은 통화 %d, 다른 표 변화 %s"
               % (purged["due"], purged["left"], len(refs), ", ".join(same) or "없음"))
        d.step("backup_keeps_old", len(_rows(bak)["calls"]) == 7, "사본에는 지우기 전 7건이 남는다")

        # 저장 파일이 깨졌으면 빈 사본을 「성공」으로 만들지 않는다.
        with open(dst_db, "wb") as f:
            f.write(b"broken file " * 64)
        empty = _py(dst, BACKUP_CODE, ["callbot-broken.sqlite3"])
        direct = _py(dst, _HEAD + "print(s.backup_to(os.path.join('..', 'portal_data', 'callbot-broken.sqlite3')))")
        d.step("no_empty_backup", empty == "False" and direct == "False"
               and not os.path.exists(os.path.join(dst, "portal_data", "callbot-broken.sqlite3")),
               "깨진 저장 파일의 백업 결과: 명령 %s, backup_to %s" % (empty, direct))
        return d, work
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="백업·복구 리허설")
    ap.add_argument("--json", action="store_true", help="JSON 출력")
    ap.add_argument("--keep", action="store_true", help="복원본 보존")
    ap.add_argument("--data", action="store_true", help="저장 파일(sqlite) 리허설")
    a = ap.parse_args()

    d, work = (data_drill if a.data else drill)(keep=a.keep)
    result = {
        "ok": d.ok,
        "elapsed_sec": d.elapsed,
        "steps": d.steps,
        "workdir": work if a.keep else None,
    }
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for s in d.steps:
            print("%s %-16s %s" % ("PASS" if s["ok"] else "FAIL", s["step"], s["detail"]))
        print("---")
        print("%s / %.1fs / %d단계" % ("성공" if d.ok else "실패", d.elapsed, len(d.steps)))
        if a.keep:
            print("복원본: %s" % work)
    return 0 if d.ok else 1


if __name__ == "__main__":
    sys.exit(main())
