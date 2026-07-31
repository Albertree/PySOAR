# -*- coding: utf-8 -*-
"""ARBOR operator body: observe (procedural LTM leaf). focus_solver 분리."""
from __future__ import annotations
import json, os, sys
from collections import Counter
from arbor.soar import Agent, Cond, Action, Production
from arbor.expr_solver import build_arckg, _load_value, _tup
from arbor.perception.nav import _op_arg, _focus_group, _load_props


def _close_observation_if_done(ag, sid, just_observed):
    """이 계층 관측이 끝났으면 관측→비교 국면 전환을 세운다: (sid ^observed yes) + 비교 agenda.

    **왜 body 인가**: 매처가 결합 부정을 지원하지 않아(`soar/production.py:122` 가 부정 조건을
    각각 독립 검사) "모든 focus 가 seen" 을 규칙 조건으로 쓸 수 없다. 규칙으로 표현 불가능한
    판정이라 body 가 맡는다 (§5 절차로 사용자 승인).

    **`just_observed` 가 필수인 이유**: `elaborate()`(agent.py:257,260)는 operator body 를
    `settle` **앞에서** 실행한다 → 이 함수가 도는 시점에 `apply*observe` 의 `(<f> ^seen yes)` 는
    아직 WM 에 없다. 빼먹으면 마지막 노드를 관측해도 "미관측 1개 남음" 으로 읽혀 ^observed 가
    영영 안 서고 관측 국면에서 무한 반복한다.

    이미 서 있으면(재진입) 아무것도 하지 않는다 — agenda 가 두 번 깔리는 것을 막는다."""
    if ag.wm.contains(sid, "observed", "yes"):
        return False
    group = _focus_group(ag, sid)
    unseen = [n for n in group
              if n != just_observed and not ag.wm.contains(n, "seen", "yes")]
    if unseen:
        return False
    ag.wm.add(sid, "observed", "yes")
    _build_agenda(ag, sid, group)
    return True


def _keep_parent_cursor(ag, sid, node):
    """관측 대상의 부모를, 그 부모를 ^focus 로 가진 goal 의 ^cursor 로 세운다 — 하강해도 소속
    path 가 상위 계층에 남아 대시보드 attention 마커(POINTER: focus/level/cursor/cmp-active,
    debugger/dashboard.py:412)로 보인다. 로직 소비자는 없고 시각화 전용이지만 §2-5 상 유지한다.
    (구 select.py 의 '(B) 상위 level cursor 유지' 를 그대로 옮긴 것.)"""
    idx = ag.kg.get("idx") if getattr(ag, "kg", None) else None
    par = idx["parent"].get(node) if (idx and node) else None
    if par is None:
        return
    pgoal = next((i for (i, a, v) in ag.wm if a == "focus" and v == par), None)
    if pgoal is None:
        return
    for (i, a, v) in list(ag.wm):
        if i == pgoal and a == "cursor":
            ag.wm.remove(i, a, v)
    ag.wm.add(pgoal, "cursor", par)


def _op_observe(ag):
    """관측 커서 ^focus 가 가리키는 **단 하나**의 노드를 관측한다 (형제 곁다리 로드 없음 — 사용자
    교정: 관측된 것끼리만 compare 대상). 관측 후 이 계층이 전부 관측됐으면 ^observed + 비교
    agenda 를 세워 비교 국면으로 넘긴다(`_close_observation_if_done`)."""
    idx, sid = ag.kg["idx"], ag.stack[-1].id
    f = _op_arg(ag)
    if f is None:
        # arg(대상) 미정 → 관측할 것이 없다. **이 분기는 방어적 코드일 뿐, "이미 전부 관측된
        # 상태로 진입"(재하강 등)을 실제로 처리하지 못한다**: Task 7 이후 propose*observe 는
        # unseen focus 노드가 있어야만 후보를 내므로, 전부 ^seen 이면 애초에 후보가 0개라 이
        # operator 자체가 선택되지 않아 이 body 가 돌지 않는다 — 국면전환 없이 상태-무변화 →
        # impasse → 하위 계층으로 하강해 버린다(실측: move/objc/flip/rota/easy 136개 태스크에서
        # 이 분기 도달 0회). 그래도 남겨두는 건 저렴한 보험 — ^seen 은 ARCKG 전역 노드 id 에
        # 찍히고 결코 지워지지 않으므로, 훗날 같은 계층에 재진입하는 경로가 생기면 그때는
        # 실제로 여기가 걸린다.
        _close_observation_if_done(ag, sid, None)
        return
    node, lvl = idx["nodes"][f], idx["level"][f]
    if lvl == "pixel":
        # PIXEL 은 색+좌표뿐이고 hypothesize 가 grid 를 직접 읽으므로 **픽셀 property 를 WM 에 안 올린다**.
        # 성능: 큰 격자(예 196 픽셀)를 커서로 하나씩 훑으면 WM 폭증+naive rematch 로 매우 느려짐 →
        # focus 픽셀 전부를 한 번에 seen 표시(bulk)해 관측을 O(1) 로. (개별 관측 정보는 어차피 안 씀.)
        for p in _focus_group(ag, sid):
            ag.wm.add(p, "seen", "yes")
        _keep_parent_cursor(ag, sid, f)
        _close_observation_if_done(ag, sid, f)
        return
    _load_props(ag, f, node, lvl)               # ^property = {type + to_json + 아티팩트 슬롯}
    for edge, c in idx["edges"][f]:
        ag.wm.add(f, edge, c)                   # 자식 존재(ref) — edge(구조)는 property 밖 그대로
    _keep_parent_cursor(ag, sid, f)
    _close_observation_if_done(ag, sid, f)


def _imbalance_goal(group, props, key):
    """A FLAT presence-dict property (value -> bool), e.g. roles={input:T, output:F},
    where ONE member differs from the majority -> that member is incomplete; return
    what it is missing. Non-flat / non-bool dicts (nested grid props) -> skip (None)."""
    dicts = [props[m][key] for m in group]
    if not all(isinstance(d, dict) and all(isinstance(v, bool) for v in d.values())
               for d in dicts):
        return None
    sigs = {m: tuple(sorted(props[m][key].items())) for m in group}
    cnt = Counter(sigs.values())
    if len(cnt) < 2:
        return None
    majority = dict(cnt.most_common(1)[0][0])
    for m in group:
        if sigs[m] != cnt.most_common(1)[0][0]:
            mind = props[m][key]
            missing = [sk for sk, sv in majority.items() if sv and not mind.get(sk)]
            return {"minority": m, "missing": missing[0] if missing else "?"}
    return None


def _build_agenda(ag, sid, group):
    """관측 끝난 계층의 비교 목록을 **WM 에 선언적으로** 깐다 (Python 리스트 아님 — 프로세스가
    고정 스크립트가 아니라 *규칙이 소비하는 WM 구조*가 되도록). 각 비교 = (S ^cmp <cid>) 마커 +
    (<cid> ^kind ..)(^order i)[+ arg WME]. (S ^cmp-active <첫>) = 커서. compare 규칙이 하나씩 소비.
    무엇을 비교할지는 ARCKG level 구조로 지각(perception): peers / within / cross / predict.
      PAIR : peers — 관측된 pair 들 비교 → 불균형(결핍 역할) 발견
      GRID : 훈련 pair 별 within(G0↔G1) → cross(입력·변화·출력 삼중쌍) → predict
      OBJECT: 각 train pair 의 G0-objects ↔ G1-objects 대응(match, score 순위)."""
    idx = ag.kg["idx"]; lvls, par = idx["level"], idx["parent"]
    kind = lvls[group[0]] if group else None
    specs = []                                          # (cid, kind, order)
    if kind == "pair" and len(group) >= 2:
        cid = f"{sid}.cmp:peers"
        for m in group:
            ag.wm.add(cid, "member", m)                 # arg: 비교할 pair 들 (WM 에 선언적)
        specs.append((cid, "peers", 0))
    elif kind == "grid":
        bypair = {}
        for g in group:
            bypair.setdefault(par[g], []).append(g)
        train = sorted(p for p, gs in bypair.items() if len(gs) >= 2)   # G0·G1 다 있는 훈련 pair
        order = 0
        for p in train:
            g0, g1 = sorted(bypair[p])
            cid = f"{sid}.cmp:within.{p.split('.')[-1]}"
            ag.wm.add(cid, "g0", g0); ag.wm.add(cid, "g1", g1); ag.wm.add(cid, "pair", p)
            specs.append((cid, "within", order)); order += 1
        if len(train) >= 2:
            for which in ("input", "change", "output"):
                cid = f"{sid}.cmp:cross.{which}"
                ag.wm.add(cid, "which", which)
                for p in train:
                    ag.wm.add(cid, "pair", p)
                specs.append((cid, "cross", order)); order += 1
        # (골조 정정 2026-07-16) predict 마커 제거 — compare 는 비교만. 답 예측/판정은 hypothesize 로.
        if train:
            ag.wm.add(sid, "to-hypothesize", "yes")         # within/cross 비교 끝나면 GRID hypothesize 발화

    elif kind == "object":
        # OBJECT: G0→G1 transformation 은 **한 PAIR 안**에서 찾는다 (사용자 교정 2026-07-10).
        # inter-PAIR object 비교(P1 의 G0×P2 의 G1 매칭 등)는 **하지 않는다** — 변환은 pair 마다
        # 그 pair 의 G0-objs ↔ G1-objs 대응만 본다(부하 O(n²)→피함).
        # (Task 3a, 2026-07-19) grid `within` 분기처럼 **G0·G1 둘 다 있는 모든 train pair** 를 찾아
        # pair 마다 cmp:match 를 하나씩 깐다 — 각 pair 의 `E_G0Oi-G1Oj` object 관계가 WM 에 남는다.
        bygrid, bypair = {}, {}
        for o in group:
            bygrid.setdefault(par[o], []).append(o)             # object → 그 grid
        for g in bygrid:
            bypair.setdefault(par[g], []).append(g)             # grid → 그 pair
        train = sorted(pp for pp, gs in bypair.items() if len(gs) >= 2)   # G0·G1 다 있는 pair
        order = 0
        for p in train:
            g0, g1 = sorted(bypair[p])
            cid = f"{sid}.cmp:match.{p.split('.')[-1]}"
            ag.wm.add(cid, "g0", g0); ag.wm.add(cid, "g1", g1); ag.wm.add(cid, "pair", p)
            specs.append((cid, "match", order)); order += 1
        if train:
            ag.wm.add(sid, "to-hypothesize", "yes")             # match 끝나면 hypothesize 발화(OBJECT 만)
    elif kind == "pixel":
        # PIXEL: GRID.pixels 를 G0·G1 로 나눠 **G0-pixels ↔ G1-pixels 교차 비교**(cross-grid 우선 —
        # grid 내부 pixel 끼리보다). object match 와 동형, 단위만 pixel. 같은 좌표끼리 kg_compare →
        # color/coord COMM/DIFF 만(**delta·크기비교 없음**; 좌표차 표현은 별도 단계). (사용자 2026-07-10)
        # (Task 1, 2026-07-19) focus group 의 pixel 만 쓰면 pxmatch 가 **그 pair 하나**로 묶인다 — grid
        # `within` 분기처럼 idx 구조에서 **G0·G1 둘 다 있는 모든 train pair** 를 찾아 pair 마다 하나씩
        # 깐다. idx["pixels"] 에 모든 pair 의 pixel 이 이미 있고 `_compare_pixels` 가 focus 와 무관하게
        # idx 를 직접 읽으므로, focus 확장 없이 그 pair 의 g0/g1 grid id 만 넘기면 된다.
        bygrid = {}
        for px in group:
            bygrid.setdefault(par[px], []).append(px)           # pixel → 그 GRID
        bypair = {}
        for g in bygrid:
            bypair.setdefault(par[g], []).append(g)             # GRID → 그 PAIR
        train = sorted(p for p, gs in bypair.items() if len(gs) >= 2)   # G0·G1 다 있는 훈련 pair
        order = 0
        for p in train:
            g0, g1 = sorted(bypair[p])
            cid = f"{sid}.cmp:pxmatch.{p.split('.')[-1]}"
            ag.wm.add(cid, "g0", g0); ag.wm.add(cid, "g1", g1)
            specs.append((cid, "pxmatch", order)); order += 1
        if train:
            ag.wm.add(sid, "to-hypothesize", "yes")             # pxmatch 끝나면 hypothesize(PIXEL) 발화
    for cid, k, order in specs:
        ag.wm.add(sid, "cmp", cid)                       # 계층 아래 비교 목록(선언적)
        ag.wm.add(cid, "kind", k)
        ag.wm.add(cid, "order", str(order))
    if specs:
        ag.wm.add(sid, "to-compare", "yes")     # compare(arg 없이) 제안 → SELECT 가 cmp-active 세움
    else:
        ag.wm.add(sid, "compared", "yes")       # 비교 없음(object/단일) → 하강/정지
