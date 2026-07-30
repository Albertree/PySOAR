# TIE impasse 처리 + preference 규칙 범주 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** operator 의 arg("무엇을 observe 할 것인가")를 Python(`select` body 의 `sorted()[0]`)이 아니라 **규칙과 preference** 가 정하게 만든다.

**Architecture:** ① `ArborAgent.run` 이 TIE/CONFLICT/CONSTRAINT-FAILURE impasse 를 substate 로 정직하게 처리하도록 고친다(지금은 죽는다). ② `arbor/procedural_memory/preference_rules/*.json` 규칙 범주를 신설하고 loader 가 production 규칙과 함께 로드한다. ③ 그 위에서 `propose*observe` 가 미관측 focus 노드마다 후보를 내고(`(<o> ^node <f>)`), blanket indifferent 규칙 + 커널의 정렬 기반 `indifferent-selection --first` 가 하나를 고른다. 결과적으로 `select` operator 와 arg-substate 4-cycle 왕복이 observe 경로에서 사라진다.

**Tech Stack:** Python 3.11+ · 표준 라이브러리만 · `unittest` (실행은 `python -m pytest -q` 또는 `python -m unittest`) · 외부 의존 없음

**설계 근거(정본):** [docs/superpowers/specs/2026-07-30-tie-preference-design.md](../specs/2026-07-30-tie-preference-design.md)

## Global Constraints

- **작업 브랜치 `seokki-refactor`.** 다른 브랜치로 옮기지 않는다.
- **모든 명령은 repo 루트 `/Users/sir_k/Desktop/PySOAR` 에서 실행한다.**
- **주 게이트: `python -m debugger.score move` → `SCORE: 60/60`.** 매 커밋 전에 통과해야 한다.
- **`debugger.score` 는 캐시를 쓰지 않는다**(`score_dataset(use_cache=False)` 기본). 별도 캐시 삭제 불필요.
- **새 operator / 새 DSL / 새 ARCKG property 를 만들지 않는다** (ARBOR_HARNESS §1-1). 이 계획에 없는 것을 추가해야 할 것 같으면 **멈추고 사용자에게 제안한다**(§5 절차).
- **결정성**(§2-6): 결과에 영향 주는 반복은 정렬된 것만 쓴다. `set.pop()`·`next(iter(set))` 금지. `wm.matching()`/`wm.__iter__` 는 이미 정렬돼 있다.
- **커밋은 코드 실행·검증이 끝난 뒤에 한다.** 테스트를 돌리지 않은 커밋은 만들지 않는다.
- 커밋 메시지 말미에 `Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>` 를 붙인다.
- 한국어 주석 관례를 따른다(주변 코드와 동일한 밀도·어조).

## 용어

- **goal / substate** — `ArborAgent.run` 은 커널 `step()` 과 달리 **항상 `self.ag.stack[-1]` 하나만** 결정한다(`arbor/agent.py:354`).
- **operator 객체** — `(<o> ^name observe)` 같은 증강을 가진 gensym id(`O1`,`O2`,…). preference 규칙은 이 증강으로 후보를 잡는다 (커널이 acceptable preference 를 WME 로 물질화하지 않기 때문 — spec §2-5).
- **`_pending_onc`** — 2-사이클 ONC 감지용 `{goal_id: (op_name, kind)}`.

## File Structure

| 파일 | 책임 | Task |
|---|---|---|
| `arbor/procedural_memory/preference_rules/__init__.py` | 패키지 마커 + 범주 설명 | 1 |
| `arbor/procedural_memory/preference_rules/observe.json` | observe 후보 선택 지식(search control) | 1 |
| `arbor/procedural_memory/loader.py` | production + preference 두 폴더를 하나의 `PRODUCTIONS` 로 로드 | 1 |
| `tests/test_preference_rules.py` | loader 가 preference 규칙·`referent` 를 보존하는가 | 1 |
| `arbor/agent.py` | run 루프: fold 추출 · TIE substate 생성 · TIE 0-후보 처리 · referent 트레이스 | 2,3,4,5 |
| `tests/test_tie_substate.py` | TIE 처리 전체(생성·해소·정직한 종료·진동 없음·fold) | 3,4 |
| `debugger/reports/dashboard.py` | rules 패널에 `referent` 노출 (§2-5) | 5 |
| `arbor/procedural_memory/operators/observe.py` | 관측 + **관측종료 감지**(② 이관) + 상위 cursor | 6,7 |
| `arbor/procedural_memory/operators/select.py` | (B)(A) 분기 제거 — compare 전용으로 축소 | 6,7 |
| `arbor/perception/nav.py` | `_op_arg` — 선택된 operator 의 `^node` | 7 |
| `arbor/procedural_memory/production_rules/observe.json` | propose/apply 에 arg(`^node`) | 7 |

---

# Phase 1 — 인프라 (행동 보존)

Phase 1 이 끝나면 `move` 점수와 step 수가 **한 바이트도 바뀌지 않는다**. 실제 run 경로에서는 후보가 1개라 TIE 분기에 도달하지 않고, 단위 테스트로만 실행된다. 이것을 숨기지 않는다 — Phase 1 의 가치는 Phase 2 의 선행 조건을 세우는 것이다.

---

### Task 1: preference_rules/ 범주 신설 + loader 확장

**Files:**
- Create: `arbor/procedural_memory/preference_rules/__init__.py`
- Create: `arbor/procedural_memory/preference_rules/observe.json`
- Modify: `arbor/procedural_memory/loader.py:20` (상수), `arbor/procedural_memory/loader.py:38-50` (`load_rules`)
- Test: `tests/test_preference_rules.py`

**Interfaces:**
- Consumes: 없음 (첫 task)
- Produces: `load_rules(rules_dir: str = _RULES_DIR, pref_dir: str = _PREF_DIR) -> tuple[list[Production], dict[str, str]]` — 반환 시그니처는 기존과 동일. 모듈 상수 `PRODUCTIONS: list[Production]`, `OP_DOCS: dict[str, str]` 도 그대로. 새 규칙 이름 `"prefer*observe*order-indifferent"` 가 `PRODUCTIONS` 에 포함된다.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

Create `tests/test_preference_rules.py`:

```python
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
```

- [ ] **Step 2: 실패를 확인한다**

Run: `python -m unittest tests.test_preference_rules -v`
Expected: 5개 중 최소 3개 FAIL — `StopIteration` (`prefer*observe*order-indifferent` 없음) 및 `AssertionError`. `test_production_rules_still_load` 는 PASS (기존 동작).

- [ ] **Step 3: preference_rules 패키지를 만든다**

Create `arbor/procedural_memory/preference_rules/__init__.py`:

```python
# -*- coding: utf-8 -*-
"""ARBOR preference_rules — operator **선택 지식**(search control) 규칙 범주.

propose/apply(`production_rules/`)가 "무엇이 후보인가"를 정한다면, 여기는 "여러 후보 중
무엇을 먼저 하는가"를 정한다. 커널에는 둘 다 그냥 `Production` 이고, 차이는 RHS 의 preference
기호뿐이다:

    propose    ⇒ (<s> ^operator <o> +)          acceptable — "후보다"
    preference ⇒ (<s> ^operator <o1> >)         best
                 (<s> ^operator <o1> > <o2>)    better  (referent 필요)
                 (<s> ^operator <o1> -)         reject  — "후보에서 빼라"
                 (<s> ^operator <o1> = <o2>)    indifferent — "아무거나"

**operator 종류에 매이지 않는다.** `(<o> ^node <f>)` 만 있으면 어떤 operator 에도 적용되는
범용 지식이므로 operator 파일 밑이 아니라 이 별도 범주에 둔다.

규칙 작성 시 지켜야 할 것 (근거: spec §2-5):
  ① **상태 `<s>` 를 조건에 바인딩한다.** 액션에만 있으면 gensym 이 새 id 를 만들어 엉뚱한
     곳에 preference 가 걸린다.
  ② **후보는 `(<s> ^operator <o>)` 로 못 잡는다.** 이 커널은 acceptable preference 를 WME 로
     물질화하지 않는다(`soar/agent.py:179` 가 instantiation 에서 읽는다). operator **객체
     증강**(`(<o> ^name ...)`, `(<o> ^node <f>)`)으로 잡는다.
  ③ 판단 근거는 `<o> ^node <f>` 로 arg 를 꺼낸 뒤 `<f>` 의 ARCKG property·relation 으로 내려간다.

매처는 equality + negation 만 지원한다 — 비교 술어(`<`,`>`,`<>`)도 결합 부정도 없다
(`soar/production.py`). 순서 지식은 커널의 정렬 기반 `indifferent-selection --first` +
blanket indifferent 규칙으로 표현한다.
"""
```

- [ ] **Step 4: 첫 preference 규칙을 쓴다**

Create `arbor/procedural_memory/preference_rules/observe.json`:

```json
{
  "operator": "observe",
  "doc": "observe 후보 선택 지식 — 관측 순서는 결과에 영향이 없다(어느 것을 먼저 봐도 얻는 정보가 같다). 따라서 후보들끼리 indifferent 로 선언하고, 커널의 결정적 indifferent-selection --first 가 정렬순 첫 후보(=노드 id 가 낮은 것)를 고르게 한다.",
  "prefer": [
    {
      "name": "prefer*observe*order-indifferent",
      "order": 100,
      "conditions": [
        {"id": "<s>", "attr": "to-observe", "value": "yes", "negated": false},
        {"id": "<o1>", "attr": "name", "value": "observe", "negated": false},
        {"id": "<o2>", "attr": "name", "value": "observe", "negated": false}
      ],
      "actions": [
        {"id": "<s>", "attr": "operator", "value": "<o1>", "pref": "=", "referent": "<o2>"}
      ]
    }
  ]
}
```

> `<o1>` 과 `<o2>` 에 `≠` 제약이 없어 자기쌍 `(S ^operator O1 = O1)` 도 생기지만 무해하다:
> 후보가 ≤1 이면 `run_preference_semantics` 가 indifferent 단계 **전에** exit point 1 로 빠지고
> (`arbor/soar/decide.py:93`), 후보가 ≥2 일 때 `binary_indiff(a,b)` 는 `a≠b` 쌍만 조회한다
> (`arbor/soar/decide.py:157`). 매처에 `≠` 술어가 없으므로 이 형태가 유일한 표현이기도 하다.

- [ ] **Step 5: loader 를 확장한다**

Modify `arbor/procedural_memory/loader.py`. 파일 상단 docstring 을 다음으로 교체:

```python
# -*- coding: utf-8 -*-
"""procedural_memory.loader — JSON 실물 규칙 → 커널 Production 리스트 로더.

두 범주를 하나의 `PRODUCTIONS` 로 합쳐 커널에 넘긴다:
  · `production_rules/<operator>.json` — operator propose/apply ("무엇이 후보인가")
  · `preference_rules/<operator>.json` — operator 선택 지식 ("여러 후보 중 무엇을 먼저")

커널에는 둘 다 그냥 `Production` 이고 차이는 RHS 의 preference 기호뿐이라, 합쳐도 의미가
섞이지 않는다. operator 실행 body 는 `procedural_memory/operators/` 에 있고 규칙의 operator
이름으로 결선된다.

`order` 필드로 원본 리스트 순서를 정확히 보존 → 대시보드 rules 패널 동일. preference 규칙은
100+ 를 써서 뒤쪽에 모이는데, 이는 **표시용일 뿐**이다 — preference 해소는
`run_preference_semantics` 가 활성 instantiation 전부를 모아 처리하므로 규칙 순서와 무관하다.
"""
```

`_RULES_DIR` 정의 바로 아래에 `_PREF_DIR` 를 추가한다:

```python
_RULES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "production_rules")
_PREF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preference_rules")
```

`load_rules` 를 다음으로 교체:

```python
def load_rules(rules_dir: str = _RULES_DIR, pref_dir: str = _PREF_DIR):
    """production_rules/*.json + preference_rules/*.json → (PRODUCTIONS 리스트, OP_DOCS 딕셔너리).

    PRODUCTIONS 는 각 규칙의 `order` 로 정렬해 원본 순서를 재현한다. OP_DOCS 는
    **production_rules 의 doc 만** 담는다 — preference 파일도 같은 operator 키를 갖지만
    그것으로 operator 설명을 덮어쓰면 대시보드가 propose/apply 설명을 잃는다."""
    ordered, op_docs = [], {}
    for path in sorted(glob.glob(os.path.join(rules_dir, "*.json"))):
        spec = json.load(open(path, encoding="utf-8"))
        if spec.get("doc"):
            op_docs[spec["operator"]] = spec["doc"]
        for entry in spec.get("propose", []) + spec.get("apply", []):
            ordered.append(_rule(entry))
    for path in sorted(glob.glob(os.path.join(pref_dir, "*.json"))):
        spec = json.load(open(path, encoding="utf-8"))
        for entry in spec.get("prefer", []):
            ordered.append(_rule(entry))
    ordered.sort(key=lambda t: t[0])
    return [p for _, p in ordered], op_docs
```

- [ ] **Step 6: 테스트가 통과하는지 확인한다**

Run: `python -m unittest tests.test_preference_rules -v`
Expected: `Ran 5 tests ... OK`

- [ ] **Step 7: 행동이 보존됐는지 확인한다**

새 규칙이 추가됐지만 후보가 1개라 indifferent 는 무동작이어야 한다.

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60  (...s)` — FAIL 목록 없음

Run: `python -m pytest -q`
Expected: 기존 테스트 전부 통과 (실패 0). 일부 skip 은 정상(`test_select.py` 등 외부 경로 의존).

- [ ] **Step 8: 커밋**

```bash
git add arbor/procedural_memory/preference_rules arbor/procedural_memory/loader.py tests/test_preference_rules.py
git commit -m "$(cat <<'EOF'
feat(preference): preference_rules 규칙 범주 신설 + loader 확장

operator 선택 지식(search control)을 production_rules 와 분리된 범주로 둔다.
커널에는 둘 다 Production 이고 RHS preference 기호만 다르므로 하나의 PRODUCTIONS
로 합친다. referent(이항 preference)는 loader 가 이미 읽고 있어 스키마 확장 0.

첫 규칙 prefer*observe*order-indifferent = "관측 순서는 결과에 영향 없다".
후보가 1개인 현재는 무동작(indifferent 는 후보 ≥2 에서만) — 행동 보존.

move 60/60 유지.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 2: `_fold_and_resume` 추출 (행동 보존 리팩터)

TIE substate 도 arg-substate 와 똑같이 "impasse 가 풀리면 제거하고 같은 사이클에 부모를 재개" 해야 한다. 지금 그 코드는 `run()` 안에 인라인으로 있어 재사용할 수 없다. **먼저 순수 추출**해 행동 보존을 확인한 뒤 Task 4 에서 재사용한다.

**Files:**
- Modify: `arbor/agent.py:408-445` (인라인 fold 블록 → 메서드 호출), `arbor/agent.py` (새 메서드 추가)

**Interfaces:**
- Consumes: 없음
- Produces: `ArborAgent._fold_and_resume(self, goal, reason: str) -> bool` — substate 를 제거하고 같은 사이클에 superstate 의 operator 를 재선택·적용한다. 반환 `True`=run 계속 / `False`=run 루프 `break`. `reason` 은 트레이스 라벨에만 쓰인다("arg 확보", "preference 확보").

- [ ] **Step 1: 새 메서드를 추가한다**

`arbor/agent.py` 의 `_open_arg_substate` 정의 **바로 앞**에 추가한다:

```python
    def _fold_and_resume(self, goal, reason):
        """substate 를 제거(folded)하고 **같은 사이클**에 superstate 의 operator 를 재선택·적용한다.
        독립 pop 사이클이 없다 — 원본 SOAR 에서 substate 제거는 부모 슬롯이 풀리는 DECIDE 에
        folded 되고 부모의 apply 는 그 사이클에 일어난다.

        arg-substate(select 이 ^cursor/^cmp-active 를 세워 impasse 해소)와 TIE substate
        (substate 안 preference 규칙이 부모에 preference 를 올려 해소) 양쪽이 공유한다.
        `reason` 은 트레이스 라벨용. 반환 True=run 계속 / False=run 루프 break."""
        sup = self.ag.stack[-2] if len(self.ag.stack) >= 2 else None
        self.emit("decide", "substate",
                  f"impasse 해소({reason}) → substate {goal.id} 제거(folded) · "
                  f"superstate {sup.id if sup else '?'} 재개")
        self.ag.remove_substates_below(max(len(self.ag.stack) - 2, 0))
        if sup is None:
            self.emit("apply", "phase", f"cycle {self.cycle} — APPLY (비어 있음)")
            self._emit_output()
            return True
        slot2 = self.ag.collect_operator_prefs(sup.id)
        imp2, cands2 = run_preference_semantics(slot2)
        if imp2.name == "NONE" and len(cands2) == 1:
            op2 = cands2[0]
            self.ag._install_operator(sup, op2)
            n2 = self.ag.operator_name(op2)
            self.emit("decide", "op-select",
                      f"({sup.id} ^operator {op2}) [name={n2}] — {reason} 후 재개",
                      highlight=[str(op2)])
            st = self._apply_operator(sup, op2, n2)
            if st == "onc_arg":
                self._pending_onc[sup.id] = (n2, "arg")
                self._emit_output()
            elif st == "onc_descend":
                self._pending_onc[sup.id] = (n2, "descend")
                self._emit_output()
            elif not self._after_apply(st):
                return False
        else:
            self.emit("apply", "phase", f"cycle {self.cycle} — APPLY (비어 있음)")
            self._emit_output()
        return True
```

- [ ] **Step 2: 인라인 블록을 호출로 바꾼다**

`arbor/agent.py:408-445` 의 `elif imp.name == "NONE" and len(cands) == 0:` 블록에서, `if selfor is not None:` 아래의 인라인 fold 코드 전체(`# ── A안 FOLD:` 주석부터 그 블록 끝 `continue` 까지)를 다음으로 교체:

```python
                if selfor is not None:
                    # ── A안 FOLD: arg 확보로 super 의 impasse 해소 → substate 제거(DECIDE)하고
                    #     **같은 사이클**에 super operator 를 재선택·적용(APPLY). _fold_and_resume 공용. ──
                    if not self._fold_and_resume(goal, "arg 확보"):
                        break
                    continue
```

- [ ] **Step 3: 행동 보존을 확인한다 (이 task 의 테스트)**

순수 추출이므로 **step 수까지 동일**해야 한다.

Run:
```bash
python -m debugger.score move
```
Expected: `SCORE: 60/60`

Run (트레이스 길이 동일 확인):
```bash
PYTHONPATH=. python3 -c "
from env.dataset import list_tasks, load_task
from arbor.agent import build_agent
from arbor.trace.sink import NullSink
t = load_task([p for i,p in list_tasks('move') if i=='move000a'][0])
a = build_agent(t,'move000a'); a.run(sink=NullSink(), max_cycles=500)
print('cycles=', a.cycle, 'correct=', [x['correct'] for x in a.attempts])
"
```
Expected: `cycles= 176 correct= [True]`

> 176 은 이 계획 작성 시점의 실측값이다. 다르게 나오면 **추출이 행동을 바꾼 것**이므로 커밋하지 말고 되돌린다.

Run: `python -m pytest -q`
Expected: 실패 0

- [ ] **Step 4: 커밋**

```bash
git add arbor/agent.py
git commit -m "$(cat <<'EOF'
refactor(agent): fold 로직을 _fold_and_resume 으로 추출

arg-substate 의 인라인 fold(제거 후 같은 사이클에 부모 재선택·적용)를 메서드로
뽑는다. TIE substate 도 같은 처리가 필요해 재사용 대상이 된다.

순수 추출 — 행동 보존(move 60/60, move000a 176 cycle 동일).

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: TIE / CONFLICT / CONSTRAINT-FAILURE → substate 생성

**Files:**
- Modify: `arbor/agent.py:454-459` (`else: 미처리, 종료` 분기), `arbor/agent.py` (새 메서드)
- Test: `tests/test_tie_substate.py`

**Interfaces:**
- Consumes: `ArborAgent._fold_and_resume` (Task 2) — 이 task 에선 안 쓰고 Task 4 에서 쓴다.
- Produces: `ArborAgent._open_impasse_substate(self, goal, imp, cands) -> Goal` — 커널 `create_substate` 로 impasse substate 를 만들고 트레이스를 방출한 뒤 그 `Goal` 을 반환한다.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

Create `tests/test_tie_substate.py`:

```python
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
```

- [ ] **Step 2: 실패를 확인한다**

Run: `python -m unittest tests.test_tie_substate -v`
Expected: `test_tie_creates_substate_with_items` FAIL — `AssertionError: TIE 인데 substate 가 안 생겼다`. `test_tie_does_not_kill_the_run` 도 FAIL (`a.cycle == 1`, run 이 첫 사이클에 break).

- [ ] **Step 3: `_open_impasse_substate` 를 추가한다**

`arbor/agent.py` 의 `_fold_and_resume` 정의 **바로 앞**에 추가:

```python
    def _open_impasse_substate(self, goal, imp, cands):
        """TIE / CONFLICT / CONSTRAINT-FAILURE → impasse substate 생성.

        커널 `create_substate`(soar/agent.py:204)가 ^impasse·^choices·^attribute·^item·
        ^item-count 를 설치한다 — 커널 수정 0. 후보들은 ^item 으로 substate 에 노출되어
        그 안의 preference 규칙이 부모에 preference 를 올릴 수 있다(SOAR 정석; 커널 테스트
        tests/test_agent.py::tie_resolve_productions 가 쓰는 패턴).

        중복 생성 가드는 두지 않는다: run 은 항상 stack[-1] 하나만 결정하므로(§run) substate 가
        존재하는 동안 그 부모의 impasse 가 다시 결정될 경로가 없다. 진짜 위험인 fold↔TIE 진동은
        '부모가 decidable 할 때만 fold' 로 막는다 (_fold_and_resume 호출부)."""
        sub = self.ag.create_substate(goal, imp, "operator", list(cands))
        word = next((v for (_i, _a, v) in self.ag.wm.matching(identifier=sub.id, attr="impasse")),
                    imp.name.lower())
        self.emit("decide", "substate",
                  f"substate {sub.id} 생성 · {word} impasse @ {goal.id} "
                  f"(후보 {len(cands)}개를 가를 preference 가 없음)",
                  highlight=[f"({sub.id} ^superstate {goal.id})",
                             f"({sub.id} ^impasse {word})"]
                            + [f"({sub.id} ^item {c})" for c in cands])
        return sub
```

- [ ] **Step 4: run 루프의 죽는 분기를 바꾼다**

`arbor/agent.py:454-459` 의 마지막 `else:` 블록을 다음으로 교체:

```python
            elif imp.name in ("TIE", "CONFLICT", "CONSTRAINT_FAILURE"):
                # 후보가 여럿인데 가릴 preference 지식이 없다 → 정직한 impasse substate.
                # (예전엔 여기서 run 이 죽어, 모든 규칙이 '후보 1개' 가 되도록 쓰여야 했다.)
                self._open_impasse_substate(goal, imp, cands)
                self.emit("apply", "phase", f"cycle {self.cycle} — APPLY (비어 있음 · 새 substate)")
                self.emit("apply", "op-apply", "새 substate — 이 사이클 apply 는 비어 있음")
                self._emit_output()
            else:
                self.emit("decide", "substate",
                          f"impasse {imp.name} (candidates={list(cands)}) — 미처리, 종료")
                self._emit_output()
                break
```

- [ ] **Step 5: 테스트가 통과하는지 확인한다**

Run: `python -m unittest tests.test_tie_substate -v`
Expected: `Ran 2 tests ... OK`

- [ ] **Step 6: 행동 보존을 확인한다**

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60`

Run: `python -m pytest -q`
Expected: 실패 0

- [ ] **Step 7: 커밋**

```bash
git add arbor/agent.py tests/test_tie_substate.py
git commit -m "$(cat <<'EOF'
feat(agent): TIE/CONFLICT/CONSTRAINT-FAILURE 를 impasse substate 로 처리

지금까지 run 은 후보가 2개 이상이면 "미처리, 종료" 로 죽었다(agent.py:454).
그래서 모든 규칙이 후보 1개가 되도록 작성돼야 했고, arg 는 select body 의
Python 이 골랐다. hypothesize.py:97 에 같은 벽에 부딪힌 기록이 남아 있다
(recolor-rel 마다 operator 제안 → TIE → move000a 0/60).

이제 커널 create_substate 로 ^impasse/^choices/^item/^item-count 를 갖춘
substate 를 만든다 — 커널 수정 0. 후보 1개인 현행 규칙에서는 도달하지 않아
행동 보존(move 60/60).

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 4: TIE substate 의 0-후보 처리 — fold 또는 정직한 종료

TIE substate 가 만들어진 다음 사이클, run 은 그 substate 를 결정한다. 그 안에 operator 가 없으면 후보 0개가 되어 **지금 코드는 SNC 로 보고 한 계층 하강한다.** 하강은 의미가 다르므로(동급 후보 선별 ≠ 계층 정보 부족) 막아야 한다.

**Files:**
- Modify: `arbor/agent.py` (`elif imp.name == "NONE" and len(cands) == 0:` 블록 — `selfor` 분기 뒤, SNC 하강 앞)
- Test: `tests/test_tie_substate.py` (추가)

**Interfaces:**
- Consumes: `ArborAgent._fold_and_resume(goal, reason) -> bool` (Task 2), `ArborAgent._open_impasse_substate` (Task 3)
- Produces: 없음 (run 루프 내부 분기)

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_tie_substate.py` 의 `TestTieOpensSubstate` 클래스 **뒤에** 추가:

```python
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

    def test_unresolved_tie_produces_no_answer(self):
        """정직한 종료 = 답 없이 끝난다. 임의 후보를 골라 답을 내지 않는다."""
        a = bare_agent(two_candidates())
        a.run(sink=NullSink(), max_cycles=10)
        self.assertEqual(a.attempts, [])
```

- [ ] **Step 2: 실패를 확인한다**

Run: `python -m unittest tests.test_tie_substate -v`
Expected: `TestTieHonestStop::test_unresolved_tie_does_not_descend` FAIL — `^level` WME 가 생김(SNC 하강이 일어남). `TestTieResolution::test_substate_preference_folds_back_and_resumes` 도 FAIL (fold 분기 없음).
`TestTieResolution::test_indifferent_*` 2개는 이미 PASS (DECIDE 단계에서 풀리므로 Task 3 만으로 동작).

- [ ] **Step 3: TIE substate 분기를 추가한다**

`arbor/agent.py` 의 `elif imp.name == "NONE" and len(cands) == 0:` 블록에서, `selfor` 분기 `continue` **바로 뒤**·`# arg-substate 아님 = ...` 주석 **바로 앞**에 삽입:

```python
                if self.ag.wm.contains(goal.id, "impasse", "tie"):
                    # TIE substate 에 operator 가 없다 = 이 후보들을 가를 지식이 없다.
                    # **하강하지 않는다** — 하강(SNC)은 '이 계층 정보로 진전 불가' 라는 다른
                    # 막힘이고, 동급 후보를 못 고르는 것과 의미가 다르다(GRID 후보 셋 중 못
                    # 고르는데 OBJECT 로 내려가도 도움이 안 된다).
                    # 부모가 이제 decidable 하면(substate 안 preference 규칙이 부모에
                    # preference 를 올렸으면) fold 해 재개하고, 아니면 정직하게 멈춘다.
                    # **decidable 할 때만 fold** 하는 것이 fold↔TIE 진동 방지 규율이다 —
                    # 무조건 fold 하면 TIE→substate→fold→TIE 로 max_cycles 까지 돈다.
                    sup = self.ag.stack[-2] if len(self.ag.stack) >= 2 else None
                    if sup is not None:
                        imp2, cands2 = run_preference_semantics(
                            self.ag.collect_operator_prefs(sup.id))
                        if imp2.name == "NONE" and len(cands2) == 1:
                            if not self._fold_and_resume(goal, "preference 확보"):
                                break
                            continue
                    items = [v for (_i, _a, v) in self.ag.wm.matching(identifier=goal.id,
                                                                     attr="item")]
                    self.emit("decide", "substate",
                              f"TIE 미해소 @ {goal.id} — 이 후보들을 가를 지식이 없음 → 정직한 종료",
                              highlight=[f"({goal.id} ^item {v})" for v in items])
                    self._emit_output()
                    break
```

- [ ] **Step 4: 테스트가 통과하는지 확인한다**

Run: `python -m unittest tests.test_tie_substate -v`
Expected: `Ran 7 tests ... OK`

- [ ] **Step 5: 행동 보존을 확인한다**

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60`

Run: `python -m pytest -q`
Expected: 실패 0

- [ ] **Step 6: 커밋**

```bash
git add arbor/agent.py tests/test_tie_substate.py
git commit -m "$(cat <<'EOF'
feat(agent): TIE substate 0-후보 — decidable 이면 fold, 아니면 정직한 종료

TIE substate 에 operator 가 없을 때 지금 코드는 SNC 로 보고 한 계층 하강했다.
하강은 '이 계층 정보로 진전 불가' 라는 다른 막힘이므로 막는다 — 동급 후보를
못 고르는데 아래로 내려가도 도움이 안 된다.

부모가 decidable 할 때만 fold 한다(substate 안 preference 규칙이 부모에
preference 를 올린 경우). 무조건 fold 하면 TIE→substate→fold→TIE 진동으로
max_cycles 를 소진한다. 아니면 하네스 §5 대로 정직하게 멈춘다(답 없음).

move 60/60 유지.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 5: referent 트레이스 노출 + Phase 1 게이트

이항 preference 가 트레이스·대시보드에서 `(S1 ^operator O1 >)` 로만 보여 무엇보다 나은지 알 수 없다. §2-5(구조체를 바꿨으면 대시보드에 반영)에 따라 노출한다.

**Files:**
- Modify: `arbor/agent.py:188-194` (`_pref_str`)
- Modify: `debugger/reports/dashboard.py:83-87` (`_rules_manifest`)
- Test: `tests/test_tie_substate.py` (추가)

**Interfaces:**
- Consumes: 없음
- Produces: `_rules_manifest()` 의 각 `then` 항목에 `"ref"` 키가 추가된다(값은 `Action.referent`, 없으면 `None`).

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_tie_substate.py` 끝에 추가:

```python
class TestPreferenceVisibility(unittest.TestCase):
    def test_binary_preference_renders_referent(self):
        """(S1 ^operator O1 > O2) — 무엇보다 나은지가 트레이스에 보여야 한다(§2-5)."""
        a = bare_agent(two_candidates())
        self.assertEqual(a._pref_str(("S1", "operator", "O1", ">")),
                         "(S1 ^operator O1 >)")
        self.assertEqual(a._pref_str(("S1", "operator", "O1", ">", "O2")),
                         "(S1 ^operator O1 > O2)")

    def test_rules_manifest_exposes_referent(self):
        """대시보드 rules 패널이 이항 preference 를 온전히 보여준다."""
        from debugger.reports.dashboard import _rules_manifest
        rows = {r["name"]: r for r in _rules_manifest()}
        self.assertIn("prefer*observe*order-indifferent", rows)
        then = rows["prefer*observe*order-indifferent"]["then"][0]
        self.assertEqual((then["pref"], then["ref"]), ("=", "<o2>"))
```

- [ ] **Step 2: 실패를 확인한다**

Run: `python -m unittest tests.test_tie_substate.TestPreferenceVisibility -v`
Expected: 2개 모두 FAIL — `_pref_str` 이 5-튜플을 받지 못하고(`ValueError: too many values to unpack`), `_rules_manifest` 결과에 `"ref"` 키가 없다(`KeyError`).

- [ ] **Step 3: `_pref_str` 을 고친다**

`arbor/agent.py:188-194` 를 다음으로 교체:

```python
    def _pref_str(self, r):
        """Render one RHS result (id, attr, value, pref[, referent]) as the preference it
        produces -- operator-slot results keep their preference symbol. 이항 preference
        (better/worse/binary-indifferent)는 referent 까지 찍어 '무엇보다 나은지' 가 보이게 한다."""
        i, a, v, pref = r[0], r[1], r[2], r[3]
        ref = r[4] if len(r) > 4 else None
        if a == "operator":
            return f"({i} ^operator {v} {pref} {ref})" if ref is not None \
                   else f"({i} ^operator {v} {pref})"
        return f"({i} ^{a} {v})" if pref == "+" else f"({i} ^{a} {v} {pref})"
```

> `Instantiation.results` 는 현재 4-튜플이므로 이 변경만으로는 referent 가 흐르지 않는다. 5-튜플 지원은 방어적으로 넣어두고(위 테스트가 고정), 실제 전달은 커널 `instantiate` 를 바꿔야 하므로 **이번 범위 밖**이다. 대시보드 rules 패널(Step 4)이 규칙 원본에서 직접 referent 를 보여주므로 §2-5 는 충족된다.

- [ ] **Step 4: `_rules_manifest` 를 고친다**

`debugger/reports/dashboard.py:83-87` 를 다음으로 교체:

```python
def _rules_manifest():
    """loader 가 읽은 규칙(production + preference)을 대시보드 rules 패널 형식으로.
    `ref` = 이항 preference(better/worse/binary-indifferent)의 referent — 없으면 None."""
    return [{"name": p.name,
             "if": [{"id": c.id, "attr": c.attr, "val": c.value, "neg": c.negated} for c in p.conditions],
             "then": [{"id": a.id, "attr": a.attr, "val": a.value, "pref": a.pref,
                       "ref": a.referent} for a in p.actions]}
            for p in PRODUCTIONS]
```

- [ ] **Step 5: 테스트가 통과하는지 확인한다**

Run: `python -m unittest tests.test_tie_substate -v`
Expected: `Ran 9 tests ... OK`

- [ ] **Step 6: Phase 1 게이트를 전부 돌린다**

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60`

Run: `python -m pytest -q`
Expected: 실패 0

Run (결정성 §2-6 — 3개 시드에서 동일):
```bash
for s in 0 1 2; do PYTHONHASHSEED=$s python -m debugger.score move; done
```
Expected: 세 줄 모두 `SCORE: 60/60`

Run (step 수 불변 — Phase 1 은 행동 보존):
```bash
PYTHONPATH=. python3 -c "
from env.dataset import list_tasks, load_task
from arbor.agent import build_agent
from arbor.trace.sink import NullSink
t = load_task([p for i,p in list_tasks('move') if i=='move000a'][0])
a = build_agent(t,'move000a'); a.run(sink=NullSink(), max_cycles=500)
print('cycles=', a.cycle)
"
```
Expected: `cycles= 176`

- [ ] **Step 7: 커밋**

```bash
git add arbor/agent.py debugger/reports/dashboard.py tests/test_tie_substate.py
git commit -m "$(cat <<'EOF'
feat(trace): 이항 preference 의 referent 를 트레이스·대시보드에 노출

(S1 ^operator O1 > O2) 로 '무엇보다 나은지' 가 보이게 한다(§2-5). rules 패널은
규칙 원본의 referent 를 직접 보여주므로 preference 규칙이 온전히 읽힌다.

Phase 1 게이트 통과: move 60/60 (PYTHONHASHSEED 0/1/2), pytest 실패 0,
move000a 176 cycle 불변(행동 보존).

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

# Phase 2 — observe 전환 (행동 변경)

여기서부터 **step 수가 바뀐다.** 게이트는 행동 보존이 아니라 **정오(60/60)** 다.

---

### Task 6: 관측종료 감지를 observe body 로 이관

`select` 의 세 임무 중 ②("이 계층 전부 관측됨 → `^observed yes` + 비교 agenda")를 옮긴다. 결합 부정이 없어 규칙으로 표현할 수 없다(spec §2-3). 규칙은 아직 안 바꾸므로 `^cursor` 경로는 그대로다.

**Files:**
- Modify: `arbor/procedural_memory/operators/observe.py:11-30` (`_op_observe`)
- Modify: `arbor/procedural_memory/operators/select.py:38-40` (분기 (B) 제거)
- Test: `tests/test_observe_agenda.py`

**Interfaces:**
- Consumes: `_focus_group(ag, sid)`, `_build_agenda(ag, sid, group)` (기존, `observe.py:53`)
- Produces: `_close_observation_if_done(ag, sid, just_observed) -> bool` — `observe.py` 내부 헬퍼. focus 그룹에 미관측이 남지 않았으면 `(sid ^observed yes)` + `_build_agenda` 를 세우고 `True`, 아니면 `False`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

Create `tests/test_observe_agenda.py`:

```python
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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 현재 상태를 확인한다 (이 테스트는 지금도 통과한다)**

Run: `python -m unittest tests.test_observe_agenda -v`
Expected: `Ran 3 tests ... OK` — 지금은 `select` 가 ②를 하므로 통과한다. 이 테스트는 **이관 후에도 계속 통과해야 한다**는 회귀 방어망이다.

- [ ] **Step 3: `_close_observation_if_done` 을 추가한다**

`arbor/procedural_memory/operators/observe.py` 에서 `_op_observe` 정의 **바로 앞**에 추가:

```python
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
```

- [ ] **Step 4: `_op_observe` 가 호출하게 한다**

`arbor/procedural_memory/operators/observe.py` 의 `_op_observe` 를 다음으로 교체:

```python
def _op_observe(ag):
    """관측 커서 ^focus 가 가리키는 **단 하나**의 노드를 관측한다 (형제 곁다리 로드 없음 — 사용자
    교정: 관측된 것끼리만 compare 대상). 관측 후 이 계층이 전부 관측됐으면 ^observed + 비교
    agenda 를 세워 비교 국면으로 넘긴다(`_close_observation_if_done`)."""
    idx, sid = ag.kg["idx"], ag.stack[-1].id
    f = _cursor(ag)
    if f is None:
        # arg(대상) 미정 → 관측할 것이 없다. 단, 이 계층이 이미 전부 관측된 상태로 진입했을 수
        # 있으므로(재하강 등) 국면 전환은 확인한다. 아무것도 안 하면 변화 없음 → ONC impasse →
        # arg-선택 substate.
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
```

- [ ] **Step 5: select 의 분기 (B) 를 제거한다**

`arbor/procedural_memory/operators/select.py` 의 `_op_select` 에서 분기 (B)(`elif not ag.wm.contains(sup, "observed", "yes"):` 와 그 두 줄)를 제거한다. 결과:

```python
    unseen = sorted(n for n in _focus_group(ag, sup) if not ag.wm.contains(n, "seen", "yes"))
    if unseen:                                                   # (A) 관측 대상: 소속 순서(노드 id 정렬)로 첫 미관측
        target = unseen[0]
        ag.wm.add(sup, "cursor", target)                        # super 커서 = 첫 미관측(정렬순 = 부모별 묶임)
    else:                                                        # 관측 끝 → 비교 대상: 미완료 cmp 중 첫(order)
        pend = [(int(next(v for (i2, a2, v) in ag.wm if i2 == cid and a2 == "order")), cid)
                for (i, a, cid) in ag.wm if i == sup and a == "cmp"
                and not ag.wm.contains(cid, "done", "yes")]
        if pend:
            pend.sort(); ag.wm.add(sup, "cmp-active", pend[0][1])
        else:
            ag.wm.add(sup, "compared", "yes")
    ag.wm.add(sid, "selected", "yes")                            # 이 substate 는 대상 정함 → retract → pop
```

`_op_select` 의 docstring 도 갱신한다 — (B)(관측 종료 전환)는 이제 observe body 소관이다:

```python
def _op_select(ag):
    """**arg-선택 substate 의 operator.** observe/compare 가 arg 없이 propose 되어 걸린 impasse 를
    푼다 — superstate 의 다음 관측/비교 대상을 preference(순서상 **첫 미완료** = a안)로 골라 super 의
    ^cursor / ^cmp-active 를 세운다.
      (A) 미관측 focus 가 있으면 → 다음 관측 대상을 super ^cursor 로.
      (B) 없으면 → 미완료 cmp 를 super ^cmp-active 로, 그것도 없으면 super ^compared.
    관측 국면 종료(^observed + 비교 agenda)는 **observe body** 가 한다
    (`observe._close_observation_if_done`; 결합 부정이 없어 규칙으로 표현 불가)."""
```

또한 `select.py` 상단의 `_build_agenda` import 가 더는 쓰이지 않으므로 제거한다:

```python
from arbor.perception.nav import _focus_group
```

(`from arbor.procedural_memory.operators.observe import _build_agenda` 줄 삭제. `import json, os, sys` 및 `from arbor.soar import ...`, `from arbor.expr_solver import ...` 는 원래 죽은 import 이므로 이번엔 건드리지 않는다 — 별도 정리 대상.)

`_op_select` 안에서 더는 쓰이지 않는 `idx = ag.kg.get("idx") ...` 줄도 제거한다.

- [ ] **Step 6: 테스트가 통과하는지 확인한다**

Run: `python -m unittest tests.test_observe_agenda -v`
Expected: `Ran 3 tests ... OK`

- [ ] **Step 7: 게이트를 확인한다**

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60`

Run: `python -m pytest -q`
Expected: 실패 0

Run (agenda 가 한 번만 깔리는지 — 재진입 가드 확인):
```bash
PYTHONPATH=. python3 -c "
from env.dataset import list_tasks, load_task
from arbor.agent import build_agent
from arbor.trace.sink import NullSink
from collections import Counter
t = load_task([p for i,p in list_tasks('move') if i=='move000a'][0])
a = build_agent(t,'move000a'); a.run(sink=NullSink(), max_cycles=500)
c = Counter(i for (i,at,v) in a.ag.wm.matching(attr='cmp'))
dup = {k:v for k,v in c.items() if v > 6}
print('cycles=', a.cycle, 'goal별 cmp 수=', dict(c))
print('중복 의심=', dup)
"
```
Expected: `중복 의심= {}` — 같은 goal 에 agenda 가 겹쳐 깔리지 않았다.

- [ ] **Step 8: 커밋**

```bash
git add arbor/procedural_memory/operators/observe.py arbor/procedural_memory/operators/select.py tests/test_observe_agenda.py
git commit -m "$(cat <<'EOF'
refactor(observe): 관측 국면 종료 감지를 select 에서 observe body 로 이관

"이 계층 전부 관측됨 → ^observed + 비교 agenda" 는 매처에 결합 부정이 없어
규칙으로 표현할 수 없다(-(<s> ^focus <f>) -(<f> ^seen yes) 는 0 매치). arg 를
규칙으로 옮기는 다음 단계에서 select 의 이 임무가 갈 곳을 잃으므로 먼저 옮긴다.
_build_agenda 는 원래 observe.py 소속이라 호출 지점이 제자리로 돌아온 셈.

실행 순서 주의: elaborate 가 body 를 settle 앞에서 돌리므로 apply*observe 의
^seen 이 아직 WM 에 없다 → 미관측 집합에서 '방금 관측한 노드' 를 뺀다. 안 그러면
^observed 가 영영 안 서고 관측 국면에서 무한 반복한다.

상위 level cursor 유지(대시보드 POINTER 마커)도 함께 이관.

move 60/60 유지.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 7: observe 규칙에 arg 를 싣는다 (4 cycle → 1 cycle)

**Files:**
- Modify: `arbor/procedural_memory/production_rules/observe.json` (propose + apply)
- Modify: `arbor/perception/nav.py:56-60` (`_cursor` 옆에 `_op_arg` 추가)
- Modify: `arbor/procedural_memory/operators/observe.py` (import + `_op_observe` 가 `_op_arg` 사용)
- Modify: `arbor/procedural_memory/operators/select.py` (분기 (A) 제거 — compare 전용으로 축소)
- Test: `tests/test_observe_agenda.py` (추가)

**Interfaces:**
- Consumes: `_close_observation_if_done(ag, sid, just_observed) -> bool`, `_keep_parent_cursor(ag, sid, node)` (Task 6)
- Produces: `_op_arg(ag) -> str | None` — `arbor/perception/nav.py`. 현재 goal 에 선택된 operator 의 `^node` 값(= 이번 적용의 arg). 없으면 `None`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_observe_agenda.py` 끝에 추가:

```python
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
```

- [ ] **Step 2: 실패를 확인하고 select 발화 수를 기록한다**

Run: `python -m unittest tests.test_observe_agenda.TestObserveIsSingleCycle -v`
Expected: 3개 모두 FAIL (`select` 가 39회 발화, `cycle == 176`).

Run (전환 전 기준값 기록):
```bash
PYTHONPATH=. python3 -c "
from env.dataset import list_tasks, load_task
from arbor.agent import build_agent
from collections import Counter
t = load_task([p for i,p in list_tasks('move') if i=='move000a'][0])
a = build_agent(t,'move000a'); a.run(max_cycles=500)
ops = [e['label'].split('name=')[-1].split(']')[0] for e in a.events if e['kind']=='op-select']
print('cycles=', a.cycle, Counter(ops))
"
```
Expected: `cycles= 176 Counter({'observe': 70, 'compare': 42, 'select': 39, ...})` — 이 `select` 39 중 **compare 몫이 몇인지** 가 Step 5 의 기대값이 된다.

- [ ] **Step 3: `_op_arg` 를 추가한다**

`arbor/perception/nav.py` 의 `_cursor` 정의 **바로 뒤**에 추가:

```python
def _op_arg(ag):
    """이번 적용의 **arg** = 현재 goal 에 선택된 operator 의 ^node.

    arg 는 더 이상 별도 WM 슬롯(^cursor)이 아니라 **operator 객체에 실려** 온다:
    `propose*observe` 가 미관측 focus 노드마다 후보를 내면서 `(<o> ^node <f>)` 를 붙이고,
    preference 가 그중 하나를 고른다. 즉 '무엇을 관측할까' 가 DECIDE 의 진짜 결정이 된다.
    `_install_operator` 가 APPLY 전에 goal.selected 를 세우므로 body 에서 바로 읽힌다."""
    op = ag.stack[-1].selected
    if op is None:
        return None
    return next((v for (i, a, v) in ag.wm if i == op and a == "node"), None)
```

- [ ] **Step 4: 규칙에 arg 를 싣는다**

`arbor/procedural_memory/production_rules/observe.json` 전체를 다음으로 교체:

```json
{
  "operator": "observe",
  "doc": "미관측 focus 노드마다 후보를 내고(arg = (<o> ^node <f>)), preference 가 그중 하나를 고른다. 적용 시 그 노드의 property 를 ARCKG 에서 읽어 WM 에 올리고(^property) ^seen 을 세운다. 관측 국면 종료(^observed + 비교 agenda)는 body 가 판정한다(결합 부정 부재).",
  "propose": [
    {
      "name": "propose*observe",
      "order": 0,
      "conditions": [
        {"id": "<s>", "attr": "to-observe", "value": "yes", "negated": false},
        {"id": "<s>", "attr": "observed", "value": "<x>", "negated": true},
        {"id": "<s>", "attr": "focus", "value": "<f>", "negated": false},
        {"id": "<f>", "attr": "seen", "value": "yes", "negated": true}
      ],
      "actions": [
        {"id": "<s>", "attr": "operator", "value": "<o>", "pref": "+", "referent": null},
        {"id": "<o>", "attr": "name", "value": "observe", "pref": "+", "referent": null},
        {"id": "<o>", "attr": "node", "value": "<f>", "pref": "+", "referent": null}
      ]
    }
  ],
  "apply": [
    {
      "name": "apply*observe",
      "order": 2,
      "conditions": [
        {"id": "<s>", "attr": "operator", "value": "<o>", "negated": false},
        {"id": "<o>", "attr": "name", "value": "observe", "negated": false},
        {"id": "<o>", "attr": "node", "value": "<f>", "negated": false}
      ],
      "actions": [
        {"id": "<f>", "attr": "seen", "value": "yes", "pref": "+", "referent": null}
      ]
    }
  ]
}
```

> 바뀐 점: ① 부정 조건이 operator 변수 `<o>` 를 재사용하던 것을 `<x>` 로 분리(부정 조건은 바인딩을 만들지 않아 우연히 동작 중이었다) ② `(<s> ^focus <f>) -(<f> ^seen yes)` 로 미관측 노드마다 발화 ③ `(<o> ^node <f>)` 로 arg 를 operator 에 실음 ④ apply 가 `^cursor` 대신 `^node` 를 읽고 `(<s> ^cursor <f> -)` 제거.

- [ ] **Step 5: body 가 `_op_arg` 를 읽게 한다**

`arbor/procedural_memory/operators/observe.py` 의 import 를 바꾼다:

```python
from arbor.perception.nav import _op_arg, _focus_group, _load_props
```

(`_cursor` 제거 — `nav.py` 의 `_cursor` 자체는 남겨둔다. compare 계열이 쓰지 않는지 확인 후 별도 정리.)

`_op_observe` 안의 `f = _cursor(ag)` 를 다음으로 바꾼다:

```python
    f = _op_arg(ag)
```

- [ ] **Step 6: select 의 분기 (A) 를 제거한다 (compare 전용으로 축소)**

`arbor/procedural_memory/operators/select.py` 의 `_op_select` 를 다음으로 교체:

```python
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
```

`select.py` 상단의 이제 안 쓰는 import 를 정리한다 — `_focus_group` 도 더는 안 쓴다:

```python
# -*- coding: utf-8 -*-
"""ARBOR operator body: select (procedural LTM leaf). compare 의 arg 선택 전용."""
from __future__ import annotations
```

(`import json, os, sys` · `from arbor.soar import ...` · `from arbor.expr_solver import ...` · `from arbor.perception.nav import _focus_group` 전부 삭제.)

- [ ] **Step 7: 테스트가 통과하는지 확인한다**

Run: `python -m unittest tests.test_observe_agenda -v`
Expected: `Ran 6 tests ... OK`

- [ ] **Step 8: 게이트를 확인한다**

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60`

Run: `python -m pytest -q`
Expected: 실패 0

> **60/60 이 아니면 커밋하지 않는다.** 가장 흔한 원인 두 가지: ① `_close_observation_if_done` 이 `just_observed` 를 안 빼서 `^observed` 가 안 섬(관측 무한 반복 → `max_cycles` 소진) ② TIE 가 열렸는데 indifferent 규칙이 매치하지 않음(`(<s> ^to-observe yes)` 조건이 그 substate 에 없는 경우). 아래 Step 9 진단으로 어느 쪽인지 가른다.

**알려진 경계**: `_do_descend` 가 만든 substate 의 focus 노드가 **진입 시점에 전부 `^seen`** 이면 새 `propose*observe` 는 아예 발화하지 않아 그 계층의 `^observed`/agenda 가 서지 않고 SNC 하강으로 넘어간다. 정상 하강은 매번 한 계층 더 깊은(따라서 미관측인) 노드를 focus 로 삼으므로 실전에서는 나오지 않지만, 나온다면 그 계층에 관측할 것이 없다는 뜻이라 하강이 옳은 반응이다. `move` 60/60 이 유지되면 이 경계는 발생하지 않은 것이다.

- [ ] **Step 9: 흐름을 눈으로 확인한다**

```bash
PYTHONPATH=. python3 -c "
from env.dataset import list_tasks, load_task
from arbor.agent import build_agent
from collections import Counter
t = load_task([p for i,p in list_tasks('move') if i=='move000a'][0])
a = build_agent(t,'move000a'); a.run(max_cycles=500)
ops = [e['label'].split('name=')[-1].split(']')[0] for e in a.events if e['kind']=='op-select']
ties = [e['label'] for e in a.events if e['kind']=='substate' and 'tie' in e['label']]
print('cycles=', a.cycle)
print(Counter(ops))
print('TIE substate 발생:', len(ties))
print('correct=', [x['correct'] for x in a.attempts])
"
```
Expected: `cycles=` 176 보다 작은 값 · `Counter` 의 `select` 가 compare 몫만 남음 · `TIE substate 발생: 0`(indifferent 규칙이 DECIDE 에서 해소) · `correct= [True]`

- [ ] **Step 10: 커밋**

```bash
git add arbor/procedural_memory/production_rules/observe.json arbor/perception/nav.py arbor/procedural_memory/operators/observe.py arbor/procedural_memory/operators/select.py tests/test_observe_agenda.py
git commit -m "$(cat <<'EOF'
feat(observe): arg 를 operator 에 실어 관측 대상을 규칙이 정하게 한다

propose*observe 가 (<s> ^focus <f>) -(<f> ^seen yes) 로 미관측 노드마다 발화하고
(<o> ^node <f>) 로 arg 를 operator 에 싣는다. 후보가 N개가 되고
prefer*observe*order-indifferent + 커널의 정렬 기반 indifferent-selection --first
가 하나를 고른다 — "무엇을 관측할까" 가 DECIDE 의 진짜 결정이 됐다.

결과: observe 1회 = 4 cycle(observe ONC → substate → select → fold) → 1 cycle.
select operator 는 compare 전용으로 축소(compare 전환은 후속).

부수: propose*observe 의 <o> 중복 사용(부정 조건 변수 = operator 변수) 정리,
^cursor 슬롯은 compare 경로에만 남음.

move 60/60 유지.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 8: Phase 2 게이트

**Files:** 없음 (검증 전용). 실패하면 원인을 고치고 해당 Task 로 돌아간다.

**Interfaces:**
- Consumes: Task 1–7 전부
- Produces: 없음

- [ ] **Step 1: 주 게이트**

Run: `python -m debugger.score move`
Expected: `SCORE: 60/60` · `FAIL:` 줄 없음

- [ ] **Step 2: 부차 데이터셋 회귀 확인**

전환 전 기준값을 **먼저 측정**한다. Task 1 커밋 직전 상태(= Phase 1 시작 전)로 임시 체크아웃해서 잰다:

```bash
BASE=$(git log --format=%H --grep="preference_rules 규칙 범주 신설" -1)^   # Task 1 직전 커밋
git stash push -u -m tie-gate 2>/dev/null || true
git checkout -q "$BASE"
for ds in mov2 objc flip rota; do echo -n "before $ds: "; python -m debugger.score $ds 2>&1 | head -1; done
git checkout -q seokki-refactor
git stash pop 2>/dev/null || true
```

그다음 현재 상태를 잰다:

```bash
for ds in mov2 objc flip rota; do echo -n "after  $ds: "; python -m debugger.score $ds 2>&1 | head -1; done
```

Expected: `after` 의 각 `SCORE: n/total` 이 `before` 보다 **작지 않다**. **`move` 외 데이터셋은 원래 만점이 아니다** — 이번 변경으로 점수가 내려가지 않았는지만 본다. 내려갔으면 Task 6/7 로 돌아간다.

> 작업 트리가 깨끗한지(`git status --porcelain` 이 비었는지) 먼저 확인한다. 커밋되지 않은 변경이 있으면 위 체크아웃이 위험하므로 먼저 커밋한다.

- [ ] **Step 3: 결정성 (§2-6)**

```bash
for s in 0 1 2 3; do PYTHONHASHSEED=$s python -m debugger.score move; done
```
Expected: 네 줄 모두 동일한 `SCORE: 60/60`

- [ ] **Step 4: 전체 테스트**

Run: `python -m pytest -q`
Expected: 실패 0

- [ ] **Step 5: 대시보드가 깨지지 않는지 (§2-5)**

Run: `python -m debugger.reports.dashboard`
Expected: 예외 없이 종료(exit 0). 생성된 HTML 경로가 출력된다. 브라우저로 열어 rules 패널에 `prefer*observe*order-indifferent` 가 보이고, cycle map 에서 observe 가 substate 왕복 없이 한 사이클에 끝나는지 확인한다.

- [ ] **Step 6: 최종 요약을 남긴다**

```bash
PYTHONPATH=. python3 -c "
from env.dataset import list_tasks, load_task
from arbor.agent import build_agent
from arbor.trace.sink import NullSink
from collections import Counter
for tid in ('move000a','move000b','move000c'):
    t = load_task([p for i,p in list_tasks('move') if i==tid][0])
    a = build_agent(t,tid); a.run(sink=NullSink(), max_cycles=500)
    print(f'{tid}: cycles={a.cycle} correct={[x[\"correct\"] for x in a.attempts]}')
"
```
Expected: 세 태스크 모두 `correct=[True]` 이고 **cycles 가 서로 다르다**(§2-4: 서로 다른 문제는 서로 다른 step 수를 낳아야 한다).

- [ ] **Step 7: 실측값을 spec 에 기록하고 커밋한다**

`docs/superpowers/specs/2026-07-30-tie-preference-design.md` 의 §5-6 검증표 아래에 이번에 잰 값을 추가한다 — 다음 작업(compare 전환)의 기준선이 된다:

```markdown
### 5-7. 실측 결과 (2026-07-30 전환 완료 시점)

| 항목 | 전환 전 | 전환 후 |
|---|---|---|
| `move` | 60/60 | (Step 1 값) |
| `move000a` cycle | 176 | (Step 6 값) |
| `move000a` op-select | observe 70 · select 39 · compare 42 | (Step 6 값) |
| `mov2` / `objc` / `flip` / `rota` | (Step 2 before) | (Step 2 after) |
```

괄호 자리를 실제 숫자로 채운 뒤:

```bash
git add docs/superpowers/specs/2026-07-30-tie-preference-design.md
git commit -m "$(cat <<'EOF'
docs(spec): TIE/preference 전환 후 실측 게이트 값 기록

move 60/60, 결정성 4시드 동일, observe 1 cycle, 부차 데이터셋 회귀 없음.
다음 작업(compare 전환)의 기준선.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## 실패 시 복구

- **`move` 점수가 떨어졌다** → 마지막 커밋으로 되돌린다: `git reset --hard HEAD`. 각 Task 는 독립 커밋이므로 어느 Task 가 깼는지 이분 탐색이 가능하다.
- **관측이 무한 반복한다(`max_cycles` 소진)** → `_close_observation_if_done` 의 `just_observed` 제외를 확인한다(Task 6 Step 3). 진단: `wm.matching(attr="observed")` 가 비어 있으면 이 문제다.
- **TIE substate 가 실제 run 에서 열린다** → indifferent 규칙이 그 substate 에서 매치하지 않는 것이다. `(<s> ^to-observe yes)` 가 그 goal 에 있는지 확인한다(`_do_descend` 가 세운다). 없는 goal 에서 observe 후보가 여럿 나오면 규칙 조건을 그 상황에 맞게 넓혀야 하는데, **그것은 새 지식이므로 멈추고 사용자에게 제안한다**(§5).
- **하네스 §1-1 을 어길 것 같다** (새 operator/DSL/property 가 필요해 보인다) → 멈추고 진단을 정리해 사용자에게 제안한다. 승인 전에는 만들지 않는다.
