"""Platform 4.73.0 (COL-01, ADR 074): 협조 카드의 늦은 조작 전후 · 대상 판본 · 완료 범위, 설계함 보완 요청, 메일 결과 미확인 · 비활성 주소 확인 · 칸 옮기기."""
from __future__ import annotations

from .screen_code import read


def test_client_sends_request_numbers_and_view_tokens():
    client = read("api/client.ts")
    assert "request_id?: string; view_token?: string" in client and "target?: CollabTarget | null" in client
    assert "resend_unknown?: boolean; confirm_inactive?: boolean" in client and '"unknown"' in client


def test_collab_card_shows_before_after_and_scope():
    card = read("components/CollabCard.tsx")
    for word in ('e.detail.code === "collab_conflict"', "저장하지 않음", "바뀐 상태에서 다시 골라 주세요", "공유한 시점 열기", "새 판본 있음",
                 "scope_text", "기준 완료"):
        assert word in card


def test_plan_board_and_design_box_reuse_the_request_number():
    plan = read("components/PlanReviewBoard.tsx")
    assert "request_id: attempt.current.id" in plan and "새로 만들지 않았습니다" in plan
    fix = read("components/design/FixAsk.tsx")
    for word in ("shareDesignView", "view_token: attempt.current.token", "request_id: attempt.current.id", "OwnerSelect", "이 두 판본에만 해당합니다"):
        assert word in fix
    assert "<FixAsk" in read("components/DesignBox.tsx") and "담당자에게 보완 요청" in read("components/DesignBox.tsx")


def test_mail_dialog_asks_before_resending_or_mailing_inactive_people():
    mail = read("components/MailDraftModal.tsx")
    for word in ('d?.code === "inactive_recipients"', 'd?.code === "send_unknown"', "도착하지 않았음을 확인, 다시 보내기", "resend_unknown: true",
                 "confirm_inactive: true", "confirmed_from_sent", "onOtherChange={setCcAddrs}", "onOtherChange={setToAddrs}"):
        assert word in mail
    rec = read("components/RecipientInput.tsx")
    assert "칸으로 옮기기" in rec and "onOtherChange(keep.join" in rec
