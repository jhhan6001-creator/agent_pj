# ADR 030 · 그림 우선 PPTX · 결정적 감사 · 3-Way 부분 정정 · 대외본 정화 (코어 PR 4)

상태: 시험 적용 (병합 전)

## 결정

1. **그림 등록부** (`core/figure_registry.py`, 표 `figure_assets` · `ppt_decks` · `ppt_slide_manifests`)
   - 슬라이드에 들어가는 그림은 등록부의 `figure_id` 로만 지정한다. 등록 행은 과제 · 종류(측정 그래프 · 회로도 · 시뮬레이션 · 컨셉 예상도 · 문서 도면 · 첨부 이미지) · 원천 ID · 원천 판본 · 측정 ID · 파일 SHA256 · 단위 · 축 · 측정값 · 공개 범위를 가진다.
   - 같은 해시의 재등록은 기존 행을 돌려준다. 같은 (과제, 원천, 종류, 측정 ID)에 새 해시가 들어오면 이전 행을 `superseded` 로 돌리고 `superseded_by` 로 잇는다.
   - 자동 등록: 실험 판정기 측정 그래프(원천 CSV 해시 = 판본, 통계 · 기준 · 판정 = 수치 근거), RAG 문서 도면(문서 해시 = 판본), 산출물 key_metrics 의 회로도 · 시뮬레이션 · 컨셉 예상도, 작업 폴더 안 첨부 이미지.
   - PPT 빌더 프롬프트의 그림 목록은 등록부의 유효 행(활성 · 파일 존재 · 해시 일치)만 보여 준다. 폴더에 놓였을 뿐인 미등록 파일은 노출하지 않는다.
2. **그림 화이트리스트** (`PptBuilderService._prepare_deck`)
   - `figure_id` 가 미등록 · 다른 과제 · 판 교체 · 파일 누락 · 해시 불일치면 그림과 차트를 함께 빼고 캡션을 「결과 그림 미확보 (사유) · 시험 계획 단계」로 바꾼다. LLM 수치로 그래프를 대신 그리지 않는다.
   - `figure_id` 없이 경로만 온 그림은 해시로 등록 행을 찾을 때만 쓴다. 못 찾으면 `unregistered_image` 로 뺀다.
3. **0토큰 결정적 감사** (`mcp_servers/ppt_audit.py`)
   - OOXML 축정렬 경계상자로 내용 도형 간 겹침 · 슬라이드 밖 배치를 찾는다. 장식 도형은 제외한다.
   - 글자 넘침: CJK TrueType 글꼴(`RDAX_PPT_FONT` · 맑은 고딕 · 나눔 · Noto CJK)이 있으면 PIL 로 실측하고, 없으면 글자 폭 추정으로 계산하며 `text_metric` 에 방식을 그대로 표기한다.
   - 수치 근거: 장에 묶인 측정값(SI 접두어 환산, 허용오차 max(0.5%, 표시 자릿수 반 ULP))과 장 글자의 수치 · PASS/합격 표기를 대조한다. 측정 근거 없는 PASS, 판정 불일치, 수치 불일치를 잡는다.
   - 결정적 감사에서 걸린 장은 Vision 을 부르지 않는다.
4. **7단계 독립 검수 상태**: storyboard · pptx_built · ooxml_geometry · numeric_grounded · png_rendered · vision_qa · external_sanitized. 값은 pass · fail · not_run · error · not_applicable.
   - 종합: fail 이 하나라도 있으면 `failed`, 그 밖에 오류 · 미실행이 있으면 `unverified`, 전부 통과일 때만 `passed`. `qa_passed` 는 `passed` 일 때만 참이다.
   - Vision 예외는 더 이상 통과로 처리하지 않고 `error` 로 남긴다(P01).
   - 그림 근거 부재(파일 누락 · 계획 단계)는 `not_run`, 규칙 위반(미등록 · 판 교체 · 해시 불일치)은 `fail` 이다.
5. **3-Way 부분 정정** (`mcp_servers/ppt_merge.py`, MCP 도구 `update_presentation_slides` · `refresh_presentation_figures`)
   - 생성 시 장마다 C14N 슬라이드 XML + 그림 바이트 해시(메모 제외)와 묶인 그림 ID 를 매니페스트에 저장한다.
   - 지정 장의 현재 해시가 생성 해시와 같으면 새로 그려 교체한다. 다르면(수동 편집) 원본을 보존하고 바로 뒤에 `[Nb AX 정정안]` 장을 넣으며 글자 차이를 `_diff.md` 로 남긴다(P02). 손대지 않은 이전 정정안 장은 새 정정안으로 바꾼다.
   - 기준본은 과제 작업 폴더 안의 .pptx 만 받고 덮어쓰지 않는다. 결과는 새 파일 · 새 매니페스트(부모 덱 연결)다. 사용자가 넣은 장은 `user` 행으로 보존한다.
   - 그림 새 판 갱신: 매니페스트에서 판이 바뀐 그림에 묶인 장만 찾아 후속 그림으로 다시 그린다. 측정값 1건 정정 시 그래프와 해당 장만 바뀐다.
   - 엔진: `revise_ppt_slide` 는 바뀐 장 번호만 부분 갱신으로 보내고, 팀장이 고쳐 첨부한 .pptx 가 있으면 그 파일을 기준본으로 쓴다. 매니페스트가 없거나 실패하면 전체 생성으로 돌아간다.
6. **대외 공유본 정화**: `visibility="external"` 이면 `<이름>_external.pptx` 를 따로 만든다. 숨김 장 · 발표자 메모 · 메모 · OLE · 차트 원본 데이터 · 사설망 링크 · 문서 속성(작성자 · 회사 등)을 지우고, 그림은 `external_ok` 등록 그림과 생성 차트만 남긴다. 저장 후 다시 열어 위반이 없을 때만 `external_sanitized=pass` 다.
7. **작업 GPS 연동**: 전체 생성 시 현재 단계 ID · 제목을 덱 기록에 남긴다.

## 배경

마스터 프롬프트 5장의 PR 4 범위다. 기존 빌더는 Vision 예외를 통과로 처리했고, 폴더에 있는 그림을 출처 확인 없이 슬라이드에 넣을 수 있었으며, 수정 요청마다 덱 전체를 다시 그려 팀장의 수동 편집을 덮었다.

## 대안

- LibreOffice 렌더 결과로 겹침 판정: 환경 의존이 커서 OOXML 좌표 기반 결정적 판정을 먼저 두고 Vision 은 보조로 남겼다.
- 수동 편집 장을 자동 병합: 도형 단위 3-Way 병합은 오판 위험이 커서, 원본 보존 + 정정안 별도 장 + 차이 보고로 결정을 팀장에게 남겼다.
- 그림 등록부를 블랙보드 산출물 표에 통합: 판 교체 · 해시 · 공개 범위 관리가 달라 별도 표로 두었다.

## 영향

- 공용 API 호출 증가 없음. 결정적 감사로 걸린 장은 Vision 호출을 건너뛰어 오히려 줄어든다.
- 신규 의존성 없음(python-pptx · Pillow · lxml 기존 사용). 버전 표기 변경 없음.
- `build_presentation` 응답에 `qa_status` · `qa_states` · `deck_id` · `figure_bindings` · `text_metric` · `external_pptx_path` 추가. 이전 응답(qa_status 없음)도 엔진이 그대로 처리한다.
- 슬라이드 레이아웃: 부제 상자 위치를 0.02in 내려 제목과의 겹침을 없앴다. 그림 없는 그림 장의 자리 표시 문구는 「결과 그림 없음 · 시험 계획 단계」다.
- 시험: `tests/test_core_pr4_figure_pptx.py`(13건), `tests/test_engine_v22.py` 를 등록 그림 기준으로 수정.

## 재검토 조건

- 팀장 PC(맑은 고딕)에서 TrueType 실측 결과와 PowerPoint 실제 줄바꿈을 대조했을 때.
- 수동 편집 장에 대한 도형 단위 병합 요구가 생길 때.
- 대외 공유 승인 절차(공개 범위 지정 화면)가 생길 때.
