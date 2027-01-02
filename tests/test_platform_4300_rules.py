"""Platform 4.30.0 (ADR 050): 한 번 정한 모양과 말이 화면마다 다시 갈라지지 않게 지킨다. 소스와 스타일을 읽어 확인한다."""
from __future__ import annotations

import json
import re
from collections import defaultdict

import pytest

from .screen_code import DASH, css_rules, needs_node, read, sources

STYLES = ("index.css", "styles/design-tokens.css", "styles/light.css", "styles/tactile.css", "styles/optical-motion.css",
          "styles/glass-aluminum.css", "styles/instruments.css", "styles/motion-hover.css", "styles/copilot-alive.css", "styles/reward.css", "styles/motion-response.css")


def _bare(text: str) -> str:
    """주석을 뺀 소스. 주석은 옛 이름을 설명할 수 있어야 한다."""
    return re.sub(r"(?<![:\"'`/\\])//[^\n]*", "", re.sub(r"/\*[\s\S]*?\*/", "", text))


@pytest.fixture(scope="module")
def code() -> dict[str, str]:
    return {name: _bare(text) for name, text in sources().items()}


def _where(code: dict[str, str], pattern: str) -> set[str]:
    return {name for name, text in code.items() if re.search(pattern, text)}


# ================================================================ 1. 같은 일은 한 부품이 맡는다
@pytest.mark.parametrize("what, pattern, home", [
    ("마크다운 그리기", r'import (?!type)[^\n]*from "react-markdown"', {"components/Markdown.tsx"}),
    ("다시 읽기 실패 알림", "새로 불러오지 못했습니다", {"components/LoadState.tsx"}),
    ("답을 못 받은 그림", r'art="offline"', {"components/LoadState.tsx"}),
    ("브라우저 기본 물음창", r"window\.(?:confirm|prompt|alert)\(", set()),
    ("걷어 낸 도식 도구", r"@xyflow|reactflow", set()),
    ("초점 되돌리기", r"document\.activeElement", {
        "lib/keepFocus.ts", "hooks/useDialogFocus.ts", "lib/viewState.ts", "lib/copilotBus.ts",  # 누른 단추 · 창 · 화면 이동 · 짚어 준 자리
        "components/AdaptiveInspector.tsx", "components/MobileBottomSheet.tsx", "components/GlobalCopilot.tsx"}),
    ("창 바탕(화면 위에 겹치는 판)", r'(?<!\[)role="dialog"', {
        "components/SheetDialog.tsx",                                       # 입력 창 · 묻는 창
        "components/RevisionReview.tsx", "components/RangeSummary.tsx",      # 화면 전체 검토 · 기간 요약
        "components/AdaptiveInspector.tsx", "components/AnchoredPopover.tsx",  # 오른쪽 상세 · 단추 옆 작은 판
        "components/PhotoLightbox.tsx", "components/GlobalCopilot.tsx"}),
    ("휴대폰 시트", r"\bDrawer\.Root\b", {"components/MobileBottomSheet.tsx"}),
    ("1초마다 도는 시계", r"set(?:Interval|Timeout)\([^\n]*, 1000\)", set()),  # 지난 시간은 hooks/useSecond.ts 하나로 읽는다
    ("훑어 읽는 눈금판", r"\[probe, set\w+\]", {"hooks/useProbe.ts"}),
])
def test_one_part_does_one_job(code, what, pattern, home):
    assert _where(code, pattern) == home, what


def test_questions_are_asked_inside_the_app(code):
    """되돌리기 어려운 일은 앱 안의 묻는 창 하나가 묻는다."""
    assert "<AskHost" in code["App.tsx"]


# ================================================================ 2. 말
def test_a_state_has_one_name(code):
    """「승인 대기」 하나로 부른다. 「팀장 승인」은 AI 흐름의 단계 이름으로만 쓴다."""
    assert _where(code, "팀장 승인") == {"lib/runView.ts", "lib/course.ts"}
    for old in ("미연결", "발의", "입력물"):
        assert not _where(code, old), old


def test_sentences_speak_in_one_voice(code):
    """합니다체. 해요체가 섞이지 않고, 문장을 긴 줄표로 잇지 않는다(「내용 — 출처」 꼴만 남긴다)."""
    casual = r"(?:해요|돼요|있어요|없어요|이에요|예요|봐요|네요|군요|할게요|드려요)(?![가-힣])"
    assert not _where(code, casual)
    dashed = _where(code, r"[가-힣}.)」] — [가-힣{$(「]")
    assert dashed <= {"components/PromoteModal.tsx", "lib/dialogText.ts", "components/NextActionWidget.tsx"}


def test_unread_data_is_not_called_empty(code):
    """읽는 중이거나 못 읽은 자료를 「없습니다」 그림에 담지 않는다. 실패를 그림으로 알리는 곳은 함께 쓰는 부품과 데스크뿐이고, 못 불러왔다고 적는다."""
    for name, text in code.items():
        for tag in re.findall(r"<Empty\b[\s\S]*?</Empty>", text):
            assert "불러오는" not in tag, name
            if "불러오지" in tag:
                assert name in {"components/LoadState.tsx", "components/MorningDesk.tsx"} and "offline" in tag, name


def test_failed_reload_keeps_what_was_on_screen():
    """다시 읽기는 답을 받은 뒤에만 보던 값과 실패 표시를 바꾼다. 먼저 지우면 「다시 시도」 단추가 눌린 순간 사라져 초점을 잃는다."""
    hook = read("hooks/useLoad.ts")
    body = hook[hook.index("const load = useCallback"):hook.index("useEffect(() =>")]
    before = body[:body.index("await read()")]
    assert "setBad(" not in before and "setGot(" not in before


def test_undo_can_be_pressed_over_a_sheet(code):
    """휴대폰 시트가 열려 있으면 화면의 나머지는 눌리지 않는다. 그 위에 뜨는 알림과 「실행 취소」는 눌려야 하고, 눌러도 시트가 닫히지 않는다."""
    floating = {name: re.findall(r'className="([^"]*\bz-toast\b[^"]*)"', text) for name, text in code.items()}
    found = {name: rows for name, rows in floating.items() if rows}
    assert set(found) == {"App.tsx", "components/SwipeableRow.tsx"}
    assert all("notes" in row.split() for rows in found.values() for row in rows)
    assert re.search(r"^\.notes > \* \{ pointer-events: auto; \}", read("styles/instruments.css"), re.M)
    assert re.search(r'onPointerDownOutside=\{[^\n]*closest\("\.notes"\)\) e\.preventDefault\(\)', code["components/MobileBottomSheet.tsx"])


def test_typed_text_stays_out_of_the_browser(code):
    """브라우저에는 화면 설정과 읽은 자리만 남긴다. 연구 내용이 담길 수 있는 글은 저장하지 않는다."""
    keep = _where(code, r"(?:local|session)Storage\.setItem\(")
    assert keep <= {"api/client.ts", "components/GlobalCopilot.tsx", "components/IdeaRoomPanel.tsx", "components/OnboardingCard.tsx",
                    "context/AuthContext.tsx", "layouts/AppShell.tsx", "lib/deskLayout.ts", "lib/theme.ts",
                    "lib/viewState.ts", "pages/MyAiConnectionPage.tsx", "pages/ScheduleCalendarPage.tsx", "pages/StatusHome.tsx",
                    # 4.47.0: 진동 켬 · 끔(화면 설정)과 「내일 다시」로 내려 둔 줄 id · 날짜(읽은 자리와 같은 성격)
                    "lib/haptics.ts", "lib/deskSnooze.ts",
                    # 4.77.0 (ADR 078): 계정 전환을 알아채는 불투명 열쇠 · 역할만(입력한 글 없음)
                    "lib/accountScope.ts",
                    # 4.79.0 (ADR 079): 탭 저장소에 요청 번호 · 내용 지문 · 작업 번호만(입력한 글 없음).
                    # 작업 확인 표시는 서버로 옮겨 lib/jobsSeen.ts 는 더 이상 저장하지 않는다
                    "lib/requestNumber.ts",
                    # 4.81.0 (ADR 081): 오른쪽 패널의 갈래(chat · work)와 「내 작업」 범위(all · project)만(입력한 글 없음)
                    "lib/copilotBus.ts", "components/MyWorkPanel.tsx"}
    assert re.findall(r"localStorage\.setItem\(([^)]*\)?)", code["components/IdeaRoomPanel.tsx"]) == ["seenKey(pid)"]


# ================================================================ 3. 모양
@needs_node
def test_pressing_feels_the_same_everywhere(code):
    """누르면 1px 내려앉고 크기는 그대로다. 줄과 글자 단추는 바탕만 바뀐다(4.19.0 의 「누를 수 있는 넓이는 줄지 않는다」)."""
    ok = {"none", "translateY(1px)"}
    for sheet in STYLES:
        for rule in css_rules(sheet):
            pressed = [s for s in rule["selectors"] if ":active" in s]
            if not pressed or all(".switch" in s or ".axi-" in s for s in pressed):  # 켜고 끄는 손잡이와 아이콘의 광점은 제 자리에서 움직인다
                continue
            assert rule["set"].get("transform", "none") in ok, f"{sheet}:{rule['line']}"
            assert rule["set"].get("translate", "0 1px") == "0 1px" and "scale" not in rule["set"], f"{sheet}:{rule['line']}"
    assert not _where(code, r"active:-?(?:scale|translate)")


@needs_node
def test_panels_and_figures_have_one_look():
    """구역 판은 이름(.panel · .card)과 상관없이 한 모양이고, 숫자 띠와 대표 수치는 같은 식으로 접힌다(다섯 칸이 4 + 1 로 갈라지지 않는다)."""
    metal = css_rules("styles/glass-aluminum.css")
    box = [r for r in metal if any(":is(.panel, .card" in s for s in r["selectors"]) and "border-radius" in r["set"]]
    assert len(box) == 1 and box[0]["set"]["border-radius"] == "var(--radius-section)" and box[0]["set"]["border-image"] == "none"
    fold = {s for r in css_rules("styles/instruments.css") if "grid-template-columns" in r["set"] for s in r["selectors"] if re.search(r"\.(?:stats|figs)\b[^ >]*$", s)}
    assert fold == {":is(.stats, .figs)", '.stats[data-n="3"]:not([data-dense])'}  # 뒤엣것은 휴대폰에서 세 칸을 세 줄로 세울 때


@needs_node
def test_sizes_and_corners_stay_on_the_scale(code):
    """글자 크기와 모서리 반경은 DESIGN.md 에 적은 단계만 쓴다. 4.28.1 에서는 글자가 18가지, 반경이 12가지라 화면마다 제목 크기가 달랐다."""
    doc = (DASH / "DESIGN.md").read_text(encoding="utf-8")
    steps = set(re.findall(r'fontSize: "([\d.]+rem)"', doc))
    corners = set(re.findall(r'"(\d+px)"', doc.split("\nrounded:\n")[1].split("\nspacing:")[0]))
    assert len(steps) == 8 and len(corners) == 8
    assert set(re.findall(r"--radius-\w+: (\d+px);", read("styles/design-tokens.css"))) == corners
    stray = []
    for sheet in STYLES:
        for rule in css_rules(sheet):
            size = rule["set"].get("font-size", "1rem")
            used = [v for prop, value in rule["set"].items() if prop.endswith("radius") for v in value.split()]
            if (size.endswith("rem") and size not in steps) or any(re.fullmatch(r"[\d.]+(?:px|rem)", v) and v not in corners for v in used):
                stray.append(f"{sheet}:{rule['line']}")
    assert stray == []
    raw = {size for text in code.values() for size in re.findall(r"\btext-\[([\d.]+(?:px|rem))\]", text)}
    assert raw <= {"16px"}  # iOS 가 화면을 확대하지 않는 입력칸 크기
    # Tailwind 의 이름(text-sm · rounded-lg …)도 같은 단계를 가리킨다
    named = (DASH / "tailwind.config.js").read_text(encoding="utf-8").split("fontSize: {")[1].split("fontFamily:")[0]
    sizes = set(re.findall(r'\[\s*"([\d.]+(?:rem|px))"', named))
    theme = json.loads((DASH / "rdax-theme.json").read_text(encoding="utf-8"))["theme"]["extend"]
    assert sizes and sizes <= steps and "fontSize" not in theme and set(theme["borderRadius"].values()) <= corners


@needs_node
def test_a_class_name_means_one_thing():
    """instruments.css 는 구역마다 다른 부품을 그린다. 두 구역이 같은 이름을 쓰면 나중 것이 앞 화면을 망가뜨린다(.bench 가 한 번 그랬다)."""
    text = read("styles/instruments.css").split("\n")
    starts = [i + 1 for i, line in enumerate(text) if line.startswith("/* ═")]
    assert len(starts) >= 31
    seen: dict[tuple[str, str], set[int]] = defaultdict(set)
    for rule in css_rules("styles/instruments.css"):
        section = sum(1 for s in starts if s <= rule["line"])
        for selector in rule["selectors"]:
            if not rule["at"] and re.fullmatch(r"\.[a-z][\w-]*", selector):
                for prop in rule["set"]:
                    seen[selector, prop].add(section)
    assert {k: v for k, v in seen.items() if len(v) > 1} == {}


@needs_node
def test_numbers_in_code_match_the_style():
    """같은 값을 코드와 스타일에 따로 적은 곳: 옆으로 흐르는 줄의 흐린 가장자리, 구역 메뉴가 목록으로 서는 너비, 표가 접히는 너비."""
    edge = re.search(r"EDGE = (\d+)", read("hooks/useRowScroll.ts"))[1]
    tokens = read("styles/design-tokens.css")
    assert re.search(rf"--fade-edge-start:[^;]*\b{edge}px", tokens)
    wide = re.search(r'WIDE = "([^"]+)"', read("components/SubNav.tsx"))[1]
    assert wide == "(min-width: 1200px)" and f"@media {wide}" in read("index.css") + read("styles/instruments.css")
    folds = {a for sheet in ("index.css", "styles/instruments.css") for r in css_rules(sheet) for a in r["at"] if a.startswith("@container rows")}
    assert folds == {"@container rows (max-width: 46rem)"}


@needs_node
def test_chosen_things_stay_visible_in_high_contrast():
    """Windows 대비 테마는 바탕색을 지운다. 고른 칸 · 켠 손잡이 · 고른 줄 · 막대는 시스템 색으로 다시 그린다. 투명도를 줄이면 창 뒤 흐림도 끈다."""
    sheet = [r for r in css_rules("styles/instruments.css") if "@media (forced-colors: active)" in r["at"]]
    drawn = " ".join(s for r in sheet for s in r["selectors"])
    assert any(r["selectors"] == [".seg.is-on"] and r["set"].get("background-color") == "Highlight" for r in sheet)
    for part in (".seg.is-on", ".switch", '[aria-pressed="true"]', '[aria-selected="true"]', "[aria-current]", ".meter", ".goal-bar", ".volts-bar", ".mem-bar", ".stop[data-path]"):
        assert part in drawn, part
    quiet = [r["set"] for r in css_rules("styles/design-tokens.css") if any("prefers-reduced-transparency" in a for a in r["at"])]
    assert any(s.get("--scrim-blur") == "0px" for s in quiet)


@needs_node
def test_keyboard_users_keep_their_place(code):
    """누른 단추가 잠기거나 사라져도 다음 Enter 가 듣는다. 조작은 `shots:interactions`의 keys 묶음이 확인한다"""
    assert re.search(r"^keepFocus\(\);$", code["main.tsx"], re.M)
    keep = code["lib/keepFocus.ts"]
    assert all(word in keep for word in ("저장", "취소", "삭제", "확정", "승인", "보내기")) and ".btn-primary" in keep  # 이어받지 않는 단추
    assert "settling()" in keep  # 화면을 옮기는 중에는 끼어들지 않는다
    # 마크다운에 끼운 단추는 한 번 정한 부품이라야 새로 읽을 때마다 다시 태어나지 않는다
    assert not _where(code, r"useMemo<Components>|components=\{\{")
    # 단추에 초점을 옮긴다고 Tab 순서에서 빼지 않는다
    assert "el.tabIndex < 0" in code["lib/motion.ts"]


def test_text_stays_readable_on_every_floor():
    """글자색은 놓이는 바닥마다 4.5:1 을 넘는다(WCAG 1.4.3). 청록(accent)은 밝은 바닥에서만 넘으므로, 더 어두운 바닥에서 한 단계 진하게 바꾸는 규칙이 함께 있다.
    금속 바탕 위의 실제 글자는 dashboard/scripts/shots/contrast.mjs 가 화면에서 잰다."""
    colours = next(r["set"] for r in css_rules("styles/design-tokens.css") if "--c-canvas" in r["set"])

    def light(name: str) -> float:
        parts = [int(v) / 255 for v in colours[f"--c-{name}"].split()]
        return sum(w * (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4) for w, c in zip((0.2126, 0.7152, 0.0722), parts))

    def faint(ink: str, floors: tuple[str, ...]) -> list[str]:
        pairs = {f: sorted((light(ink), light(f))) for f in floors}
        return [f for f, (low, high) in pairs.items() if (high + 0.05) / (low + 0.05) < 4.5]

    bright, dark = ("surface", "surface-subtle", "canvas"), ("surface-sunken", "sidebar", "surface-hover")
    for ink in ("fg", "fg-strong", "fg-secondary", "fg-muted", "fg-subtle", "accent-800", "warn", "danger", "run", "personal"):
        assert faint(ink, bright + dark) == [], ink
    assert faint("accent", bright) == []
    deeper = [s for r in css_rules("styles/instruments.css") if r["set"].get("--c-accent") == "var(--c-accent-800)" for s in r["selectors"]]
    assert ".ai-dock" in deeper and any(".hover-row" in s and s.endswith(":hover") for s in deeper)


@needs_node
def test_readouts_and_rails_hold_together():
    """훑어 읽는 한 줄이 모자라면 긴 글만 줄고 상태 이름과 시각은 남는다. 세로 길은 다음 줄 밑에 조금 깔아 두어 줄이 미끄러지는 동안에도 이어지되, 길 끝의 점을 넘지 않는다."""
    rules = css_rules("styles/instruments.css")
    shrink = {s: r["set"]["flex-shrink"] for r in rules for s in r["selectors"] if s.startswith(".bench-read") and "flex-shrink" in r["set"]}
    assert shrink == {".bench-read > *": "0", ".bench-read > .bench-give": "1"}
    assert "<b>{seen.label}</b>" in read("components/StatusBreakdown.tsx") and "<b>{seen.name}</b>" in read("components/EvidenceBench.tsx")

    def rem(prop: str, *selectors: str) -> list[float]:
        return [abs(float(r["set"][prop].removesuffix("rem"))) for r in rules if prop in r["set"] and set(selectors) & set(r["selectors"])]

    assert rem("bottom", ".trail .stop:has(+ .stop)::before")[0] <= min(rem("--dot", ".trail .stop[data-lead]"))
    assert rem("bottom", ".plan-course .stop:has(+ .stop)::before")[0] <= min(rem("--dot", ".plan-course .stop"))


@needs_node
def test_nothing_moves_by_itself():
    """돌아가는 움직임은 AI 가 정말 일할 때만 쓰는 부품이 맡는다. 새로 짠 화면의 스타일에는 끝없는 움직임을 두지 않는다."""
    for sheet in ("styles/instruments.css", "styles/motion-response.css"):
        text = re.sub(r"/\*[\s\S]*?\*/", "", read(sheet))
        assert "infinite" not in text and "@keyframes" not in text, sheet
