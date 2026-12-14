# RD-AX 관리자 계정 지정 · 허가제 · 통합 파이프라인 관제 가이드 (Engine 2.6.0)

## 1. 관리자(Lead) 계정 지정 방법 (3가지)

1. **`.env` 영구 지정 (가장 안전 · 실수로 강등/삭제 불가 보호)**
   ```ini
   LEAD_EMAILS=jhhan6001@company.com,sub_lead@company.com
   ```
   - `LEAD_EMAILS`에 등록된 이메일은 실수로 정지·삭제·권한 강등할 수 없도록 코드 레벨(`protect_admin`)에서 보호됩니다.
2. **관리자 화면 / API에서 동적 지정**
   - 기존 관리자가 `POST /api/admin/users/{email}/designate-admin` (`{"is_admin": true}`) 또는 `PUT /api/admin/users/{email}` (`{"role": "lead", "is_active": true}`)을 호출하면 즉시 관리자 권한이 부여됩니다.
3. **서버 호스트 PC에서 직접 접속 (`127.0.0.1`)**
   - AX 엔진이 실행 중인 내 컴퓨터 브라우저에서 `http://127.0.0.1:8000`으로 직접 열면 `.env`의 `LOCAL_DEV_ROLE=lead`(기본값)로 즉시 관리자 콘솔을 조작할 수 있습니다.

---

## 2. 대시보드 허가제(가입 승인제) 및 PC·스마트폰 영구 접근 구조

외부 링크(`https://rd-ax.<도메인>`)가 공유되더라도 허가받지 않은 외부인은 절대 들어올 수 없고, **한 번 승인받은 팀원은 PC와 스마트폰에서 다시 설정할 필요 없이 계속 접근**합니다.

1. **초기 1회 활성화 설정 (`.env` + 관리자 승인제 ON)**
   ```ini
   REQUIRE_CF_ACCESS=true
   CF_ACCESS_TEAM_DOMAIN=yourteam.cloudflareaccess.com
   CF_ACCESS_AUD=<Cloudflare_Application_AUD_Tag>
   ```
   이후 관리자 계정으로 `PUT /api/admin/approval` (`{"required": true}`)을 켜면 허가제가 즉시 가동됩니다.
2. **팀원 최초 1회 허가 흐름**
   - 미등록 사용자가 URL로 접속 → 이메일 인증 후 **「가입 승인 요청」(`POST /api/auth/signup`)** 버튼만 표시되고 대시보드 데이터는 전면 차단(`403`).
   - 관리자가 `GET /api/admin/monitor/users`에서 대기 인원을 확인하고 `POST /api/admin/users/{email}/approve`로 **1회 승인**.
3. **승인 후 PC · 스마트폰 무설정 지속 접근**
   - 계정 권한·화면 설정(`ui_prefs`)·개인 AI 모델 선호값(`ai_model_prefs`)·Connect PC 등록 정보가 모두 이메일 기준으로 서버 SQLite(`data/blackboard.db`)에 영구 저장됩니다.
   - 따라서 팀원이 스마트폰에서 접속하든 사내 PC에서 접속하든 한 번 로그인 세션이 맺어지면 별도 재설정 없이 동일한 환경이 그대로 유지됩니다.

---

## 3. 관리자 전용 실시간 관제 & 공용 API 비용 · 저활용 진단 API

모든 엔드포인트는 `manage_users_permissions` 권한(관리자 전용)으로 보호됩니다.

| 엔드포인트 | 점검 내용 |
|---|---|
| `GET /api/admin/monitor/users` | 전체 팀원 계정 허가 상태(`active`/`pending`/`rejected`), 관리자 여부, **현재 접속 중인 인원(`online_now`)**, 등록 접속 기기(`desktop`/`mobile`/`tablet`), Connect PC 온라인 여부, 최근 Slack 활동 통합 조회 |
| `GET /api/admin/monitor/overview` | **내 PC 로컬 저장소(`blackboard.db`, `qdrant_local`, `workspace/` 바이트 용량·테이블 건수)** + **멀티모달 데이터 분포(PDF, PPTX, 이미지, 회로도 SVG, 웹 시뮬레이터 HTML, 실험 XLSX, 기억 MD, 온톨로지 엔티티/관계)** + **벤치마크 점수 추이** + **공용 API 사용량 요약** |
| `GET /api/admin/monitor/api-usage` | **AX 시스템 공용 API(`billed_to='team'`) 집중 모니터링**: 오늘/기간별 입력·출력 토큰과 비용(USD), 일일 한도(`DAILY_COST_LIMIT_USD`) 대비 소진율·잔여 예산, 제공사(`claude`/`openai`/`gemini`)·모델·에이전트·과제별 비용 분해, **팀원 개인 구독 토큰 분담률(`token_offload_ratio_pct`)** |
| `GET /api/admin/monitor/underutilized` | **시스템 저활용 & 병목 자동 분석**: 미사용 에이전트, 그래픽/시뮬레이터 미활용 여부, 검색 히트 0건인 죽은 RAG 문서, 리뷰 반려율 상위 에이전트, 미접속 팀원, 공용 API 예산 소진 경보를 자동 진단해 **우선순위(`HIGH`/`MEDIUM`)별 구체적 패치·업데이트 권고안** 반환 |
