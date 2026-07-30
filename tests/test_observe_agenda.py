"""
관측 국면 종료 감지가 observe body 에 있는지 검증.

지금까지는 select operator 가 arg-선택 substate 에서 "미관측이 없다" 를 감지해
^observed + 비교 agenda 를 세웠다. arg 를 규칙으로 옮기면 그 감지 지점이 사라지므로
observe body 가 맡는다(결합 부정이 없어 규칙으로는 표현 불가 — spec §2-3).

**실행 순서 주의**: elaborate() 는 operator body 를 settle **앞에서** 돌린다
(agent.py:257,260). 그래서 body 시점에 apply*observe 의 (<f> ^seen yes) 는 아직 WM 에
없다 — 미관측 집합에서 '방금 관측한 노드' 를 빼지 않으면 ^observed 가 영영 안 서고
관측 국면에서 무한 반복한다.

Run: cd ~/Desktop/PySOAR && python -m unittest tests.test_observe_agenda -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from env.dataset import list_tasks, load_task  # noqa: E402
from arbor.agent import build_agent  # noqa: E402
from arbor.trace.sink import NullSink  # noqa: E402


def solve(tid="move000a", dataset="move", max_cycles=500):
    path = [p for i, p in list_tasks(dataset) if i == tid][0]
    a = build_agent(load_task(path), tid)
    a.run(sink=NullSink(), max_cycles=max_cycles)
    return a


class TestObservationClose(unittest.TestCase):
    def test_observed_is_set_on_every_observed_level(self):
        """관측이 끝난 계층마다 ^observed 가 선다 — 안 서면 비교 국면으로 못 넘어간다."""
        a = solve()
        observed = {i for (i, _at, v) in a.ag.wm.matching(attr="observed") if v == "yes"}
        self.assertGreaterEqual(len(observed), 2,
                                f"^observed 가 선 goal 이 너무 적다: {observed}")

    def test_compare_agenda_is_built(self):
        """^to-compare + ^cmp 마커가 서야 compare 가 제안된다."""
        a = solve()
        self.assertTrue(any(v == "yes" for (_i, _at, v) in a.ag.wm.matching(attr="to-compare")))
        self.assertTrue(list(a.ag.wm.matching(attr="cmp")))

    def test_solver_still_solves(self):
        a = solve()
        self.assertTrue(any(x["correct"] for x in a.attempts))


class TestObserveIsSingleCycle(unittest.TestCase):
    def _ops(self, a):
        return [e["label"].split("name=")[-1].split("]")[0]
                for e in a.events if e["kind"] == "op-select"]

    def test_observe_no_longer_drives_select(self):
        """arg 가 operator 에 실리면 observe 는 무변화 ONC 를 내지 않는다 → observe 몫의 select
        발화가 사라진다. compare 는 아직 arg-substate 를 쓰므로 select 이 0 이 되지는 않는다 —
        남은 select 은 전부 compare 몫이어야 하므로 compare 발화 수를 넘지 않는다."""
        path = [p for i, p in list_tasks("move") if i == "move000a"][0]
        a = build_agent(load_task(path), "move000a")
        a.run(max_cycles=500)                          # JournalSink (events 필요)
        ops = self._ops(a)
        self.assertGreater(ops.count("observe"), 0)
        self.assertLessEqual(ops.count("select"), ops.count("compare"),
                             f"select({ops.count('select')}) 이 compare({ops.count('compare')}) "
                             f"보다 많다 — observe 가 아직 arg-substate 를 연다")

    def test_cycle_count_drops(self):
        """observe 1회가 4 cycle → 1 cycle. 전환 전 실측 176 cycle 보다 확실히 줄어야 한다."""
        a = solve()
        self.assertLess(a.cycle, 176, f"사이클이 줄지 않았다: {a.cycle}")

    def test_still_solves(self):
        a = solve()
        self.assertTrue(any(x["correct"] for x in a.attempts))


if __name__ == "__main__":
    unittest.main()
