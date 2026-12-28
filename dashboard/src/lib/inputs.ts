// Platform 4.30.0 · 과제 입력자료의 분류 (순수 함수). 분류 값의 원본은 core/collab_requests.py INPUT_CATEGORIES 다
export const INPUT_CATS: [id: string, label: string][] = [
  ["circuit", "회로도 · BOM"], ["mechanical", "기구물 · 사진"], ["drawing", "설계도 · CAD · 스펙"], ["paper", "논문 · 특허 · 근거"], ["test_data", "시험 · 측정 데이터"], ["other", "기타 참고 자료"],
];
/** 고르지 않으면 파일마다 종류로 나눈다 */
export const AUTO_CAT = "auto";

/** 3.5.0: 파일 이름과 확장자로 분류를 짐작한다 */
export function guessInputCategory(name: string): string {
  const n = name.toLowerCase();
  if (/\.(sch|brd|kicad_sch|kicad_pcb|dsn|pcbdoc|schdoc)$/.test(n) || /(회로|schematic|bom|pcb)/.test(n)) return "circuit";
  if (/\.(step|stp|stl|igs|iges|dwg|dxf|sldprt|sldasm|x_t)$/.test(n) || /(도면|drawing|cad|스펙|spec)/.test(n)) return "drawing";
  if (/\.(jpg|jpeg|png|heic|webp|gif)$/.test(n) || /(기구|사진|photo)/.test(n)) return "mechanical";
  if (/\.(csv|xlsx|xls)$/.test(n) || /(시험|측정|test|data)/.test(n)) return "test_data";
  if (/\.(pdf)$/.test(n) || /(논문|특허|paper|patent)/.test(n)) return "paper";
  return "other";
}
export const inputCategory = (picked: string, fileName: string) => (picked === AUTO_CAT ? guessInputCategory(fileName) : picked);
