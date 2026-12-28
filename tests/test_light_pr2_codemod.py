"""밝은 테마 PR-2: 클래스 자동 변환(코드모드) 시험 (계획안 11.2 · 12.3 · 13.2).

① 코드모드 단위 시험 통과 ② `--check` 종료 코드 0(이미 적용됨, 멱등)
③ 자동 규칙의 `from` 이름이 src에 남지 않음(12.4 수동 목록의 줄만 예외)
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
NODE = shutil.which("node")

# 12.4 「단색 흰색 · 검은색」: 켜고 끄기 손잡이는 PR-3(.switch-thumb), 산출물 종이 · 전체 화면 슬라이드는 두 테마 같은 색
ALLOWED = {
    "bg-white": {"components/AdminMonitor.tsx", "pages/AdminConsole.tsx",
                 "components/EngineeringStudio.tsx", "components/ecad/SchematicViewer.tsx",
                 "components/RevisionReview.tsx"},
    "bg-black": {"components/MobileSlideViewer.tsx"},
}


def _src_files():
    for p in (DASH / "src").rglob("*"):
        if p.suffix in (".ts", ".tsx", ".css") and p.name != "design-tokens.css":
            yield p


@pytest.mark.skipif(NODE is None, reason="node 없음")
def test_codemod_unit_tests_pass():
    r = subprocess.run([NODE, "--test", "scripts/codemod/light-tokens.test.mjs"], cwd=DASH,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.skipif(NODE is None, reason="node 없음")
def test_codemod_check_is_idempotent():
    r = subprocess.run([NODE, "scripts/codemod/light-tokens.mjs", "--check", "--quiet"], cwd=DASH,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_auto_rule_from_names_absent():
    rules = json.loads((DASH / "scripts" / "codemod" / "map.json").read_text(encoding="utf-8"))["rules"]
    assert len(rules) >= 130
    left = []
    for p in _src_files():
        rel = p.relative_to(DASH / "src").as_posix()
        text = p.read_text(encoding="utf-8")
        for r in rules:
            fr = r["from"]
            if rel in ALLOWED.get(fr, ()):
                continue
            if re.search(r"(?:^|[\s\"`':!])" + re.escape(fr) + r"(?=$|[\s\"`'/])", text, re.M):
                left.append(f"{rel}: {fr}")
    assert left == [], left


def test_pr2_hand_fixes():
    """12.4 「PR-2에서 손으로 처리」 표."""
    src = DASH / "src"
    shell = (src / "layouts" / "AppShell.tsx").read_text(encoding="utf-8")
    assert "border-r border-line bg-sidebar" in shell and "theme(colors." not in shell
    gc = (src / "components" / "GlobalCopilot.tsx").read_text(encoding="utf-8")
    # 4.30.0 (ADR 050): 제안 개수는 경고가 아니라 새로 온 것이라 호박 대신 청록 배지. PC · 휴대폰이 스타일 한 곳(.corner-n)을 함께 쓴다
    badge = next(ln for ln in (src / "styles" / "instruments.css").read_text(encoding="utf-8").split("\n") if ln.startswith(".corner-n {"))
    # 4.51.0: 고리 위에 비치지 않게 단단한 청록 점 + 바탕색 테두리(여전히 호박이 아닌 청록)
    assert "corner-n" in gc and "background-color: rgb(var(--c-accent-strong))" in badge and "color: rgb(var(--c-surface))" in badge
    assert "text-zinc-950" not in gc
    studio = (src / "pages" / "ArtifactStudio.tsx").read_text(encoding="utf-8")
    # 4.30.0 (ADR 050): 달라진 장은 주의할 일이 아니라 바뀐 자리라 청록(변경점 검토의 표시와 같은 색)
    assert "text-black" not in studio and "bg-accent-soft px-1 text-meta text-accent-strong" in studio
    # 4.30.0 (ADR 050): 휴대폰 시트의 로그인 만료는 붉은 바탕 대신 다른 알림과 같은 줄(■ 로그인 만료 · 다시 로그인)로 바뀌었다
    banner = (src / "components" / "SessionExpiredBanner.tsx").read_text(encoding="utf-8")
    assert "bg-[#1A0B0E]" not in banner and "bg-danger-tint" in banner
    raw = re.compile(r"\b(?:bg|border|text|ring|accent)-(?:rose|amber|emerald|orange|indigo|zinc|ink)-\d+")
    for p in _src_files():
        if "components/office" in p.as_posix():
            continue
        t = p.read_text(encoding="utf-8")
        # 그라데이션 줄(PR-4 · PR-5)은 다음 PR 몫
        bad = [ln for ln in t.splitlines() if raw.search(ln) and "gradient" not in ln]
        assert bad == [], (p.name, bad[:3])
    for rel in ("components/EngineeringStudio.tsx", "components/ecad/SchematicViewer.tsx", "components/MobileSlideViewer.tsx"):
        assert "design-lint-disable-next-line L01:" in (src / rel).read_text(encoding="utf-8"), rel


def test_dark_state_text_final_values():
    # 4.16.1 PR-8: 어두운 블록을 지웠다(T-26). 기록용 면제 목록(waivers.json)만 확인한다
    css = (DASH / "src" / "styles" / "design-tokens.css").read_text(encoding="utf-8")
    assert '[data-theme="dark"]' not in css
    w = json.loads((DASH / "scripts" / "shots" / "waivers.json").read_text(encoding="utf-8"))
    st = w["pr2StateText"]
    assert (len(st["text-warn"]), len(st["text-danger"]), len(st["text-ok"])) == (12, 23, 5)
    assert all(x.get("reason") for x in w["waivers"])


def test_status_pill_tone_survives_codemod():
    """단계 상태의 색을 클래스 문자열로 판별하지 않는다(옛 색 이름 판별 금지)."""
    ui = (DASH / "src" / "components" / "ui.tsx").read_text(encoding="utf-8")
    # 4.30.0(ADR 050): StatusPill 은 지웠다. 멈춤 · 보완 · 작업 중의 표시와 색은 lib/bench 의 say 한 곳에서 고른다
    say = (DASH / "src" / "lib" / "bench.ts").read_text(encoding="utf-8")
    assert 'tone: "danger", shape: "stop"' in say and 'tone: "warn", shape: "warn"' in say and 'tone: "run", shape: "run"' in say
    run = (DASH / "src" / "lib" / "runView.ts").read_text(encoding="utf-8")
    assert 'case "failed": return say.stop(' in run and 'case "rejected": return say.care(' in run and "say.live(" in run
    for src in (ui, say, run):
        assert "/rose/.test" not in src and "/emerald/.test" not in src
