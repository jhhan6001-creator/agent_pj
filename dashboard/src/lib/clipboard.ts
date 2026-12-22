/** 글자 복사. 권한이 막히거나 http 주소라 클립보드를 못 쓰면 선택 복사로 한 번 더 해 본다. 성공 여부를 돌려준다 */
export async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* 아래 방법으로 */ }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.className = "sr-only";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  return ok;
}
