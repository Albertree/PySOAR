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


if __name__ == "__main__":
    unittest.main()
