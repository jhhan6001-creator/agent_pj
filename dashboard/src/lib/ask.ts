// Platform 4.30.0 · 되돌리기 어려운 일을 하기 전에 한 번 묻는다 (ADR 050). 브라우저 기본 확인 창 대신 쓴다(화면은 components/AskHost.tsx).
//  · 물음은 한 줄, 누르면 무슨 일이 생기는지는 그 아래. 단추는 「확인」이 아니라 하는 일 그대로의 동사다
//  · 그 자리에서 끝나는 작은 일(줄 하나 빼기 · 열쇠 회수)은 묻는 창 대신 같은 단추를 한 번 더 누른다(hooks/useArmed.ts)
export interface AskField { label: string; value?: string; placeholder?: string; unit?: string; number?: boolean; /** 골라서 복사할 글 */ readOnly?: boolean; /** 고칠 점이 있으면 그 문장 */ problem?: (v: string) => string }
export interface Ask {
  title: string;
  /** 누르면 생기는 일 */ body?: string;
  /** 눈으로 확인할 값(받는 사람 · 제목 · 첨부) */ facts?: [name: string, value: string, tone?: "warn"][];
  /** 하는 일 그대로의 동사 */ ok: string;
  /** 하지 않는 쪽. 다른 일을 뜻하면 그 일을 적는다 */ no?: string;
  /** 지우거나 끊는 일: 처음 초점이 하지 않는 쪽에 놓인다 */ danger?: boolean;
  field?: AskField;
}
/** ok = 하기 · no = 하지 않는 쪽을 누름 · close = 답하지 않고 닫음 */
export type Answer = "ok" | "no" | "close";
export interface AskItem extends Ask { id: number; answer: (a: Answer, value: string) => void }

let queue: AskItem[] = [];
let seq = 0;
const heard = new Set<() => void>();
const set = (next: AskItem[]) => { queue = next; heard.forEach((f) => f()); };

export const onAsk = (f: () => void) => { heard.add(f); return () => { heard.delete(f); }; };
export const currentAsk = (): AskItem | null => queue[0] ?? null;
/** 닫히는 움직임이 끝난 뒤 다음 물음으로 */
export const dropAsk = (id: number) => set(queue.filter((q) => q.id !== id));

function put<T>(a: Ask, map: (r: Answer, value: string) => T): Promise<T> {
  return new Promise((resolve) => set([...queue, { ...a, id: ++seq, answer: (r, value) => resolve(map(r, value)) }]));
}

/** 하겠다고 답했을 때만 true */
export const ask = (a: Ask): Promise<boolean> => put(a, (r) => r === "ok");
/** 두 쪽이 서로 다른 일일 때: 닫으면 null */
export const askEither = (a: Ask & { no: string }): Promise<"ok" | "no" | null> => put(a, (r) => (r === "close" ? null : r));
/** 값 하나를 적어야 하는 물음: 하지 않으면 null */
export const askValue = (a: Ask & { field: AskField }): Promise<string | null> => put(a, (r, value) => (r === "ok" ? value : null));
