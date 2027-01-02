// Platform 4.30.0 · 화면 오류 (ADR 050): 한 화면을 그리다 오류가 나도 앱 전체가 흰 화면이 되지 않는다.
//  그 화면 자리에만 안내가 서고 메뉴 · 비서 · 알림은 그대로 쓴다. 다른 화면으로 옮기면 저절로 풀린다
//  메뉴를 그리는 바깥 틀에서 난 오류는 맨 바깥의 whole 이 받는다. 어떤 경우에도 빈 화면으로 끝나지 않는다
//  새 판이 배포된 뒤 열려 있던 탭은 지난 파일을 받지 못해 같은 오류가 난다 → 새로 고치면 풀리므로 그렇게 안내한다
import { Component, type ErrorInfo, type ReactNode } from "react";
import { Empty } from "./ui";

export const STALE = /dynamically imported module|importing a module script|loading chunk|preload CSS/i;

export default class PageBoundary extends Component<{ page: string; whole?: boolean; children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error("화면을 그리지 못했습니다:", this.props.page, error, info.componentStack); }
  componentDidUpdate(prev: { page: string }) { if (this.state.error && prev.page !== this.props.page) this.setState({ error: null }); }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = STALE.test(error.message), { whole } = this.props;
    return (
      <div className={`grid place-items-center px-4 ${whole ? "min-h-app" : "min-h-[60vh]"}`} role="alert">
        <Empty art="broken" title={stale ? "새 판으로 바뀌었습니다" : "이 화면을 그리지 못했습니다"}
          action={<div className="flex flex-wrap justify-center gap-2">
            {!stale && !whole && <button type="button" className="btn-ghost touch" onClick={() => this.setState({ error: null })}>다시 열기</button>}
            <button type="button" className={`${stale || whole ? "btn-primary" : "btn-ghost"} touch`} onClick={() => window.location.reload()}>새로 고침</button>
          </div>}>
          {stale ? "열어 둔 동안 새 판이 배포되었습니다. 새로 고치면 이어서 쓸 수 있습니다."
            : whole ? "저장한 내용은 그대로입니다. 새로 고쳐도 같으면 관리자에게 알려 주세요."
              : "저장한 내용은 그대로입니다. 다른 메뉴는 계속 쓸 수 있습니다. 다시 열어도 같으면 관리자에게 알려 주세요."}
        </Empty>
      </div>
    );
  }
}
