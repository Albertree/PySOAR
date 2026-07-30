"""
preference 규칙 범주(procedural_memory/preference_rules/*.json) 로딩 테스트.

preference 규칙은 propose/apply 와 같은 Production 이고 RHS 의 preference 기호(>, <, =, -, !)
만 다르다. 커널은 둘을 구분하지 않으므로 loader 가 하나의 PRODUCTIONS 로 합친다.

Run: cd ~/Desktop/PySOAR && python -m unittest tests.test_preference_rules -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from arbor.procedural_memory.loader import load_rules  # noqa: E402

PREF_RULE = "prefer*observe*order-indifferent"


class TestPreferenceRuleLoading(unittest.TestCase):
    def test_preference_rule_is_in_productions(self):
        prods, _docs = load_rules()
        self.assertIn(PREF_RULE, [p.name for p in prods])

    def test_binary_preference_keeps_referent(self):
        """이항 preference(O1 = O2) 는 referent 가 살아야 커널이 BINARY_INDIFFERENT 로 읽는다."""
        prods, _docs = load_rules()
        p = next(x for x in prods if x.name == PREF_RULE)
        self.assertEqual(len(p.actions), 1)
        a = p.actions[0]
        self.assertEqual((a.attr, a.pref, a.referent), ("operator", "=", "<o2>"))

    def test_production_rules_still_load(self):
        """preference 폴더 추가가 기존 production 규칙 로딩을 깨지 않는다."""
        prods, docs = load_rules()
        names = [p.name for p in prods]
        self.assertIn("propose*observe", names)
        self.assertIn("apply*observe", names)
        self.assertIn("observe", docs)

    def test_op_docs_not_clobbered_by_preference_file(self):
        """preference 파일도 operator 키를 갖지만 OP_DOCS 를 덮어쓰지 않는다 — 덮어쓰면
        대시보드가 그 operator 의 propose/apply 설명을 잃는다."""
        _prods, docs = load_rules()
        self.assertIn("observe", docs)
        self.assertNotIn("후보 선택 지식", docs["observe"],
                         "preference 파일의 doc 이 operator 설명을 덮어썼다")

    def test_preference_rules_sort_after_production_rules(self):
        """order 100+ 라서 rules 패널에서 뒤에 모인다(표시용)."""
        prods, _docs = load_rules()
        names = [p.name for p in prods]
        self.assertGreater(names.index(PREF_RULE), names.index("apply*observe"))


if __name__ == "__main__":
    unittest.main()
