# TIE impasse 처리 + preference 규칙 범주 신설 — 설계

> 2026-07-30 · brainstorming(§5 절차) 으로 사용자 승인 완료 · 브랜치 `seokki-refactor`
> 근거 규약: `ARBOR_HARNESS.md` §1-1(새 operator 임의 신설 금지) · §1-3/§1-5(탐색이 아키텍처에
> 보여야 함) · §1-6(단일 메인 run 수정) · §2-1(정보는 ARCKG property) · §2-5(대시보드 반영) ·
> §2-6(결정성) · §5(막힘은 정직하게 드러낸다)

---

## 1. 문제

지금 ARBOR 의 operator arg("무엇을 observe 할 것인가")는 **규칙이 아니라 Python 이 정한다.**

- `propose*observe` 는 arg 없이 후보 **하나**만 제안한다. 적용해도 WM 이 안 변해 ONC impasse 가 나고,
  arg-선택 substate 가 열려 `select` operator 가 super 의 `^cursor` 를 세워준다. 관측 대상 하나를
  옮기는 데 **4 cycle** 이 든다.
- `select` body 는 `sorted(unseen)[0]` 으로 대상을 고른다. **왜 그것인가가 WM 에 남지 않는다.**
- hypothesize 이후 구간은 더 심해서, arg 도 탐색 루프도 전부 body 안 Python 이다
  (`resolve` = op-select 1회 안에 후보식 생성·train 대조·기각 33회).

원인은 하나다: **후보가 항상 1개가 되도록 규칙이 작성돼 있다.** 그래야 하는 이유는 아래 §2-4.

## 2. 실측 근거 (이 설계의 전제)

측정은 `move000a` / 커널 단독 프로브로 수행했다. 메인 run 은 호출만 했다(§1-6).

### 2-1. 커널에는 preference 가 이미 완전히 구현돼 있다

- `arbor/soar/preference.py` — C++ `enums.h:423` 의 13개 PreferenceType 그대로.
- `arbor/soar/decide.py:60` `run_preference_semantics` — `decide.cpp:1104` 의 6단계 캐스케이드
  (require → acceptable−reject−prohibit → better/worse → best → worst → indifferent → TIE) 그대로.
- `arbor/procedural_memory/loader.py:28` 이 JSON 의 `referent` 를 이미 읽는다 →
  **이항 preference(`O1 > O2`) 는 스키마 변경 없이 지금 표현 가능.**

### 2-2. arg 를 operator 에 실으면 후보가 N개로 늘어난다 (프로브 실측)

커널만 써서 focus 노드 3개(G0,G1 은 부모 P0 관측됨 / G2 는 부모 P9 미관측)로 확인:

| 규칙 구성 | impasse | 후보 |
|---|---|---|
| ① 현재 규칙 (arg 없음) | NONE | 1개 `[(O1, -)]` |
| ② arg 를 operator 에 (`^node <f>`) | TIE | 3개 `[(O1,G0),(O2,G1),(O3,G2)]` |
| ③ ② + better/worse 규칙 | TIE | 2개 — G2 탈락 |
| ④ ② + best 규칙 | TIE | 2개 |
| ⑤ ④ + indifferent 규칙 | **NONE** | **1개 `[(O1,G0)]`** |

`instantiate`(`elaborate.py:53`) 의 gensym 이 `(production, matched, var)` 로 id 를 만들므로,
`<f>` 바인딩이 다르면 matched 가 달라 별개 operator id 가 생긴다.

### 2-3. 매처 능력의 경계 (설계를 제약한다)

`arbor/soar/production.py:89-134` 는 **equality + negation 만** 지원한다.

- **비교 술어(`<`,`>`,`<>`) 없음** → `번호가 낮은 것부터` 를 조건으로 직접 못 쓴다.
- **결합 부정(negated conjunction) 없음** — `_negation_satisfied`(`production.py:122`)가 각 부정
  조건을 독립 검사한다. `-(<s> ^focus <f>) -(<f> ^seen yes)` 는 **0 매치**(실측) →
  `모든 focus 가 관측됨` 을 규칙으로 못 쓴다.

반면 `arbor/soar/wm.py:94` `matching()` 은 `(str(id), str(attr), str(value))` 로 **정렬 반복**한다
(§2-6 대응). 따라서 매처 바인딩 순서 = 노드 id 정렬순 = acceptable preference 삽입 순서이고,
`run_preference_semantics` 의 `indifferent-selection --first` 가 `candidates[0]` 을 집는다 →
**"번호 낮은 것부터" 는 커널이 이미 보장한다.**

### 2-4. 지금 후보가 1개인 진짜 이유 — run 이 TIE 를 못 견딘다

`arbor/agent.py:454`:

```python
else:
    # tie/conflict/etc -- not expected in this (single-candidate) solver
    self.emit("decide", "substate", f"impasse {imp.name} ... — 미처리, 종료")
    self._emit_output()
    break                      # ← run 이 죽는다
```

이 벽에 이미 부딪힌 기록이 코드에 있다 — `procedural_memory/operators/hypothesize.py:97`:

> `(<s> ^recolor-rel <e>)` 로 직접 매칭하면 relation 마다 별도 `<e>` 바인딩 → 매 relation 당
> 별개의 operator 가 제안돼 TIE(미처리)로 run 이 죽음을 실측(move000a 가 score 0/60).

즉 **올바른 SOAR 패턴을 시도했다가 TIE 미처리 때문에 되돌린** 것이고, `recolor-rel-pending` 이라는
단일 scalar 게이트가 그 우회물이다. TIE 처리가 이 설계의 **선행 조건**인 이유다.

### 2-5. preference 규칙이 후보를 참조하는 방법

진짜 SOAR 은 acceptable preference 를 `(<s> ^operator <o> +)` WME 로 물질화해 preference 규칙이
그것을 매칭한다. 이 커널은 그러지 않는다:

- `arbor/soar/agent.py:179` `collect_operator_prefs` 는 WM 이 아니라 `elaborator.active`
  (instantiation 집합)에서 preference 를 읽는다.
- `arbor/agent.py:152` `_sync_candidates` 가 WM 에 넣는 값은 **문자열** `"O1 +"` 이고 주석에도
  "for the trace" 라고 돼 있다 → 매칭 불가.

→ **preference 규칙은 operator 객체 증강(`(<o> ^name ...)`, `(<o> ^node <f>)`)으로 후보를 잡는다.**
그리고 상태 변수 `<s>` 는 반드시 조건에 바인딩해야 한다(액션에만 있으면 gensym 이 새 id 를 만들어
엉뚱한 곳에 preference 가 걸린다 — 프로브 ③④가 처음 발화하지 않은 원인).

### 2-6. 현재 흐름의 비용 (move000a, 176 cycle)

```
operator 선택 175회: observe 70 · compare 42 · select 39 · solve 8 ·
                     hypothesize 4 · verify 3 · coloring 2 · generalize 2 ·
                     synthesize 1 · compress 1 · resolve 1 · apply_solution 1 · submit 1
```

observe 1회 = 4 cycle(observe ONC → substate → select → fold+observe).

---

## 3. 승인된 설계 결정

| # | 결정 | 근거 |
|---|---|---|
| D1 | TIE 는 substate 로 정직하게 드러낸다 (run 이 죽지 않는다) | 하네스 §5 |
| D2 | TIE substate 안에서 **compare 를 쓰지 않는다.** 후보 선별은 preference 규칙(구조적 순서 지식)이 한다 | 사용자 결정 — compare 는 다른 operator |
| D3 | 순서 지식은 **커널 기본값(정렬순 first) + blanket indifferent 규칙** 으로 표현한다. 매처에 술어를 추가하지 않는다 | §2-3 · 커널 수정 0 |
| D4 | preference 규칙은 `arbor/procedural_memory/preference_rules/*.json` 에 둔다 | production/activation 과 형제 |
| D5 | 범위 = 1단계(인프라, 행동 보존) → 2단계(observe 전환, 행동 변경). compare 전환은 **범위 밖** | 회귀 원인 분리 |
| D6 | select 임무 ②("전부 관측됨 → agenda")는 **observe body** 가 맡는다 | 결합 부정 부재(§2-3) · `_build_agenda` 는 원래 observe.py 소속 |

### §1-1 자가점검 — 새로 만드는 것이 있는가

- **새 operator 0개.** TIE substate 는 커널 `create_substate` 가 이미 만든다.
- **새 ARCKG property 0개.** `(<o> ^node <f>)` 는 operator 객체 증강이며, `production_rules/` 의
  hypothesize·synthesize·coloring·verify·submit·solve·generalize 규칙이 **이미** `(<o> ^node <f> +)`
  를 방출한다. `docs/REFACTOR_PLAN.md` 의 원래 observe.json 예시에도 있던 스키마다.
- **새로 생기는 것은 규칙 *범주* 하나**(preference_rules) — operator/DSL/property 가 아니다.
  §5 절차로 사용자 승인 완료.

---

## 4. 1단계 — 인프라 (행동 보존)

### 4-1. run 루프의 TIE 분기 — `arbor/agent.py:454`

```
imp ∈ {TIE, CONFLICT, CONSTRAINT_FAILURE}
  → create_substate(goal, imp, "operator", cands)
  → emit substate 이벤트
  → 새 substate 는 operator 없음 → 이 사이클 APPLY 비어 있음 → OUTPUT → continue
```

**중복 생성 가드는 필요 없다 (정정 2026-07-30).** `ArborAgent.run` 은 커널 `step()` 과 달리 goal
스택을 top-down 으로 훑지 않고 **항상 `stack[-1]` 하나만 결정한다**(`arbor/agent.py:354`).
따라서 TIE substate 가 존재하는 동안 그 부모의 TIE 는 다시 결정되지 않으며, substate 가 중복
생성될 경로 자체가 없다. 커널 `_substate_matches`/`_update_items` 를 run 루프에 옮기는 것은
도달 불가능한 방어 코드가 되므로 **넣지 않는다**(YAGNI).

진짜 위험은 다른 데 있다 — **fold ↔ TIE 진동**이다. TIE substate 가 후보 0으로 끝났을 때
무조건 fold 하면, 부모가 여전히 TIE → 다시 substate → 다시 fold … 로 `max_cycles` 까지 돈다.
이를 막는 규율은 §4-2 에 둔다: **부모가 decidable 할 때만 fold 한다.**

커널 `create_substate`(`arbor/soar/agent.py:204`)가 `^impasse tie` · `^choices multiple` ·
`^item O1 O2 O3` · `^item-count 3` 을 설치한다. **커널 수정 0.**
재진입 가드는 커널 `step()` 의 `_substate_matches` / `_update_items` 규율을 그대로 쓴다 —
없으면 매 사이클 substate 가 쌓인다.

### 4-2. TIE substate 에서 진전이 없을 때

현재 `len(cands)==0` 분기는 SNC → `_do_descend`(한 계층 하강)로 간다.
**TIE substate 에서는 하강이 의미상 틀리다** — "동급 후보 중 못 고르겠다" 는 "이 계층 정보가
부족하다" 와 다른 막힘이다. GRID 후보 셋 중 못 고르는데 OBJECT 로 내려가도 도움이 안 된다.

→ 현재 goal 이 `^impasse tie` 이면 **하강하지 않는다.** 대신 부모를 한 번 확인한다:

```
TIE substate 의 후보가 0개
  ├ 부모(superstate)의 operator slot 이 이제 decidable 한가? (imp=NONE ∧ 후보 1개)
  │    예 → FOLD: substate 제거 + 같은 사이클에 부모 operator 재선택·적용
  │           (substate 안의 preference 규칙이 부모에 preference 를 올린 경우 — SOAR 정석.
  │            커널 테스트 `tests/test_agent.py::tie_resolve_productions` 가 쓰는 패턴)
  └ 아니오 → 정직한 종료: "TIE 미해소 — 이 후보들을 가를 지식이 없음" emit 후 break
```

**부모가 decidable 할 때만 fold** 하는 것이 §4-1 의 진동 방지 규율이다. 무조건 fold 하면
TIE → substate → fold → TIE 로 `max_cycles` 까지 돈다.

정직한 종료는 **답 없이 끝나는 것**이다 — output-link 가 비어 있고 `attempts` 도 비어 채점상
미해결로 집계된다. 그것이 정직한 결과다. 답을 내려고 임의 후보를 고르지 않는다.

D2(TIE 안에서 compare 를 쓰지 않는다) 하에서 fold 분기는 **지금은 발화하지 않는다** —
substate 안에서 preference 를 만드는 규칙을 아직 안 쓰기 때문이다. 그래도 구현하는 이유는
그것이 preference 지식을 넣는 표준 확장점이고, 커널이 이미 그 패턴을 테스트하고 있어서다.

### 4-3. preference_rules/ + loader

```
arbor/procedural_memory/
  production_rules/*.json     operator propose / apply        (기존)
  preference_rules/*.json     operator 선택 지식 = search control  (신설)
  activation_rules/           DSL 선택                         (기존 빈 슬롯)
```

스키마는 production_rules 와 **동일**하고 배열 이름만 `prefer`:

```json
{
  "operator": "observe",
  "doc": "observe 후보 선택 지식 (search control).",
  "prefer": [{
    "name": "prefer*observe*order-indifferent",
    "order": 100,
    "conditions": [
      {"id": "<s>",  "attr": "to-observe", "value": "yes"},
      {"id": "<o1>", "attr": "name",       "value": "observe"},
      {"id": "<o2>", "attr": "name",       "value": "observe"}
    ],
    "actions": [
      {"id": "<s>", "attr": "operator", "value": "<o1>", "pref": "=", "referent": "<o2>"}
    ]
  }]
}
```

`loader.load_rules()` 가 두 폴더를 읽어 하나의 `PRODUCTIONS` 로 합친다.
preference 는 `order` 100+ 로 두어 rules 패널에서 뒤에 모인다 — **표시용일 뿐**이고,
preference 해소는 `run_preference_semantics` 가 전부 모아 처리하므로 순서와 무관하다.
`referent` 는 loader·커널이 이미 지원한다(§2-1) → **스키마 확장 0.**

### 4-4. 첫 preference 규칙

위 `prefer*observe*order-indifferent` 하나. 내용은 **"관측 순서는 결과에 영향 없다"** 는 진짜
지식이다(G0 을 먼저 보든 G1 을 먼저 보든 얻는 것이 같다).
1단계에선 후보가 1개라 무동작이다(TIE 는 후보 ≥2 에서만 난다) — 2단계의 씨앗으로 미리 깐다.

`<o1>` 과 `<o2>` 에 `≠` 제약이 없어 자기쌍 `(S ^operator O1 = O1)` 도 생기지만 무해하다:
`run_preference_semantics` 는 후보가 ≤1 이면 indifferent 단계 **전에** exit point 1 로 빠지고
(`decide.py:93`), 후보가 ≥2 일 때 `binary_indiff(a,b)` 는 `a≠b` 인 쌍만 조회한다
(`decide.py:157`). 매처에 `≠` 술어가 없으므로(§2-3) 이 형태가 유일한 표현이기도 하다.

### 4-5. 트레이스 가시성 (§2-5)

- `_pref_str`(`arbor/agent.py:188`)이 referent 를 렌더하지 않아 이항 preference 가
  `(S1 ^operator O1 >)` 로만 보인다 → `(S1 ^operator O1 > O2)` 로 보강.
- decide 이벤트에 impasse=TIE 와 `^item` 후보가 남게 한다.
- 대시보드는 `debugger/reports/dashboard.py:9` 가 `loader.PRODUCTIONS` 를 그대로 읽으므로
  preference 규칙이 rules 패널에 **자동 노출**된다 — 추가 작업 없음.

### 4-6. 1단계 검증

| 항목 | 기준 |
|---|---|
| 주 게이트 | `python -m debugger.score move` → **60/60** |
| 행동 보존 | 후보가 1개라 TIE 가 실제 run 에서 발생하지 않음 → step 수 불변 |
| 신규 테스트 | `tests/test_tie_substate.py` — ① 인위적 2후보 → TIE substate 생성 + `^item`/`^item-count` 설치 ② indifferent 규칙 있으면 TIE 소멸·operator 선택 ③ 선별 지식 없으면 정직한 종료(**하강하지 않음** = `^level` substate 미생성) ④ fold↔TIE 진동 없음(`max_cycles` 소진 전 종료) ⑤ substate 안 preference 규칙 → fold 후 부모 재개 |
| 신규 테스트 | `tests/test_preference_rules.py` — loader 가 `preference_rules/` 를 PRODUCTIONS 에 합치고 `referent` 를 보존하는가 |
| 결정성 (§2-6) | `PYTHONHASHSEED` 3종에서 move 동일 결과 |
| 기존 테스트 | `tests/` 전체 통과 |

> 1단계에서 TIE 분기는 **단위 테스트로만 실행된다.** 실제 run 경로에서는 후보가 1개라 도달하지
> 않는다. 이 사실을 숨기지 않는다 — 1단계의 가치는 2단계의 선행 조건을 세우는 것이다.

---

## 5. 2단계 — observe 전환 (행동 변경)

### 5-1. `propose*observe` 에 arg 를 싣는다

```
지금: IF (<s> ^to-observe yes) -(<s> ^observed <o>)
      ⇒ (<s> ^operator <o> +) (<o> ^name observe)

새로: IF (<s> ^to-observe yes) -(<s> ^observed <x>)
         (<s> ^focus <f>) -(<f> ^seen yes)
      ⇒ (<s> ^operator <o> +) (<o> ^name observe) (<o> ^node <f>)
```

미관측 focus 노드마다 후보 1개가 생긴다(§2-2 프로브 ②).
현재 규칙의 `<o>` 중복 사용(부정 조건 변수와 operator 변수가 같은 이름 — 부정 조건은 바인딩을
만들지 않아 우연히 동작 중)도 `<x>` 로 정리한다.

### 5-2. `apply*observe` 가 `^node` 를 읽는다

```
지금: IF (<s> ^operator <o>) (<o> ^name observe) (<s> ^cursor <f>)
      ⇒ (<f> ^seen yes) (<s> ^cursor <f> -)

새로: IF (<s> ^operator <o>) (<o> ^name observe) (<o> ^node <f>)
      ⇒ (<f> ^seen yes)
```

`^cursor` 슬롯이 소멸한다.

### 5-3. body 가 선택된 operator 의 `^node` 를 읽는다

`arbor/perception/nav.py:56` `_cursor(ag)`(현재 substate 의 `^cursor` 를 읽음) →
`_op_arg(ag)`: `ag.stack[-1].selected` 의 `^node`.
`_install_operator` 가 APPLY 전에 `goal.selected` 를 세우므로 body 에서 바로 읽힌다.

### 5-4. select 임무 재배치

| | 임무 | 2단계 처리 |
|---|---|---|
| ① | 다음 미관측 → super `^cursor` | **규칙이 대체**(5-1) — 소멸 |
| ② | 전부 관측 → `^observed yes` + `_build_agenda` | **observe body 로**(D6) |
| ③ | 다음 미완료 cmp → super `^cmp-active` | compare 몫 — **범위 밖**, 그대로 유지 |

③ 때문에 **`select` operator 와 arg-substate 메커니즘은 2단계에서 제거하지 않는다.**
observe 만 규칙 경로로 옮기고 compare 는 기존 경로를 그대로 쓴다.

②를 규칙으로 못 쓰는 이유는 §2-3(결합 부정 부재)이고, ②가 없으면 `^to-compare` 가 서지 않아
compare 가 제안되지 않고 → select 도 열리지 않는 **닭-달걀**이 된다. 반드시 어딘가로 가야 한다.
`_build_agenda` 는 원래 `procedural_memory/operators/observe.py` 에 있는 함수이므로
호출 지점이 제자리로 돌아오는 셈이다.

`_op_observe` 말미:

```
관측 수행 후
  → 미관측 = focus그룹 − {^seen yes 인 것} − {방금 관측한 노드 f}
      남음 → 종료 (다음 사이클에 propose 가 다시 후보를 냄)
      없음 → (sid ^observed yes) + _build_agenda(ag, sid, focus그룹)
```

**`− {방금 관측한 노드 f}` 가 필수다.** `elaborate()`(`arbor/agent.py:257,260`)는 operator body 를
`settle` **앞에서** 실행한다 → body 가 도는 시점에 `apply*observe` 의 `(<f> ^seen yes)` 는 아직 WM
에 없다. 이를 빼먹으면 마지막 노드를 관측해도 "미관측 1개 남음"으로 읽혀 `^observed` 가 영영 안
서고, 그러면 `^to-compare` 도 안 서서 **관측 국면에서 무한 반복**한다.
(지금은 이 판정을 `select` 가 *다음 사이클의 substate* 에서 하므로 그때는 `^seen` 이 이미
materialize 돼 있어 문제가 없다 — 호출 지점을 옮기면서 새로 생기는 위험이다.)

세우고 난 다음 사이클의 순서: `-(<s> ^observed <x>)` 가 observe propose 를 막고,
`^to-compare yes` 가 `propose*compare` 를 발화시킨다 → 비교 국면으로 전환.

**PIXEL 계층 예외**: `_op_observe` 는 PIXEL 에서 focus 픽셀 전부를 body 안에서 bulk `^seen`
표시하고 조기 반환한다(성능 — 개별 픽셀 property 는 쓰지 않는다). 이 경로에서는 body 가 이미
`^seen` 을 직접 넣으므로 미관측 집합이 즉시 비고, ②가 같은 호출에서 곧장 성립한다. 결과는
현재(다음 사이클 select 이 판정)와 같고 사이클만 준다.

### 5-5. 부수효과 — 상위 level `^cursor` 전파

`select.py:29-37` 의 "관측 대상의 부모를, 그 부모를 `^focus` 로 가진 goal 의 `^cursor` 로 세움"도
사라진다. **로직 소비자는 없고** 대시보드 POINTER 마커(`debugger/dashboard.py:412` —
`POINTER = new Set(['focus','level','cursor','cmp-active'])`)만 쓴다.
§2-5 상 시각 단서를 잃지 않도록 observe body 가 ②와 함께 처리한다.

### 5-6. 2단계 검증

observe 1회가 **4 cycle → 1 cycle** 이 된다. move000a 기준 observe 70 + select 39 회가
observe 70 회로 접히고 총 cycle 수가 크게 준다. **행동 보존이 아니다** — 게이트는 정오다.

| 항목 | 기준 |
|---|---|
| 주 게이트 | `python -m debugger.score move` → **60/60** |
| 부차 | `mov2` · `objc` 점수 회귀 없음 |
| 흐름 | 트레이스에서 observe 1회 = 1 cycle · observe 로 인한 `select` 발화 0 |
| 결정성 (§2-6) | `PYTHONHASHSEED` 3종 동일 결과 |
| 대시보드 (§2-5) | operator 객체에 `^node` · TIE 후보(`^item`) · 상위 cursor 마커 유지 |

---

### 5-7. 실측 결과 (2026-07-31 전환 완료)

기준선 = `95788fa`(Phase 1 직전), 전환 후 = `c524681`.

| 항목 | 전환 전 | 전환 후 |
|---|---|---|
| `move` (주 게이트) | 60/60 | **60/60** |
| `mov2` · `objc` · `flip` · `rota` | 60/60 · 8/8 · 24/24 · 36/36 | **동일 (회귀 0)** |
| 결정성 `PYTHONHASHSEED` 0·1·2·3 | — | 4시드 모두 60/60 |
| `move000a` cycle | 176 | **97** |
| `move000a` operator | observe 70 · select 39 · compare 42 | **observe 20 · select 14 · compare 38** |
| TIE substate 발생 | (해당 없음 — run 이 죽음) | **0** (preference 가 DECIDE 에서 해소) |
| 전체 테스트 | 1 failed / 199 passed | **224 passed / 0 failed** |
| `move` 총 소요 | 45s (0.75s/task) | 69s (1.15s/task) |

`select` 은 이제 **compare 몫만** 발화한다(observe 는 arg 를 operator 에 싣고 preference 로 고름).
문제별 cycle 수가 갈린다(§2-4): move000a·c = 97, move000b·d = 119.

소요 1.5배는 후보 N개를 실제로 제안하는 구조적 비용이다(복잡도는 동일, 상수만 증가 — 리뷰 확인).
단항 preference 로 바꾸기 전에는 이항 cross-product 로 N² 였고 move000a 한 문제가 155.9초였다.

전체 테스트가 199→224 passed 로 는 것은 신규 테스트(+21)와 **전역 오염 수정**(`51496ee`) 때문이다:
`test_literal_gridprops` 가 `verify` 모듈 함수를 복원 없이 monkeypatch 해 이후 모든 테스트가 망가진
operator 로 솔버를 돌리고 있었다. 그 탓에 "사전 존재 실패"로 취급되던 2건이 실은 이 오염이었고,
게이트 "새 실패 0" 이 측정 불가능한 상태였다.

## 6. 범위 밖 (후속)

- **compare 전환** — `^cmp` agenda(`^cmp`/`^order`/`^done`)는 observe 의 `^focus` 와 구조가 달라
  별도 설계가 필요하다. 이것이 끝나야 `select` operator 와 arg-substate 가 완전히 사라진다.
- **hypothesize 이후 구간 전개** — `resolve` 의 후보식 33개, `coloring` 의 셀 N개,
  `generalize` 의 정렬을 operator 후보로 펼치는 작업. 이 spec 의 인프라가 그 전제다.
- **매처에 비교 술어 / 결합 부정 추가** — 커널 충실도상 언젠가 필요하지만(진짜 Soar 에 있다)
  오라클 차등테스트 재검증을 동반하므로 별도 작업.
- **`(<o> ^node <f>)` 의 미바인딩 `<f>`** — `production_rules/` 의 hypothesize·synthesize 등
  여러 규칙이 조건에 없는 `<f>` 를 `^node` 로 방출해 gensym id 가 붙는다(무의미한 값).
  동작에 영향은 없으나 정리 대상.
- **`tests/golden_steps.json`** — 이를 돌리던 `verify_refactor.py` 가 이미 없고 코드 참조도 0이다.
  살아있는 게이트는 `debugger.score` 뿐이므로 이번에 갱신하지 않는다. 별도 정리 대상.

## 7. 위험

| 위험 | 완화 |
|---|---|
| fold ↔ TIE 진동으로 `max_cycles` 소진 | **부모가 decidable 할 때만 fold**(§4-2). 단위 테스트 ④. (substate 중복 생성은 경로 자체가 없다 — §4-1 정정) |
| 2단계에서 `^observed` 전환이 안 걸려 관측이 무한 반복 | **가장 큰 위험.** 원인은 body 가 `settle` 앞에서 도는 실행 순서다(§5-4) — 미관측 집합에서 방금 관측한 노드를 반드시 뺀다. 트레이스에서 `^observed`/`^to-compare` 가 서는 사이클을 확인 |
| indifferent 규칙이 too broad — 나중에 진짜 순위 지식이 생겼을 때 덮어씀 | `=` 는 캐스케이드 **마지막 단계**다. best/better 규칙이 먼저 후보를 줄이므로 공존한다(프로브 ③④⑤) |
| 2단계에서 step 수 변화가 정오까지 흔듦 | 1단계를 별도 커밋으로 먼저 검증(60/60 불변)해 원인을 분리 |
| `_build_agenda` 호출 지점 이동으로 agenda 가 두 번 깔림 | `^observed yes` 존재를 가드로 확인 |

## 8. 커밋 계획

1. **1단계** — TIE 분기 + preference_rules/ + loader + indifferent 규칙 + 트레이스 보강 + 단위 테스트.
   게이트: move 60/60 (행동 완전 보존) + `tests/` 전체 통과.
2. **2단계** — observe 규칙 전환 + body arg 읽기 + ② 이관 + 상위 cursor 유지.
   게이트: move 60/60 + mov2/objc 회귀 없음 + observe 1 cycle 확인.

각 커밋은 코드 실행·검증을 끝낸 뒤에 만든다.
