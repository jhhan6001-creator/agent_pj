// Platform 4.31.0: 뷰티기기 및 의료기기 선행연구팀 전용 광학 실험대 에셋 묶음(rdax-beauty-med-v1)
//  · Blender 스튜디오 촬영 톤(밝은 #F5F8FA 붕규산 유리 · 브러시드 알루미늄 · 사파이어 광학 · 청록 굴절광)
//  · 로그인 무대 그림 2종 + 과제 스튜디오 프리셋 썸네일 6종 + 공학·리서치 스팟 그림 2종
import type { Project } from "../api/client";

export const BEAUTY_MED_BUNDLE = "rdax-beauty-med-v1";
export const BEAUTY_MED_BASE = `/assets/${BEAUTY_MED_BUNDLE}`;
/** 4.61.0 에 같은 이름으로 다시 그린 그림(presets · empty)의 주소 꼬리. 이미 받아 둔 옛 그림이 보이지 않게 한다. 다시 그리면 숫자를 올린다 */
export const STUDIO_REV = "?v=2";

export const BEAUTY_MED_AUTH_URL = `${BEAUTY_MED_BASE}/auth-caustic-wide.webp`;

export const AUTH_PHONE_URL = `${BEAUTY_MED_BASE}/auth-caustic-phone.webp`;

export interface BeautyMedPreset {
  id: "rf_handpiece" | "hifu_transducer" | "led_phototherapy" | "peltier_cooling" | "biosensor_probe" | "medical_pcb_module";
  title: string;
  domain: string;
  url: string;
  keywords: RegExp;
}

export const BEAUTY_MED_PRESETS: readonly BeautyMedPreset[] = [
  {
    id: "rf_handpiece",
    title: "RF 고주파 핸드피스",
    domain: "고주파 · 바이폴라 · 사파이어 팁",
    url: `${BEAUTY_MED_BASE}/presets/rf_handpiece.webp${STUDIO_REV}`,
    keywords: /고주파|\brf\b|바이폴라|모노폴라|플라즈마|핸드피스/i,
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
    keywords: /센서|진단|두피|수분|임피던스|미세전류|\bems\b|갈바닉|전도성|은사|칫솔|전극|패치/i,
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
export const AUTH_SHOWCASE_PRESETS = BEAUTY_MED_PRESETS.slice(0, 3);

export const BEAUTY_MED_SPOTS = {
  cadHousingFit: {
    url: `${BEAUTY_MED_BASE}/spots/cad_housing_fit.webp`,
    title: "인체공학 핸드피스 하우징 · 기판 평면 정합",
    caption: "기구 외곽과 보드 장착 홀의 중심 편차 · 최악 조건 간격을 한 무대에서 대조합니다",
  },
  clinicalPrismResearch: {
    url: `${BEAUTY_MED_BASE}/spots/clinical_prism_research.webp`,
    title: "광학 투과 · 임상 및 특허 문헌 근거 검증",
    caption: "논문 · 특허 · 시험 성적서의 수치와 출처를 등급별 눈금으로 교차 확인합니다",
  },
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
