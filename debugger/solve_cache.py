# -*- coding: utf-8 -*-
"""solve 캐시 — 태스크를 1회만 solve 하고 그 결과를 dashboard·program report 가 공유한다.

병목은 ARBOR 솔버 재실행이었다(태스크당 2번: dashboard + report). 이 캐시로:
  · 한 번 solve 한 결과(events/wm/wm_states/attempts)를 디스크에 저장 → 두 리포트가 재사용(솔버 1회).
  · 입력(task JSON)도 솔버 코드도 안 바뀐 태스크는 재-solve 없이 캐시 로드 → 푼 문제/안 바뀐 문제 스킵.

캐시 키 = task 내용 해시 + **솔버 코드 지문**(`_code_fingerprint()`: production_rules/preference_rules
JSON + solve 경로 Python 모듈을 해시, Fix 1 · 2026-07-31). 예전엔 task 해시만 키였어서 솔버 로직을
바꿔도 캐시가 그대로 살아남아 **branch 이전 트레이스를 계속 서빙**하는 버그가 있었다 — 이제 솔버
소스가 바뀌면 지문이 달라져 캐시가 자동으로 낡는다. `debugger/traces/.solve_cache/` 를 수동으로
지울 필요는 없어졌지만, 완전히 새로 시작하고 싶으면 여전히 clear_cache() 로 지울 수 있다.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import pickle

# pickle 사용: wm_states 등에 튜플이 있어 JSON 라운드트립 시 list 로 바뀌면 wm_deltas 의 set 연산이
# 깨진다(unhashable list). pickle 은 튜플/객체를 그대로 보존한다.
_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "traces", ".solve_cache")

# 캐시 지문(위)에 포함할 솔버 소스 — 규칙 JSON + solve 경로가 실제 쓰는 Python 모듈(agent.py 의
# 단일 run·커널·operator body·지각·추론). 이 목록 밖(예: dashboard/report 렌더 코드)이 바뀌어도
# 캐시는 그대로 유효하다 — 그 코드는 solve 결과(events/wm/attempts)에 영향을 주지 않는다.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FINGERPRINT_TARGETS = [
    os.path.join(_REPO_ROOT, "arbor", "procedural_memory", "production_rules"),
    os.path.join(_REPO_ROOT, "arbor", "procedural_memory", "preference_rules"),
    os.path.join(_REPO_ROOT, "arbor", "agent.py"),
    os.path.join(_REPO_ROOT, "arbor", "soar"),
    os.path.join(_REPO_ROOT, "arbor", "procedural_memory", "operators"),
    os.path.join(_REPO_ROOT, "arbor", "perception"),
    os.path.join(_REPO_ROOT, "arbor", "reasoning"),
]


def _fingerprint_files():
    """`_FINGERPRINT_TARGETS` 아래 .py/.json 전부를 **정렬된** 절대경로 리스트로 (§2-6 결정성 —
    os.walk 의 디렉터리 순회 순서는 파일시스템에 달려 있어 sorted() 없이 그대로 해시에 먹이면
    실행마다 지문이 흔들릴 수 있다; __pycache__ 는 제외 — 소스가 아니라 빌드 산물)."""
    files = []
    for target in _FINGERPRINT_TARGETS:
        if os.path.isfile(target):
            files.append(target)
        elif os.path.isdir(target):
            for dirpath, dirnames, filenames in os.walk(target):
                dirnames[:] = [d for d in dirnames if d != "__pycache__"]
                for fn in filenames:
                    if fn.endswith(".py") or fn.endswith(".json"):
                        files.append(os.path.join(dirpath, fn))
    return sorted(files)


@functools.lru_cache(maxsize=None)
def _code_fingerprint() -> str:
    """솔버 소스 코드 지문 — **프로세스당 1회만 계산**(lru_cache; 태스크마다 트리를 훑으면 느리다).
    내용이 한 바이트라도 바뀌면 다른 지문이 나와 캐시가 자동으로 무효화된다(Fix 1)."""
    h = hashlib.md5()
    for path in _fingerprint_files():
        h.update(os.path.relpath(path, _REPO_ROOT).encode())
        h.update(open(path, "rb").read())
    return h.hexdigest()[:12]


def _task_hash(task) -> str:
    return hashlib.md5(json.dumps(task, sort_keys=True).encode()).hexdigest()[:12]


def clear_cache():
    """전체 solve 캐시 삭제(예: 지문 대상 밖의 변경을 강제로 반영하고 싶을 때). 평소엔 코드 지문이
    자동으로 캐시를 낡게 하므로 수동 호출이 필수는 아니다."""
    import shutil
    if os.path.isdir(_CACHE_DIR):
        shutil.rmtree(_CACHE_DIR)


def run_solve(tid, task, max_cycles=500, use_cache=True, mode="debug"):
    """태스크를 solve(또는 캐시 로드)해 {events, wm, wm_states, attempts, error} 반환.
    dashboard(_dash_data)·program report(_collect) 가 이 하나를 공유한다(솔버 1회).
    캐시 히트 = 같은 task 해시 + 같은 솔버 코드 지문 + 같은(이상) max_cycles → 솔버 재실행 없음.
    mode='score' → NullSink(방출·스냅샷 0, attempts 만) / 'debug' → JournalSink+Renderer."""
    h = _task_hash(task)
    cfp = _code_fingerprint()
    cf = os.path.join(_CACHE_DIR, f"{tid}.{mode}.pkl")
    if use_cache and os.path.exists(cf):
        try:
            c = pickle.load(open(cf, "rb"))
            if (c.get("hash") == h and c.get("code") == cfp
                    and c.get("max_cycles", 0) >= max_cycles):
                return c["result"]
        except (pickle.PickleError, KeyError, OSError, EOFError):
            pass
    from arbor.agent import build_agent
    if mode == "score":
        from arbor.trace.sink import NullSink
        agent = build_agent(task, tid)                # ArborAgent — 스스로 돈다
        agent.run(sink=NullSink(), max_cycles=max_cycles)
        result = {"events": [], "wm": [list(t) for t in agent.ag.wm],
                  "wm_states": [], "attempts": agent.attempts, "error": None}
    else:
        agent = build_agent(task, tid)                # JournalSink 기본(기록 → dashboard)
        agent.run(max_cycles=max_cycles)
        # agent.events/_wm_states = lazy render+memoize → 단일 render 재사용
        result = {"events": agent.events, "wm": [list(t) for t in agent.ag.wm],
                  "wm_states": agent._wm_states, "attempts": agent.attempts, "error": None}
    if use_cache:
        try:
            os.makedirs(_CACHE_DIR, exist_ok=True)
            pickle.dump({"hash": h, "code": cfp, "max_cycles": max_cycles, "result": result},
                        open(cf, "wb"))
        except (OSError, pickle.PickleError):
            pass
    return result
