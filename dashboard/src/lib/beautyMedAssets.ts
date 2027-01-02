// Platform 4.31.0 → 4.77.0: 뷰티기기 및 의료기기 선행연구팀 전용 광학 실험대 에셋 묶음(rdax-beauty-med-v1)
//  · Blender 스튜디오 촬영 톤(밝은 #F5F8FA 붕규산 유리 · 브러시드 알루미늄 · 사파이어 광학 · 청록 굴절광)
//  · 로그인 무대 그림 2종 + 과제 스튜디오 프리셋 썸네일 10종 + 공학·구매 스팟 그림 6종 + 연결·안전 안내 그림 2종
import type { Project } from "../api/client";

export const BEAUTY_MED_BUNDLE = "rdax-beauty-med-v1";
export const BEAUTY_MED_BASE = `/assets/${BEAUTY_MED_BUNDLE}`;
/** 4.61.0 → 4.77.0 에 같은 이름으로 다시 그린 그림(presets · empty · spots)의 주소 꼬리. 이미 받아 둔 옛 그림이 보이지 않게 한다 */
export const STUDIO_REV = "?v=3";

export const BEAUTY_MED_AUTH_URL = `${BEAUTY_MED_BASE}/auth-caustic-wide.webp`;

export const AUTH_PHONE_URL = `${BEAUTY_MED_BASE}/auth-caustic-phone.webp`;

export type BeautyMedPresetId =
  | "rf_handpiece"
  | "hifu_transducer"
  | "led_phototherapy"
  | "peltier_cooling"
  | "oral_sonic_brush"
  | "microneedle_injector"
  | "plasma_ozone_tip"
  | "wearable_neck_mask"
  | "biosensor_probe"
  | "medical_pcb_module";

export interface BeautyMedPreset {
  id: BeautyMedPresetId;
  title: string;
  domain: string;
  url: string;
  keywords: RegExp;
}

export const BEAUTY_MED_PRESETS: readonly BeautyMedPreset[] = [
  {
    id: "oral_sonic_brush",
    title: "전도성 구강 · 음파 브러시",
    domain: "은사 전극 · 음파 진동 · 구강 케어",
    url: `${BEAUTY_MED_BASE}/presets/oral_sonic_brush.webp${STUDIO_REV}`,
    keywords: /칫솔|구강|치아|잇몸|브러시|은사|(?<!초)음파|전동칫솔/i,
  },
  {
    id: "microneedle_injector",
    title: "마이크로니들 · 인젝터",
    domain: "니들 RF · 스킨부스터 · 약물 전달",
    url: `${BEAUTY_MED_BASE}/presets/microneedle_injector.webp${STUDIO_REV}`,
    keywords: /마이크로니들|니들|인젝터|주입|스킨부스터|약물전달|\bmts\b/i,
  },
  {
    id: "plasma_ozone_tip",
    title: "플라즈마 · 갈바닉 팁",
    domain: "쿼츠 유전체 · 플라즈마 · 이온 도입",
    url: `${BEAUTY_MED_BASE}/presets/plasma_ozone_tip.webp${STUDIO_REV}`,
    keywords: /플라즈마|오존|이온토|쿼츠|유전체|방전|살균/i,
  },
  {
    id: "wearable_neck_mask",
    title: "웨어러블 넥 · 두피 기기",
    domain: "곡면 아크 · 두피 헬멧 · 넥케어",
    url: `${BEAUTY_MED_BASE}/presets/wearable_neck_mask.webp${STUDIO_REV}`,
    keywords: /웨어러블|넥케어|목케어|두피\s*헬멧|헤어밴드|넥마스크|밴드형/i,
  },
  {
    id: "rf_handpiece",
    title: "RF 고주파 핸드피스",
    domain: "고주파 · 바이폴라 · 사파이어 팁",
    url: `${BEAUTY_MED_BASE}/presets/rf_handpiece.webp${STUDIO_REV}`,
    keywords: /고주파|\brf\b|바이폴라|모노폴라|핸드피스/i,
  },
  {
    id: "hifu_transducer",
    title: "HIFU 초음파 카트리지",
    domain: "집속초음파 · 압전 트랜스듀서",
    url: `${BEAUTY_MED_BASE}/presets/hifu_transducer.webp${STUDIO_REV}`,
    keywords: /초음파|hifu|집속|카트리지|트랜스듀서|압전|음향/i,
  },
  {
    id: "led_phototherapy",
    title: "LED · VCSEL 광테라피",
    domain: "다파장 광학 · 마이크로렌즈",
    url: `${BEAUTY_MED_BASE}/presets/led_phototherapy.webp${STUDIO_REV}`,
    keywords: /\bled\b|vcsel|레이저|광테라피|광학|파장|적외선|\bir\b|\buv\b|광원|마스크/i,
  },
  {
    id: "peltier_cooling",
    title: "펠티어 열제어 프로브",
    domain: "크라이오 쿨링 · 사파이어 열전달",
    url: `${BEAUTY_MED_BASE}/presets/peltier_cooling.webp${STUDIO_REV}`,
    keywords: /펠티어|쿨링|냉각|온열|열전달|열제어|크라이오|히터|방열|온도/i,
  },
  {
    id: "biosensor_probe",
    title: "생체계측 · 미세전류",
    domain: "임피던스 · 갈바닉 · 전도성 센서",
    url: `${BEAUTY_MED_BASE}/presets/biosensor_probe.webp${STUDIO_REV}`,
    keywords: /센서|진단|두피|수분|임피던스|미세전류|\bems\b|갈바닉|전도성|전극|패치/i,
  },
  {
    id: "medical_pcb_module",
    title: "고밀도 구동 · RF 보드",
    domain: "전력 구동 · MCU · 차폐 모듈",
    url: `${BEAUTY_MED_BASE}/presets/medical_pcb_module.webp${STUDIO_REV}`,
    keywords: /회로|\bpcb\b|보드|발진|드라이버|정전류|\bgan\b|전원|배터리|충전|펌웨어|\bmcu\b|모듈/i,
  },
] as const;

/** 로그인 화면 우측 하단 도메인 쇼케이스 3종 */
const SHOWCASE_IDS: readonly BeautyMedPresetId[] = ["rf_handpiece", "hifu_transducer", "led_phototherapy"];
export const AUTH_SHOWCASE_PRESETS = SHOWCASE_IDS
  .map((id) => BEAUTY_MED_PRESETS.find((p) => p.id === id))
  .filter((p): p is BeautyMedPreset => !!p);

export const BEAUTY_MED_SPOTS = {
  cadHousingFit: {
    url: `${BEAUTY_MED_BASE}/spots/cad_housing_fit.webp${STUDIO_REV}`,
    title: "인체공학 핸드피스 하우징 · 기판 평면 정합",
    caption: "기구 외곽과 보드 장착 홀의 중심 편차 · 최악 조건 간격을 한 무대에서 대조합니다",
  },
  clinicalPrismResearch: {
    url: `${BEAUTY_MED_BASE}/spots/clinical_prism_research.webp${STUDIO_REV}`,
    title: "광학 투과 · 임상 및 특허 문헌 근거 검증",
    caption: "논문 · 특허 · 시험 성적서의 수치와 출처를 등급별 눈금으로 교차 확인합니다",
  },
  fwGdlinkProbe: {
    url: `${BEAUTY_MED_BASE}/spots/fw_gdlink_probe.webp${STUDIO_REV}`,
    title: "GD32 보드 · GD-Link 안전 기록 및 판본 대조",
    caption: "기판에 인쇄된 판본과 승인 HEX를 맞추고, 연결된 PC에서 기록 검증까지 차례로 확인합니다",
  },
  labScopeFixture: {
    url: `${BEAUTY_MED_BASE}/spots/lab_scope_fixture.webp${STUDIO_REV}`,
    title: "계측 파형 · 허용 범위 자동 판정 실험대",
    caption: "승인한 측정 채널과 허용 범위에 계측 파일을 대조하여 시료별 통과 · 실패를 가립니다",
  },
  partReelLedger: {
    url: `${BEAUTY_MED_BASE}/spots/part_reel_ledger.webp${STUDIO_REV}`,
    title: "팀 부품 대장 · 승인 품번 정격 비교",
    caption: "사내 승인 부품표 판본을 기준으로 요구 정격을 계산하고 권장 품번과 대안을 고릅니다",
  },
  bomErpProcurement: {
    url: `${BEAUTY_MED_BASE}/spots/bom_erp_procurement.webp${STUDIO_REV}`,
    title: "승인 BOM 부족량 · 이카운트 구매 품의 검수",
    caption: "제작 대수 기준 소요량에서 창고 재고와 입고 예정을 빼고 부족한 자재만 품의 초안으로 묶습니다",
  },
} as const;

export type BeautyMedSpotKey = keyof typeof BEAUTY_MED_SPOTS;

export const BEAUTY_MED_GUIDES = {
  pcConnect: `${BEAUTY_MED_BASE}/guides/guide_pc_connect.webp${STUDIO_REV}`,
  gdlinkSafety: `${BEAUTY_MED_BASE}/guides/guide_gdlink_safety.webp${STUDIO_REV}`,
} as const;

/** 직접 올린 썸네일이 아직 없는 과제에 제목 · 의도 키워드로 선행연구 스튜디오 그림을 자동 매칭한다 */
export function matchBeautyMedPreset(project?: Pick<Project, "project_name" | "latest_intent" | "track_name"> | null): BeautyMedPreset | null {
  if (!project) return null;
  const title = project.project_name || "";
  const intent = project.latest_intent || "";
  return BEAUTY_MED_PRESETS.find((preset) => preset.keywords.test(title))
    ?? BEAUTY_MED_PRESETS.find((preset) => preset.keywords.test(intent))
    ?? null;
}
