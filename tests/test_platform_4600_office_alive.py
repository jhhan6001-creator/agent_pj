"""Platform 4.60.0: 라이브 오피스가 살아 움직인다 — 길 · 걸음 · 진행표(쉬는 몸짓 · 일하는 사이 동작 · 완료 한 번) (ADR 062)."""
import json

import pytest
from .screen_code import needs_node, read, run_screen

pytestmark = needs_node

IMPORTS = {
    "components/office/crew.ts": "Crew", "components/office/floor.ts": "BLOCKS, blocked, iso, route, seatsOf",
    "components/office/walk.ts": "facing, planWalk, ungrid", "components/office/sprites.ts": "CLIPS, stripOf",
}
# 시계와 주사위를 손으로 돌리는 오피스. 한 번짜리 동작은 화면 대신 여기서 끝났다고 알린다
STAGE = """
  const ids = ['router','planner','strategist','researcher','hw_eng','fw_eng','me_eng','reviewer','ppt_builder','pmo_wbs'];
  const home = { router:'plan', planner:'plan', strategist:'plan', researcher:'research', hw_eng:'lab', fw_eng:'lab', me_eng:'lab', reviewer:'review', ppt_builder:'review', pmo_wbs:'review' };
  let now = 0, n = 0, seed = SEED; const jobs = new Map();
  const clock = { now: () => now, random: () => (seed = (seed * 16807) % 2147483647) / 2147483647,
    later: (fn, ms) => { jobs.set(++n, { at: now + ms, fn }); return n; }, cancel: (id) => { jobs.delete(id); } };
  const all = (f = () => ({})) => ids.map((id) => ({ id, state: 'idle', zone: 'lounge', passed: false, ...f(id) }));
  const work = (id) => ({ state: id === 'researcher' ? 'research' : home[id] === 'review' ? 'review' : 'working', zone: home[id] });
  const crew = new Crew(all(), clock), log = [], shots = new Set();
  const seen = () => ids.map((id) => { const v = crew.view(id), p = v.walk ? v.walk.pos(now - v.walk.from) : iso(...v.seat);
    if (v.act.once && !shots.has(v.act.seq)) { shots.add(v.act.seq); jobs.set(++n, { at: now + CLIPS[v.act.clip].frames / CLIPS[v.act.clip].fps * 1000, fn: () => crew.ended(id, v.act.seq) }); }
    return { t: now, id, clip: v.act.clip, moving: v.act.moving, flip: !!v.act.flip, once: !!v.act.once, seq: v.act.seq, seat: v.seat, x: p[0], y: p[1], walk: !!v.walk && v.walk.legs.length > 0, begun: v.begun, cheer: v.cheer, spot: crew.spot(id) }; });
  const run = (ms) => { const end = now + ms; while (now < end) { now += 50; for (const [k, j] of [...jobs]) if (j.at <= now && jobs.has(k)) { jobs.delete(k); j.fn(); } log.push(...seen()); } };
  const on = { alive: true, calm: false };
"""


def office(body: str, seed: int = 7):
    return run_screen(IMPORTS, "(() => {" + STAGE.replace("SEED", str(seed)) + body + "})()")


def test_paths_go_around_furniture():
    out = run_screen(IMPORTS, """(() => {
      const zones = ['plan', 'research', 'lab', 'review', 'lounge'], spots = zones.flatMap(seatsOf), bad = [], far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
      let most = 0;
      for (const a of spots) for (const b of spots) if (a !== b) {
        const p = route(a, b), len = p.slice(1).reduce((s, q, i) => s + far(q, p[i]), 0);
        most = Math.max(most, len / far(a, b));
        for (let i = 1; i < p.length; i++) for (let k = 0; k <= 40; k++) {
          const q = [p[i-1][0] + (p[i][0] - p[i-1][0]) * k / 40, p[i-1][1] + (p[i][1] - p[i-1][1]) * k / 40];
          // 모서리를 0.06칸까지 스치는 것은 몸 반폭(0.27칸) 안이다
          if ([[0,0],[.06,0],[-.06,0],[0,.06],[0,-.06]].every(([x, y]) => blocked(q[0] + x, q[1] + y)) && far(q, a) > 0.55 && far(q, b) > 0.55) bad.push([a, b, q]);
        }
      }
      return { seats: spots.filter((s) => blocked(...s)), bad: bad.slice(0, 3), most, back: ungrid(iso(3.5, 6.25)),
        near: Math.min(...zones.flatMap((z) => seatsOf(z).flatMap((a, i) => seatsOf(z).slice(i + 1).map((b) => far(a, b))))) };
    })()""")
    assert out["seats"] == [] and out["bad"] == []
    assert out["most"] < 1.8 and out["near"] > 0.9 and out["back"] == [3.5, 6.25]


def test_steps_match_the_ground():
    """출발과 정지가 부드럽고, 걷는 띠의 빠르기가 실제 이동 속도를 따라간다."""
    out = run_screen(IMPORTS, """[['trot', [[7.75, 4.9], [1, 1.6]]], ['trot', [[11.65, 6.35], [6, 3], [1, 1.6]]], ['stroll', [[7.75, 4.9], [7.75, 6.35]]]].map(([g, p]) => {
      const w = planWalk(p, g), v = []; for (let t = 0; t + 20 <= w.dur; t += 20) { const a = w.pos(t), b = w.pos(t + 20); v.push(Math.hypot(b[0] - a[0], b[1] - a[1]) * 50); }
      return { dur: w.dur, fps: w.fps, top: Math.max(...v), first: v[0], last: v[v.length - 1], legs: w.legs, end: w.pos(1e9), goal: iso(...p[p.length - 1]) }; })""")
    for w, (fps, pace) in zip(out, ((22, 49), (22, 49), (15, 16.5))):
        assert w["top"] / pace == pytest.approx(w["fps"] / fps, rel=0.04) and w["fps"] <= 28
        assert w["first"] < w["top"] * 0.2 and w["last"] < w["top"] * 0.2
        assert w["end"] == w["goal"] and w["dur"] < 5000
    # f 는 왼쪽 아래, b 는 오른쪽 위를 보고 그렸다. 반대쪽은 뒤집는다
    assert run_screen(IMPORTS, "[[-1, 1], [1, 1], [1, -1], [-1, -1], [5, 0]].map(([x, y]) => facing(x, y))") == [
        {"back": False, "flip": False}, {"back": False, "flip": True}, {"back": True, "flip": False}, {"back": True, "flip": True}, {"back": False, "flip": True}]


@pytest.mark.parametrize("seed", [7, 77, 777])
def test_resting_office_is_alive(seed):
    """쉬는 2분: 모두 숨 쉬고 저마다 다른 때에 움직이되, 일하는 모습은 없고 휴식 구역을 벗어나지 않는다."""
    log = office("crew.sync(all(), on); run(120000); return log;", seed)
    rest = {"breath", "idle", "look", "stretch", "sip", "chat", "walkf", "walkb"}
    assert {r["clip"] for r in log} <= rest and all(r["moving"] or r["clip"] == "idle" for r in log)
    shots = {(r["id"], r["seq"]): r["clip"] for r in log if r["once"]}
    by = {i: [c for (a, _), c in shots.items() if a == i] for i in {r["id"] for r in log}}
    assert all(6 <= len(v) <= 45 for v in by.values())
    assert {"idle", "look"} <= set(shots.values()) and len(set(shots.values()) & {"stretch", "sip", "chat"}) >= 2
    ticks: dict[int, list] = {}
    for r in log:
        ticks.setdefault(r["t"], []).append(r)
    for rows in ticks.values():
        assert len({tuple(r["seat"]) for r in rows}) == 10  # 같은 자리에 둘이 서지 않는다
        assert all(6 <= r["seat"][0] and 4 <= r["seat"][1] for r in rows)
        assert sum(r["clip"] in ("sip", "stretch") for r in rows) <= 4 and sum(r["walk"] for r in rows) <= 1
    starts = sorted({next(r["t"] for r in log if (r["id"], r["seq"]) == k) for k in list(shots)[:10]})
    assert len(starts) >= 8  # 한꺼번에 움직이지 않는다


def test_talk_faces_each_other():
    for seed in range(1, 9):
        log = office("crew.sync(all(), on); run(60000); return log;", seed)
        for r in (r for r in log if r["clip"] == "chat"):
            near = [o for o in log if o["t"] == r["t"] and o["id"] != r["id"] and 20 < abs(o["x"] - r["x"]) < 48 and abs(o["y"] - r["y"]) < 28]
            # 왼쪽 사람은 뒤집혀 오른쪽을, 오른쪽 사람은 그대로 왼쪽을 본다
            assert any((o["x"] > r["x"]) == r["flip"] and o["flip"] != r["flip"] and o["clip"] == "breath" for o in near), r
        if any(r["clip"] == "chat" for r in log):
            return
    pytest.fail("대화가 한 번도 없었다")


def test_work_starts_and_finishes():
    out = office("""crew.sync(all(), on); run(3000); const seats = crew.places();
      crew.sync(all((id) => (id === 'hw_eng' ? work(id) : {})), on); run(20000); const mid = seen(), busy = log.splice(0);
      crew.sync(all((id) => (id === 'hw_eng' ? { passed: true } : {})), on); run(20000);
      return { seats, busy, mid, end: log };""")
    hw = [r for r in out["busy"] if r["id"] == "hw_eng" and r["t"] > 3000]
    assert {"runf", "runb"} & {r["clip"] for r in hw} and {"working", "workb"} <= {r["clip"] for r in hw}
    walked = [r for r in hw if r["walk"]]
    assert max(abs(b["x"] - a["x"]) + abs(b["y"] - a["y"]) for a, b in zip(hw, hw[1:])) < 6  # 순간 이동이 없다
    assert walked and hw[-1]["seat"][0] >= 8 and hw[-1]["seat"][1] < 4
    # 남은 사람은 자리를 새로 배정받지 않는다(느린 걸음으로 스스로 옮긴 사람은 빼고)
    strolled = {r["id"] for r in out["busy"] if r["clip"].startswith("walk")}
    assert all(out["seats"][r["id"]] == r["seat"] for r in out["mid"] if r["id"] not in strolled | {"hw_eng"})
    back = [r for r in out["end"] if r["id"] == "hw_eng"]
    done = {r["seq"] for r in back if r["clip"] == "done"}
    assert len(done) == 1 and back[-1]["cheer"] == 1
    assert not any(r["walk"] for r in back if r["clip"] == "done")  # 걸어온 뒤에 기뻐한다
    assert all(r["cheer"] == 0 for r in out["end"] if r["id"] != "hw_eng")
    # 시작 고리와 축하(ADR 061)는 그 자리에 닿은 순간이다. 몸이 있는 자리를 이펙트에도 그대로 알린다
    first = next(r for r in hw if r["begun"])
    assert first["spot"] == [first["x"], first["y"]] == run_screen(IMPORTS, f"iso(...{json.dumps(hw[-1]['seat'])})") or strolled
    assert not first["walk"] and first["clip"] == "working" and hw[-1]["begun"] == 1
    glad = next(r for r in back if r["cheer"])
    assert not glad["walk"] and glad["clip"] == "done" and all(r["begun"] == 0 for r in out["end"] if r["id"] != "hw_eng")


def test_everyone_at_once_and_change_of_mind():
    out = office("""crew.sync(all(), on); run(1000); crew.sync(all(work), on); run(1500);
      crew.sync(all((id) => (home[id] === 'lab' ? { state: 'error', zone: 'lab' } : work(id))), on); run(9000); const a = seen(); const cut = log.length;
      crew.sync(all(), on); run(1200); crew.sync(all(work), on); run(9000); return { a, b: seen(), log, cut };""")
    zones = lambda rows: {tuple(r["seat"]) for r in rows}  # noqa: E731
    assert len(zones(out["a"])) == 10 and len(zones(out["b"])) == 10
    assert [r["clip"] for r in out["a"] if r["id"] in ("hw_eng", "fw_eng", "me_eng")] == ["error"] * 3
    assert not any(r["clip"] in ("breath", "error") for r in out["b"]) and not any(r["cheer"] for r in out["b"])
    for i in {r["id"] for r in out["log"]}:  # 가던 길에 돌아서도 튀지 않는다
        me = [r for r in out["log"] if r["id"] == i]
        assert max(abs(b["x"] - a["x"]) + abs(b["y"] - a["y"]) for a, b in zip(me, me[1:])) < 6


def test_quiet_when_hidden_or_slow():
    out = office("""crew.sync(all(work), on); const first = seen(); run(4000); crew.sync(all(work), { alive: false, calm: false });
      const left = [...jobs.values()].length; run(9000); const off = seen(); crew.sync(all(), { alive: false, calm: false }); const moved = seen();
      crew.sync(all(), on); const back = seen(); log.length = 0; crew.sync(all((id) => (id === 'planner' ? work(id) : {})), { alive: true, calm: true }); run(90000);
      return { first, off, moved, back, calm: [...new Set(log.filter((r) => r.t > 25000).map((r) => r.clip))] };""")
    assert not any(r["walk"] for r in out["first"] + out["off"] + out["moved"] + out["back"])  # 첫 표시 · 다시 보일 때는 제자리
    assert not any(r["moving"] for r in out["off"]) and {r["clip"] for r in out["back"]} == {"breath"}
    assert set(out["calm"]) <= {"breath", "idle", "working", "runf", "runb"}


def test_lost_end_signal_recovers():
    """그림을 못 받아 끝 신호가 오지 않아도 스스로 돌아온다."""
    out = office("crew.sync(all(), on); const s = shots; for (let i = 0; i < 1e5; i++) s.add(i); run(60000); return log.filter((r) => r.t > 30000);")
    assert {r["clip"] for r in out} >= {"breath", "look"}


def test_new_clips_have_pictures():
    out = run_screen(IMPORTS, "({ clips: CLIPS, twins: ['researcher', 'reviewer', 'ppt_builder', 'pmo_wbs'].map((id) => [stripOf(id, 'workb').src, stripOf(id, 'reviewb').src]) })")
    for a, b in out["twins"]:
        assert a == b
    assert all(c["still"][0] in ("idle", "working", "review", "error", "done") for c in out["clips"].values())
    json.dumps(out)


def test_screen_wiring():
    office_tsx, hook, css = read("components/LiveOffice.tsx"), read("components/office/useCrew.ts"), read("index.css")
    assert "shown && awake && !still && !!seed" in office_tsx  # 보이지 않거나 움직임 줄이기이거나 기록을 받기 전이면 멈춘다
    assert "saveData" in hook and ".office-paused *" in css
    agent = next(line for line in css.splitlines() if line.startswith(".office-agent {"))
    assert "transition" not in agent  # 걸음은 useWalk 하나가 맡는다
    sprite = read("components/office/Sprite.tsx")
    fx = read("components/office/OfficeFx.tsx")
    assert "useWalk(ref, view);" in fx and "crew.spot(id)" in fx and "WALK_MS" not in fx  # 이펙트도 걷는 사람을 따라간다
    assert "waiting.current = next" in sprite and "onAnimationIteration" in sprite
