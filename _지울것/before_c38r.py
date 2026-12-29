import os, subprocess, sys, types, importlib.util
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
src = subprocess.run(["git", "show", "HEAD:api/wellbeing.py"], cwd=ROOT, capture_output=True).stdout.decode("utf-8")
old = types.ModuleType("wb_old"); old.__file__ = os.path.join(ROOT, "api", "wellbeing.py")
exec(compile(src, "wb_old", "exec"), old.__dict__)
import test_wellbeing_missed_risk as t
import wellbeing as new
def risk(m, k, s):
    a = dict(m.PROFILES["ok"]); a[k] = s
    return m.score_answers(a)["risk_level"]
for name, m in (("before", old), ("after", new)):
    bad = [(k, s, want, risk(m, k, s)) for k, s, want in t.CASES_REVIEW if risk(m, k, s) != want]
    print(name, len(t.CASES_REVIEW), "wrong", len(bad))
    for b in bad:
        print("  ", b)
    bad2 = [(k, s) for k, s, want in t.CASES if risk(m, k, s) != want]
    print(name, "old table wrong", len(bad2))
