import json
from arbor.reasoning import program_ast as PA
from arbor.procedural_memory.operators.verify import _literal_grid_props


def test_literal_grid_props_from_output():
    out = [[0, 3, 3], [0, 0, 0]]                        # 2x3, 색 {0,3}
    size_leaf, color_leaf = _literal_grid_props(out)
    assert size_leaf == PA.const({"height": 2, "width": 3})
    assert color_leaf == PA.const([0, 3])              # sorted 색집합


def test_assembled_program_has_literal_size_not_pending():
    # skeleton(size=pending·color=pending·contents=pending) + 하강 coloring body → 조립 결과가
    # 그 pair 출력의 리터럴 size/color 를 갖고, pending 이 없어야 한다.
    import arbor.procedural_memory.operators.verify as V
    sk = PA.grid_program(PA.pending("size"), PA.pending("color"),
                         PA.set_grid_contents(PA.pending("contents"))["args"]["contents"])
    code = json.dumps(PA.program([PA.step("coloring", target=PA.ref("coord", PA.const([0, 1])),
                                          color=PA.const(3))]))

    class _Ag:
        task = {"train": [{"input": [[0, 0, 0], [0, 0, 0]], "output": [[0, 3, 0], [0, 0, 0]]}]}
        stack = []
        wm = []
    ag = _Ag()
    # grid-skeleton 을 조상 substate 대신 직접 주입하도록 monkeypatch (_find_grid_skeleton).
    # **반드시 복원한다**: 이 둘은 모듈 전역이라 복원하지 않으면 같은 프로세스의 이후 테스트가
    # 망가진 verify operator 로 실제 솔버를 돌리게 되고(pair_cursor 가 늘 0, skeleton 이 늘 고정),
    # test_op_transform·test_observe_agenda 처럼 솔버를 돌리는 테스트가 전체 실행에서만 실패해
    # "새 실패 0" 게이트를 측정 불가능하게 만든다(2026-07-30 원인 규명).
    _orig_skel, _orig_cursor = V._find_grid_skeleton, V.pair_cursor
    V._find_grid_skeleton = lambda a: json.dumps(sk)
    V.pair_cursor = lambda a: 0
    try:
        out = json.loads(V._assemble_pair_program(ag, code))
    finally:
        V._find_grid_skeleton, V.pair_cursor = _orig_skel, _orig_cursor
    parts = {s["call"]: s["args"] for s in out["body"]}
    assert parts["set_grid_size"]["size"] == PA.const({"height": 2, "width": 3})   # 출력 [[0,3,0],[0,0,0]] = 2x3
    assert parts["set_grid_color"]["color"] == PA.const([0, 3])                    # 색집합 {0,3}
    assert "pending" not in json.dumps(out)
