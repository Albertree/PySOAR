"""
preference 규칙 범주(procedural_memory/preference_rules/*.json) 로딩 테스트.

preference 규칙은 propose/apply 와 같은 Production 이고 RHS 의 preference 기호(>, <, =, -, !)
만 다르다. 커널은 둘을 구분하지 않으므로 loader 가 하나의 PRODUCTIONS 로 합친다.

Run: cd ~/Desktop/PySOAR && python -m unittest tests.test_preference_rules -v
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from arbor.procedural_memory.loader import load_rules  # noqa: E402

PREF_RULE = "prefer*observe*order-indifferent"


class TestPreferenceRuleLoading(unittest.TestCase):
    def test_preference_rule_is_in_productions(self):
        prods, _docs = load_rules()
        self.assertIn(PREF_RULE, [p.name for p in prods])

    def test_observe_indifference_rule_is_unary(self):
        """observe 의 order-indifferent 는 이제 **단항**(referent 없음)이다. propose*observe 가
        미관측 focus 노드마다 발화하게 된 뒤(Task 7) 이항 O1=O2 는 후보 N개당 N×N instantiation 을
        매 settle 마다 재도출해 move000a 를 97 cycle 인데도 155.9s 로 만들었다(§2-6 급 성능 결함).
        관측 순서 무관은 후보 쌍의 관계가 아니라 후보 하나하나의 성질이므로 단항이 의미상으로도
        맞다 — referent 를 None 으로 낮췄더니 인스턴스화가 선형이 됐다."""
        prods, _docs = load_rules()
        p = next(x for x in prods if x.name == PREF_RULE)
        self.assertEqual(len(p.actions), 1)
        a = p.actions[0]
        self.assertEqual((a.attr, a.pref, a.referent), ("operator", "=", None))

    def test_loader_still_parses_binary_referent_from_json(self):
        """이항 preference(referent 있음) 파싱 자체는 다음에 쓰일 예정이라 로더가 여전히
        지원해야 한다. 실물 규칙이 전부 단항이 된 지금 이를 실물 없이 미검증으로 남기지
        않기 위해, 합성 JSON preference 파일로 round-trip 을 직접 확인한다."""
        spec = {
            "operator": "probe",
            "prefer": [{
                "name": "prefer*synthetic*binary",
                "order": 100,
                "conditions": [
                    {"id": "<s>", "attr": "probe", "value": "yes", "negated": False},
                    {"id": "<o1>", "attr": "kind", "value": "probe", "negated": False},
                    {"id": "<o2>", "attr": "kind", "value": "probe", "negated": False},
                ],
                "actions": [
                    {"id": "<s>", "attr": "operator", "value": "<o1>", "pref": "=", "referent": "<o2>"}
                ],
            }],
        }
        with tempfile.TemporaryDirectory() as empty_rules, tempfile.TemporaryDirectory() as pref_dir:
            with open(os.path.join(pref_dir, "synthetic.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f)
            prods, _docs = load_rules(rules_dir=empty_rules, pref_dir=pref_dir)
        p = next(x for x in prods if x.name == "prefer*synthetic*binary")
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
