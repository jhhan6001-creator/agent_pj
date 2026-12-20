"""Playwright smoke test for the subscription view with synthetic data only.

Start the Vite dev server in dashboard with npm run dev -- --host 127.0.0.1 --port 5317 --strictPort.
Run python scripts/check_provider_cards.py with Playwright and Chromium installed.
"""
from shutil import which

BASE = "http://127.0.0.1:5317"
STATES = ("설치 안 됨", "PC 설치 승인 대기", "설치 중", "로그인 필요",
          "로그인 중", "응답 확인 중", "연결 완료", "확인 필요")
ENTRY = """
    import React from "/node_modules/.vite/deps/react.js";
    import ReactDom from "/node_modules/.vite/deps/react-dom_client.js";
    import "/src/index.css";
    import Page from "/src/pages/MyAiConnectionPage.tsx";
    document.getElementById('boot')?.remove();
    ReactDom.createRoot(document.getElementById('root')).render(React.createElement(Page,{toast:console.log}));
"""


def fixture(index):
    device = dict(id="a", version="0.12.0", hostname="work-pc", online=True, ax_consent=True)
    kind = {1: "install", 2: "install", 4: "login", 5: "check", 7: "install"}.get(index)
    if kind:
        state = {1: "pending", 7: "failed"}.get(index, "running")
        device["job"] = dict(provider="agy", kind=kind, state=state, id="some", check=index == 5)
    device["accounts"] = {"agy": dict(installed=index > 2, logged_in=index in (5, 6), account="tester@example.com",
                                       plan="", checked_at=1799000000,
                                       usage=[dict(group="Gemini", window="5h", remaining=0.72)])}
    checks = {"agy": dict(ok=True, device="a", checked_at=1799000000)} if index == 6 else {}
    return dict(devices=[device], version=device["version"], route="a", codex_allowed=True,
                claude_allowed=True, agy_allowed=True, install_allowed=dict(codex=True, claude=True, agy=True),
                checks=checks)


def check():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=which("chromium"), headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(BASE + "/api/**", lambda route: route.fulfill(
            json=status if route.request.url.endswith("/connect") else {"profiles": []}))
        page.route("**/src/main.tsx*", lambda route: route.fulfill(content_type="application/javascript", body=ENTRY))
        for width in [390, 1440]:
            page.set_viewport_size({"width": width, "height": 980})
            for index, word in enumerate(STATES):
                status = fixture(index)
                page.goto(BASE + "/", timeout=90000)
                card = page.locator('article[aria-label="Gemini 연결"]')
                card.get_by_text(word, exact=True).wait_for(timeout=15000)
                assert page.locator('article[aria-label$="연결"]').count() >= 3
                assert card.locator('img[src="/brand/gemini.svg"]').count() >= 1
                assert page.evaluate("document.documentElement.scrollWidth") <= width, (width, word)
                assert not errors, errors
                print(width, word, flush=True)
        browser.close()


if __name__ == "__main__":
    check()
