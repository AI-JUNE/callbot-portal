import sys, os, re
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(R, "api"))
sys.path.insert(0, os.path.join(R, "tests"))
import _engine as E
import test_consent_questions as T
new = [s for s in T.TASK + T.QUESTIONS if E._affirm_hit(s)]
E._QUESTION = re.compile("(?!x)x")
old = [s for s in T.TASK + T.QUESTIONS if E._affirm_hit(s)]
print("total", len(T.TASK + T.QUESTIONS), "old_wrong", len(old), "new_wrong", len(new))
