"""
TIE impasse 를 substate 로 처리하는 run 루프 동작 테스트.

지금까지 ArborAgent.run 은 후보가 2개 이상이면(TIE) "미처리, 종료" 로 죽었다. 그래서 모든
규칙이 "후보는 항상 1개" 가 되도록 작성돼 왔고, arg 는 select operator 가 Python 으로 골랐다.
이 테스트는 TIE 가 정직한 substate 로 드러나고, preference 지식이 있으면 해소되며, 없으면
정직하게 멈추는(하강하지 않는) 것을 고정한다.

지각(ARCKG) 없이 **커널 흐름만** 보기 위해 input_functions 를 비우고 productions 를 교체한다.

Run: cd ~/Desktop/PySOAR && python -m unittest tests.test_tie_substate -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from arbor.agent import build_agent  # noqa: E402
from arbor.soar import Action, Cond, Production  # noqa: E402
from arbor.trace.sink import NullSink  # noqa: E402

TRIVIAL_TASK = {"train": [{"input": [[0]], "output": [[0]]}], "test": [{"input": [[0]]}]}


def two_candidates():
    """서로 다른 두 규칙이 각각 operator 를 제안한다 → 후보 2개. gensym 이 O1/O2 를 민다.
    `^kind probe` 는 preference 규칙이 후보를 잡는 손잡이(커널은 acceptable pref 를 WM 에
    물질화하지 않으므로 operator 객체 증강으로 잡아야 한다)."""
    return [
        Production("propose*probe*a", [Cond("<s>", "probe", "yes")],
                   [Action("<s>", "operator", "<oa>", "+"),
                    Action("<oa>", "name", "probe-a"), Action("<oa>", "kind", "probe")]),
        Production("propose*probe*b", [Cond("<s>", "probe", "yes")],
                   [Action("<s>", "operator", "<ob>", "+"),
                    Action("<ob>", "name", "probe-b"), Action("<ob>", "kind", "probe")]),
    ]


def bare_agent(prods, seeds=(("S1", "probe", "yes"),)):
    """ARCKG 지각을 끄고 productions 를 교체한 최소 ArborAgent."""
    a = build_agent(TRIVIAL_TASK, "probe")
    a.ag.input_functions = []                       # inject_perception 끔
    a.ag.elaborator.productions = list(prods)
    for (i, attr, v) in seeds:
        a.ag.wm.add(i, attr, v)
    return a


class TestTieOpensSubstate(unittest.TestCase):
    def test_tie_creates_substate_with_items(self):
        a = bare_agent(two_candidates())
        a.run(sink=NullSink(), max_cycles=2)
        self.assertGreater(len(a.ag.stack), 1, "TIE 인데 substate 가 안 생겼다")
        sub = a.ag.stack[1]
        self.assertTrue(a.ag.wm.contains(sub.id, "impasse", "tie"))
        self.assertTrue(a.ag.wm.contains(sub.id, "choices", "multiple"))
        self.assertTrue(a.ag.wm.contains(sub.id, "attribute", "operator"))
        items = sorted(v for (_i, _a, v) in a.ag.wm.matching(identifier=sub.id, attr="item"))
        self.assertEqual(len(items), 2, f"^item 후보 2개여야 한다: {items}")
        self.assertTrue(a.ag.wm.contains(sub.id, "item-count", 2))

    def test_tie_does_not_kill_the_run(self):
        """예전엔 여기서 run 이 break 로 죽었다. 이제 substate 를 만들고 다음 사이클로 간다."""
        a = bare_agent(two_candidates())
        a.run(sink=NullSink(), max_cycles=2)
        self.assertGreaterEqual(a.cycle, 2)


def indifferent_rule():
    """'이 후보들은 순서가 상관없다' — blanket indifferent. 커널의 결정적
    indifferent-selection --first 가 정렬순 첫 후보를 고르게 한다."""
    return Production("prefer*probe*indifferent",
                      [Cond("<s>", "probe", "yes"),
                       Cond("<o1>", "kind", "probe"), Cond("<o2>", "kind", "probe")],
                      [Action("<s>", "operator", "<o1>", "=", "<o2>")])


def substate_resolver():
    """TIE substate 안에서 부모에 preference 를 올리는 규칙 (SOAR 정석 selection space).
    커널 테스트 tests/test_agent.py::tie_resolve_productions 와 같은 패턴."""
    return Production("prefer*probe*from-substate",
                      [Cond("<sub>", "impasse", "tie"),
                       Cond("<sub>", "superstate", "<ss>"),
                       Cond("<o1>", "name", "probe-b")],
                      [Action("<ss>", "operator", "<o1>", "!")])       # require


class TestTieResolution(unittest.TestCase):
    def test_indifferent_rule_resolves_tie_without_substate(self):
        """preference 지식이 있으면 DECIDE 에서 풀려 substate 가 아예 안 열린다."""
        a = bare_agent(two_candidates() + [indifferent_rule()])
        a.run(sink=NullSink(), max_cycles=2)
        self.assertEqual(len(a.ag.stack), 1, "indifferent 로 풀렸는데 substate 가 열렸다")
        self.assertIsNotNone(a.ag.stack[0].selected, "operator 가 선택되지 않았다")

    def test_indifferent_selection_is_deterministic(self):
        """§2-6: 같은 입력이면 같은 후보를 고른다."""
        picks = []
        for _ in range(3):
            a = bare_agent(two_candidates() + [indifferent_rule()])
            a.run(sink=NullSink(), max_cycles=2)
            picks.append(a.ag.operator_name(a.ag.stack[0].selected))
        self.assertEqual(len(set(picks)), 1, f"실행마다 다른 후보를 골랐다: {picks}")

    def test_substate_preference_folds_back_and_resumes(self):
        """substate 안 규칙이 부모에 preference 를 올리면 fold 되고 부모가 그 자리에서 재개된다."""
        a = bare_agent(two_candidates() + [substate_resolver()])
        a.run(sink=NullSink(), max_cycles=4)
        self.assertEqual(len(a.ag.stack), 1, "impasse 가 풀렸는데 substate 가 남아 있다")
        self.assertEqual(a.ag.operator_name(a.ag.stack[0].selected), "probe-b")


class TestTieHonestStop(unittest.TestCase):
    def test_unresolved_tie_does_not_descend(self):
        """가릴 지식이 없으면 하강하지 않는다 — 하강은 '계층 정보 부족' 이라는 다른 막힘이다."""
        a = bare_agent(two_candidates())
        a.run(sink=NullSink(), max_cycles=10)
        levels = [v for (_i, _a, v) in a.ag.wm.matching(attr="level")]
        self.assertEqual(levels, [], f"TIE 미해소인데 계층 하강이 일어났다: {levels}")

    def test_unresolved_tie_stops_before_max_cycles(self):
        """fold↔TIE 진동이 없다 — 부모가 decidable 할 때만 fold 하므로 곧 정직하게 멈춘다."""
        a = bare_agent(two_candidates())
        a.run(sink=NullSink(), max_cycles=50)
        self.assertLess(a.cycle, 50, f"진동으로 max_cycles 를 소진했다 (cycle={a.cycle})")

    def test_unresolved_tie_emits_honest_stop_not_snc(self):
        """WM 부작용만으로는 새 분기와 옛 SNC-하강 분기를 못 가른다 — bare_agent 는 ARCKG
        지각이 꺼져 있어(`input_functions=[]`) 옛 분기를 태워도 `_do_descend` 가 빈 계층
        (kids 없음)으로 dead-end 해 `^level` 을 쓰기도 전에 멈춘다(리뷰에서 실측: 분기를
        통째로 지운 코드에서도 `test_unresolved_tie_does_not_descend`·
        `test_unresolved_tie_stops_before_max_cycles` 는 그대로 PASS 했다). 그래서 '어느
        분기를 탔는지' 를 WM 상태가 아니라 **이벤트 트레이스의 라벨**로 직접 구분한다 — 새
        분기는 'TIE 미해소' 를 남기고 옛 분기는 'state no-change impasse' 를 남기며, 이
        레이블은 상호배타적이어야 한다.
        (예전엔 여기서 `a.attempts == []` 를 확인했지만, 이 fixture 의 productions 는
        애초에 'submit' operator 를 제안하지 않으므로 그 값은 어느 분기를 타든 항상 빈
        리스트다 — 실패할 수 없는 tautology 였다. 이 assert 로 교체한다.)"""
        a = bare_agent(two_candidates())
        a.run(max_cycles=10)                  # sink 생략 → JournalSink 기본값, a.events 로 트레이스 확인
        labels = [e["label"] for e in a.events]
        self.assertTrue(any("TIE 미해소" in lbl for lbl in labels),
                        f"honest-stop 분기 라벨이 이벤트에 없다 — 새 분기를 안 탔다: {labels}")
        self.assertFalse(any("state no-change impasse" in lbl for lbl in labels),
                         f"구 SNC 하강 분기 라벨이 섞여 있다 — 옛 경로를 탔다: {labels}")


class TestPreferenceVisibility(unittest.TestCase):
    """대시보드 rules 패널의 `ref` 필드(§2-5) — 이항 preference 는 referent 를, 단항은 None 을
    보여줘야 한다. 이항 지원은 지금 실제 규칙에 없다(observe 의 indifference 가 성능 문제로
    단항으로 바뀌었다 — 아래 test_real_observe_indifference_rule_is_unary), 하지만 이항
    preference 는 다음에 쓰일 예정이라 렌더 지원 자체는 남겨둔다. 그 지원을 실물 없이
    미검증으로 남기지 않기 위해, 합성 Production 을 `_rules_manifest(productions=...)` 에
    직접 주입해 검증한다 — 51496ee 가 고친 전역 PRODUCTIONS monkeypatch(복원 누락 시 이후
    테스트 전부 오염)를 재도입하지 않는다."""

    def test_rules_manifest_serializes_binary_and_unary_referents(self):
        """`_rules_manifest` 에 규칙 리스트를 직접 넘기면(모듈 PRODUCTIONS 오염 없이) 이항
        Action(referent 있음)은 그 referent 를, 단항 Action(referent 없음)은 ref=None 을 낸다."""
        from debugger.reports.dashboard import _rules_manifest
        binary_rule = Production(
            "prefer*synthetic*binary",
            [Cond("<s>", "probe", "yes"), Cond("<o1>", "kind", "probe"), Cond("<o2>", "kind", "probe")],
            [Action("<s>", "operator", "<o1>", "=", "<o2>")])
        unary_rule = Production(
            "prefer*synthetic*unary",
            [Cond("<s>", "probe", "yes"), Cond("<o1>", "kind", "probe")],
            [Action("<s>", "operator", "<o1>", "=")])
        rows = {r["name"]: r for r in _rules_manifest([binary_rule, unary_rule])}
        binary_then = rows["prefer*synthetic*binary"]["then"][0]
        self.assertEqual((binary_then["pref"], binary_then["ref"]), ("=", "<o2>"))
        unary_then = rows["prefer*synthetic*unary"]["then"][0]
        self.assertEqual((unary_then["pref"], unary_then["ref"]), ("=", None))

    def test_rules_manifest_default_arg_is_module_productions(self):
        """인자를 생략하면 기존 호출부(make_dashboard)와 동일하게 module-level PRODUCTIONS 전체를
        직렬화한다 — 시그니처 변경이 기존 호출부를 깨지 않는다는 것의 증거."""
        from debugger.reports.dashboard import _rules_manifest
        from arbor.procedural_memory.loader import PRODUCTIONS
        names = {r["name"] for r in _rules_manifest()}
        self.assertEqual(names, {p.name for p in PRODUCTIONS})

    def test_real_observe_indifference_rule_is_unary(self):
        """prefer*observe*order-indifferent 는 이제 단항으로 선언된다(ref=None) — 이항(N×N
        instantiation)이 propose*observe 가 노드마다 발화하도록 바뀐 뒤 성능을 이차로 무너뜨렸기
        때문(measured: move000a 97 cycle 인데 155.9s). 순서 무관은 후보 쌍이 아니라 후보 하나하나의
        성질이므로 단항이 의미상으로도 맞다."""
        from debugger.reports.dashboard import _rules_manifest
        rows = {r["name"]: r for r in _rules_manifest()}
        self.assertIn("prefer*observe*order-indifferent", rows)
        then = rows["prefer*observe*order-indifferent"]["then"][0]
        self.assertEqual((then["pref"], then["ref"]), ("=", None))

    def test_unary_action_has_null_referent(self):
        """단항 액션은 ref=None — 렌더가 'None' 을 찍지 않도록 구분 가능해야 한다."""
        from debugger.reports.dashboard import _rules_manifest
        rows = {r["name"]: r for r in _rules_manifest()}
        then = rows["propose*observe"]["then"]
        self.assertTrue(all(t["ref"] is None for t in then))


if __name__ == "__main__":
    unittest.main()
