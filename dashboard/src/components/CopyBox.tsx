// Platform 4.29.0 · 복사할 글 한 칸: 명령 · 코드 · 설정 조각. 한 줄이면 글과 단추가 나란하고, 여러 줄이면 단추가 머리에 선다
import { IconCopy } from "./icons/AxIcons";
import ActionButton from "./ActionButton";
import { copyText } from "../lib/clipboard";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function CopyBox({ text, label, toast, where, big = false, primary = false, onCopied }: {
  text: string; /** 조사까지: 「연결 코드를」 */ label: string; toast: Toast;
  /** 붙여 넣을 곳 */ where?: string; big?: boolean; /** 이 화면에서 지금 눌러야 할 단추 */ primary?: boolean; onCopied?: () => void;
}) {
  const lines = text.includes("\n") || !!where;
  const button = (
    <ActionButton className={`${primary ? "btn-primary" : "btn-ghost"} touch shrink-0`} done="복사됨" icon={<IconCopy className="h-4 w-4" />}
      onAction={async () => {
        const ok = await copyText(text);
        if (ok) onCopied?.(); else toast(`${label} 복사하지 못했습니다. 직접 선택해 복사하세요.`, "err");
        return ok;
      }}>복사</ActionButton>
  );
  return (
    <div className="copybox" data-lines={lines || undefined}>
      {lines ? <><div className="copybox-h"><span>{where}</span>{button}</div><pre className="mono">{text}</pre></>
        : <><code className="mono" data-big={big || undefined}>{text}</code>{button}</>}
    </div>
  );
}
