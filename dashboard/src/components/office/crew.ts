// Platform 4.60.0 라이브 오피스의 열 명을 움직이는 진행표 (ADR 062). 화면 그리기와 떨어져 있어 시계와 주사위를 바꿔 시험한다.
//  · 자리: 구역이 바뀐 사람만 옮긴다. 남은 사람은 제자리에 있다
//  · 이동: 가구와 사람을 피해 걷는다. 가는 길에 할 일이 바뀌면 지금 자리에서 방향을 튼다
//  · 쉬는 동안: 늘 숨 쉬고, 사람마다 다른 때에 눈을 깜빡이거나 두리번거리고, 가끔 기지개 · 음료 · 옆 사람과 대화 · 자리 옮기기를 한다
//  · 일하는 동안: 몇 번 되풀이한 뒤 손을 멈추고 생각하거나 고개를 끄덕이고, 드물게 같은 구역의 옆자리로 옮긴다
//  쉬는 사람은 일하는 자세를 쓰지 않는다. 완료 · 오류는 실제 상태가 바뀐 때에만 한 번 보인다
import type { OfficeState, Zone } from "./agents";
import type { Act } from "./Character";
import { route, seatsOf, iso, type Spot } from "./floor";
import { CLIPS, clipOf, type Clip } from "./sprites";
import { planWalk, ungrid, type Gait, type Walk } from "./walk";

export interface Member { id: string; state: OfficeState; zone: Zone; /** 방금 통과한 실행인지 */ passed: boolean }
export interface View { act: Act; /** 서 있을(도착할) 자리 */ seat: Spot; /** 걷는 중이면 시간표와 출발 시각 */ walk: (Walk & { id: number; from: number }) | null; /** 일할 자리에 닿은 횟수 · 통과하고 돌아와 기뻐한 횟수. 이펙트가 이 순간에 맞춘다 */ begun: number; cheer: number }
export interface Mode { /** 움직여도 되는가(화면에 보이고, 움직임 줄이기가 아니고, 실행 기록을 받았다) */ alive: boolean; /** 느린 기기: 숨쉬기 · 눈 깜빡임 · 이동만 */ calm: boolean }
interface Clock {
  now: () => number; random: () => number; later: (fn: () => void, ms: number) => number; cancel: (id: number) => void;
  /** 걸음 그림을 미리 받는다. 다 받기 전에 떠나면 서 있는 모습으로 미끄러진다 */ load: (id: string, clips: Clip[]) => Promise<unknown> | void;
}

const BUSY = new Set<OfficeState>(["working", "review", "research"]);
/** 쉬는 동안의 몸짓과 고를 확률의 무게. idle 은 눈 깜빡임이다 */
const REST: [Clip | "talk" | "roam", number][] = [["idle", 42], ["look", 26], ["sip", 9], ["stretch", 7], ["talk", 10], ["roam", 6]];
/** 한꺼번에 크게 움직이는 사람 수, 자리 옮기기 사이의 쉼(ms), 걸음 그림을 기다리는 한도(ms) */
const CROWD = 3, ROAM_GAP = 14000, LOAD_MAX = 700;
/** 일하다가 옆자리로 옮겨 볼 확률 */
const SHIFT = 0.12;
const BIG = new Set<Clip>(["sip", "stretch", "chat"]);

interface One extends Member { view: View; timers: Set<number>; next: (() => void) | null; /** 도착하면 보일 동작 */ after: Clip | null; /** 방금 맡은 일이라 닿으면 시작을 알린다 */ fresh: boolean; with: string }

export class Crew {
  private all = new Map<string, One>();
  private mode: Mode = { alive: false, calm: false };
  private subs = new Map<string, Set<() => void>>();
  private seq = 0;
  private roamed = -Infinity;
  private clock: Clock;
  private seats: Record<string, Spot> = {};

  constructor(members: Member[], clock: Partial<Clock> = {}) {
    this.clock = { now: () => performance.now(), random: Math.random, later: (fn, ms) => window.setTimeout(fn, ms), cancel: (id) => window.clearTimeout(id), load: () => undefined, ...clock };
    for (const m of members) this.all.set(m.id, { ...m, view: { act: this.still(m.state), seat: this.pick(m.zone, null), walk: null, begun: 0, cheer: 0 }, timers: new Set(), next: null, after: null, fresh: false, with: "" });
    this.note();
  }

  /** 지금 몸이 있는 그림판 자리 */
  spot = (id: string): Spot => this.at(this.all.get(id)!);
  view = (id: string) => this.all.get(id)!.view;
  /** 자리표. 누가 옮기면 새 객체가 된다 */
  places = () => this.seats;
  subscribe = (id: string, fn: () => void) => { let s = this.subs.get(id); if (!s) this.subs.set(id, s = new Set()); s.add(fn); return () => { s.delete(fn); }; };

  /** 실행 상태와 화면 형편을 알린다. 바뀐 사람만 움직인다 */
  sync(members: Member[], mode: Mode) {
    const woke = mode.alive && !this.mode.alive, slept = !mode.alive && this.mode.alive;
    this.mode = mode;
    if (slept) for (const a of this.all.values()) this.freeze(a);
    // 처음 기록을 받았거나 다시 보이게 된 순간에는 걷지 않고 제자리에서 시작한다
    if (woke) for (const m of members) { const a = this.all.get(m.id); if (a && a.zone !== m.zone) { a.zone = m.zone; a.state = m.state; this.put(a, { seat: this.pick(m.zone, a) }); } }
    let turn = 0;
    for (const m of members) {
      const a = this.all.get(m.id);
      if (!a) continue;
      const was = a.state, zone = a.zone;
      a.state = m.state; a.zone = m.zone; a.passed = m.passed;
      const moved = zone !== m.zone, changed = was !== m.state;
      if (woke) { this.rest(a); continue; }
      if (!moved && !changed) continue;
      if (changed) a.after = m.state === "error" ? "error" : m.state === "idle" && m.passed && BUSY.has(was) ? "done" : null;
      if (changed) a.fresh = BUSY.has(m.state) && !BUSY.has(was);
      if (!moved && a.view.walk) continue; // 가는 중이면 도착해서 이어 한다
      this.leave(a);
      if (moved) this.go(a, this.pick(m.zone, a), "trot", Math.min(900, turn++ * (120 + this.clock.random() * 160)));
      else this.arrive(a);
    }
    this.note();
  }

  /** 한 번짜리 동작이 끝났다. 끝난 그 동작의 신호만 받는다 */
  ended(id: string, seq: number) {
    const a = this.all.get(id);
    if (!a || a.view.walk || a.view.act.seq !== seq || !a.view.act.once) return;
    this.clear(a);
    const next = a.next;
    a.next = null;
    if (next) next(); else this.rest(a);
  }

  stop() { this.mode = { alive: false, calm: false }; for (const a of this.all.values()) this.freeze(a); }

  // ---------------------------------------------------------------- 안쪽
  private still = (state: OfficeState): Act => ({ clip: clipOf(state), moving: false, seq: 0 });
  private note() {
    const all = [...this.all.values()];
    if (all.every((a) => this.seats[a.id] === a.view.seat)) return;
    this.seats = Object.fromEntries(all.map((a) => [a.id, a.view.seat]));
    this.tell("*");
  }
  private tell(id: string) { this.subs.get(id)?.forEach((f) => f()); }
  private put(a: One, v: Partial<View>) { a.view = { ...a.view, ...v }; this.tell(a.id); }
  private later(a: One, ms: number, fn: () => void) { const t = this.clock.later(() => { a.timers.delete(t); fn(); }, ms); a.timers.add(t); }
  private clear(a: One) { a.timers.forEach((t) => this.clock.cancel(t)); a.timers.clear(); }
  private at = (a: One): Spot => (a.view.walk ? a.view.walk.pos(this.clock.now() - a.view.walk.from) : iso(...a.view.seat));

  /** 비어 있는 자리. 지금 선 곳에서 가까운 자리를 고르되, 처음에는 가운데부터 채운다 */
  private pick(zone: Zone, a: One | null): Spot {
    const taken = [...this.all.values()].filter((o) => o !== a).map((o) => o.view.seat.join());
    const seats = seatsOf(zone), free = seats.filter((s) => !taken.includes(s.join()));
    if (!free.length) return seats[seats.length - 1];
    if (!a || zone !== "lounge") return free[0];
    const [x, y] = ungrid(this.at(a));
    const main = free.filter((s) => seats.indexOf(s) < 10); // 끝의 두 자리는 서성일 때 쓴다
    return (main.length ? main : free).reduce((p, q) => (Math.hypot(q[0] - x, q[1] - y) < Math.hypot(p[0] - x, p[1] - y) ? q : p));
  }

  /** 멈춰야 할 때(가려짐 · 움직임 줄이기): 갈 곳에 이미 가 있는 정지 그림 */
  private freeze(a: One) { this.clear(a); a.next = null; a.after = null; a.fresh = false; a.with = ""; this.put(a, { act: this.still(a.state), walk: null }); }

  /** 하던 몸짓과 대화를 그만둔다 */
  private leave(a: One) {
    this.clear(a);
    a.next = null;
    const mate = a.with && this.all.get(a.with);
    a.with = "";
    if (mate && mate.with === a.id) { mate.with = ""; this.clear(mate); mate.next = null; this.rest(mate); }
  }

  private go(a: One, seat: Spot, gait: Gait, wait = 0) {
    if (!this.mode.alive) { a.after = null; a.fresh = false; this.put(a, { seat, walk: null, act: this.still(a.state) }); return; }
    // 여럿이 함께 떠날 때는 조금씩 어긋나게, 걸음 그림을 받은 뒤에 떠난다. 자리표는 갈 곳을 바로 알지만 몸은 아직 지금 자리에 있다
    const from = this.at(a), id = ++this.seq, set = () => a.view.walk?.id === id && this.set(a, from, seat, gait);
    let waited = false, loaded = false;
    this.put(a, { seat, walk: { id, from: this.clock.now(), dur: wait + LOAD_MAX, fps: 0, legs: [], pos: () => from }, ...(a.view.act.clip.startsWith("run") || a.view.act.clip.startsWith("walk") ? { act: { ...this.still(a.state), clip: "idle" } } : {}) });
    const job = this.clock.load(a.id, gait === "trot" ? ["runf", "runb"] : ["walkf", "walkb"]);
    if (job) job.then(() => { loaded = true; if (waited) set(); }, () => { loaded = true; if (waited) set(); }); else loaded = true;
    this.later(a, wait, () => { waited = true; if (loaded) set(); else this.later(a, LOAD_MAX, set); });
  }

  private set(a: One, from: Spot, seat: Spot, gait: Gait) {
    const others = [...this.all.values()].filter((o) => o !== a && !o.view.walk).map((o) => o.view.seat);
    this.clear(a);
    const walk = planWalk(route(ungrid(from), seat, others), gait);
    if (!walk) { this.put(a, { seat, walk: null }); this.arrive(a); return; }
    const step = (i: number): Act => ({ clip: walk.legs[i].clip, moving: true, flip: walk.legs[i].flip, fps: walk.fps, seq: ++this.seq });
    this.put(a, { seat, walk: { ...walk, id: ++this.seq, from: this.clock.now() }, act: step(0) });
    walk.legs.forEach((l, i) => { if (i) this.later(a, l.at, () => this.put(a, { act: step(i) })); });
    this.later(a, walk.dur, () => { this.put(a, { walk: null }); this.arrive(a); });
  }

  private arrive(a: One) {
    const clip = a.after;
    a.after = null;
    if (!this.mode.alive) { this.put(a, { act: this.still(a.state) }); return; }
    if (a.fresh) { a.fresh = false; this.put(a, { begun: a.view.begun + 1 }); }
    if (!clip) return this.rest(a);
    this.play(a, clip, false, false);
    if (clip === "done") this.put(a, { cheer: a.view.cheer + 1 });
  }

  /** 한 번짜리 동작. soft 면 지금 되풀이가 한 바퀴를 마칠 때 이어 붙는다 */
  private play(a: One, clip: Clip, flip = false, soft = true) {
    this.clear(a);
    const seq = ++this.seq;
    this.put(a, { act: { clip, moving: true, once: true, flip, soft: soft && !a.view.act.flip === !flip, seq } });
    // 그림을 못 받는 등으로 끝 신호가 오지 않아도 언젠가 돌아온다
    this.later(a, (CLIPS[clip].frames / CLIPS[clip].fps) * 1000 + 6000, () => this.ended(a.id, seq));
  }

  /** 상태에 맞는 바탕 동작으로 돌아가 다음 몸짓을 기다린다 */
  private rest(a: One, flip = false) {
    if (!this.mode.alive) return this.freeze(a);
    this.clear(a);
    if (a.state === "error") { this.put(a, { act: this.still("error") }); return; }
    const busy = BUSY.has(a.state), clip = busy ? clipOf(a.state) : "breath", cur = a.view.act;
    if (cur.clip !== clip || !cur.moving || cur.once || !!cur.flip !== flip) this.put(a, { act: { clip, moving: true, flip, soft: !cur.flip === !flip, seq: ++this.seq } });
    if (a.with) return;
    const r = this.clock.random();
    if (busy && this.mode.calm) return;
    // 작업 · 검토는 두 ~ 네 바퀴 되풀이한 뒤, 쉬는 사람은 2.5 ~ 9초 뒤
    this.later(a, busy ? (CLIPS[clip].frames / CLIPS[clip].fps) * 1000 * (2 + Math.floor(r * 3)) - 200 : 2500 + r * 6500, () => {
      if (!busy) this.gesture(a);
      else if (this.clock.random() >= SHIFT || !this.roam(a)) this.play(a, a.state === "review" ? "reviewb" : "workb");
    });
  }

  private gesture(a: One) {
    const list = [...this.all.values()], big = list.filter((o) => o.view.act.once && BIG.has(o.view.act.clip) || (o.state === "idle" && o.view.walk)).length;
    const table = this.mode.calm ? REST.slice(0, 1) : big >= CROWD ? REST.slice(0, 2) : REST;
    let r = this.clock.random() * table.reduce((s, [, w]) => s + w, 0), pick: (typeof REST)[number][0] = "idle";
    for (const [name, w] of table) { r -= w; if (r <= 0) { pick = name; break; } }
    if (pick === "talk" && this.talk(a)) return;
    if (pick === "roam" && this.roam(a)) return;
    this.play(a, pick === "talk" ? "look" : pick === "roam" ? "look" : pick);
  }

  /** 옆 사람과 마주 보고 한 마디씩 주고받는다. 화면 왼쪽 사람은 좌우를 뒤집어 상대를 본다 */
  private talk(a: One): boolean {
    const [x, y] = iso(...a.view.seat);
    const mate = [...this.all.values()].find((o) => {
      if (o === a || o.state !== "idle" || o.with || o.view.walk || o.view.act.once) return false;
      const [ox, oy] = iso(...o.view.seat);
      return Math.abs(ox - x) > 20 && Math.abs(ox - x) < 48 && Math.abs(oy - y) < 28;
    });
    if (!mate) return false;
    const left = x < iso(...mate.view.seat)[0] ? a : mate, right = left === a ? mate : a;
    a.with = mate.id; mate.with = a.id;
    const say = (who: One, turns: number) => {
      const other = who === left ? right : left;
      this.rest(other, other === left);
      this.play(who, "chat", who === left);
      who.next = () => { if (turns) say(other, turns - 1); else { left.with = right.with = ""; this.rest(left); this.rest(right); } };
    };
    say(a, 1 + Math.floor(this.clock.random() * 2));
    return true;
  }

  /** 자기 구역 안의 가까운 빈자리로 천천히 옮긴다 */
  private roam(a: One): boolean {
    const now = this.clock.now();
    if (now - this.roamed < ROAM_GAP) return false;
    const list = [...this.all.values()], taken = list.map((o) => o.view.seat.join()), [x, y] = a.view.seat;
    const free = seatsOf(a.zone).filter((s) => !taken.includes(s.join()) && Math.hypot(s[0] - x, s[1] - y) < 3.2);
    if (!free.length) return false;
    this.roamed = now;
    this.go(a, free[Math.floor(this.clock.random() * free.length)], "stroll");
    this.note();
    return true;
  }
}
