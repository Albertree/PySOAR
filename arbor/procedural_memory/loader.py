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
from __future__ import annotations

import glob
import json
import os

from arbor.soar import Cond, Action, Production

_RULES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "production_rules")
_PREF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preference_rules")


def _cond(d):
    return Cond(d["id"], d["attr"], d["value"], d.get("negated", False))


def _action(d):
    return Action(d["id"], d["attr"], d["value"], d.get("pref", "+"), d.get("referent"))


def _rule(entry):
    return (entry["order"],
            Production(entry["name"],
                       [_cond(c) for c in entry["conditions"]],
                       [_action(a) for a in entry["actions"]]))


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


PRODUCTIONS, OP_DOCS = load_rules()
