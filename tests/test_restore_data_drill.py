# -*- coding: utf-8 -*-
"""저장 파일 리허설(`scripts/restore_drill.py --data`)이 모든 단계를 지나는지.

실행: python -m unittest tests/test_restore_data_drill.py
임시 폴더, 지어낸 자료. 네트워크, 유료 호출, 전화 회선 없음.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import restore_drill   # noqa: E402


class TestDataDrill(unittest.TestCase):
    def test_backup_restore_compare_and_purge(self):
        d, _ = restore_drill.data_drill()
        self.assertEqual([s for s in d.steps if not s["ok"]], [])
        self.assertEqual([s["step"] for s in d.steps],
                         ["fill", "backup_to", "backup_rows", "restore_rows", "restore_app",
                          "purge_off", "purge_30d", "backup_keeps_old", "no_empty_backup"])


if __name__ == "__main__":
    unittest.main()
