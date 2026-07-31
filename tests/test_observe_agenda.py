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

    def test_observe_never_opens_arg_substate(self):
        """arg 가 operator 에 실리면 observe 는 무변화 ONC 를 더 이상 내지 않는다 → observe 몫의
        arg-선택 substate 가 아예 안 열린다. `_open_arg_substate`(agent.py) 는 열릴 때마다
        f"{opname} 의 arg 선택" 라벨을 이벤트에 남기므로(agent.py:647), "observe 의 arg 선택"
        이 이벤트 스트림에 한 번도 없어야 한다 — 이게 진짜 회귀 가드다. Task 7 을 되돌리면
        select.py 의 관측-대상 분기(구 (A) 미관측 focus → super ^cursor)가 되살아나 observe 가
        다시 무변화 ONC 를 내고, 그때마다 이 라벨이 찍힌다(실측 20 회, 아래 scratch-revert 증명 참조).

        구 assert(select 발화 ≤ compare 발화)는 참고용으로 남긴다: compare 의 arg 해소 1 회가
        op-select 트레이스 이벤트를 2~3 개씩 내고 select 발화는 1 개씩만 내므로, 이 비율은 Task 7
        의 유무와 무관하게 항상 성립한다(리뷰에서 지적된 판별력 없음 — pre-Task-7 도 34≤38 로 이미
        참이었다). 그래도 "남은 select 은 전부 compare 몫" 이라는 구조 자체는 깨지면 안 되므로
        스모크 체크로만 둔다 — 회귀를 잡는 근거는 위 assertFalse 하나뿐이다."""
        path = [p for i, p in list_tasks("move") if i == "move000a"][0]
        a = build_agent(load_task(path), "move000a")
        a.run(max_cycles=500)                          # JournalSink (events 필요)
        self.assertFalse(
            any("observe 의 arg 선택" in e["label"] for e in a.events),
            "observe 가 여전히 arg-선택 substate 를 연다 — Task 7 회귀(select.py 의 관측-대상 "
            "분기가 되살아났다)")
        ops = self._ops(a)
        self.assertGreater(ops.count("observe"), 0)
        self.assertLessEqual(ops.count("select"), ops.count("compare"),
                             f"select({ops.count('select')}) 이 compare({ops.count('compare')}) "
                             f"보다 많다 — compare 의 arg-선택 구조가 깨졌다(참고용 스모크 체크)")

    def test_cycle_count_drops(self):
        """observe 1회가 4 cycle(ONC → arg-substate → select → fold) → 1 cycle 로 준 결과,
        전체 cycle 수도 준다. 구 기준 176 은 이 Task 이전에 이미 끝난 5d1b51f(관측 종료 감지를
        select→observe body 로 옮긴 작업)의 감소분까지 섞여 들어간 오기였다 — 진짜 Task-7-직전
        실측치는 **157**(Task 7 을 되돌리면 157 이 나온다 — 아래 scratch-revert 증명 참조),
        Task 7 이후는 97. 176 을 기준으로 두면 157 < 176 이 이미 참이라 Task 7 을 통째로
        되돌려도 이 assert 는 통과했다(판별력 없음, 리뷰에서 지적됨).

        cycle 수는 결과일 뿐 원인이 아니므로, 매직넘버 하나에 기대지 않고 원인(observe 의
        arg-선택 substate 가 한 번도 안 열림)도 같이 확인한다 — 위 test 와 같은 라벨 체크다."""
        path = [p for i, p in list_tasks("move") if i == "move000a"][0]
        a = build_agent(load_task(path), "move000a")
        a.run(max_cycles=500)                          # JournalSink (events 필요 — cycle 만 볼
                                                         # 거면 solve()/NullSink 로도 되지만, 원인
                                                         # 쪽 assert 를 같이 걸려면 필요하다)
        self.assertFalse(
            any("observe 의 arg 선택" in e["label"] for e in a.events),
            "observe 가 여전히 arg-선택 substate 를 연다 — Task 7 회귀")
        self.assertLess(a.cycle, 157, f"사이클이 pre-Task-7 진짜 기준(157)만큼도 안 줄었다: {a.cycle}")

    def test_still_solves(self):
        a = solve()
        self.assertTrue(any(x["correct"] for x in a.attempts))


if __name__ == "__main__":
    unittest.main()
