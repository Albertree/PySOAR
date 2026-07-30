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
