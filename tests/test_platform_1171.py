"""Platform 1.17.1 / Connect 0.10.4: GPT 모델 목록을 내 PC 의 Codex(app-server model/list)에서 받아 온다.
목록을 못 받으면(0.10.3 이하 Connect, 로그아웃) 서버 고정 목록을 그대로 쓴다."""
from pathlib import Path

from core.ai_prefs import MODEL_OPTIONS, clean_catalog

from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM_H
from .test_platform_1100 import _device, _report

SOURCE = Path(__file__).resolve().parents[1] / "connect" / "windows" / "Connect.cs"

# 실제 Codex 0.177.4 `app-server` model/list 응답을 Connect 가 줄인 모양(일부)
CATALOG = [
    {"id": "gpt-6.3-astra", "label": "GPT-6.3-Astra", "efforts": ["low", "medium", "high", "xhigh", "max"],
     "default_effort": "low", "is_default": True},
    {"id": "gpt-5.6-luna", "label": "GPT-5.6-Luna", "efforts": ["low", "medium", "high", "xhigh", "max"],
     "default_effort": "medium"},
    {"id": "gpt-5.5", "label": "GPT-5.5", "efforts": ["low", "medium", "high", "xhigh"], "default_effort": "medium"},
]


def _opts(c):
    return c.get(ME, headers=KIM_H).json()["model_options"]


def test_builtin_list_until_pc_reports_models(accounts):
    c, _ = accounts
    token, _ = _device(c)
    assert _opts(c)["source"]["codex"] == "builtin"
    assert _opts(c)["models"]["codex"] == MODEL_OPTIONS["codex"]
    # 0.10.3 이하 Connect: models 없이 보고 → 고정 목록 유지
    _report(c, token, "codex", True, account="kim@example.com", plan="plus")
    assert _opts(c)["source"]["codex"] == "builtin"
    assert c.put(ME + "/models", headers=KIM_H, json={"provider": "codex", "model": "gpt-6.3-astra", "effort": ""}).status_code == 422


def test_pc_catalog_replaces_list_and_limits_efforts_per_model(accounts):
    c, _ = accounts
    token, _ = _device(c)
    _report(c, token, "codex", True, account="kim@example.com", plan="plus", models=CATALOG)
    opts = _opts(c)
    assert opts["source"] == {"codex": "pc", "claude": "builtin", "agy": "builtin"}
    ids = [o["id"] for o in opts["models"]["codex"]]
    assert ids == ["", "gpt-6.3-astra", "gpt-5.6-luna", "gpt-5.5"]
    assert "기본" in opts["models"]["codex"][1]["label"]  # 계정 기본 모델 표시
    assert [o["id"] for o in opts["efforts"]["codex"]] == ["", "low", "medium", "high", "xhigh", "max"]
    put = lambda m, e: c.put(ME + "/models", headers=KIM_H, json={"provider": "codex", "model": m, "effort": e})
    assert put("gpt-5.6-luna", "max").is_success
    assert c.get(ME, headers=KIM_H).json()["models"]["codex"] == {"model": "gpt-5.6-luna", "effort": "max"}
    assert put("gpt-5.5", "max").status_code == 422          # GPT-5.5 는 max 를 알리지 않았다
    assert put("gpt-9", "").status_code == 422                # 목록에 없는 모델
    assert put("", "xhigh").is_success                        # 계정 기본 모델 + 목록의 노력 정도
    # Claude 는 그대로 고정 목록
    assert _opts(c)["models"]["claude"] == MODEL_OPTIONS["claude"]


def test_logout_or_missing_catalog_falls_back_and_resets_choice(accounts):
    c, _ = accounts
    token, _ = _device(c)
    _report(c, token, "codex", True, models=CATALOG)
    assert c.put(ME + "/models", headers=KIM_H, json={"provider": "codex", "model": "gpt-6.3-astra", "effort": "low"}).is_success
    _report(c, token, "codex", False, models=CATALOG)  # 로그아웃 보고의 목록은 저장하지 않는다
    assert _opts(c)["source"]["codex"] == "builtin"
    assert c.get(ME, headers=KIM_H).json()["models"]["codex"] == {"model": "", "effort": ""}


def test_catalog_is_sanitized():
    out = clean_catalog([
        {"id": "gpt-5.5", "label": "<b>GPT</b>\n", "efforts": ["low", "ultra", "persistent", "x;rm"]},
        {"id": "GPT 5", "label": "bad id"}, {"id": "a" * 60}, {"id": "gpt-5.5"}, "junk",
    ] + [{"id": f"m-{i}"} for i in range(40)])
    assert out[0] == {"id": "gpt-5.5", "label": "bGPT/b", "efforts": ["low"], "default_effort": "", "is_default": False}
    assert len(out) == 30 and len({o["id"] for o in out}) == 30


def test_connect_reads_model_list_from_official_app_server():
    src = SOURCE.read_text(encoding="utf-8")
    assert '"model/list"' in src and "ReadAccount(exe, out models, out usage)" in src
    assert 'Call("account/rateLimits/read"' in src
    assert "m.hidden" in src  # 숨김 모델은 보내지 않는다
    # 모델 이름 검사가 gpt-5.4-mini 같은 이름을 막지 않고, 노력 정도를 high 로 깎지 않는다
    assert '@"^[a-z0-9][a-z0-9.\\-]{0,40}$"' in src
    assert '(effort == "xhigh" || effort == "max" ? "high" : effort)' not in src
