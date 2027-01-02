"""AX 평가 세트 실행 (RD-AX 5.0 보조 단위 23, ADR 087).

기본은 모델을 부르지 않는 모의 응답이다.

    python scripts/ax_eval.py --out workspace/_benchmarks/ax_eval_1
    python scripts/ax_eval.py --subject review_core --stages senior_review --out ...
    python scripts/ax_eval.py --apply-verdicts verdicts.json --key key.json --result result.json --out ...

출력 폴더에는 result.json(전체 기록), summary.md(30.2 평가표), sheet.json(단계를 가린 사람 판정지), key.json(판정지 번호 → 실행 번호)
이 생긴다. key.json 은 판정자에게 주지 않는다. 기존 폴더에는 덮어쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.ax_eval import (STAGES, OracleSubject, ReviewCoreSubject, StageStub, apply_verdicts, blind_sheet,  # noqa: E402
                          load_review_core, run_eval, summarize, to_markdown)


def _write(out: Path, result: dict, seed: int) -> None:
    out.mkdir(parents=True, exist_ok=False)
    sheet, key = blind_sheet(result, seed=seed)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.md").write_text(to_markdown(summarize(result)), encoding="utf-8")
    (out / "sheet.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AX 평가 세트(모델 호출 없음이 기본)")
    ap.add_argument("--subject", choices=["stage_stub", "oracle", "review_core"], default="stage_stub")
    ap.add_argument("--stages", default=",".join(k for k, _ in STAGES))
    ap.add_argument("--only", default="", help="장면 번호(쉼표), 예: S02,S10")
    ap.add_argument("--seed", type=int, default=17)
    ap.add_argument("--out", required=True)
    ap.add_argument("--result", help="판정을 붙일 기존 result.json")
    ap.add_argument("--apply-verdicts", dest="verdicts", help="판정지 번호 → {verdict, by} JSON")
    ap.add_argument("--key", help="판정지 번호 → 실행 번호 JSON(blind 판정일 때)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        print(f"이미 있는 경로입니다: {out}", file=sys.stderr)
        return 2
    if a.verdicts:
        if not a.result:
            print("--apply-verdicts 에는 --result 가 필요합니다.", file=sys.stderr)
            return 2
        result = json.loads(Path(a.result).read_text(encoding="utf-8"))
        key = json.loads(Path(a.key).read_text(encoding="utf-8")) if a.key else None
        apply_verdicts(result, json.loads(Path(a.verdicts).read_text(encoding="utf-8")), key)
        _write(out, result, a.seed)
        print(out / "summary.md")
        return 0
    if a.subject == "review_core":
        fn = load_review_core()
        if fn is None:
            print("B 읽기 전용 검토 핵심(작업 단위 10)을 찾지 못했습니다. RDAX_AX_EVAL_REVIEW=모듈:함수 로 지정하세요.", file=sys.stderr)
            return 3
        subject = ReviewCoreSubject(fn)
    else:
        subject = OracleSubject() if a.subject == "oracle" else StageStub()
    only = [s.strip() for s in a.only.split(",") if s.strip()] or None
    result = run_eval(subject, stages=[s.strip() for s in a.stages.split(",") if s.strip()], seed=a.seed, only=only)
    _write(out, result, a.seed)
    print(out / "summary.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
