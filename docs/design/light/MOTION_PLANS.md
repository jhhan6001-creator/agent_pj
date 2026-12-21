# RD-AX 화이트 톤 모션 계획서 (M-01 ~ M-15)

- 양식: [emilkowalski/skills](https://github.com/emilkowalski/skills) `improve-animations/PLAN-TEMPLATE.md`(82d613b). 한 건에 하나의 문제, 값은 모두 적었다.
- 기준 커밋: `6c88626` (main, 2026-12-20). 상위 문서: [화이트 톤 재설계 계획](../../PLAN_LIGHT_REDESIGN_2026-12-20.md) 8장.
- 실행하는 쪽에게: 단계의 「현재 코드」가 실제 코드와 다르면(기준 커밋 이후 바뀜) **임의로 고치지 말고 멈춘 뒤 보고한다.** 모든 건은 PR-4(M-11은 PR-3, M-12는 PR-6)에 들어간다. 움직임 값 외의 마크업 · 구조는 단계가 시키는 것만 바꾼다. 새 의존성을 추가하지 않는다.
- 공통 토큰(계획 8.1, `dashboard/src/styles/design-tokens.css`에 M-05가 넣는다): `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`, `--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1)`, `--ease-drawer: cubic-bezier(0.32, 0.72, 0, 1)`, `--dur-press: 160ms`, `--dur-hover: 150ms`, `--dur-tooltip: 150ms`, `--dur-menu-in: 180ms`, `--dur-menu-out: 120ms`, `--dur-popover-in: 200ms`, `--dur-popover-out: 140ms`, `--dur-tab: 200ms`, `--dur-panel-in: 260ms`, `--dur-panel-out: 200ms`, `--dur-modal-in: 250ms`, `--dur-modal-out: 180ms`, `--dur-sheet: 500ms`, `--dur-toast-in: 400ms`, `--dur-toast-out: 200ms`, `--dur-changed: 900ms`. **M-05를 가장 먼저 한다.**
- 모든 건의 공통 확인: `cd dashboard && npm run build`(tsc 포함) 성공, 루트 `python -m pytest -q` 통과(계획 13장의 시험 변경을 같은 커밋에), `git diff --check` 통과.

실행 순서: M-05 → M-11(PR-3) → M-02 → M-03 → M-01 → M-13 → M-06 → M-07 → M-04 → M-08 → M-10 → M-09 → M-14 → M-15 → M-12(PR-6). M-02를 M-03 앞에 두는 이유: M-03 끝의 `motion` 의존성 삭제는 두 `layoutId`(M-02 · M-03)가 모두 없어진 뒤에만 할 수 있다.

- **모션 감소 규칙을 넣는 자리**: 아래 계획서 코드의 `@media (prefers-reduced-motion: reduce) { … }` 조각은 새 블록을 만들지 말고 `index.css`의 기존 전역 모션 감소 블록(파일의 마지막 모션 감소 블록) 안에 넣는다. `test_platform_1120.py:96-97`과 `test_platform_1230.py:135-136`이 `css.rindex("@media (prefers-reduced-motion: reduce)")`로 마지막 블록만 읽는다(1.15.0 때 같은 이유로 옮긴 적이 있다).

---

## M-01 — 카드 hover 들림 제거, 경계 · 그림자로만 반응

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 빈도 · 목적(hover는 하루 수십 번 → 크게 줄임)
- **Estimated scope**: 2개 파일, 10줄 안팎

### Problem

누를 수 있는 카드가 hover마다 2px 떠오른다. 대시보드 카드는 하루 수십 번 지나가는 대상이라 움직임이 피로하고, 흰 화면에서는 그림자와 같이 움직여 화면이 출렁인다. taste-skill은 「떠오르지 않는 hover」를, emil 빈도 표는 「수십 번/일 → 없애거나 크게 줄임」을 요구한다.

```tsx
// dashboard/src/components/fx/SpotlightCard.tsx:66-68 — current
const motion = interactive
  ? "cursor-pointer transition-[transform,border-color,background-color,box-shadow] duration-hover ease-out hover:-translate-y-0.5 active:translate-y-0 active:scale-[0.985] active:duration-press motion-reduce:transform-none motion-reduce:hover:translate-y-0"
  : "transition-[border-color,background-color] duration-hover";
```

```css
/* dashboard/src/index.css:32-34 — current */
.tile-link { transition: transform var(--dur-tap) var(--ease-tap), border-color var(--dur-state) var(--ease-state), background-color var(--dur-state) var(--ease-state); }
.tile-link:hover { transform: translateY(-2px); border-color: rgb(1 178 186 / 0.35); background-color: theme("colors.ink.800"); }
.tile-link:active { transform: scale(0.985); }
```

### Target

```tsx
// SpotlightCard.tsx — target
const motion = interactive
  ? "press-card cursor-pointer transition-[border-color,background-color,box-shadow] duration-hover ease-[ease] hover:border-line-strong hover:shadow-e2"
  : "transition-[border-color,background-color] duration-hover ease-[ease]";
```

```css
/* index.css — target */
.tile-link { transition: border-color var(--dur-hover) ease, background-color var(--dur-hover) ease; }
@media (hover: hover) and (pointer: fine) {
  .tile-link:hover { border-color: rgb(var(--c-line-strong)); background-color: rgb(var(--c-surface-hover)); }
}
/* 누름은 M-13의 .press-card 로 */
```

### Repo conventions to follow

- Tailwind `hover:` 변형은 `future.hoverOnlyWhenSupported`로 이미 정밀 포인터에만 걸린다(`tailwind.config.js`). 원시 CSS는 직접 `@media (hover: hover) and (pointer: fine)`로 감싼다.
- 모범: `dashboard/src/index.css:514` `.pick` — 색 · 그림자만 전환한다.

### Steps

1. `SpotlightCard.tsx:66-68`을 Target으로 바꾼다. `hover:-translate-y-0.5`, `active:translate-y-0`, `active:scale-[0.985]`, `active:duration-press`, `motion-reduce:transform-none`, `motion-reduce:hover:translate-y-0`를 지운다(누름은 M-13의 `.press-card`).
2. `index.css:32-34`를 Target으로 바꾼다.
3. `index.css:475`의 모션 감소 규칙 `.tile-link:hover, .tile-link:active, .btn:not(:disabled):active { transform: none !important; }`에서 `.tile-link:hover`를 지운다(이제 들리지 않음). `.tile-link:active`와 `.btn` 부분은 M-13이 정리한다.
4. `tests/test_platform_1230.py:99`의 `"motion-reduce:hover:translate-y-0" in s`를 `"hover:-translate-y" not in s`로 바꾼다(계획 13장 T-16).

### Boundaries

- 카드의 바탕 · 경계 색 토큰(밝은 판)은 PR-3 · PR-5가 바꾼다. 이 건은 움직임 속성만.
- 포인터 광원(빛 레이어)은 M-01에서 건드리지 않는다(계획 7.1 (3)은 PR-4의 별도 작업).

### Verification

- **Mechanical**: `grep -rn "hover:-translate-y\|translateY(-2px)" dashboard/src` 결과 0건. build · pytest 통과.
- **Feel check**: 홈 「판단할 일」 카드 위로 마우스를 천천히 지나가며 확인한다.
  - 카드가 위로 움직이지 않고 경계와 그림자만 짙어진다.
  - 카드 여러 장을 빠르게 지나가도 화면이 출렁이지 않는다.
  - DevTools Animations 10%에서 transform 트랙이 없다.
- **Done when**: 들림 클래스 0건, 시험 갱신, 화면 확인.

---

## M-02 — 분할 선택 표시기를 `layoutId`에서 CSS 잘라내기로

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 성능(레이아웃 애니메이션은 주 스레드)
- **Estimated scope**: 2개 파일(SegTabs.tsx, index.css) + 시험 1곳

### Problem

`SegTabs`의 활성 알약이 `motion`의 `layoutId`로 움직인다. 레이아웃 애니메이션은 모든 버전에서 주 스레드에서 돌아(emil STANDARDS 성능 절 118행, 표 「Tab indicator layoutId during route change」), 과제 작업실처럼 탭을 바꾸며 무거운 내용이 같이 그려질 때 끊긴다. 글자색 전환과 알약 이동의 시점도 어긋난다.

```tsx
// dashboard/src/components/SegTabs.tsx:35-37 — current
className={`seg ${grow ? "flex-1" : ""} ${size === "sm" ? "px-2.5 py-1 text-xs" : ""} ${on ? "font-semibold text-zinc-50" : ""}`}>
  {on && <m.span layoutId={`seg-${uid}`} className="seg-pill" aria-hidden
    transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }} />}
```

### Target

표시기(흰 알약) 하나를 탭 줄 전체 폭으로 깔고, 활성 탭 자리만 보이게 `clip-path: inset()`으로 잘라 그 값을 전환한다. `clip-path`는 STANDARDS 성능 절이 인정한 예외(합성 비용이 작다)이고, emil `animate/RECIPES.md` 「Tab indicator with a color transition」의 잘라내기 기법과 같다. 레시피는 글자색까지 맞추려고 탭 목록을 한 벌 더 그리지만, 밝은 판에서는 글자색 차이가 작아(`fg-muted #5C646F` ↔ `fg-strong #111922`) 복제 없이 표시기만 자르고 글자색은 같은 시간 · 곡선으로 전환한다. 글자 굵기는 모든 탭 500으로 고정해 선택할 때 탭 폭이 바뀌지 않게 한다(지금은 `font-semibold`로 바뀌어 뒤 탭들이 밀린다).

```tsx
// SegTabs.tsx — target (요지)
const rowRef = useRef<HTMLDivElement>(null);
const [clip, setClip] = useState<string | null>(null);
useLayoutEffect(() => {
  const row = rowRef.current;
  const btn = row?.querySelector<HTMLElement>(`[data-id="${CSS.escape(value)}"]`);
  if (!row || !btn) return;
  const update = () => {
    const l = btn.offsetLeft, r = row.offsetWidth - (btn.offsetLeft + btn.offsetWidth);
    setClip(`inset(0 ${r}px 0 ${l}px round 7px)`);
  };
  update();
  const ro = new ResizeObserver(update); ro.observe(row); ro.observe(btn);
  return () => ro.disconnect();
}, [value, items.length]);

<div ref={ref} role="tablist" … className={`seg-bar …`}>
  <div ref={rowRef} className="seg-row">
    {clip && <span aria-hidden className="seg-indicator-wrap"><span className="seg-indicator" style={{ clipPath: clip }} /></span>}
    {items.map((it) => /* 지금과 같은 단추. on 이어도 m.span 없음, 클래스는 `seg ${on ? "is-on" : ""}` */)}
  </div>
</div>
```

```css
/* index.css — target (계획 9.4 분할 선택 규격과 같은 치수: 우물 트랙 3px 여백 · 반경 10 · 알약 반경 7) */
.seg-bar { display: flex; overflow-x: auto; scrollbar-width: none; padding: 3px; border-radius: 10px; background: rgb(var(--c-surface-sunken)); }
.seg-row { position: relative; display: flex; gap: 2px; min-width: max-content; }
.seg-indicator-wrap { position: absolute; inset: 0; z-index: 0; pointer-events: none; filter: drop-shadow(0 1px 1.5px rgb(17 25 34 / 0.10)); }
.seg-indicator { position: absolute; inset: 0; border-radius: 7px; background: rgb(var(--c-surface));
  box-shadow: inset 0 0 0 1px rgb(var(--c-overlay) / 0.04); transition: clip-path var(--dur-tab) var(--ease-in-out); }
.seg { position: relative; z-index: 1; height: 32px; padding: 0 14px; border-radius: 7px; font-weight: 500; color: rgb(var(--c-fg-muted));
  transition: color var(--dur-tab) var(--ease-in-out); }
.seg.is-on { color: rgb(var(--c-fg-strong)); }
@media (prefers-reduced-motion: reduce) { .seg-indicator { transition: none; } }
```

- 그림자는 잘린 표시기를 감싼 요소의 `drop-shadow`가 만든다(잘린 모양을 따라 생긴다). `box-shadow`는 `clip-path`에 같이 잘리므로 쓰지 않는다.

- 표시기를 줄(`.seg-row`) 안에 두므로 막대가 가로로 스크롤돼도 같이 움직인다(`.seg-bar`의 `overflow-x-auto`, index.css:97).
- 첫 그리기 전(`clip === null`)에는 표시기를 그리지 않는다. 그래서 처음 열 때 왼쪽에서 미끄러져 오는 움직임이 없다.

### Repo conventions to follow

- 키보드 조작(←/→/Home/End, `SegTabs.tsx:24-29`)과 `role="tab"` · `aria-selected` · `tabIndex`는 그대로 둔다.
- 표시기는 `.seg-row` 기준이라 트랙의 3px 여백 안쪽에 맞는다. 지금 `.seg-bar`(index.css:97)의 경계선 · `gap-1 p-1`은 Target 값으로 바꾼다.

### Steps

1. `SegTabs.tsx`에서 `import * as m from "motion/react-m";`과 36-37행의 `m.span`을 지운다. 단추 클래스에서 `font-semibold text-zinc-50`을 `is-on`으로 바꾼다.
2. Target의 `rowRef` · `useLayoutEffect` · `.seg-row` · `.seg-indicator`를 넣는다.
3. `index.css:100-101` `.seg-pill`을 지우고 Target CSS를 넣는다. `.seg`(:95)의 `text-zinc-400 transition hover:text-zinc-200`은 Target 값으로, hover는 `@media (hover: hover) and (pointer: fine) { .seg:not(.is-on):hover { color: rgb(var(--c-fg-secondary)); } }`. `.seg-on`(단독 사용 폴백, :96)은 `bg-surface text-fg-strong` + 같은 안쪽 선.
4. `tests/test_platform_1160.py:40`의 ``"layoutId={`seg-${uid}`}" in seg``를 `"seg-indicator" in seg and "layoutId" not in seg`로, `tests/test_platform_1230.py:76`의 `"duration: 0.18" in read("components/SegTabs.tsx")`를 `".seg-indicator" in css and "clip-path var(--dur-tab)" in css`로 바꾼다(계획 13장 T-12 · T-13).

### Boundaries

- 탭 내용 전환 자체는 움직이지 않는다(즉시 교체).
- `AppShell.tsx`의 `nav-pill`은 M-03이 처리한다.

### Verification

- **Mechanical**: `grep -n "layoutId" dashboard/src/components/SegTabs.tsx` 0건, build · pytest 통과.
- **Feel check**: 과제 작업실 탭을 ←/→로 빠르게 다섯 번 바꾼다.
  - 알약 이동과 글자색 전환이 같은 시간에 끝난다(10% 재생에서 확인).
  - 탭을 바꿔도 뒤쪽 탭들이 좌우로 밀리지 않는다(굵기 고정).
  - 연타 중 표시기가 처음부터 다시 출발하지 않고 지금 자리에서 이어 간다(전환이라 가능).
  - 10% 재생에서 `clip-path`만 움직이고 레이아웃 트랙이 없다.
  - 모션 감소에서 표시기가 즉시 옮겨 간다.
- **Done when**: 위 확인 통과, 탭 막대 가로 스크롤 상태에서도 정렬이 맞는다.

---

## M-03 — 화면 전환 · 메뉴 표시를 즉시로, `motion` 의존성 제거

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: HIGH
- **Category**: 빈도(화면 이동은 하루 수십 ~ 백 번)
- **Estimated scope**: 5개 파일 + package.json · package-lock.json + 시험 1곳. 전제: M-02 완료

### Problem

화면을 옮길 때마다 페이지 전체가 260ms 페이드로 나타나고, 사이드바 활성 알약이 280ms `layoutId`로 미끄러진다. 메뉴 이동은 하루 수십 ~ 백 번이라 emil 빈도 표의 「움직이지 않음」 대상이다. 키보드로 화면을 옮겨도 같은 애니메이션이 돈다.

```tsx
// dashboard/src/components/motion.tsx:31-33 — current
export function PageEnter({ children, k }: { children: ReactNode; k: string }) {
  return <div key={k} className="page-enter">{children}</div>;
}
```

```css
/* dashboard/src/index.css:265 — current */
.page-enter { animation: fade-in var(--t-enter) var(--ease-out) both; }
/* dashboard/src/index.css:324 — current (사용처 없음) */
.nav-ind { position: absolute; left: 0; width: 2px; background: var(--brand-primary); transition: transform 280ms var(--ease-out), height 280ms var(--ease-out), opacity var(--t-base); }
```

```tsx
// dashboard/src/layouts/AppShell.tsx:174-178 — current
{on && <m.span layoutId="nav-pill" aria-hidden className="absolute inset-0 rounded-lg border border-brand/30"
  style={{ background: "linear-gradient(90deg, rgb(1 178 186 / 0.18), rgb(1 178 186 / 0.04))" }}
  transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}>
  <span className="absolute -left-px top-2 bottom-2 w-[3px] rounded-full bg-brand" style={{ boxShadow: "var(--glow-teal-sm)" }} />
</m.span>}
```

```tsx
// dashboard/src/main.tsx:8-9, 41-47 — current
import { LazyMotion, MotionConfig } from "motion/react";
const motionFeatures = () => import("./lib/motionFeatures").then((r) => r.default);
…
<LazyMotion features={motionFeatures} strict>
  <MotionConfig reducedMotion="user">
    …
  </MotionConfig>
</LazyMotion>
```

### Target

```tsx
// motion.tsx — target: key 로 화면마다 새로 마운트하는 동작은 유지(상태 초기화에 쓰인다), 애니메이션만 없앤다
export function PageEnter({ children, k }: { children: ReactNode; k: string }) {
  return <div key={k}>{children}</div>;
}
```

```tsx
// AppShell.tsx — target: 활성 메뉴는 정적인 흰 알약(밝은 판) · 왼쪽 막대와 번짐 없음
className={`group relative flex h-[2.8rem] w-full items-center gap-3 rounded-lg px-3 text-t3 transition-colors duration-hover ${
  on ? "bg-surface font-semibold text-fg-strong shadow-raised-pill" : "font-medium text-fg-secondary hover:bg-overlay/[0.04] hover:text-fg-strong"}`}>
<Icon className={`relative h-[18px] w-[18px] shrink-0 ${on ? "text-accent-icon" : "text-fg-muted group-hover:text-fg-secondary"}`} strokeWidth={1.75} />
```

### Repo conventions to follow

- `PageEnter`의 `key`는 과제마다 화면 상태를 새로 시작하게 하므로 지우지 않는다(`App.tsx:175`).
- 색 전환 150ms는 남긴다(누른 뒤 색이 바뀌는 것은 피드백, 자리 이동은 아님).

### Steps

1. `motion.tsx:31-33`을 Target으로. `index.css:265` `.page-enter`와 `:324` `.nav-ind`를 지운다.
2. `AppShell.tsx:174-178`의 `m.span`을 지우고 단추 클래스를 Target으로. `import * as m from "motion/react-m"`(AppShell 상단)를 지운다.
3. 모바일 하단 메뉴(`MobileAppShell.tsx`)의 활성 표시도 이동 없이 색 · 아이콘만 바뀌는지 확인한다(지금 이동 애니메이션 없음, 확인만).
4. M-02가 끝났으면 `grep -rn "motion/react" dashboard/src`가 `main.tsx` · `lib/motionFeatures.ts`만 남는다. `main.tsx`의 `LazyMotion` · `MotionConfig`를 지우고 `lib/motionFeatures.ts`를 삭제한 뒤 `npm uninstall motion`(package.json · package-lock.json).
5. `tests/test_platform_1160.py:20`(`"motion" in pkg["dependencies"]`)와 `:42`(`LazyMotion` · `reducedMotion="user"`)를 「`motion` 의존성 없음, `layoutId` 0건」 검사로 바꾼다(계획 13장 T-14).

### Boundaries

- 코파일럿 패널 · 시트의 등장은 M-04 · 기존 vaul이 맡는다. 이 건은 화면 전환과 메뉴 표시만.
- 사이드바 색 · 크기 토큰의 밝은 판 전체는 PR-5(껍데기)에서 한다. 이 건에서는 활성 표시 클래스만.

### Verification

- **Mechanical**: `grep -rn "page-enter\|layoutId\|motion/react" dashboard/src` 0건. `npm run build` 뒤 `dist/assets`에 motion 지연 청크가 없다. pytest 통과.
- **Feel check**:
  - 사이드바에서 홈 → 달력 → 과제를 연달아 누르면 내용이 곧바로 바뀐다(페이드 없음).
  - 활성 메뉴 알약이 미끄러지지 않고 누른 칸에 바로 생긴다.
  - 브라우저 뒤로 가기 연타에서도 깜빡임이 없다.
- **Done when**: 위 확인, 번들 크기 비교(PR 설명에 dist js 바이트 전후 기록).

---

## M-04 — 코파일럿: 단축키는 지금처럼 즉시, 버튼으로 열 때만 버튼 쪽에서

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 원점 · 빈도
- **Estimated scope**: 1개 파일(GlobalCopilot.tsx) + index.css 몇 줄

### Problem

코파일럿은 지금 두 방법 모두 애니메이션 없이 나타난다. 단축키(Ctrl/⌘+K)는 이것이 맞다(하루 수십 번, emil 「단축키는 절대 움직이지 않는다」). 버튼으로 열 때는 패널이 어디서 왔는지 알 수 없다(원점 없음). 모바일에서는 화면 아래 붙은 패널이 갑자기 덮는다. 또 버튼이 hover에 커지고(`hover:scale-105`), 번지는 청록 그림자를 가진다.

```tsx
// dashboard/src/components/GlobalCopilot.tsx:170-178 — current (유지할 동작)
// Ctrl/Cmd + K: 어디서든 열고 입력창으로
useEffect(() => {
  const onKey = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      setTeaser(false);
      setOpen(true);
      window.setTimeout(() => inputRef.current?.focus(), 30);
```

```tsx
// GlobalCopilot.tsx:581-585, 595 — current
const panelPos = mobile
  ? "fixed inset-x-0 bottom-0 z-[80] rounded-t-2xl"
  : isDocked
    ? "fixed right-0 top-0 z-[70] h-dvh w-[420px] rounded-none border-l"
    : "w-[min(92vw,400px)] rounded-2xl";
className={`pointer-events-auto flex flex-col overflow-hidden border border-brand/40 bg-ink-900/95 shadow-[0_18px_50px_rgba(0,0,0,0.65)] backdrop-blur-xl ${panelPos}`}
```

```tsx
// GlobalCopilot.tsx:885 — current
className={`group relative flex h-12 items-center justify-center rounded-full border border-brand-ink/50 bg-gradient-to-br from-brand to-brand-dark text-white shadow-[0_8px_28px_rgba(1,178,186,0.45)] transition-transform hover:scale-105 active:scale-95 ${
```

### Target

- 열린 방법을 기억한다: `const [openedBy, setOpenedBy] = useState<"key" | "click">("key");` 단축키 → `"key"`, 버튼 · 말풍선 → `"click"`.
- `const { mounted, state } = usePresence(open, openedBy === "key" ? 0 : mobile ? 500 : 140);`(`lib/motion.ts:79`) 로 닫힘 전환이 끝날 때까지 붙여 둔다.
- 패널에 `data-state={state}` `data-opened-by={openedBy}`와 클래스 `copilot-panel`.

```css
/* index.css — target */
.copilot-panel { transform-origin: bottom right; }
.copilot-panel[data-opened-by="click"] { transition: opacity var(--dur-popover-out) var(--ease-out), transform var(--dur-popover-out) var(--ease-out); }
.copilot-panel[data-opened-by="click"][data-state="open"] { transition-duration: var(--dur-popover-in); }
.copilot-panel[data-opened-by="click"][data-state="closed"] { opacity: 0; transform: scale(0.96); }
@media (max-width: 767px) {
  .copilot-panel[data-opened-by="click"] { transform-origin: bottom center; transition: transform var(--dur-sheet) var(--ease-drawer); }
  .copilot-panel[data-opened-by="click"][data-state="closed"] { opacity: 1; transform: translateY(100%); }
}
/* 고정(도킹) 패널은 #root 여백이 바뀌므로 움직이지 않는다 */
html[data-copilot-dock] .copilot-panel { transition: none; transform: none; opacity: 1; }
```

- 버튼(885행): `glass press rounded-full border-line text-accent-strong shadow-e3` (계획 9장 「떠 있는 버튼」). `hover:scale-105`, `active:scale-95`, 그라데이션, 청록 번짐 그림자 삭제. 누름은 M-13 `.press`.

### Repo conventions to follow

- 모범: `dashboard/src/index.css:507-511` `.inspector` — `data-state`와 전환, 닫힌 뒤 클릭 차단.
- 모바일 시트 곡선과 시간은 vaul 기본(500ms `cubic-bezier(0.32, 0.72, 0, 1)`)과 맞춘다.

### Steps

1. 단축키 핸들러(173-178행)에서 `setOpenedBy("key")`를 `setOpen(true)` 앞에 추가. 버튼(883행) · 말풍선(870행) · 「바로 실행」 경로에서 `setOpenedBy("click")`.
2. `const panel = open && (` (588행)을 `const panel = mounted && (`로, 패널 `div`에 `data-state` · `data-opened-by` · `copilot-panel`을 붙인다.
3. 패널 클래스의 `shadow-[0_18px_50px_rgba(0,0,0,0.65)] backdrop-blur-xl bg-ink-900/95 border-brand/40`를 `glass-thick border-transparent`로(밝은 판 7.3).
4. 885행 버튼을 Target으로.
5. 모바일 뒷배경(856행 `bg-black/50`)은 `bg-scrim/[0.28] backdrop-blur-[2px]`, 같은 `data-state`로 투명도 전환(`--dur-sheet`).

### Boundaries

- 입력창 초점 이동(30ms 지연)은 그대로 둔다.
- 도킹(1280px 이상) 동작 · 단축키 동작은 바꾸지 않는다.

### Verification

- **Mechanical**: build · pytest(`test_v3_phase1_copilot_speed.py`의 `.copilot-hl` · `html[data-copilot-dock]` 단정 유지) 통과.
- **Feel check**:
  - Ctrl+K: 패널이 즉시 있고 입력창에 커서가 있다. 연속으로 열고 닫아도 움직임이 없다.
  - 데스크톱 버튼 클릭: 패널이 오른쪽 아래 버튼 쪽에서 커져 나온다(가운데에서 커지지 않음). 10% 재생으로 원점 확인.
  - 열리는 도중 버튼을 다시 누르면 지금 크기에서 되돌아간다(전환이라 끊김 없음).
  - 모바일: 아래에서 올라오고 같은 길로 내려간다.
  - 모션 감소: 이동 없이 투명도만.
- **Done when**: 네 경로(단축키 · 데스크톱 버튼 · 모바일 버튼 · 도킹) 확인.

---

## M-05 — 곡선 · 시간 토큰 교체, 원시 `:hover`는 정밀 포인터에서만

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 곡선 · 시간 · 포인터 한정
- **Estimated scope**: 3개 파일(design-tokens.css, tailwind.config.js, index.css), 호출부 치환 다수

### Problem

곡선이 다섯 가지(`(0.16,1,0.3,1)` · `(0.2,0,0,1)` · `(0.22,1,0.36,1)` · `(0.65,0,0.35,1)` · `ease-in-out`)로 흩어져 있고, 누름 90ms · 상태 220ms · 등장 280ms · 채움 650ms처럼 이름과 값이 많다. 원시 CSS `:hover`는 터치에서 눌렀을 때 hover가 남는다.

```css
/* dashboard/src/styles/design-tokens.css:56-68, 107-121 — current (발췌) */
--dur-fast: 150ms; --dur-menu-in: 180ms; --dur-menu-out: 150ms; --dur-panel-in: 270ms; --dur-panel-out: 250ms;
--ease-out-soft: cubic-bezier(0.2, 0, 0, 1);
--dur-tooltip: 150ms; --dur-changed-in: 150ms; --ease-enter: cubic-bezier(0.2, 0, 0, 1); --move-menu: 4px; --move-panel: 16px;
--dur-tap: 90ms; --dur-state: 220ms; --dur-enter: 280ms; --dur-exit: 180ms; --dur-fill: 650ms;
--dur-press: 90ms; --dur-hover: 140ms; --dur-tab: 180ms; --dur-expand: 220ms; --dur-modal: 240ms; --dur-drawer: 270ms; --dur-done: 500ms;
--ease-tap: cubic-bezier(0.22, 1, 0.36, 1); --ease-state: cubic-bezier(0.16, 1, 0.3, 1);
/* dashboard/src/index.css:243-250 — current */
:root { --ease-out: cubic-bezier(0.16, 1, 0.3, 1); --ease-in-out: cubic-bezier(0.65, 0, 0.35, 1);
  --t-fast: var(--dur-fast, 150ms); --t-base: 200ms; --t-enter: 260ms; --t-fill: 640ms; }
```

### Target

`design-tokens.css`의 움직임 토큰을 상단 「공통 토큰」 목록으로 바꾸고 별칭을 둔다.

```css
/* 호환 별칭(PR-7에서 호출부 정리 후 삭제) */
--ease-enter: var(--ease-out); --ease-state: var(--ease-out); --ease-tap: var(--ease-out); --ease-out-soft: var(--ease-out);
--t-fast: var(--dur-fast); --t-base: var(--dur-tab); --t-enter: var(--dur-panel-in); --t-fill: 300ms;
--dur-tap: var(--dur-press); --dur-state: var(--dur-tab); --dur-enter: var(--dur-panel-in); --dur-exit: var(--dur-panel-out);
--dur-expand: var(--dur-menu-in); --dur-modal: var(--dur-modal-in); --dur-drawer: var(--dur-sheet); --dur-done: 400ms;
--dur-changed-in: 150ms;   /* 시험 단정 유지 */
```

- `index.css:243-250`의 `:root` 블록은 지운다(토큰은 `design-tokens.css` 하나에만).
- `tailwind.config.js:71-73`: `transitionDuration`을 `{ fast: "150ms", hover: "150ms", press: "160ms", tooltip: "150ms", menu: "180ms", tab: "200ms", popover: "200ms", panel: "260ms", modal: "250ms", sheet: "500ms", toast: "400ms" }`, `transitionTimingFunction`을 `{ out: "cubic-bezier(0.23, 1, 0.32, 1)", "in-out": "cubic-bezier(0.77, 0, 0.175, 1)", drawer: "cubic-bezier(0.32, 0.72, 0, 1)" }`로. 이전 키(`tap` · `state` · `enter` · `fill` · `expand` · `drawer` · `done` · `out-soft`)를 쓰는 클래스는 `grep -rn "duration-\(tap\|state\|enter\|fill\|expand\|drawer\|done\)\|ease-\(out-soft\|tap\)" dashboard/src`로 찾아 새 키로 바꾼다.
- 원시 `:hover` 규칙을 `@media (hover: hover) and (pointer: fine) { … }`로 감싼다: `index.css:33`(M-01에서 처리), `:86` `.trow:hover, .hover-row:hover, tr:has(> .td):hover`, `:297-298` `.seg-wrap`, `:303` `.block-row`, `:334-335` `.fc .fc-event:hover`(M-12에서 처리), `:344` `.fc-daygrid-day:hover`.
- `ease-in` 계열 금지: `:276` `toast-out`의 `var(--ease-in-out)` 퇴장은 M-07에서 바꾼다.

### Repo conventions to follow

- 토큰 원본은 `dashboard/src/styles/design-tokens.css` 하나(1.14.0부터). Tailwind 값은 토큰과 같은 숫자를 쓴다(지금 `transitionDuration`처럼).
- 시험이 보는 이름 · 값: `--dur-fast`, `--dur-menu-in`, `--dur-panel-in`(test_platform_1140), `--dur-tooltip: 150ms`, `--dur-changed-in: 150ms`, `--move-menu: 4px`, `--move-panel: 16px`(test_platform_1150)는 그대로 남긴다. `--ease-enter`의 값 단정만 바뀐다(계획 13장).

### Steps

1. `design-tokens.css`에 공통 토큰과 별칭을 넣고 이전 값 줄을 지운다.
2. `index.css:243-250` 삭제. `--t-*`는 별칭이 받는다.
3. `tailwind.config.js:71-73` 교체, 이전 키 호출부 치환.
4. 원시 `:hover` 감싸기.
5. `tests/test_platform_1150.py:15`의 `--ease-enter: cubic-bezier(0.2, 0, 0, 1)` 단정을 `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)` · `--ease-enter: var(--ease-out)`로, `tests/test_platform_1230.py:67-72`의 Tailwind · 토큰 시간 단정을 새 값으로 바꾼다(계획 13장 T-08 · T-09 · T-10).

### Boundaries

- 개별 컴포넌트의 시간 결정(M-03 · M-06 등)은 각 건에서. 이 건은 토큰과 이름만.

### Verification

- **Mechanical**: `grep -rn "cubic-bezier(" dashboard/src --include=*.css --include=*.tsx`가 `design-tokens.css`와 `AiSignals`의 SVG 패킷 곡선(M-14에서 정리) 말고 없다. `grep -rn "ease-in[^-]" dashboard/src` 0건. build · pytest 통과.
- **Feel check**: 펼침 목록 · 상세 패널 · 모달을 열어 출발이 빠르고 끝이 부드러운지(10% 재생에서 첫 20%에 대부분 이동). 휴대폰에서 표 행을 눌렀을 때 hover 바탕이 남지 않는다.
- **Done when**: 곡선 3개 · 시간 토큰 목록으로 정리, 별칭으로 기존 호출부 동작 유지.

---

## M-06 — 모달 · 팝오버 · 펼침 · 툴팁의 원점과 퇴장

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 원점 · 퇴장 · 중단
- **Estimated scope**: index.css + 모달 9개 파일의 클래스

### Problem

모달은 키프레임 `pop`(8px 아래에서 scale .98)으로만 들어오고 닫힐 때는 즉시 사라진다. 뒷배경은 별도 키프레임이라 둘이 따로 논다. 달력 기간 요약 팝오버(`range-pop`)는 누른 칸이 아니라 가운데 기준으로 올라온다. `.dialog-in`은 자체 곡선을 쓴다.

```css
/* dashboard/src/index.css:254, 268-272, 466, 470 — current */
@keyframes pop { from { opacity: 0; transform: translateY(8px) scale(0.98); } to { opacity: 1; transform: none; } }
.overlay-in { animation: fade-in var(--t-base) var(--ease-out) both; }
.range-pop { animation: rise var(--t-base) var(--ease-out) both; }
.modal-in { animation: pop var(--dur-modal) var(--ease-out) both; box-shadow: theme("boxShadow.float"); }
.dialog-in { animation: dialog-in 260ms cubic-bezier(0.22, 1, 0.36, 1) both; }
@keyframes dialog-in { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
```

사용처: `.overlay-in` · `.modal-in` — `BottleneckModal.tsx:76-77`, `CharacterCustomizer.tsx:139-140`, `ExternalWorkBar.tsx:60-61`, `NewProjectKickoffModal.tsx:50, 53, 96`, `PhotoLightbox.tsx:36, 38`, `PlanReviewBoard.tsx:441`, `PromoteModal.tsx:73-74`, `ScheduleCalendarPage.tsx:61-62`, `StatusHome.tsx:81-82`. `.range-pop` — `RangeSummary.tsx:84`. `.dialog-in` — `ProjectDialogPanel.tsx:150, 234, 249`.

### Target

emil `animate/RECIPES.md` 「Modal」 · 「Dropdown, popover」 · 「Tooltip」.

```css
/* 모달: 가운데 고정(원점 예외), scale .96 + 불투명, 뒷배경과 같은 시간 */
.modal { transform-origin: center; transition: opacity var(--dur-modal-out) var(--ease-out), transform var(--dur-modal-out) var(--ease-out); box-shadow: var(--shadow-e4); }
.modal[data-state="open"] { transition-duration: var(--dur-modal-in); }
.modal[data-state="closed"] { opacity: 0; transform: scale(0.96); }
.scrim { background: rgb(var(--c-scrim) / 0.28); -webkit-backdrop-filter: blur(2px); backdrop-filter: blur(2px);
  transition: opacity var(--dur-modal-out) var(--ease-out); }
.scrim[data-state="open"] { transition-duration: var(--dur-modal-in); }
.scrim[data-state="closed"] { opacity: 0; }

/* 팝오버: 누른 것 쪽에서. --popover-origin 은 위치 계산 때 함께 넣는다(예: "12px top", "right bottom") */
.popover { transform-origin: var(--popover-origin, top left); transition: opacity var(--dur-popover-out) var(--ease-out), transform var(--dur-popover-out) var(--ease-out); box-shadow: var(--shadow-e3); }
.popover[data-state="open"] { transition-duration: var(--dur-popover-in); }
.popover[data-state="closed"] { opacity: 0; transform: scale(0.96); }

/* 툴팁: 지연은 지금 전역 툴팁(main.tsx)의 값 유지, 등장 150ms, 열린 툴팁이 있으면 이웃은 즉시 */
.tooltip { transform-origin: var(--popover-origin, bottom center); transition: opacity var(--dur-tooltip) var(--ease-out), transform var(--dur-tooltip) var(--ease-out); }
.tooltip[data-state="closed"] { opacity: 0; transform: scale(0.97); }
.tooltip[data-instant] { transition-duration: 0ms; }

/* 과제 대화 말풍선: 새 말풍선만 4px 올라오며 200ms */
.dialog-in { animation: dialog-in var(--dur-popover-in) var(--ease-out) both; }
@keyframes dialog-in { from { opacity: 0; transform: translateY(var(--move-menu)); } to { opacity: 1; transform: none; } }
```

### Repo conventions to follow

- 열림 · 닫힘 상태는 `lib/motion.ts:79` `usePresence(open, exitMs)`가 준다(`mounted`, `state`). 모범: `components/motion.tsx`의 `Disclosure`, `index.css:507-511` `.inspector`.
- 초점 복귀는 `hooks/useDialogFocus.ts` 그대로(test_platform_1230 `test_dialogs_return_focus`).

### Steps

1. 위 CSS를 넣고 `@keyframes pop`, `.overlay-in`, `.modal-in`, `.range-pop` 정의를 지운다.
2. 모달 9개 파일: 뒷배경 `overlay-in` → `scrim` + `data-state`, 패널 `modal-in` → `modal` + `data-state`. 각 파일에서 `const { mounted, state } = usePresence(open, 180)`로 닫힘 전환을 보인다. 지금 `open`이 부모에서 조건부 렌더(`{open && <Modal/>}`)인 파일은 부모 조건을 `mounted`로 옮기는 최소 변경만 한다.
3. `RangeSummary.tsx:84`: `range-pop` → `popover`, 위치 계산에서 끈 칸 쪽 모서리로 `--popover-origin`을 넣는다.
4. `.dialog-in`은 Target 값으로(사용처 그대로).
5. 메뉴 · 선택 목록(`Disclosure`)은 지금 규칙(`index.css:497-505`)을 유지하고 시간만 토큰(`--dur-menu-in` 180 · `--dur-menu-out` 120)으로 확인.
6. `tests/test_platform_1230.py:75`의 `".modal-in { animation: pop var(--dur-modal)" in css`를 `".modal[data-state=\"open\"] { transition-duration: var(--dur-modal-in); }" in css and "modal-in" not in css`로 바꾼다(계획 13장 T-11).

### Boundaries

- 모달 안 내용 · 단추 구성은 바꾸지 않는다(밝은 판 색은 PR-3 · PR-6).
- 토스트는 M-07.

### Verification

- **Mechanical**: `grep -rn "modal-in\|overlay-in\|range-pop" dashboard/src` 0건. build · pytest(`test_dialogs_return_focus`) 통과.
- **Feel check**:
  - 병목 보고 모달: 뒷배경과 패널이 한 몸처럼 같이 나타나고, Esc로 닫으면 180ms에 같이 사라진다.
  - 열리는 중 Esc: 지금 크기에서 되돌아간다.
  - 달력에서 기간을 끌어 놓으면 요약 팝오버가 놓은 칸 쪽에서 커진다(10% 재생).
  - 툴팁: 첫 툴팁만 지연 뒤 나타나고, 옆 단추로 옮기면 즉시 바뀐다.
- **Done when**: 모달 9개 · 팝오버 1개 · 툴팁 전역 확인.

---

## M-07 — 토스트를 키프레임에서 전환으로

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: HIGH
- **Category**: 중단(빠르게 반복되는 요소에 키프레임)
- **Estimated scope**: App.tsx 토스트 영역 + index.css 몇 줄

### Problem

토스트가 키프레임으로 들어오고(`rise` 260ms) 오른쪽으로 빠진다(`slide-out-right` 220ms `ease-in-out`). 저장 · 복사처럼 연달아 생기는 토스트에서 키프레임은 처음부터 다시 시작하고, 들어온 길(아래)과 나가는 길(오른쪽)이 다르다. emil 「Never Ship」 표: 토스트에 키프레임 금지, 들어온 길로 나간다.

```css
/* dashboard/src/index.css:274-278 — current */
.toast-in { animation: rise var(--t-enter) var(--ease-out) both; }
.toast-out { animation: slide-out-right 220ms var(--ease-in-out) both; }
.toast-bar { position: absolute; left: 0; right: 0; bottom: 0; height: 1px; transform-origin: left; background: currentColor; opacity: 0.35;
  animation: tick-line var(--toast-ms, 6000ms) linear both; }
```

```tsx
// dashboard/src/App.tsx:204-207 — current
<div key={t.id} role="status" onClick={() => dismissToast(t.id)} title="누르면 닫힙니다"
  className={`relative cursor-pointer overflow-hidden rounded-md border bg-ink-850 px-4 py-2.5 text-sm shadow-lg ${
    t.leaving ? "toast-out" : "toast-in"} ${
    t.tone === "err" ? "border-rose-900/80 text-rose-200" : "border-line-strong text-zinc-100"}`}>
```

### Target

emil `animate/RECIPES.md` 「Toast」(Sonner 방식: `ease`, 400ms, 들어온 길로).

```css
.toast { opacity: 1; transform: translateY(0); transition: opacity var(--dur-toast-in) ease, transform var(--dur-toast-in) ease; }
.toast[data-mounted="false"] { opacity: 0; transform: translateY(100%); }
.toast[data-leaving="true"] { opacity: 0; transform: translateY(100%); transition-duration: var(--dur-toast-out); }
.toast-bar { /* 지금 그대로: 남은 시간을 보여 주는 일정한 움직임(linear) */ }
```

```tsx
// App.tsx — target: 마운트 다음 프레임에 data-mounted=true
function ToastItem({ t, onDismiss }: { t: Toast; onDismiss: () => void }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => { const r = requestAnimationFrame(() => setMounted(true)); return () => cancelAnimationFrame(r); }, []);
  return (
    <div role="status" onClick={onDismiss} title="누르면 닫힙니다" data-mounted={mounted} data-leaving={!!t.leaving}
      className={`toast glass-thick relative cursor-pointer overflow-hidden rounded-lg px-4 py-2.5 text-t4-sub ${
        t.tone === "err" ? "text-danger" : "text-fg"}`}>
      …지금 내용(상태 점은 .led data-tone)…
    </div>
  );
}
```

### Repo conventions to follow

- 토스트 큐 · 6초 타이머 · 누르면 닫힘(`App.tsx:29-67`)은 그대로. `leaving` 뒤 제거까지의 지연을 `--dur-toast-out`과 같은 200ms로 맞춘다(지금 값 확인 후 조정).
- 유리 · 상태색은 계획 7.3 · 9장.

### Steps

1. `App.tsx` 토스트 렌더를 `ToastItem`으로 빼고 Target 속성을 붙인다. `toast-in` · `toast-out` 클래스를 지운다.
2. `index.css:274-276`을 Target CSS로. `@keyframes slide-out-right`(:255)는 다른 사용처가 없으면 지운다.
3. `leaving` 처리 후 실제 제거 지연이 200ms인지 확인(`dismissToast`).

### Boundaries

- 토스트 문구 · 개수 제한 · 위치(모바일 하단 메뉴 위)는 바꾸지 않는다.

### Verification

- **Mechanical**: `grep -rn "toast-in\|toast-out\|slide-out-right" dashboard/src` 0건, build · pytest 통과.
- **Feel check**:
  - 「복사」를 1초에 세 번 누른다: 토스트가 쌓이며 들어오고, 기존 토스트가 처음부터 다시 움직이지 않는다.
  - 닫힐 때 들어온 아래쪽으로 내려가며 사라진다.
  - 모션 감소: 이동 없이 투명도만.
- **Done when**: 연타 · 닫기 · 모션 감소 세 가지 확인.

---

## M-08 — 깜빡이는 점을 정지 LED로

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 목적(장식 반복) · impeccable `pulsing-dot`
- **Estimated scope**: index.css, tailwind.config.js, 9개 파일

### Problem

「살아 있음」을 깜빡임으로 보여 주는 점이 곳곳에 있다. 상시 깜빡임은 주의를 끌 이유가 없을 때도 시선을 뺏고, impeccable `pulsing-dot` 슬롭 규칙에 걸린다. 실행 중 표시는 쓸기 선(M-10)이 맡는다.

```css
/* dashboard/src/index.css:262, 311, 421 — current */
@keyframes live-dot { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }
.live-dot { animation: live-dot 2.4s var(--ease-in-out) infinite; }
.ai-dot { display: inline-block; width: 6px; height: 6px; border-radius: 999px; background: #01B2BA; animation: live-dot 1s ease-in-out infinite; }
```

```js
// dashboard/tailwind.config.js:74 — current
animation: { pulsering: "pulsering 1.8s ease-out infinite", subtle: "subtle 1.6s ease-in-out infinite", slidein: "slidein 160ms ease-out" },
```

사용처: `live-dot` — `AdminMonitor.tsx:147`, `AiQuickSheet.tsx:41, 58`, `Glyphs.tsx:23`, `AppShell.tsx:218`. `ai-dot` — `AiPulseBanner.tsx:66`, `AiWorking.tsx:93`, `ArtifactStudio.tsx:394`. `animate-pulse` — `AiPulseBanner.tsx:48`, `GlobalCopilot.tsx:757`, `TeamPulseWidget.tsx:69`, `Workspace.tsx:12`, `ui.tsx:28, 29, 33`. `animate-subtle` — `InspectorDrawer.tsx:180`.

### Target

계획 7.1 (6) `.led`.

```css
.led { display: inline-block; vertical-align: middle; width: 8px; height: 8px; border-radius: 999px; flex: none;
  background: rgb(var(--c-accent-led)); box-shadow: 0 0 0 3px rgb(var(--c-accent-100)); }
.led[data-tone="run"] { … } .led[data-tone="warn"] { … } .led[data-tone="danger"] { … } .led[data-tone="personal"] { … } .led[data-tone="off"] { … }
```

### Repo conventions to follow

- 상태는 늘 글자 · 아이콘과 같이 보인다(`components/Glyphs.tsx` `StatusMark`). LED만으로 상태를 말하지 않는다.
- 로딩 자리표시(`ui.tsx`의 `animate-pulse`가 스켈레톤이면)는 깜빡임이 아니라 로딩 표시라 `.skel`(지금 index.css:288)로 바꾸고 유지한다.

### Steps

1. `.led` 규칙을 넣는다. `.live-dot`, `.ai-dot`, `@keyframes live-dot`을 지운다.
2. 위 사용처를 하나씩 `<span className="led" data-tone="…" aria-hidden />`로 바꾼다. 상태 글자가 옆에 없으면 `sr-only` 글자를 함께 둔다.
3. `ui.tsx:28-33`: 스켈레톤 용도면 `.skel`로, 상태 점이면 `.led`로. `Workspace.tsx:12` · `TeamPulseWidget.tsx:69`도 같은 판단.
4. `tailwind.config.js`의 `pulsering` · `subtle` 애니메이션과 키프레임을 지운다(사용처 `InspectorDrawer.tsx:180` 정리 뒤).
5. `tests/test_platform_1230.py:122`의 `".ai-working .ai-dot { animation: none; }" in css`를 `"ai-dot" not in css and ".led {" in css`로 바꾼다(계획 13장 T-17).

### Boundaries

- 라이브 오피스 캐릭터 동작(`office-*`)은 이 건 밖(PR-6 계획 10장).

### Verification

- **Mechanical**: `grep -rn "live-dot\|ai-dot\|animate-pulse\|animate-subtle\|pulsering" dashboard/src` 0건(스켈레톤 `.skel` 제외). 화면 검사 `npm --prefix dashboard run shots:impeccable -- --theme light`에서 `pulsing-dot` 0건(이 규칙은 그린 화면에서만 판정된다. 계획 14.1).
- **Feel check**: 홈 · 사이드바 「지금 일하는 AI」 · 코파일럿 작업 줄을 10초 바라본다. 깜빡이는 것이 없고, 실행 중인 항목만 아래 선이 흐른다.
- **Done when**: 깜빡임 0, 상태마다 글자 또는 아이콘이 같이 있다.

---

## M-09 — 테두리 광선: 청록 한 색 · 6초 · 한 화면 하나 · 화면 밖 정지

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 목적 · 성능
- **Estimated scope**: BorderBeam.tsx + 사용처 3개 파일 + 새 훅 1개

### Problem

```tsx
// dashboard/src/components/fx/BorderBeam.tsx:12-21 — current
export function BorderBeam({
  colorFrom = "#01B2BA",
  colorTo = "#22D3EE",
  durationSec = 4.5,
  className = "",
}: BorderBeamProps) {
  const style: CSSProperties = {
    background: `conic-gradient(from 0deg, transparent 0deg, transparent 275deg, ${colorFrom} 325deg, ${colorTo} 355deg, transparent 360deg)`,
    animation: `spin ${durationSec}s linear infinite`,
  };
```

시안(#22D3EE) 끝색은 「네온」 인상의 핵심 원인이고, 4.5초 회전이 여러 카드에서 동시에 돈다(MobileStatusHome · MorningDesk · AiPulseBanner, 14곳). 화면 밖에서도 돈다.

### Target

```tsx
export function BorderBeam({ variant = "card", durationSec = variant === "edge" ? 3 : 6, className = "" }: BorderBeamProps) {
  const slot = useBeamSlot(variant);           // 같은 화면에서 card 광선은 하나만 true
  const ref = useOffscreenPause<HTMLDivElement>();
  if (!slot) return null;
  const from = variant === "edge" ? "rgb(var(--c-accent-600))" : "rgb(var(--c-accent-400))";
  const to = variant === "edge" ? "rgb(var(--c-accent-300))" : "rgb(var(--c-accent-led))";
  const style: CSSProperties = {
    background: `conic-gradient(from 0deg, transparent 0deg, transparent 250deg, ${from} 320deg, ${to} 350deg, transparent 360deg)`,
    animation: `spin ${durationSec}s linear infinite`,
  };
  …지금 마스크 구조 그대로, 바깥 div 에 ref…
}
```

```css
[data-offscreen] > .beam-rotor, html[data-hidden] .beam-rotor { animation-play-state: paused; }
@media (prefers-reduced-motion: reduce) { .beam-static { box-shadow: inset 0 0 0 1px rgb(var(--c-accent-line) / 0.5); } }
```

- `BeamSlotProvider`(같은 파일)를 `App.tsx`의 `PageEnter` 안쪽에 둔다. `useBeamSlot`은 첫 요청자(마운트 순서)에게만 `true`. `variant="edge"`(가장자리 빛 응답 중)는 따로 하나.
- 새 `hooks/useOffscreenPause.ts`: 모듈 전역 IntersectionObserver 하나(`rootMargin: "64px"`), 보이지 않으면 `data-offscreen` 속성. `main.tsx`에서 `visibilitychange` 때 `document.documentElement.dataset.hidden` 토글.

### Repo conventions to follow

- 지금처럼 마스크 안 큰 정사각형을 `transform: rotate`로 돌린다(합성 단계, STANDARDS 성능 절). CSS 변수로 각도를 돌리는 방식은 쓰지 않는다.
- 모범: `index.css:393` `.office-paused`(화면 밖 · 숨긴 탭 정지 규칙).

### Steps

1. Target대로 `BorderBeam.tsx`를 바꾸고 `colorFrom` · `colorTo` 속성을 없앤다(호출부에서 넘기는 곳이 있으면 지운다).
2. `useOffscreenPause` 훅 · `BeamSlotProvider`를 만든다.
3. 사용처 정리(계획 10장 화면별): 홈의 「AI가 일하는 중」 묶음 카드 하나에만 남기고, `AiPulseBanner` · `MorningDesk`의 나머지는 쓸기 선(M-10)으로.
4. 모션 감소: 회전 요소를 그리지 않고 `beam-static` 테두리.

### Boundaries

- 광선을 새 곳에 추가하지 않는다.

### Verification

- **Mechanical**: `grep -rn "#22D3EE\|brand-bright" dashboard/src` 0건(brand-bright 4곳 포함, 계획 12장). build · pytest 통과.
- **Feel check**: 실행 중 AI가 두 개인 합성 상태에서 홈을 연다. 광선은 묶음 카드 하나에서만 돈다. 스크롤해 카드를 화면 밖으로 보내면 멈춘다(DevTools Animations에서 재생 멈춤 확인).
- **Done when**: 한 화면 광선 1개, 화면 밖 정지, 모션 감소 정적.

---

## M-10 — 쓸기 선 하나로 통일 · 선형 · 화면 밖 정지

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: LOW
- **Category**: 일관성 · 성능
- **Estimated scope**: index.css + AiWorking · AiPulseBanner · SegmentedTrackBar

### Problem

같은 「실행 중」 신호가 세 벌이다.

```css
/* dashboard/src/index.css:294-296, 424-428, 461 — current */
.seg-run-live::after { content: ""; position: absolute; inset: 0; width: 60%;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,0.45), transparent);
  animation: sweep 1.8s var(--ease-in-out) infinite; }
.ai-bar { position: absolute; left: 0; right: 0; bottom: 0; height: 2px; overflow: hidden; background: rgba(1, 178, 186, 0.12); }
.ai-bar::after { content: ""; position: absolute; inset: 0; width: 40%; background: linear-gradient(90deg, transparent, #01B2BA, transparent);
  animation: ai-sweep 1.4s ease-in-out infinite; }
.ai-sweep-bar { left: 0; animation: ai-sweep 1.6s ease-in-out infinite; }
```

흰 바탕에서 `.seg-run-live`의 흰 45% 띠는 보이지 않는다.

### Target

계획 7.1 (4) `.light-sweep`(1.6s `linear`, 개인 AI 파랑 · 대기 정지 변형, `data-offscreen` 정지).

### Steps

1. `.light-sweep` 규칙을 넣는다.
2. `AiWorking`의 `.ai-bar` → `.light-sweep` + `data-source` · `data-state`. 지금 `is-personal` · `is-wait` 클래스 규칙(index.css:442-447, 454)은 속성 규칙으로 옮긴다.
3. `AiPulseBanner`의 `.ai-sweep-bar` → `.light-sweep`.
4. 진행 막대의 실행 중 칸(`.seg-run-live`, `SegmentedTrackBar`)은 칸 안 흰 띠 대신 칸 아래 2px `.light-sweep`로 바꾸거나, 칸 색을 `run-led`로 두고 쓸기를 없앤다(계획 9장 진행 막대: 후자 권장, 실행 중 표시는 카드 아래 선 하나).
5. 각 요소에 `useOffscreenPause` ref.
6. 지운다: `@keyframes sweep`(:258) · `ai-sweep`(:428), `.ai-bar*`, `.ai-sweep-bar`, `.seg-run-live*`. 모션 감소 블록의 해당 줄(:479, 485, 489)은 `.light-sweep::after { animation: none; width: 100%; opacity: .5; }` 한 줄로.
7. `tests/test_platform_1230.py:123`의 `".ai-working.is-wait .ai-bar::after { animation: none;" in css`를 `"ai-bar" not in css and ".light-sweep[data-state=\"wait\"]::after" in css`로 바꾼다(계획 13장 T-18).

### Verification

- **Mechanical**: `grep -rn "ai-bar\|ai-sweep\|seg-run-live\|@keyframes sweep" dashboard/src` 0건, build · pytest(test_platform_1120의 마지막 모션 감소 블록 단정 유지) 통과.
- **Feel check**: 엔진 실행 · 개인 AI 실행 · 승인 대기 세 카드를 나란히 본다. 앞의 둘은 같은 속도로 청록 · 파랑 선이 흐르고, 대기는 멈춘 호박색 선과 「PC에서 승인 필요」 글자.
- **Done when**: 실행 신호 한 가지, 화면 밖 정지.

---

## M-11 — 변경 강조 통일(숫자 흰색 번쩍임 수정 포함)

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: HIGH (밝은 테마에서 숫자가 순간 사라짐)
- **Category**: 상태 표시
- **Estimated scope**: index.css, Workspace.tsx(1곳). **PR-3에서 한다.**

### Problem

```css
/* dashboard/src/index.css:260, 281 — current */
@keyframes tick { 0% { color: #FFFFFF; } 100% { color: inherit; } }
.num-tick { animation: tick 600ms var(--ease-out); }
/* :284-285 */
@keyframes changed-row { 0% { background-color: transparent; } 10% { background-color: rgb(1 178 186 / 0.14); } 100% { background-color: transparent; } }
.is-changed { animation: changed-row 900ms var(--ease-out-soft) both; }
/* :467-469 */
.brief-changed { box-shadow: inset 2px 0 0 rgb(1 178 186 / 0.7); padding-left: 0.75rem; margin-left: -0.75rem;
  background: linear-gradient(90deg, rgb(1 178 186 / 0.07), transparent 60%); animation: brief-changed 1.6s ease-out; }
/* :523-524 */
.copilot-hl { outline: 2px solid var(--brand-primary); outline-offset: 2px; border-radius: 0.75rem; animation: copilot-hl 2s ease-out; }
@keyframes copilot-hl { 0% { box-shadow: 0 0 0 6px rgb(1 178 186 / 0.35); } 100% { box-shadow: 0 0 0 0 rgb(1 178 186 / 0); } }
```

흰 바탕에서 `#FFFFFF`로 시작하는 숫자는 600ms 동안 보이지 않는다(`AnimatedNumber` 15곳 · 7개 파일). 「바뀜」 표시가 네 가지 모양(흰 번쩍임, 청록 바탕, 왼쪽 띠 + 그라데이션, 청록 링)이다. 왼쪽 띠는 impeccable `side-tab`에 걸린다.

### Target

```css
--c-changed-ink: var(--c-accent-strong);   /* 어두운 테마는 248 250 252 (지금 흰색과 같은 효과) */
--c-changed-bg: var(--c-accent-50);        /* 어두운 테마는 1 178 186 / 0.14 */
@keyframes tick { 0% { color: rgb(var(--c-changed-ink)); } 100% { color: inherit; } }
.num-tick { animation: tick var(--dur-changed) var(--ease-out); }
@keyframes changed-row { 0% { background-color: transparent; } 10% { background-color: rgb(var(--c-changed-bg)); } 100% { background-color: transparent; } }
.is-changed, .brief-changed { animation: changed-row var(--dur-changed) var(--ease-out) both; border-radius: 6px; }
.copilot-hl { outline: 2px solid rgb(var(--c-accent-line)); outline-offset: 2px; border-radius: 0.75rem; animation: copilot-hl 1.2s var(--ease-out); }
@keyframes copilot-hl { 0% { box-shadow: 0 0 0 6px rgb(var(--c-accent-led) / 0.28); } 100% { box-shadow: 0 0 0 0 rgb(var(--c-accent-led) / 0); } }
```

- 「바뀜」은 바탕 한 번(행 · 문단)과 글자색 한 번(숫자) 두 가지로 끝난다. 남는 단서는 지금처럼 「새」 · 「방금 바뀜」 글자.

### Steps

1. 위 토큰 두 개를 `design-tokens.css`의 두 테마에 넣는다.
2. `index.css`의 네 규칙을 Target으로. `@keyframes brief-changed`를 지운다.
3. `Workspace.tsx:43` `.brief-changed`는 클래스 이름 그대로 두어도 된다(같은 규칙). 왼쪽 여백 보정(`padding-left` · `margin-left`)이 사라지므로 그 줄 정렬을 확인한다.
4. 모션 감소 블록의 `.brief-changed`(:490) 줄은 유지(애니메이션 없음, 최종 상태).

### Verification

- **Mechanical**: `grep -n "#FFFFFF" dashboard/src/index.css`에 `tick` 없음. build · pytest(test_v3_phase1 `.copilot-hl` 단정) 통과.
- **Feel check**: 밝은 테마에서 합성 이벤트로 KPI 숫자를 바꾼다. 숫자가 사라지지 않고 짙은 청록에서 본래 색으로 돌아온다. 새 의견 행은 옅은 청록 바탕이 한 번 지나간다.
- **Done when**: 두 테마 모두에서 숫자가 늘 읽힌다.

---

## M-12 — 달력 애니메이션 정리

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 빈도(보기 전환 수십 번) · 필터 hover
- **Estimated scope**: index.css 달력 블록. **PR-6에서 한다**(달력 밝은 판과 같이).

### Problem

```css
/* dashboard/src/index.css:331-335, 339, 342, 344, 347 — current */
.fc .fc-view-harness .fc-view { animation: fade-in var(--t-enter) var(--ease-out) both; }
.fc .fc-event { animation: rise 320ms var(--ease-out) both; transition: border-color var(--t-fast) var(--ease-out),
  background-color var(--t-fast) var(--ease-out), filter var(--t-fast) var(--ease-out); }
.fc .fc-event:hover { filter: brightness(1.2); }
.fc .ev-milestone:hover { border-color: #FFFFFF; }
… background-size: 17px 17px; animation: rise 320ms var(--ease-out) both; }
.fc .fc-list-event.ev-bottleneck { background-image: none !important; animation: rise 320ms var(--ease-out) both; }
.fc .fc-daygrid-day:hover { background-color: rgba(255,255,255,0.025); }
.fc .fc-day-today .fc-daygrid-day-frame::before { content: ""; position: absolute; left: 0; right: 0; top: 0; height: 2px; background: var(--grad-brand); box-shadow: 0 0 10px rgb(1 178 186 / 0.45); }
```

월 · 주 이동마다 모든 일정 막대가 320ms 올라오고 보기 전체가 페이드된다. `filter: brightness`는 흰 바탕에서 막대를 탁하게 만든다.

### Target

```css
/* 등장 · 보기 페이드 없음 */
.fc .fc-event { transition: border-color var(--dur-hover) ease, background-color var(--dur-hover) ease; }
@media (hover: hover) and (pointer: fine) {
  .fc .fc-event:hover { border-color: rgb(var(--c-line-control)); }
  .fc .ev-meeting:hover { background-color: rgb(var(--c-accent-100)); }
  .fc .fc-daygrid-day:hover { background-color: rgb(var(--c-overlay) / 0.025); }
}
/* 오늘 칸: 위 빛 막대 대신 옅은 칸 바탕 + 날짜 알약(계획 10.4) */
.fc .fc-day-today { background: rgb(var(--c-accent-softer)); }
.fc .fc-day-today .fc-daygrid-day-number { background: rgb(var(--c-accent-solid)); color: rgb(var(--c-fg-on-accent)); border-radius: 999px; padding: 0 0.45em; }
```

### Steps

1. `:331`, `:332`의 `animation`, `:334-335`, `:339`와 `:342`의 `animation`, `:347`의 `::before`를 지우고 Target으로.
2. 모션 감소 블록 `:476` `.fc .fc-day-today .fc-daygrid-day-frame::before { box-shadow: none; }`를 지운다(대상 없음).
3. `ScheduleCalendarPage.tsx`의 `AnimatedNumber`(띠 KPI)는 M-11 규칙 그대로.

### Verification

- **Mechanical**: `grep -n "fc-event.*animation\|fc-view.*animation\|brightness" dashboard/src/index.css` 0건.
- **Feel check**: 월간에서 다음 달 · 이전 달을 빠르게 다섯 번 넘긴다. 막대가 올라오지 않고 바로 그려진다. 일정 위 hover는 경계만 짙어진다. 기간 끌기 · 여러 달 끌기(`useMonthSpanDrag`)는 지금과 같다.
- **Done when**: 보기 전환에 움직임 0.

---

## M-13 — 누름 피드백 통일(27곳 → `.press` 하나)

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: LOW
- **Category**: 일관성 · 누름
- **Estimated scope**: index.css + 11개 파일 27곳

### Problem

누름 크기가 `scale-95` · `[0.975]` · `[0.98]` · `[0.985]` · `[0.99]` 다섯 가지이고, 시간은 Tailwind 기본(150ms) · 90ms(`--dur-press`)가 섞여 있다. 코파일럿 버튼은 hover에 커진다(`hover:scale-105`).

```css
/* dashboard/src/index.css:319-321 — current */
.btn { transition: background-color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out),
  color var(--t-fast) var(--ease-out), transform var(--t-fast) var(--ease-out); }
.btn:not(:disabled):active { transform: scale(0.975); }
```

사용처: `AiQuickSheet.tsx:55` · `UrgentTaskPanel.tsx:222, 354` · `SwipeableRow.tsx:185` · `MobileStatusHome.tsx:255, 314, 319, 328` · `MobileAiCommandSheet.tsx:332, 347, 368, 445, 468, 482` · `NextActionWidget.tsx:197` · `GlobalCopilot.tsx:622, 885` · `fx/MobileTactileCard.tsx:35, 102` · `fx/SpotlightCard.tsx:67` · `MobileAppShell.tsx:33, 192` · `ProjectWorkspace.tsx:237, 257, 392`.

### Target

emil `animate/RECIPES.md` 「Button press」.

```css
.press, .btn { transition: transform var(--dur-press) var(--ease-out), background-color var(--dur-hover) ease, border-color var(--dur-hover) ease, color var(--dur-hover) ease, box-shadow var(--dur-hover) ease; }
.press:not(:disabled):active, .btn:not(:disabled):active { transform: scale(0.97); }
.press-card { transition: transform var(--dur-press) var(--ease-out), border-color var(--dur-hover) ease, box-shadow var(--dur-hover) ease, background-color var(--dur-hover) ease; }
.press-card:active { transform: scale(0.985); }   /* 넓은 면은 덜 줄인다 */
```

### Steps

1. 위 규칙을 넣고 `.btn`의 기존 전환 · 누름 규칙(:319-321)을 바꾼다.
2. 27곳의 `active:scale-*`를 단추는 `press`, 카드 · 행은 `press-card`로 바꾼다. `hover:scale-105`와 `active:scale-100`(MobileTactileCard:102)은 지운다.
3. `MobileTactileCard.tsx`의 자체 누름 처리(35행)가 손가락 누름 유지 시간 동안 눌린 상태를 유지하는지 확인한다(눌림 → 떼면 160ms 복귀, 지금 동작 유지).
4. 모션 감소 블록 `:475`의 `.btn:not(:disabled):active { transform: none }`는 8.4의 전역 규칙(이동 속성은 즉시)으로 대체되므로 지운다. 누름 크기 변화는 모션 감소에서도 즉시 적용 · 즉시 복귀한다(피드백은 남김).

### Verification

- **Mechanical**: `grep -rno "active:scale-[^ \"\`]*\|hover:scale-[^ \"\`]*" dashboard/src --include=*.tsx` 0건.
- **Feel check**: 단추를 길게 눌렀다 뗀다. 눌린 동안 살짝 작고, 떼면 160ms에 돌아온다. 카드는 단추보다 덜 줄어든다. 트랙패드로 빠르게 연타해도 크기가 튀지 않는다.
- **Done when**: 누름 두 가지(.97 · .985) 160ms로 통일.

---

## M-14 — AI 쓰는 중 표시(점 · 커서) 정리

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: LOW
- **Category**: 목적 · impeccable `blinking-cursor`(권고)
- **Estimated scope**: index.css, AiWorking · ProjectDialogPanel · GlobalCopilot · AiSignals

### Problem

```css
/* dashboard/src/index.css:416-421, 462-465, 526 — current (발췌) */
.ai-orb i { width: 4px; height: 4px; border-radius: 999px; background: #01B2BA; animation: ai-bounce 1.1s ease-in-out infinite; }
.ai-typing i { display: inline-block; width: 5px; height: 5px; margin: 0 1.5px; border-radius: 999px; background: #5EEAD4;
  animation: ai-bounce 1.1s ease-in-out infinite; }
.copilot-caret::after { content: "▍"; margin-left: 1px; animation: skel 1s steps(2) infinite; }
```

점 세 개가 튀는 「입력 중」 표시는 채팅 앱의 상투적인 모양이다(`ai-bounce` 4px 상하). 커서는 답이 다 온 뒤에도 깜빡일 수 있다.

### Target

- 「AI가 쓰는 중」: 점 튀기기 대신 말풍선 자리 안 짧은 문장 「정리하는 중…」 + 말풍선 아래 2px `.light-sweep`(M-10).
- 커서: 글자가 흘러나오는 동안(스트리밍)만 정지 커서 `▍`(`color: accent-icon`, 깜빡임 없음). 스트림이 끝나면 즉시 없앤다(`data-streaming` 속성).
- `.ai-orb`(AI 작업 카드 아이콘): 점 세 개 대신 정적 `EngineGlyph`(이미 AiSignals에 있음). AI 작업 카드 안에서는 지금도 아이콘이 멈춰 있다(index.css:451 규칙).
- `AiSignals`의 궤도 회전(`ai-orbit` 2.4s) · 패킷(`ai-packet`)은 사이드바 「지금 일하는 AI」 한 곳에서만 돈다(지금 규칙 유지). 곡선 `cubic-bezier(0.45, 0, 0.55, 1)`(:437)은 `--ease-in-out`으로.

### Steps

1. `ProjectDialogPanel.tsx`의 `ai-typing`(점 세 개) → 문장 + `.light-sweep`.
2. `GlobalCopilot.tsx:740` `copilot-caret`에 스트리밍 조건을 건다(이미 조건부면 확인만). CSS를 `content: "▍"; color: rgb(var(--c-accent-icon)); animation: none;`으로.
3. `AiWorking.tsx`의 `ai-orb` → 정적 아이콘.
4. 지운다: `.ai-orb*`, `.ai-typing*`, `@keyframes ai-bounce`. 모션 감소 블록의 `.ai-typing i`(:490)와 `.copilot-caret::after`(:488) 언급 정리(test_platform_1120이 보는 `.ai-glyph .eg-orbit` · `pg-packet` 줄은 남긴다).

### Verification

- **Mechanical**: `grep -rn "ai-bounce\|ai-typing\|ai-orb" dashboard/src` 0건, pytest 통과.
- **Feel check**: 과제 대화에서 질문을 보내 답이 흘러나오게 한다. 흐르는 동안만 커서가 있고 끝나면 사라진다. 기다리는 동안 튀는 점이 없다.
- **Done when**: 반복 장식 0, 스트리밍 커서만.

---

## M-15 — 데이터 채움 · 차트 애니메이션 정리

- **Status**: TODO
- **Commit**: 6c88626
- **Severity**: MEDIUM
- **Category**: 빈도(화면 열 때마다) · 성능(`width` 전환)
- **Estimated scope**: index.css, CostPanel.tsx, AdminMonitor.tsx

### Problem

홈 · 관제 화면을 열 때마다 막대 · 진행률 · 차트가 0에서 자란다(640 · 650 · 520 · 420ms). 하루에 여러 번 여는 화면에서는 기다림이 된다. 진행률 막대는 `width`를 전환한다.

```css
/* dashboard/src/index.css:291-292, 297-298, 301-303, 308 — current */
.seg-cell { transform-origin: left center; animation: fill-x var(--t-fill) var(--ease-out) both;
  transition: background-color var(--t-base) var(--ease-out), filter var(--t-fast) var(--ease-out); }
.seg-wrap:hover .seg-cell { filter: brightness(0.75); }
.seg-wrap .seg-cell:hover { filter: brightness(1.25); }
.grow-y { transform-origin: bottom; transform-box: fill-box; animation: fill-y 520ms var(--ease-out) both; }
.block-cell { transform-origin: bottom; animation: fill-y 420ms var(--ease-out) both; transition: filter var(--t-fast) var(--ease-out); }
.block-row:hover .block-cell { filter: brightness(1.35); }
.meter > i { position: absolute; inset: 0 auto 0 0; border-radius: 999px; background: var(--grad-brand); transition: width var(--t-fill) var(--ease-out); }
```

```tsx
// dashboard/src/components/CostPanel.tsx:20 — current
const ANIM = { animationDuration: 640, animationEasing: "ease-out" as const };
// dashboard/src/components/AdminMonitor.tsx:313, 355-356, 520 — current: animationDuration={650}
```

### Target

```css
.seg-cell, .grow-y, .block-cell { animation: none; }
.seg-cell { transition: background-color var(--dur-hover) ease, opacity var(--dur-hover) ease; }
@media (hover: hover) and (pointer: fine) {
  .seg-wrap:hover .seg-cell { opacity: 0.55; } .seg-wrap .seg-cell:hover { opacity: 1; }
  .block-row:hover .block-cell { opacity: 0.85; }
}
.meter { background: rgb(var(--c-surface-sunken)); }
.meter > i { inset: 0; width: 100%; transform-origin: left; transform: scaleX(var(--meter, 0));
  background: rgb(var(--c-accent-solid)); transition: transform 300ms var(--ease-out); }
```

- 호출부는 `style={{ width: … }}` 대신 `style={{ "--meter": ratio }}`(0~1). 값이 바뀔 때만 300ms 따라간다.
- Recharts: `isAnimationActive={false}`(StatusBreakdown.tsx:48이 이미 이렇게 한다). `CostPanel`의 `ANIM` 상수를 지운다.
- 막대 색은 그라데이션 대신 단색(`--grad-brand` 금지, 계획 5장).

### Steps

1. index.css 위 규칙을 Target으로, `@keyframes fill-x` · `fill-y`는 다른 사용처가 없으면 지운다.
2. `.meter > i`를 쓰는 곳(`grep -rn "meter" dashboard/src --include=*.tsx`)을 `--meter`로 바꾼다.
3. `CostPanel.tsx`의 `{...ANIM}` 펼침과 `AdminMonitor.tsx`의 `animationDuration={650}` 네 곳을 `isAnimationActive={false}`로.

### Verification

- **Mechanical**: `grep -rn "animationDuration\|fill-x\|fill-y\|brightness(" dashboard/src` 0건, build · pytest 통과.
- **Feel check**: 홈 → 다른 화면 → 홈을 세 번 오간다. 진행 막대 · 차트가 기다림 없이 바로 그려진다. 합성 이벤트로 진행률을 바꾸면 막대 끝만 300ms 따라간다.
- **Done when**: 화면 열 때 채움 애니메이션 0, 값 변화에만 반응.
