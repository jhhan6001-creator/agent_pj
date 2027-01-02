"""Platform 4.31.0: 뷰티·의료기기 선행연구 스튜디오 에셋(rdax-beauty-med-v1) · 제목줄 분광 레일 · 주목 인디케이션 검증."""
from __future__ import annotations

import json
from PIL import Image

from .screen_code import DASH, needs_node, read, run_screen

BUNDLE_DIR = DASH / "public" / "assets" / "rdax-beauty-med-v1"


def test_beauty_med_webp_bundle_and_manifest():
    manifest_path = BUNDLE_DIR / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["bundle"] == "rdax-beauty-med-v1"
    assert manifest["total_assets"] == 34 and len(manifest["assets"]) == 34
    kinds = [item["kind"] for item in manifest["assets"]]
    assert (kinds.count("preset"), kinds.count("spot"), kinds.count("empty"), kinds.count("guide"), kinds.count("login_hero")) == (10, 6, 14, 2, 2)
    assert len({item["path"] for item in manifest["assets"]}) == len(kinds)

    for item in manifest["assets"]:
        rel = item["path"].removeprefix("/assets/rdax-beauty-med-v1/")
        fp = BUNDLE_DIR / rel
        assert fp.is_file(), rel
        assert fp.stat().st_size == item["bytes"], rel
        with Image.open(fp) as im:
            assert im.format == "WEBP"
            if item["kind"] in ("preset", "empty", "spot", "guide"):
                assert im.mode == "RGBA"
                if item["kind"] == "preset":
                    assert im.size == (512, 512) and item["bytes"] <= 40000
                elif item["kind"] == "empty":
                    assert im.size == (640, 480) and item["bytes"] <= 35000
                elif item["kind"] == "spot":
                    assert im.size == (720, 405) and item["bytes"] <= 40000
                elif item["kind"] == "guide":
                    assert im.size in ((640, 480), (640, 360)) and item["bytes"] <= 38000
            elif item["kind"] == "login_hero":
                assert im.size == ((900, 1200) if "phone" in rel else (1600, 1200))
                assert item["bytes"] <= 120000
            assert im.size == (item["width"], item["height"]), rel


def test_studio_environment():
    folder = BUNDLE_DIR.parent / "env"
    item, = json.loads((folder / "manifest.json").read_text(encoding="utf8"))["assets"]
    hdr = folder / "studio_bench_2k.hdr"
    assert item["path"] == "/assets/env/" + hdr.name
    assert hdr.stat().st_size == item["bytes"] <= 1500000
    assert (item["width"], item["height"]) == (2048, 1024)
    assert b"-Y 1024 +X 2048" in hdr.read_bytes()[:512]


@needs_node
def test_domain_preset_matching_for_beauty_and_medical_projects():
    samples = [
        {"project_name": "바이폴라 RF 고주파 리프팅 핸드피스", "latest_intent": ""},
        {"project_name": "초음파 HIFU 카트리지 집속 렌즈", "latest_intent": ""},
        {"project_name": "다파장 LED · VCSEL 광테라피 마스크", "latest_intent": ""},
        {"project_name": "사파이어 펠티어 크라이오 쿨링 모듈", "latest_intent": ""},
        {"project_name": "은사를 활용한 전도성 칫솔 제작", "latest_intent": "미세전류 센서"},
        {"project_name": "피부 수분 임피던스 진단 프로브", "latest_intent": ""},
        {"project_name": "마이크로니들 RF 스킨부스터 인젝터", "latest_intent": ""},
        {"project_name": "플라즈마 쿼츠 살균 팁", "latest_intent": ""},
        {"project_name": "웨어러블 넥케어 아크 기기", "latest_intent": ""},
        {"project_name": "GaN 발진 정전류 드라이버 PCB 설계", "latest_intent": ""},
        {"project_name": "일반 일정 정리", "latest_intent": ""},
        {"project_name": "VCSEL 피부 리프팅 모듈", "latest_intent": "RF 장비 벤치마크"},
    ]
    got = run_screen(
        {"lib/beautyMedAssets.ts": "BEAUTY_MED_PRESETS, AUTH_SHOWCASE_PRESETS, matchBeautyMedPreset", "lib/tactileAssets.ts": "AUTH_ARTWORK_URL"},
        f"({{ auth: AUTH_ARTWORK_URL, count: BEAUTY_MED_PRESETS.length, showcase: AUTH_SHOWCASE_PRESETS.length,"
        f" matched: {json.dumps(samples, ensure_ascii=False)}.map((p) => matchBeautyMedPreset(p)?.id ?? null) }})",
    )
    assert got["auth"] == "/assets/rdax-beauty-med-v1/auth-caustic-wide.webp"
    assert got["count"] == 10 and got["showcase"] == 3
    assert got["matched"] == [
        "rf_handpiece",
        "hifu_transducer",
        "led_phototherapy",
        "peltier_cooling",
        "oral_sonic_brush",
        "biosensor_probe",
        "microneedle_injector",
        "plasma_ozone_tip",
        "wearable_neck_mask",
        "medical_pcb_module",
        None,
        "led_phototherapy",
    ]


def test_login_title_rails_hotspots_and_studio_spots_wired():
    gate = read("components/AccountGate.tsx")
    assert "auth-caustic-beam" in gate and "gate-showcase glass-thin" in gate and "light-beam-rule" in gate

    for rel in ("components/ui.tsx", "pages/ProjectWorkspace.tsx", "components/DeskNow.tsx", "components/MorningDesk.tsx"):
        assert "light-beam-rule" in read(rel), rel

    home = read("pages/StatusHome.tsx")
    assert "light-beam-rule" not in home and "hideRule" in home

    for rel in ("components/AttentionList.tsx", "pages/StatusHome.tsx"):
        assert "hotspot-row" in read(rel), rel

    thumb_dlg = read("components/ThumbDialog.tsx")
    assert "BEAUTY_MED_PRESETS" in thumb_dlg and "선행연구 기기 스튜디오 그림" in thumb_dlg
    assert "matchBeautyMedPreset" in read("components/ProjectThumb.tsx")
    assert 'spot="cadHousingFit"' in read("components/DesignBox.tsx")
    assert 'spot="clinicalPrismResearch"' in read("pages/ResearchDbPage.tsx")
    assert 'spot="fwGdlinkProbe"' in read("components/fw/FwFlash.tsx")
    assert 'spot="labScopeFixture"' in read("components/LabPanel.tsx")
    assert 'spot="partReelLedger"' in read("components/PartsAdvisor.tsx")
    assert 'spot="bomErpProcurement"' in read("components/PurchasePanel.tsx")

    motion = read("styles/optical-motion.css")
    for needle in (".auth-caustic-beam", ".light-beam-rule", ".hotspot-row", "@keyframes light-beam-beacon", "prefers-reduced-motion: reduce"):
        assert needle in motion, needle
    # 4.45.1: 제목 밑줄이 가로 flex 행 안에서 제목 옆 허공에 뜨거나, 할 일의 길(.trail-row)에 분홍 상자가 생기는 회귀를 막는다
    assert "basis-full" not in read("components/DeskNow.tsx").split('className="trail"')[0]
    assert ".trail .stop[data-lead] > .trail-row" not in motion.split("@media (forced-colors")[0]
