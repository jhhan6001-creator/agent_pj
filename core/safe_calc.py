"""제한된 수식/스크립트 계산기 (명세서 v0.3 5.1).

exec/eval 을 쓰지 않고 AST 를 직접 해석한다.
- 허용: 숫자, 변수, 사칙/거듭제곱/나머지, 비교, and/or/not, 조건식, 리스트/튜플,
        대입문(한 줄씩), math.*, statistics.*, abs/min/max/sum/round/len/float/int
- 차단: import, 속성 접근(math/statistics 제외), 반복문, 함수 정의, open/os/sys 등 모든 다른 이름
- 거듭제곱 지수와 수의 크기를 제한하고, 3초가 넘으면 중단한다.
"""
from __future__ import annotations

import ast
import concurrent.futures
import math
import operator
import statistics
from typing import Any, Optional

TIMEOUT_S = 3.0
MAX_POW_EXP = 1000
MAX_ABS = 1e300
MAX_LEN = 10_000
MAX_SOURCE = 20_000

_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_}
_CMP = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
}
_FUNCS: dict[str, Any] = {
    "abs": abs, "min": min, "max": max, "sum": sum, "round": round, "len": len, "float": float, "int": int,
}
_MODULES = {"math": math, "statistics": statistics}


class CalcError(ValueError):
    pass


class _Evaluator:
    def __init__(self, variables: dict[str, float]):
        self.env: dict[str, Any] = dict(variables)

    def run(self, tree: ast.Module) -> Any:
        last: Any = None
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                value = self.eval(stmt.value)
                for target in stmt.targets:
                    if not isinstance(target, ast.Name):
                        raise CalcError("대입은 단순 변수명만 가능합니다.")
                    if target.id in _FUNCS or target.id in _MODULES:
                        raise CalcError(f"예약된 이름입니다: {target.id}")
                    self.env[target.id] = value
                last = value
            elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
                cur = self._name(stmt.target.id)
                self.env[stmt.target.id] = self._binop(type(stmt.op), cur, self.eval(stmt.value))
                last = self.env[stmt.target.id]
            elif isinstance(stmt, ast.Expr):
                last = self.eval(stmt.value)
            else:
                raise CalcError(f"허용되지 않는 문장: {type(stmt).__name__}")
        return self.env.get("result", last)

    def _name(self, name: str) -> Any:
        if name in self.env:
            return self.env[name]
        if name in ("pi", "e"):
            return getattr(math, name)
        if name in ("True", "False"):
            return name == "True"
        raise CalcError(f"정의되지 않은 변수: {name}")

    @staticmethod
    def _check(value: Any) -> Any:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if isinstance(value, float) and math.isfinite(value) and abs(value) > MAX_ABS:
                raise CalcError("결과 값이 너무 큽니다.")
            if isinstance(value, int) and value.bit_length() > 1000:
                raise CalcError("결과 값이 너무 큽니다.")
        if isinstance(value, (list, tuple)) and len(value) > MAX_LEN:
            raise CalcError("리스트가 너무 깁니다.")
        return value

    def _binop(self, op: type, left: Any, right: Any) -> Any:
        if op not in _BIN:
            raise CalcError(f"허용되지 않는 연산: {op.__name__}")
        if op is ast.Pow and isinstance(right, (int, float)) and abs(right) > MAX_POW_EXP:
            raise CalcError("거듭제곱 지수가 너무 큽니다.")
        if op is ast.Mult and isinstance(left, (list, tuple, str)) or op is ast.Mult and isinstance(right, (list, tuple, str)):
            raise CalcError("시퀀스 반복 곱은 허용되지 않습니다.")
        try:
            return self._check(_BIN[op](left, right))
        except ZeroDivisionError as exc:
            raise CalcError("0으로 나눌 수 없습니다.") from exc

    def eval(self, node: ast.AST) -> Any:  # noqa: C901
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float, bool)) or node.value is None:
                return node.value
            if isinstance(node.value, str) and len(node.value) <= 200:
                return node.value
            raise CalcError("허용되지 않는 상수")
        if isinstance(node, ast.Name):
            return self._name(node.id)
        if isinstance(node, ast.BinOp):
            return self._binop(type(node.op), self.eval(node.left), self.eval(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](self.eval(node.operand))
        if isinstance(node, ast.BoolOp):
            values = [self.eval(v) for v in node.values]
            return all(values) if isinstance(node.op, ast.And) else any(values)
        if isinstance(node, ast.Compare):
            left = self.eval(node.left)
            for op, comp in zip(node.ops, node.comparators):
                if type(op) not in _CMP:
                    raise CalcError("허용되지 않는 비교")
                right = self.eval(comp)
                if not _CMP[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return self.eval(node.body) if self.eval(node.test) else self.eval(node.orelse)
        if isinstance(node, (ast.List, ast.Tuple)):
            if len(node.elts) > MAX_LEN:
                raise CalcError("리스트가 너무 깁니다.")
            return [self.eval(e) for e in node.elts]
        if isinstance(node, ast.Subscript):
            target = self.eval(node.value)
            index = self.eval(node.slice)
            if not isinstance(target, list) or not isinstance(index, int):
                raise CalcError("리스트 정수 인덱스만 허용됩니다.")
            return target[index]
        if isinstance(node, ast.Call):
            if node.keywords:
                raise CalcError("키워드 인자는 허용되지 않습니다.")
            func = self._func(node.func)
            args = [self.eval(a) for a in node.args]
            try:
                return self._check(func(*args))
            except (TypeError, ValueError, statistics.StatisticsError) as exc:
                raise CalcError(f"함수 호출 오류: {exc}") from exc
        raise CalcError(f"허용되지 않는 구문: {type(node).__name__}")

    @staticmethod
    def _func(node: ast.AST) -> Any:
        if isinstance(node, ast.Name) and node.id in _FUNCS:
            return _FUNCS[node.id]
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in _MODULES and not node.attr.startswith("_")):
            fn = getattr(_MODULES[node.value.id], node.attr, None)
            if callable(fn):
                return fn
        raise CalcError("허용되지 않는 함수 (math.*, statistics.*, abs/min/max/sum/round/len/float/int 만 가능)")


def _evaluate(source: str, variables: dict[str, float]) -> tuple[Any, dict[str, Any]]:
    tree = ast.parse(source, mode="exec")
    ev = _Evaluator(variables)
    result = ev.run(tree)
    return result, ev.env


_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="safe_calc")


def safe_calculate(expression_or_script: str, variables: Optional[dict[str, float]] = None,
                   timeout: float = TIMEOUT_S) -> dict[str, Any]:
    """계산 결과 dict: {ok, result, variables, error}."""
    source = (expression_or_script or "").strip()
    variables = {str(k): float(v) for k, v in (variables or {}).items()}
    if not source:
        return {"ok": False, "result": None, "variables": variables, "error": "빈 수식"}
    if len(source) > MAX_SOURCE:
        return {"ok": False, "result": None, "variables": variables, "error": "수식이 너무 깁니다."}
    future = _POOL.submit(_evaluate, source, variables)
    try:
        result, env = future.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        return {"ok": False, "result": None, "variables": variables, "error": f"{timeout:.0f}초 시간 초과"}
    except SyntaxError as exc:
        return {"ok": False, "result": None, "variables": variables, "error": f"문법 오류: {exc.msg}"}
    except (CalcError, RecursionError, OverflowError, IndexError, TypeError) as exc:
        return {"ok": False, "result": None, "variables": variables, "error": str(exc)}
    numbers = {k: v for k, v in env.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    if isinstance(result, float) and result.is_integer() and abs(result) < 1e15:
        result = int(result)
    return {"ok": True, "result": result, "variables": numbers, "error": ""}
