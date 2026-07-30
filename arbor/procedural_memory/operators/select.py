# -*- coding: utf-8 -*-
"""ARBOR operator body: select (procedural LTM leaf). compare 의 arg 선택 전용."""
from __future__ import annotations


def _op_select(ag):
    """**arg-선택 substate 의 operator — 이제 compare 전용.** compare 가 arg 없이 propose 되어
    걸린 impasse 를 푼다: superstate 의 다음 미완료 비교(order 순 첫)를 골라 ^cmp-active 를
    세운다. 그러면 super 의 compare 가 그 arg 로 apply 가능해져 impasse 가 해소되고 substate 는
    fold 된다.

    observe 는 더 이상 여기를 거치지 않는다 — arg 가 operator 에 실려(`(<o> ^node <f>)`)
    preference 가 DECIDE 에서 고른다. 관측 국면 종료(^observed + agenda)는 observe body 소관
    (`observe._close_observation_if_done`). compare 도 같은 방식으로 옮기는 것이 후속 작업이다."""
    sid = ag.stack[-1].id                                        # 현재 = arg-선택 substate
    sup = next((v for (i, a, v) in ag.wm if i == sid and a == "superstate"), None)
    pend = [(int(next(v for (i2, a2, v) in ag.wm if i2 == cid and a2 == "order")), cid)
            for (i, a, cid) in ag.wm if i == sup and a == "cmp"
            and not ag.wm.contains(cid, "done", "yes")]
    if pend:
        pend.sort(); ag.wm.add(sup, "cmp-active", pend[0][1])
    else:
        ag.wm.add(sup, "compared", "yes")
    ag.wm.add(sid, "selected", "yes")                            # 이 substate 는 대상 정함 → retract → pop
