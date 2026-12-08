# v0.3 PC 확인 가이드 (ZIP 기준)

v0.3 에서 새로 생긴 것:
- 리서치 에이전트가 웹·논문(PubMed)·특허를 직접 검색해서 출처(URL, PMID, 특허번호)와 함께 보고
- BOM·예산·배터리 계산을 Python 으로 다시 계산한 `계산 검증` 표
- PPT 다음 단계 버튼: **Stage 2 상세 개발계획(WBS 엑셀)** / **스펙 변경 영향도 분석**
- 사내 공용·직군별 자료를 한 번에 지식창고에 넣는 프로그램
- OpenAI 크레딧이 없어도 GPT 담당 역할이 바로 Claude/Gemini 로 넘어가서 진행

---

## 1. 새 버전 받기

1. 실행 중인 Slack 봇 창에서 **Ctrl + C** 를 눌러 봇을 끕니다.
2. GitHub 저장소 페이지 → **Code → Download ZIP** 으로 받아 **새 폴더**에 풉니다.
   (PR 이 아직 합쳐지기 전이면, PR 페이지 위쪽의 브랜치 이름 `claude/project-thread-8bf46c` 을 눌러 그 화면에서 Code → Download ZIP)
3. 지금 쓰는 폴더에서 아래 3가지를 새 폴더로 **복사**합니다.
   - `.env` 파일
   - `data` 폴더
   - `workspace` 폴더

## 2. 설치와 자동 테스트

새 폴더에서 PowerShell 을 열고 한 줄씩 실행합니다.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

마지막 줄이 `64 passed, 1 skipped` (또는 `65 passed`) 이면 정상입니다.
이번에 엑셀(openpyxl)과 웹 검색(tavily) 부품이 새로 설치됩니다.

## 3. .env 에 추가할 줄 (선택)

`.env` 를 메모장으로 열어 맨 아래에 붙여 넣습니다. 넣지 않아도 아래 기본값으로 동작합니다.

```
# 웹·경쟁사·특허 검색 키 (없으면 PubMed 논문 검색만 사용, PubMed 는 키 불필요)
TAVILY_API_KEY=
# 외부 검색 끄기: 0
WEB_RESEARCH=1
# 크레딧 부족/키 오류가 난 제공사를 건너뛰는 시간(분)
LLM_SKIP_FAILED_PROVIDER_MINUTES=30
```

- Tavily 키는 https://tavily.com 에서 가입하면 받을 수 있습니다(무료 플랜 있음). 키를 넣으면 웹·특허 검색이 켜집니다.
- **OpenAI 크레딧이 없어도 OPENAI_API_KEY 는 그대로 두셔도 됩니다.** 첫 호출에서 크레딧 부족이 확인되면 재시도 없이 바로 Claude/Gemini 로 넘어가고,
  30분 동안은 OpenAI 를 아예 건너뜁니다. 지우면 처음부터 Claude/Gemini 가 맡습니다.

## 4. 키 없이 전체 흐름 확인 (모의 실행)

```powershell
python run.py --mode cli --mock --project v03_test --once "RF 홈뷰티 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 10주 안에 시연" --auto-approve --stage2 "예산 500만 원 이내로 줄이고 6주 내 시연" --tradeoff "배터리 1200mAh 로 축소"
```

화면 끝부분에서 확인할 것:
- `📊 WBS 엑셀 생성 완료 (작업 8개, 6주, ...)`
- `📎 파일: ...\workspace\v03_test\outputs\v03_test_proto_wbs_v1.xlsx` → 더블클릭해서 엑셀로 열기
  - 첫 시트 `WBS_간트차트`: 주차별 색 막대 (HW 파랑 / FW 초록 / ME 주황 / Planner 보라)
  - 둘째 시트 `예산_및_KPI요약`: 직군별 예산 합계, 예산 사용률
- `...proto_design_....md` (HW/ME/FW 상세 설계서), `...tradeoff_....md` (영향도 분석)
- `workspace\v03_test\artifacts\art_v03_test_hw_v1.md` 를 메모장으로 열면 맨 아래에 `## 계산 검증 (Python)` 표

## 5. 사내 공용·직군별 자료 한 번에 넣기

> Slack 봇이 켜져 있으면 지식창고가 잠겨 있어 실패합니다. 봇을 끄고 실행하세요.

1. 먼저 폴더를 만들기 위해 한 번 실행합니다.
   ```powershell
   python scripts/ingest_company_kb.py --dry-run
   ```
2. 생긴 폴더에 파일(PDF, PPTX, MD, TXT)을 넣습니다.
   - `workspace\_company_kb\` : 과거 선행연구 보고서, 사내 규제 가이드 등 공용 자료
   - `workspace\_domain_kb\hw\`, `fw\`, `me\`, `regulatory\` : 직군별 데이터시트·레퍼런스
3. 다시 `--dry-run` 으로 목록을 확인합니다. `[신규]` 로 표시된 파일이 적재 대상입니다.
4. 실제로 넣습니다. (Gemini 로 페이지를 읽으므로 파일이 많으면 시간이 걸립니다)
   ```powershell
   python scripts/ingest_company_kb.py
   ```
5. 한 번 더 실행하면 `적재 예정 0개` 가 나옵니다. 이미 넣은 파일은 건너뛰어 비용이 들지 않습니다.
   파일 내용을 바꾸면 그 파일만 다시 넣고, 전부 다시 넣으려면 `--force` 를 붙입니다.

## 6. Slack 에서 Stage 2 확인 (실제 LLM)

1. 봇을 켭니다: `python run.py --mode slack`
2. 채널에서 봇을 멘션해 PoC 제안을 요청하고, `✅ 승인 및 PPT 생성` 을 누릅니다.
   researcher 진행 중에 외부 검색을 하므로 v0.2 보다 조금 더 걸립니다.
3. `.pptx` 가 올라온 뒤 아래 버튼 2개가 보이면 정상입니다.
   - `🚀 경영진 승인 완료 → Stage 2 상세 개발계획(WBS) 수립`
   - `🔄 스펙/조건 변경 영향도 분석`
4. `🚀` 를 누르면 입력창이 뜹니다. 예: `예산 500만 원 이내로 줄이고 6주 내 시연` 을 쓰고 **실행**.
   - 진행 메시지에 `📝 PoC 헌장 업데이트: proto_budget_krw=5,000,000, target_demo_weeks=6`
   - 끝나면 설계서 `.md` 와 `WBS 간트차트 .xlsx` 가 스레드에 올라옵니다.
   - 입력창이 뜨지 않으면 봇이 "스레드에 입력해 주세요" 라고 안내합니다. 그 스레드에서 봇을 멘션해 같은 내용을 쓰면 됩니다.
5. `🔄` 를 눌러 `배터리를 2000mAh → 1200mAh 로 줄이고 무게 150g 이하` 처럼 쓰면 HW/FW/ME/사업 영향도 보고서 `.md` 가 올라옵니다.
6. 새 Slack 권한은 필요 없습니다. (입력창은 버튼과 같은 Interactivity 설정을 씁니다)

## 7. OpenAI 크레딧 부족 대체 확인

OpenAI 크레딧이 없는 상태로 위 흐름을 돌리면 진행 메시지에 아래처럼 보입니다.

```
🔁 [Strategist] openai:gpt-5.5 사용 불가(과부하·크레딧 부족 등)로 claude:claude-sonnet-5-5 로 대체 실행
```

- 예전처럼 같은 오류로 여러 번 기다리지 않고 바로 넘어갑니다.
- 교차 리뷰도 OpenAI 대신 작성자와 다른 제공사(예: Claude 가 쓴 글은 Gemini)가 맡습니다.
- 크레딧을 충전하면 30분 뒤(또는 봇 재시작 후)부터 다시 OpenAI 를 씁니다.

## 문제가 생기면

- `python -m pytest` 가 실패하면 마지막 20줄을 복사해 알려 주세요.
- 봇 실행 중 오류는 `data\logs\` 폴더의 `mcp_web.log`, `mcp_compute.log` 를 함께 보내 주시면 원인 찾기가 빠릅니다.
