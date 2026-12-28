"""Platform 4.30.1: 계정 확인 화면(가입 요청 · 승인 대기 · 거절 · 정지)에서도 다른 계정으로 돌아갈 수 있다.

팀장이 다른 메일로 들어와 「관리자 승인을 기다리고 있습니다」에서 멈췄을 때, 계정 칸이 없는 이 화면에는
로그아웃할 길이 없어 원래 계정으로 돌아가지 못했다. 소스를 읽어 확인한다.
"""
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_gate_offers_account_switch_in_every_state():
    gate = read("components/AccountGate.tsx")
    foot = gate[gate.index('className="gate-foot"'):]
    # 정지 화면(at === 0)과 가입 차례 화면이 함께 쓰는 아래 줄에 둔다
    assert "canSwitchAccount(me)" in foot and "href={ACCESS_LOGOUT}" in foot
    assert "다른 계정으로 로그인" in foot


def test_one_logout_address_and_rule():
    lib = read("lib/accessLogout.ts")
    assert '"/cdn-cgi/access/logout"' in lib
    for rel in ("components/AccountCard.tsx", "components/AccountGate.tsx"):
        src = read(rel)
        assert '"/cdn-cgi/access/logout"' not in src, rel
        assert "ACCESS_LOGOUT" in src, rel
    assert "canSwitchAccount(me)" in read("hooks/useAccount.ts")
