"""Platform 4.82.0: Slack 조회 분기와 과제 이름 찾기 (5.0 설계안 작업 단위 03, ADR 082). 과제 · 사람 · 병목은 모두 합성이다.

인수 조건: 링크 없이 과제명을 물어도 새 방이 생기지 않는다(설계안 16장 단위 03).
추가 조건(통합개발기준 S12): 조회를 연구 의뢰 · 과제로 만들지 않고, 채널에는 허용된 공식 상태만 본인에게 보인다.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from adapters.slack_lookup import NO_ACCOUNT
from core import project_lookup as pl
from core import project_status as ps

from .test_v09 import ALICE, BOB, CHANNEL, TEAM, listener, setup_adapter

A_PID, B_PID, C_PID, P_PID = "synth-a", "synth-b", "synth-c", "synth-private"
BOB_EMAIL = "bob@example.test"


def seed(engine) -> None:
    """A: 코드 EZT-26-17 · 이름에 P17 · 열린 병목 2 + 해소 1. B · C: 이름에 「칫솔」. 비공개 과제도 「칫솔」."""
    engine.bb.get_project(A_PID, "[합성] P17 저전력 구강기기")
    engine.bb.get_project(B_PID, "[합성] 음파 칫솔 A형")
    engine.bb.get_project(C_PID, "[합성] 음파 칫솔 B형")
    engine.bb.get_project(P_PID, "[합성] 비공개 칫솔 과제")
    engine.ops.set_project_private(P_PID, True)
    engine.ax.promote(A_PID, engine.ax.project_meta(A_PID)["track_type"], "EZT-26-17")
    bn = engine.bottlenecks
    bn.create(project_id=A_PID, title="[합성] 시료 입고 대기")
    bn.create(project_id=A_PID, title="[합성] 협력사 회신 대기")
    done = bn.create(project_id=A_PID, title="[합성] 지그 수리")
    bn.resolve(done["id"], "가상 해소")


def no_engine(engine) -> AsyncMock:
    """조회 분기는 엔진(모델 · 연구 의뢰)을 부르지 않는다."""
    engine.handle_event = AsyncMock(side_effect=AssertionError("조회가 엔진으로 넘어감"))
    return engine.handle_event


def mention(adapter, slack, text: str, *, user: str = BOB, ts: str = "1796977000.000100", thread_ts: str = "",
            channel: str = CHANNEL) -> None:
    event = {"channel": channel, "ts": ts, "user": user, "text": f"<@U0BOT09> {text}"}
    if thread_ts:
        event["thread_ts"] = thread_ts
    asyncio.run(listener(adapter, "on_mention")(event, slack, {"team_id": TEAM}))


def ephemeral(slack) -> dict:
    return slack.chat_postEphemeral.await_args.kwargs


@pytest.mark.parametrize("text,kind,scope,terms", [
    ("지금 우리 과제 뭐 진행 중이야?", "list", "visible", []),
    ("내 거만 보여줘", "list", "mine", []),
    ("P17 어디까지 됐어?", "project", "visible", ["P17"]),
    ("칫솔 과제 보여줘", "project", "visible", ["칫솔"]),
    ("저전력 구강기기 어디까지야", "project", "visible", ["저전력", "구강기기"]),
    ("어디까지 됐어?", "project", "visible", []),
])
def test_classify_lookup_questions(text, kind, scope, terms):
    it = pl.classify(text)
    assert it is not None and (it.kind, it.scope, it.terms) == (kind, scope, terms)


@pytest.mark.parametrize("text", [
    "새 아이디어로 올려줘", "막힌 것 해소해 줘", "P17 회로 검토해줘", "RF 출력 개선 아이디어입니다",
    "칫솔 문헌 알려줘", "진행해보자", "저전력 칫솔 진행 상황 공유합니다. 회로는 완료", "요약", "고마워",
    "회로 설계 방법 알려줘", "P17 현황\n회로 변경안 첨부",
])
def test_not_lookup_goes_the_usual_way(text):
    assert pl.classify(text) is None


def test_code_lookup(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    v = ps.viewer_for_email(engine, BOB_EMAIL, via="slack")
    for text in ("EZT-26-17 현황", "ezt-26-17 어디까지 됐어?", "26-17 상태 알려줘"):
        r = pl.resolve(engine, v, pl.classify(text))
        assert (r.status, r.project_ids, r.via) == ("one", [A_PID], "code"), text


def test_name_question_without_link_creates_no_room_and_answers_only_the_asker(settings):
    """인수 조건: 링크 없이 과제명을 물어도 새 방이 생기지 않는다. 답은 공통 현황과 같은 숫자."""
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    handle = no_engine(engine)
    before = {r["project"].project_id for r in engine.bb.list_project_rows(include_test=True)}
    mention(adapter, slack, "P17 어디까지 됐어?", ts="1796977000.000100")
    after = {r["project"].project_id for r in engine.bb.list_project_rows(include_test=True)}
    assert after == before and not engine.bb.project_exists(f"{CHANNEL}:1796977000.000100")
    handle.assert_not_awaited()
    assert slack.posts == []  # 채널 전체에 게시하지 않는다
    reply = ephemeral(slack)
    assert reply["user"] == BOB and reply["channel"] == CHANNEL
    n = ps.status_for(engine, A_PID, ps.viewer_for_email(engine, BOB_EMAIL, via="slack"))["bottlenecks"]["open"]
    assert n == 2 and f"미해결 병목 {n}건" in reply["text"]  # 해소된 병목은 세지 않는다
    assert "EZT-26-17 · [합성] P17 저전력 구강기기" in reply["text"]


def test_list_and_mine_questions(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    no_engine(engine)
    mention(adapter, slack, "지금 우리 과제 뭐 진행 중이야?", ts="1796977001.000100")
    text = ephemeral(slack)["text"]
    res = ps.status_list(engine, ps.viewer_for_email(engine, BOB_EMAIL, via="slack"))
    assert f"나에게 보이는 진행 과제 {res['count']}건" in text and "비공개" not in text
    assert not engine.bb.project_exists(f"{CHANNEL}:1796977001.000100")
    engine.bottlenecks.create(project_id=B_PID, title="[합성] 내 병목", owner_email=BOB_EMAIL)
    mention(adapter, slack, "내 거만 보여줘", ts="1796977002.000100")
    mine = ephemeral(slack)["text"]
    assert "내 담당 과제 1건" in mine and "음파 칫솔 A형" in mine


def test_ambiguous_name_offers_only_visible_candidates_and_pick_by_asker(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    no_engine(engine)
    mention(adapter, slack, "칫솔 과제 보여줘", ts="1796977003.000100")
    offer = ephemeral(slack)
    assert offer["user"] == BOB and "맞는 과제가 2건" in offer["text"]
    assert "비공개" not in offer["text"]  # 볼 수 없는 과제는 후보 · 건수에도 넣지 않는다
    buttons = [b["accessory"] for b in offer["blocks"] if b.get("accessory")]
    assert len(buttons) == 2
    pick = buttons[1]
    pid = pick["value"].split("|", 1)[1]
    slack.chat_postEphemeral.reset_mock()
    on_pick = listener(adapter, "on_lookup_pick")
    body = {"user": {"id": ALICE}, "channel": {"id": CHANNEL}, "actions": [pick]}
    asyncio.run(on_pick(AsyncMock(), body, slack))
    slack.chat_postEphemeral.assert_not_awaited()  # 다른 사람은 남의 후보를 고를 수 없다
    asyncio.run(on_pick(AsyncMock(), {**body, "user": {"id": BOB}}, slack))
    shown = ephemeral(slack)
    name = engine.bb.get_project(pid).project_name
    assert shown["user"] == BOB and name in shown["text"] and "미해결 병목" in shown["text"]
    # 고른 과제가 직전 대상: 대상 없이 이어 물으면 같은 과제
    mention(adapter, slack, "어디까지 됐어?", ts="1796977004.000100")
    assert name in ephemeral(slack)["text"]
    assert not engine.bb.project_exists(f"{CHANNEL}:1796977004.000100")


def test_lead_sees_private_candidate_member_does_not(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    member = pl.resolve(engine, ps.viewer_for_email(engine, BOB_EMAIL), pl.classify("칫솔 과제 보여줘"))
    lead = pl.resolve(engine, ps.viewer_for_email(engine, "alice@example.test"), pl.classify("칫솔 과제 보여줘"))
    assert P_PID not in member.project_ids and member.total == 2
    assert P_PID in lead.project_ids and lead.total == 3


def test_unknown_name_says_not_found_without_creating_anything(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    no_engine(engine)
    mention(adapter, slack, "비공개 칫솔 과제 어디까지 됐어?", ts="1796977005.000100")
    text = ephemeral(slack)["text"]
    assert "찾지 못했습니다" in text and "새 방을 만들지 않습니다" in text
    mention(adapter, slack, "없는이름 어디까지 됐어?", ts="1796977006.000100")
    assert ephemeral(slack)["text"].startswith("‘없는이름’에 맞는 과제를 찾지 못했습니다")  # 없음 · 볼 수 없음이 같은 문장
    assert not engine.bb.project_exists(f"{CHANNEL}:1796977005.000100")
    assert not engine.bb.project_exists(f"{CHANNEL}:1796977006.000100")


def test_thread_follow_up_and_name_that_differs_from_thread(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    no_engine(engine)
    root = "1796977100.000100"
    tpid = engine.bb.get_slack_thread(CHANNEL, root, "[합성] 스레드 과제")
    engine.ops.log_activity(slack_user_id=BOB, project_id=tpid, summary="가상 참여")
    engine.bottlenecks.create(project_id=tpid, title="[합성] 스레드 병목")
    mention(adapter, slack, "어디까지 됐어?", ts="1796977101.000100", thread_ts=root)
    reply = ephemeral(slack)
    assert reply["thread_ts"] == root and "[합성] 스레드 과제" in reply["text"] and "미해결 병목 1건" in reply["text"]
    mention(adapter, slack, "P17 어디까지 됐어?", ts="1796977102.000100", thread_ts=root)
    ask = ephemeral(slack)
    assert "이 스레드의 과제가 다릅니다" in ask["text"] and len([b for b in ask["blocks"] if b.get("accessory")]) == 2


def test_unlinked_slack_user_gets_link_guide_only(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    no_engine(engine)
    mention(adapter, slack, "P17 어디까지 됐어?", user="U0STRANGER", ts="1796977200.000100")
    assert ephemeral(slack)["text"] == NO_ACCOUNT
    assert not engine.bb.project_exists(f"{CHANNEL}:1796977200.000100")


def test_idea_post_still_opens_a_room(settings):
    """조회가 아닌 멘션은 기존처럼 아이디어방이 된다(회귀 확인)."""
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    handle = no_engine(engine)
    mention(adapter, slack, "RF 출력 개선 아이디어 검토해줘", ts="1796977300.000100")
    assert engine.bb.project_exists(f"{CHANNEL}:1796977300.000100")
    handle.assert_awaited()


def test_dm_question_answers_in_the_dm(settings):
    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    no_engine(engine)
    done = asyncio.run(adapter.lookup.handle(slack, channel="D0BOBDM01", thread_ts="1796977400.000100", user=BOB,
                                             text="저전력 구강기기 어디까지야", place="dm"))
    assert done and slack.chat_postEphemeral.await_count == 0
    post = slack.posts[-1]
    assert post["channel"] == "D0BOBDM01" and "EZT-26-17" in post["text"] and "미해결 병목 2건" in post["text"]
    # 약한 표현인데 과제를 못 찾으면 기존 경로(개인 워커)로 넘긴다
    assert asyncio.run(adapter.lookup.handle(slack, channel="D0BOBDM01", thread_ts="1", user=BOB,
                                             text="없는이름 알려줘", place="dm")) is False


def test_recent_target_is_per_user_and_place():
    r = pl.Recent(ttl=60)
    r.put(("T", "U1", "C1"), project_id="p1")
    assert r.get(("T", "U1", "C1")) == ("p1", "")
    assert r.get(("T", "U2", "C1")) == ("", "") and r.get(("T", "U1", "C2")) == ("", "")
    gone = pl.Recent(ttl=0)
    gone.put(("T", "U1", "C1"), project_id="p1")
    assert gone.get(("T", "U1", "C1")) == ("", "")
