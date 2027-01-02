"""시험용 내 AI 연결(5.0 단위 06). 실제 PC · 구독 없이 「내 PC 연결 · 사용 가능」 상태와 답을 흉내 낸다. 계정 · 기기 · 답은 모두 합성이다."""
from __future__ import annotations

import copy
from typing import Any, Optional


def provider(p: str, family: str, label: str, **kw: Any) -> dict[str, Any]:
    return {"provider": p, "family": family, "label": label, "allowed": True, "logged_in": True, "cooling": False, "remaining": None, **kw}


def ready_status(**over: Any) -> dict[str, Any]:
    st = {"route": "@auto", "eligible": True, "devices": [{
        "id": "pc_synth", "hostname": "가상PC", "current": True, "online": True, "busy": False,
        "providers": [provider("codex", "openai", "GPT"), provider("claude", "claude", "Claude"), provider("agy", "gemini", "Gemini")]}]}
    st.update(over)
    return st


def use_personal(engine: Any, app: Any, *, status: Optional[dict[str, Any]] = None, answer: str = "", source: str = "codex",
                 error: Optional[BaseException] = None) -> list[dict[str, Any]]:
    """engine 의 경로 상태와 개인 호출을 바꿔 끼운다. 받은 (email, prompt, family) 를 돌려준 목록에 쌓는다."""
    calls: list[dict[str, Any]] = []
    st = copy.deepcopy(status) if status is not None else ready_status()
    engine.connect_route_status = lambda email: st

    async def fake(email: str, prompt: str, family: str) -> tuple[str, str]:
        calls.append({"email": email, "prompt": prompt, "family": family})
        if error is not None:
            raise error
        q = prompt.rsplit("[이번 질문]", 1)[-1].strip().splitlines()[-1]
        return (answer or f"모의 개인 답: {q}"), source

    app.state.me_rooms.personal_call = fake
    return calls
