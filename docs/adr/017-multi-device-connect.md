# 017 내 기기 연결(멀티 디바이스): 자동 배정 · 대기열 · 팀 엔진 수동 실행

- 상태: 시험 적용 (Platform 1.17.0)
- 날짜: 2026-12-15 KST
- 관련: [011 개인 구독 실행](011-connect-personal.md), [016 내 PC 먼저 연결](016-pc-first-subscription-connect.md)

## 결정

팀원 한 명이 PC · 노트북 여러 대를 등록하면, 어디서 요청하든 켜져 있는 본인 기기가 본인 구독으로 처리한다.

1. **자동 배정.** `connect_route.device` 에 기기 id 대신 `@auto` 를 둘 수 있다. AX 작업마다 본인 기기 중 최신 Connect 로 켜져 있는 것을 고르고, 같은 시점에 다른 작업을 처리 중이 아닌 기기를 먼저 고른다. 순서는 로그인된 구독이 있는 기기 → 마지막으로 AX 작업을 마친 기기(`device_success`) → 최근 접속. 두 번째 기기에서 구독 로그인을 마치면 이미 다른 기기를 쓰던 사용자는 자동으로 `@auto` 로 바뀐다. 한 대만 쓰려면 화면에서 자동 배정을 끄면 된다(그 순간 다음 요청을 맡을 기기로 고정).
2. **대기열.** 고를 기기가 없으면(모두 꺼짐) 요청을 서버 메모리에 보관하고 2초마다 다시 고른다. 기본 30분(`CONNECT_QUEUE_WAIT_S`). 기다리는 동안 본인 화면에 `queued` 를, 기기가 켜지면 기존 `approval → running → done` 단계를 같은 작업 표시로 이어서 알린다. 지정 PC 한 대 모드도 그 PC가 꺼져 있으면 같은 방식으로 기다린다(이전에는 바로 실패).
3. **팀 엔진 수동 실행.** 기다리는 에이전트 작업에서 본인이 「팀 엔진으로 실행」을 누를 때만 30분 동안 그 사람의 에이전트 호출이 기존 팀 경로(서버 구독 → 개인 API 키 → 팀 공용 키)로 간다. 팀원별 하루 횟수 한도 `TEAM_ENGINE_DAILY_PASSES`(기본 3, 0이면 막음, KST 날짜 기준, 표 `team_engine_passes`). 아이디어방 · Slack 개인 작업은 개인 AI 전용 원칙대로 팀 엔진으로 넘기지 않는다(`team_ok` 호출만 허용).
4. **본인 기기끼리만.** 후보는 `connect_devices.email = 요청자` 인 기기뿐이다. PC가 작업을 가져갈 때도 같은 사용자의 기기인지 다시 확인한다.
5. 기기별 로그인 표시를 위해 `connect_device_accounts(email, device, provider)` 를 추가했다. 기존 `connect_accounts`(공급자별 최근 기기 하나)는 이전 화면 호환을 위해 그대로 쓴다.

## 배경

사용자가 PC와 노트북을 오가며 쓰고 싶어 했고, 지금은 사용 PC 한 대를 지정해야 해서 그 PC가 꺼져 있으면 AX 작업이 바로 실패했다. 팀 비용으로 자동 전환하면 개인 구독 원칙(011)과 비용 통제가 깨진다.

## 대안

- 꺼지면 팀 엔진으로 자동 전환: 비용이 사용자 모르게 생겨 제외.
- DB 영구 대기열: 엔진 실행 단계 전체를 나중에 다시 시작해야 해서 엔진 구조 변경이 크다. 이번에는 서버 메모리 대기(재시작하면 사라짐)로 시작한다.
- 비용(달러) 기준 팀원별 한도: 팀 공용 키 비용 기록(`billed_to='team'`)에 요청자가 없어 지금은 횟수로 제한한다.
- `connect_accounts` 기본 키를 (email, device, provider)로 바꾸기: 이전 코드가 읽지 못해 새 표를 추가했다.

## 영향

- 새 API: `PUT /api/me/connect/route?device=@auto`, `GET /api/me/connect/queue`, `DELETE /api/me/connect/queue/{id}`, `POST|DELETE /api/me/connect/team-engine`. `GET /api/me/connect` 에 `auto_route`, 기기별 `logins` · `last_used`.
- 새 표 `connect_device_accounts`, `team_engine_passes`(CREATE IF NOT EXISTS, 사용자 · 기기 삭제 트리거). 시작 시 `connect_accounts` 에서 기기별 표로 한 번 옮긴다.
- 되돌릴 때: 이전 코드는 시작 정리에서 `@auto` 를 등록 해제된 PC로 보고 `@reconnect`(PC 다시 연결 필요)로 바꾼다. 사용자는 사용 PC를 다시 고르면 된다. 새 표는 무시된다.
- Connect PC 프로그램은 바뀌지 않았다(0.10.3 그대로).

## 재검토 조건

- 서버 재시작으로 기다리던 요청이 사라지는 일이 실제로 문제 되면 영구 대기열을 검토한다.
- 팀 공용 키 비용에 요청자 기록이 생기면 횟수 한도를 금액 한도로 바꾼다.
- 기기가 3대 이상이거나 기기마다 다른 구독을 쓰는 사용 패턴이 보이면 공급자별 기기 선택을 검토한다.
