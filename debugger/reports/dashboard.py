# -*- coding: utf-8 -*-
"""ARBOR debugger.reports.dashboard — 풀이 과정 시각화(대시보드) 빌더 + 진입점.
build_agent 으로 태스크를 SOAR 로 구동, 트레이스를 dashboard.html 로 렌더.

    python -m debugger.reports.dashboard        # -> debugger/reports/dashboard.html
"""
from __future__ import annotations
import json, os, sys
from arbor.procedural_memory.loader import PRODUCTIONS, OP_DOCS
from arbor.agent import build_agent
from env.dataset import list_tasks, load_task


def _cycle_tree(events):
    """git dev-tree 용 **cycle 별 요약 노드** 목록. 각 노드 = 한 decision cycle:
      depth  = substate 깊이(S1=0, 하강할수록 +1) → 그래프의 lane(가로 위치)
      branch = 이 cycle 에 substate 가 생겼나(가지 침 = impasse)
      summary= 한 줄 요약 (무엇이 선택·적용됐나 / 뭐가 안돼 substate 가 났나)
      step   = 이 cycle 의 첫 이벤트 seq (노드 클릭 시 stepper 점프 대상)."""
    import re
    from itertools import groupby
    nodes = []
    for c, grp in groupby(events, key=lambda e: e["cycle"]):
        ec = list(grp)
        stk = ec[-1].get("goal_stack") or ["S1"]              # cycle 끝 시점의 goal 스택(=살아있는 lane 들)
        depth, gid = max(0, len(stk) - 1), stk[-1]
        op = None
        for e in ec:
            if e["kind"] == "op-select":
                m = re.search(r"name=([a-z]+)", e["label"])
                if m:
                    op = m.group(1)
        sub = [e for e in ec if e["kind"] == "substate"]
        applied = any(e["kind"] == "op-apply" and "새 substate" not in e["label"] for e in ec)
        subd = next((e for e in ec if e["kind"] == "substate" and "생성" in e["label"]), None)
        if sub:                                                   # 가지 침 (impasse → substate)
            lab = (subd or sub[-1])["label"]
            lv = re.search(r"level=([A-Z]+)", lab)
            if "하강" in lab:
                summ = f"‹{op or 'solve'}› 미구현 → 하강" + (f" · {lv.group(1)} 관측 시작" if lv else "")
            elif "arg" in lab:
                summ = f"‹{op or 'observe/compare'}› 대상 미정 → 대상 선택 substate"
            elif "자식 없음" in lab:
                summ = "더 하강할 계층 없음 → 종료"
            else:
                summ = lab[:70]
            knd = "branch"
        elif applied:
            summ, knd = f"‹{op}› 선택 → 적용", "apply"
        elif op:
            summ, knd = f"‹{op}› 제안·선택", "select"
        elif any(e["kind"] == "output" and "answer" in e["label"].lower() for e in ec):
            summ, knd = "답 제출(output)", "output"
        else:
            summ, knd = (ec[-1]["label"] or "")[:70], "phase"
        nodes.append({"cycle": c, "depth": depth, "goal": gid, "op": op or "", "kind": knd,
                      "branch": bool(sub), "summary": summ, "step": ec[0]["seq"], "stack": stk})
    return nodes


def _dash_data(task, tid="0a", max_cycles=500):   # observe+compare+aggregate+find+solve+…×levels
    from debugger.solve_cache import run_solve
    r = run_solve(tid, task, max_cycles=max_cycles)      # 1회 solve(+캐시) — program report 와 공유
    events, wm_states, attempts = r["events"], r["wm_states"], r["attempts"]
    # 제출 시도(3회 환경)를 대시보드 후보로: 각 시도의 답 격자 + 정답 여부.
    # HTML 은 c.answer 를 *테스트 pair 별 격자들의 리스트* 로 렌더(c.answer.map(grid)) →
    # 단일 test 답을 리스트로 감싼다.
    candidates = [{"answer": [a["answer"]] if a["answer"] else [],
                   "position": f"attempt {i + 1}: {a['hyp']}",
                   "color": "✓" if a["correct"] else "✗"}
                  for i, a in enumerate(attempts)]
    correct_i = next((i for i, a in enumerate(attempts) if a["correct"]), None)
    from debugger.dashboard import wm_deltas
    return {
        "id": tid, "events": events, "wm_states": wm_deltas(wm_states),
        "cycle_tree": _cycle_tree(events),                  # git dev-tree(좌측 패널) — cycle 노드 + substate 가지
        "grids": {"train": task["train"],
                  "test": [{"input": tp["input"]} for tp in task["test"]]},
        "candidates": candidates, "correct_attempt": correct_i, "n_steps": len(events),
    }


def _rules_manifest(productions=None):
    """규칙(production + preference) 리스트를 대시보드 rules 패널 형식으로 직렬화.
    `ref` = 이항 preference(better/worse/binary-indifferent)의 referent — 없으면 None.
    `productions` 를 생략하면 loader 가 읽은 module-level `PRODUCTIONS`(실제 규칙 전체)를 쓴다 —
    기존 호출부(`make_dashboard`)는 그대로 동작한다. 인자를 주면 그 리스트만 직렬화한다 — 테스트가
    합성 Production 을 넣어 이항/단항 referent 직렬화를 확인할 때 전역 PRODUCTIONS 를
    monkeypatch 하지 않고도(51496ee) 쓸 수 있게 하기 위함."""
    if productions is None:
        productions = PRODUCTIONS
    return [{"name": p.name,
             "if": [{"id": c.id, "attr": c.attr, "val": c.value, "neg": c.negated} for c in p.conditions],
             "then": [{"id": a.id, "attr": a.attr, "val": a.value, "pref": a.pref,
                       "ref": a.referent} for a in p.actions]}
            for p in productions]


def _safe_dash_data(task, tid, timeout_s=180):   # 제출 예산과 동일한 문제당 3분
    """_dash_data 를 **태스크당 타임아웃 + 예외 격리**로 감싼다. 일반 ARC-AGI 태스크는 솔버가
    가정한 구조(2 train + 1 test 등)와 달라 크래시하거나 오래 걸릴 수 있으므로, 한 태스크가
    전체 생성을 죽이지 않게 한다. 실패/초과 시 빈 이벤트 stub + ^error 필드 → 대시보드는 그
    태스크를 '무진행(n_steps=0)'으로 표시한다 (다양성 관찰이 목적이라 실패도 하나의 데이터)."""
    import signal
    stub = {"id": tid, "events": [], "wm_states": [],
            "grids": {"train": task.get("train", []),
                      "test": [{"input": tp["input"]} for tp in task.get("test", [])]},
            "candidates": [], "correct_attempt": None, "n_steps": 0, "error": None}
    if not hasattr(signal, "SIGALRM"):                   # Windows: SIGALRM 없음 → 타임아웃 없이 예외격리만
        try:                                             # (max_cycles 가 런타임을 bound 하므로 무한대기 없음)
            return _dash_data(task, tid)
        except Exception as e:                           # noqa: BLE001
            stub["error"] = f"{type(e).__name__}: {str(e)[:120]}"
            return stub
    class _TO(Exception):
        pass
    def _h(sig, frm):
        raise _TO()
    old = signal.signal(signal.SIGALRM, _h)
    try:
        signal.alarm(timeout_s)
        d = _dash_data(task, tid)
        signal.alarm(0)
        return d
    except _TO:
        stub["error"] = f"timeout>{timeout_s}s"
        return stub
    except Exception as e:                               # noqa: BLE001 (관찰용, 어떤 실패든 stub)
        stub["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return stub
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def make_dashboard(tasks, dataset="focus (slice 1)", out_name="dashboard.html",
                   report_href="program_report.html"):
    """tasks: [(tid, task_dict), ...] — 대시보드 TASK BROWSER 에 카드로 나열.
    out_name/report_href 로 다른 데이터셋(예: move)용 대시보드도 같은 구성으로 생성."""
    from debugger.dashboard import _HTML
    if isinstance(tasks, dict):                        # 단일 태스크 하위호환: make_dashboard(task_dict)
        tasks = [("task", tasks)]
    dash = []
    for i, (tid, t) in enumerate(tasks, 1):
        d = _safe_dash_data(t, tid)
        term = "" if d["n_steps"] == 0 else ("✓풀림" if d.get("correct_attempt") is not None else "종료/중지")
        print(f"  [{i:2}/{len(tasks)}] {tid:12} n_steps={d['n_steps']:6} {d.get('error') or term}", flush=True)
        dash.append(d)
    data = {"dataset": dataset, "tasks": dash,
            "rules": _rules_manifest(), "op_docs": OP_DOCS}
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), out_name)
    doc = _HTML.replace("__DATA__", json.dumps(data))
    # 상단 nav 링크(고정): 각 태스크의 PAIR.program(text+AST+시각화)+TASK.solution 을 확인하는
    # program 뷰어로 이동. 공유 _HTML 를 오염시키지 않으려 출력에만 주입한다.
    nav = (f'<a href="{report_href}" onclick="try{{location.href=\'{report_href}#\''
           '+D.tasks[ti].id;return false}catch(e){}" style="position:fixed;top:8px;right:12px;'
           'z-index:99999;background:#243b52;color:#bcd8f5;padding:6px 12px;border-radius:7px;'
           'text-decoration:none;font:13px/1 -apple-system,sans-serif;border:1px solid #3a5a7a;'
           'box-shadow:0 2px 8px #0006">▤ 이 문제 program 보기 →</a>')
    doc = doc.replace("<body>", "<body>" + nav, 1)
    with open(out, "w", encoding="utf-8") as f:
        f.write(doc)
    return out


def build_move_dashboard():
    """arc_human/move 전 태스크 → move_dashboard.html (dashboard 와 동일 구성)."""
    tasks = [(tid, load_task(p)) for tid, p in list_tasks("move")]
    print(f"move dashboard: {len(tasks)} 태스크 — max_cycles=500")
    return make_dashboard(tasks, dataset="arc_human/move",
                          out_name="move_dashboard.html",
                          report_href="move_program_report.html")


def build_objc_dashboard():
    """object_coloring 전 태스크 → objc_dashboard.html (dashboard 와 동일 구성)."""
    tasks = [(tid, load_task(p)) for tid, p in list_tasks("objc")]
    print(f"objc dashboard: {len(tasks)} 태스크 — max_cycles=500")
    return make_dashboard(tasks, dataset="arc_human/objc",
                          out_name="objc_dashboard.html",
                          report_href="objc_program_report.html")


def build_rotate_dashboard():
    """arc_human/rotate 전 태스크 → rotate_dashboard.html (dashboard 와 동일 구성)."""
    tasks = [(tid, load_task(p)) for tid, p in list_tasks("rotate")]
    print(f"rotate dashboard: {len(tasks)} 태스크 — max_cycles=500")
    return make_dashboard(tasks, dataset="arc_human/rota",
                          out_name="rotate_dashboard.html",
                          report_href="rotate_program_report.html")


if __name__ == "__main__":
    import sys
    from debugger.reports import program_report
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    if arg == "move":
        # arc_human/move 전용: move_dashboard.html + move_program_report.html (동일 구성)
        out = build_move_dashboard()
        print(f"wrote {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")
        mv = program_report.build_move()
        print(f"wrote {mv}\nopen it:  open {out}")
    elif arg == "objc":
        # object_coloring 전용: objc_dashboard.html + objc_program_report.html (동일 구성)
        out = build_objc_dashboard()
        print(f"wrote {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")
        oc = program_report.build_objc()
        print(f"wrote {oc}\nopen it:  open {out}")
    elif arg == "rotate":
        out = build_rotate_dashboard()
        print(f"wrote {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")
        rt = program_report.build_rotate()
        print(f"wrote {rt}\nopen it:  open {out}")
    else:
        # 사용자 요청(2026-07-17): 시간 단축 — 지정 ARC-AGI 5문제 제외. dashboard = easy a-h(8)
        # + 08ed6ac7(1) = 9. (easy000i·made000a/b 인프라는 데이터셋/코드에서 은퇴됨.)
        _SURVEY = ["easy000a", "easy000b", "easy000c", "easy000d",
                   "easy000e", "easy000f", "easy000g", "easy000h"] + ["08ed6ac7"]
        tasks = []
        for _tid in _SURVEY:
            for _ds in ("easy", "agi"):
                _hits = [(t, p) for t, p in list_tasks(_ds) if t == _tid]
                if _hits:
                    tasks.append((_hits[0][0], load_task(_hits[0][1])))
                    break                                                # 8 + 1 = 9
        print(f"survey: {len(tasks)} 태스크 ({', '.join(t for t, _ in tasks)}) — max_cycles=500")
        out = make_dashboard(tasks, dataset="survey = easy a-h(8) + 08ed6ac7")
        sz = os.path.getsize(out) / 1e6
        print(f"wrote {out}  ({sz:.1f} MB)")
        # companion 페이지: easy a-h program 뷰어 (nav 링크 대상; 스펙 §12)
        pv = program_report.build()
        print(f"wrote {pv}\nopen it:  open {out}")
