"""Platform 4.75.0: 구매 품의 탭 (ERP-01, ADR 076). 계산은 서버가 하고 화면은 읽는 말로만 바꾼다. 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import needs_node, read, run_screen

LIB = "lib/purchase.ts"
LINE = {"key": "MAKERA|DISP-100", "name": "표시 부품", "gross": 10, "available": 3, "incoming": {"certain": 2, "uncertain": 0, "late": 0, "other": 0, "rows": []},
        "net": 5, "moq": 10, "multiple": 10, "suggest": 10, "leftover": 5, "alt": None, "prev_note": "", "prev_diff": "1000", "holds": []}


def ui(names: str, expr: str):
    return run_screen({LIB: names}, expr)


@needs_node
def test_numbers_read_like_the_plan_table():
    got = ui("money, netText, suggestNote, prevText, incomingText, lineState", f"""(() => {{ const l = {json.dumps(LINE)};
      return [money('28600'), money(null), money('12.5', 'USD'), netText(l), suggestNote(l), prevText(l), prevText({{ ...l, prev_diff: null }}),
              prevText({{ ...l, prev_note: 'x' }}), incomingText(l), lineState(l).text, lineState({{ ...l, holds: ['a'] }}).text, lineState({{ ...l, suggest: 0 }}).text,
              suggestNote({{ ...l, alt: {{ net: 3, suggest: 10 }} }})]; }})()""")
    norm = [g.replace("\u00a0", " ") if isinstance(g, str) else g for g in got]
    assert norm[:3] == ["28,600원", "미상", "12.5 USD"]
    assert norm[3] == "10 − 3 − 2 = 5" and norm[4] == "최소 10 · 배수 10 · 5개 남음"
    assert norm[5] == "+1,000원" and norm[6] == "직전 단가 없음" and norm[7] == "조건 달라 비교 안 함"
    assert norm[8] == "확정 2" and norm[9:12] == ["구매", "확인 필요", "재고로 충분"]
    assert norm[12].endswith("제때 들어오면 10개")


def test_the_panel_sends_only_after_a_preview_and_never_resends_an_unknown_result():
    panel = read("components/PurchasePanel.tsx")
    assert "ecountPreview" in panel and "pv.print" in panel and "구매 입력 등록" in panel  # 미리보기 지문 그대로만 보낸다
    assert "결과 정리" in panel and "askEither" in panel  # 결과 미확인은 사람이 이카운트에서 보고 정리한다
    assert "savePurchaseDraft(projectId, c.id, c.version, r.print)" in panel  # 본 계산 지문으로만 초안 저장
    assert "사용자 입력" in panel and "이카운트 입력용 CSV" in panel
    assert panel.count("btn-primary") <= 8
    ws = read("pages/ProjectWorkspace.tsx")
    assert '{ id: "buy", label: "구매 품의"' in ws and "<PurchasePanel" in ws
    css = read("styles/purchase.css")
    assert "border-left" not in css and "border-inline-start" not in css  # 강조 글 앞의 색 막대를 쓰지 않는다
    client = read("api/client.ts")
    assert "/api/erp/ecount" in client and "API_CERT_KEY" not in client  # 인증키는 화면으로 오지 않는다
