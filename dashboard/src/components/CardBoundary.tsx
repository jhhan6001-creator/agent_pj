// Platform 4.83.0 · 칸 오류 (ADR 083): 칸 하나를 그리다 난 오류를 그 칸에서 멈춘다. 같은 화면의 다른 칸은 그대로 쓴다.
//  화면 전체의 오류는 PageBoundary 가 받는다. 이 안내는 칸이 빠진 자리에 서는 한 줄이다
//  k 가 바뀌면(다른 과제 · 다른 탭) 저절로 풀린다. quiet 는 안내를 세울 자리가 없는 곳(떠 있는 비서)에 쓴다
import { Component, type ErrorInfo, type ReactNode } from "react";
import { LoadFail } from "./LoadState";
import { STALE } from "./PageBoundary";

interface Props { /** 칸 이름: 「주간보고 초안」 */ name: string; k?: string; quiet?: boolean; children: ReactNode }

export default class CardBoundary extends Component<Props, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error("칸을 그리지 못했습니다:", this.props.name, error, info.componentStack); }
  componentDidUpdate(prev: Props) { if (this.state.error && prev.k !== this.props.k) this.setState({ error: null }); }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    if (this.props.quiet) return null;
    const stale = STALE.test(error.message);
    return (
      <section className="panel overflow-hidden" aria-label={this.props.name} data-card-error>
        <LoadFail word={`${this.props.name}: ${stale ? "새 판으로 바뀌었습니다" : "그리지 못했습니다"}`}
          retry={() => (stale ? window.location.reload() : this.setState({ error: null }))}>
          {stale ? "다시 불러오면 이어서 쓸 수 있습니다." : "다른 칸은 그대로 쓸 수 있습니다. 다시 불러와도 같으면 관리자에게 알려 주세요."}
        </LoadFail>
      </section>
    );
  }
}
