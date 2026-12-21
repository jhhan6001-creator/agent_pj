# RD-AX Design Asset Pack v2.0 카탈로그 (`dashboard/public/brand/` & `src/components/fx/`)

프론트엔드 디자인 개편(Platform 2.0) 시 바로 가져다 쓸 수 있도록 사전 제작·최적화 완료된 에셋 목록입니다.

## 1. 고해상도 비주얼 아트워크 (`.webp` 경량 우선 · `.png` 폴백)

| 에셋 경로 (웹 URL) | 해상도 / WebP 크기 | 용도 및 배치 가이드 |
|---|---|---|

## 2. 엔지니어링 텍스처 · 패턴 SVG

| 에셋 경로 | 크기 | 용도 |
|---|---|---|

## 3. 8대 전문 에이전트 시그니처 듀얼톤 SVG 배지 (`/brand/agents/`)

| 에이전트 ID | 파일 | 포인트 컬러 |
|---|---|---|
| `researcher` | `/brand/agents/researcher.svg` | Cyan `#22D3EE` (문헌·탐색) |
| `strategist` | `/brand/agents/strategist.svg` | Indigo `#818CF8` (전략·규제) |
| `planner` | `/brand/agents/planner.svg` | Violet `#A78BFA` (PoC 기획) |
| `hw_eng` | `/brand/agents/hw_eng.svg` | EASYTEM Teal `#01B2BA` (회로·파형) |
| `fw_eng` | `/brand/agents/fw_eng.svg` | Emerald `#34D399` (MCU·제어) |
| `me_eng` | `/brand/agents/me_eng.svg` | Amber `#FBBF24` (기구·열·소재) |
| `pmo_wbs` | `/brand/agents/pmo_wbs.svg` | Sky `#38BDF8` (일정·WBS) |
| `ppt_builder` | `/brand/agents/ppt_builder.svg` | Rose `#FB7185` (보고·시각화) |

## 4. 5대 과제 트랙 아이콘 SVG (`/brand/tracks/`)
- `/brand/tracks/integrated_poc.svg`
- `/brand/tracks/circuit_device.svg`
- `/brand/tracks/fw_algorithm.svg`
- `/brand/tracks/material_me.svg`
- `/brand/tracks/tech_patent_study.svg`

## 5. 즉시 임포트 가능한 FX 컴포넌트 팩 (`dashboard/src/components/fx/`)
외부 라이브러리 없이 React 19 + Tailwind CSS로 즉시 동작하며 `prefers-reduced-motion`을 자동 준수합니다.

```tsx
import {
  SpotlightCard,       // 마우스 추적 미세 Teal 광채 카드 (KPI, 관제 카드, AI 연결 카드)
  BorderBeam,          // 실행 중 AI 카드 / 연결 완료 카드 전용 1px 회전 빛줄기
  AgentSignatureBadge, // 8대 전문 에이전트 듀얼톤 배지
  TrackSignatureIcon,  // 5대 트랙 아이콘
} from "../components/fx";
```

> 4.16.1 (밝은 테마 PR-8): 어두운 판 전용 그림 `auth-bg-v2` · `hero-mesh-dark` · `studio-hardware-hero` · `blueprint-dot-grid` · `noise-texture` · `easytem-symbol-ondark`는 지웠다.
