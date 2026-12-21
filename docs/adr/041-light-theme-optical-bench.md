# 041 밝은 테마(Optical Bench) · 의미 토큰과 단계 전환

- 상태: 시험 적용(PR-1, Platform 4.12.1). 기본 테마는 PR-7 전까지 어두운 판.
- 기준: [화이트 톤 UI/UX 재설계 계획안](../PLAN_LIGHT_REDESIGN_2026-12-20.md)(2026-12-20), 팀장 결정 6건은 계획안 권장안(A)을 기본값으로 진행.

## 배경

대시보드는 남색 바탕, 청록 그라데이션 주 단추, 청록 번짐 그림자, 시안 · 보라 포인트, 배경 메시 그림과 점 격자로 된 「어두운 네온」 톤이었다(계획안 2장). 색은 Tailwind 설정과 `rdax-theme.json`의 hex로 정해졌고, 컴포넌트는 원시 팔레트 클래스(`text-zinc-400` 등 약 3,200곳)를 직접 썼다. 밝은 화면으로 바꾸려면 값을 한곳에서 테마마다 바꿀 수 있어야 하고, 전환 중에도 운영 화면이 깨지지 않아야 한다.

## 결정

1. **의미 토큰 + `data-theme`.** 색 값의 원본은 `dashboard/src/styles/design-tokens.css`의 `--c-*`(공백으로 구분한 sRGB 채널)다. `:root, :root[data-theme="dark"]`와 `:root[data-theme="light"]` 두 블록의 이름 집합은 같다. Tailwind는 `rgb(var(--c-x) / <alpha-value>)`로 읽어 투명도 클래스가 그대로 동작한다.
2. **플래그 뒤 단계 공사.** `<html data-theme>`은 `index.html` `<head>`의 인라인 스크립트가 그리기 전에 정한다(`?theme=` → `localStorage rdax.theme` → 기본값). PR-1 ~ PR-6 동안 기본은 어두운 판이고 어두운 값은 지금 화면과 같다. PR-3부터 팀장 · 관리자만 「내 설정 › 화면 테마(시험)」로 밝은 판을 켠다.
3. **PR-7에서 기본값 전환, PR-8에서 어두운 토큰 정리.** 전환 뒤 한 릴리스 동안 `?theme=dark`로만 되돌릴 수 있다.
4. **기준 문서와 검사.** 디자인 기준은 `dashboard/DESIGN.md` · `PRODUCT.md`(impeccable 형식, detect가 위로 올라가며 찾다 `package.json`에서 멈추므로 `dashboard/`에 둔다). 검사는 저장소의 `design-lint`(L01 ~ L17)와 판을 고정한 `impeccable@4.13.16`(Pro 엔진 · 네트워크 · 텔레메트리 끔) 파일 검사 · 화면 검사, axe, 캡처 리그. PR-7부터 design-lint · impeccable 파일 검사를 CI 차단 검사로 쓴다.
5. **테마 차이는 CSS로만.** 화면 코드는 테마에 따라 마크업을 나누지 않는다(design-lint L16). 바꾸는 코드는 `lib/theme.ts`의 `applyTheme` · `useTheme`뿐이다.

## 버린 대안

- **한 번에 전환:** 1,300곳이 넘는 원시 클래스를 한 PR에서 바꾸면 검토와 되돌리기가 어렵고 중간 배포가 깨진다.
- **Tailwind `dark:` 변형:** 모든 클래스를 두 벌로 써야 하고 기본값을 뒤집을 때 다시 전부 고쳐야 한다.
- **CSS-in-JS 테마 객체:** 정적 Tailwind 클래스와 맞지 않고 실행 시간 비용과 새 의존성이 든다.
- **어두운 테마를 사용자 선택지로 계속 유지(결정 1 B):** 화면 · 검수가 영구히 두 벌이 된다. 결정 1이 바뀌면 PR-8을 하지 않는다.

## 영향

- 시험 단정 26건을 바꾼다(계획안 13장 T-01 ~ T-26). 단정이 지키던 성질은 유지하고 값을 적는 방법만 바꾼다.
- PR-4에서 `motion` 의존성을 지워 지연 청크 하나가 빠진다.
- 개발 의존성 `playwright-core` · `pixelmatch` · `pngjs` · `axe-core` · `impeccable`(정확한 판). 운영 번들에는 들어가지 않는다. 캡처 리그는 브라우저를 내려받지 않고 `CHROMIUM_PATH`를 쓴다.
- 개인 AI 색은 밝은 판에서 보라 대신 파랑 `#265BC5`, 주 단추는 청록 700 `#097C82` 단색(결정 2 · 3 A).

## 재검토 조건

- 결정 1이 「둘 다 유지」로 바뀌면 PR-8을 하지 않고 테마 선택을 모두에게 연다.
- impeccable 판을 올리면 별도 PR에서 detect 결과 차이를 적는다. 공급망 문제가 확인되면 결정 6 B(CI 제외)로 낮춘다.
- PR-7 실사용 확인에서 눈부심 · 피로 평균이 2를 넘으면 기본값 전환을 미룬다.

## 덧붙임: 어두운 판 삭제 완료 (Platform 4.16.1, PR-8)

- `design-tokens.css`의 어두운 블록을 지워 테마 블록은 밝은 판 `:root` 하나다(T-26). 옛 변수 이름(`--color-*` · `--rdax-*` · `--surface-1` ~ `3` · `--radius-*`)은 별칭으로 남겼다.
- `index.html`은 `data-theme="light"` 고정이고 `?theme=dark` 처리와 저장값을 지운다. 시작 화면은 밝은 값 하나다.
- 어두운 판 전용 그림(`auth-bg-v2` · `hero-mesh-dark` · `studio-hardware-hero` · `blueprint-dot-grid` · `noise-texture` · `easytem-symbol-ondark`)과 `only-dark` 로고를 지웠다. 서버(`core/`)는 이 경로를 내보내지 않는다(검색 0건).
- `lib/theme.ts`의 바꾸기 함수는 남겼지만 화면에 노출하지 않는다.

