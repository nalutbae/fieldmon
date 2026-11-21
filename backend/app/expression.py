"""미니 수식 파서/평가기 — 파생(expression) 태그용.

지원 문법
---------
- 숫자: 123, 3.14, 1e3, -5 (단항 마이너스)
- 태그 참조: ``{태그 이름}``  — 이름에 공백/한글/특수문자 가능, ``}`` 만 불가
- 연산자: + - * / % , 비교(> >= < <= == !=)
- 괄호
- 함수: min, max, avg, abs, sqrt, floor, ceil, round, pow, clamp, if
  - avg/min/max 는 1개 이상의 인자
  - if(cond, a, b) — cond 가 0이 아니면 a, 아니면 b
  - clamp(x, lo, hi)

안전성
------
- eval/exec 미사용. 허용된 토큰만 파싱하는 재귀하강 파서.
- 식 길이 512자, 중첩 깊이 32, 태그 체인(파생→파생) 깊이 16 제한.
- 0으로 나누기 등 수치 오류는 예외가 아니라 NaN/inf → 호출 측에서 quality='bad' 처리.
"""

from __future__ import annotations

import math
import re
from typing import Callable, Iterable

MAX_LEN = 512
MAX_DEPTH = 32


class ExprError(Exception):
    """수식 파싱/평가 오류 (사용자에게 메시지 그대로 노출)."""


# ───────────────────────── 토크나이저 ─────────────────────────

_TOKEN_RE = re.compile(
    r"""
      (?P<ws>\s+)
    | (?P<tag>\{[^{}]*\})            # {태그 이름}
    | (?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+)
    | (?P<op>>=|<=|==|!=|[-+*/%(),><])
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    """,
    re.VERBOSE,
)


def _tokenize(src: str) -> list[tuple[str, str]]:
    if len(src) > MAX_LEN:
        raise ExprError(f"수식이 너무 깁니다 (최대 {MAX_LEN}자)")
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(src):
        m = _TOKEN_RE.match(src, pos)
        if not m:
            raise ExprError(f"{pos}번째 문자를 해석할 수 없습니다: {src[pos]!r}")
        pos = m.end()
        kind = m.lastgroup
        text = m.group()
        if kind == "ws":
            continue
        tokens.append((kind, text))
    tokens.append(("eof", ""))
    return tokens


# ───────────────────────── AST 노드 ─────────────────────────
# ('num', float) | ('tag', name) | ('bin', op, l, r) | ('neg', e)
# | ('call', fname, [args])


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]):
        self.toks = tokens
        self.i = 0
        self.depth = 0

    def peek(self):
        return self.toks[self.i]

    def next(self):
        tok = self.toks[self.i]
        self.i += 1
        return tok

    def expect(self, kind: str, text: str | None = None):
        k, t = self.next()
        if k != kind or (text is not None and t != text):
            raise ExprError(f"'{text or kind}' 가 필요합니다 (현재: {t!r})")
        return t

    def parse(self):
        node = self.parse_cmp()
        if self.peek()[0] != "eof":
            raise ExprError(f"수식 끝에 알 수 없는 토큰: {self.peek()[1]!r}")
        return node

    def parse_cmp(self):
        node = self.parse_add()
        while self.peek()[0] == "op" and self.peek()[1] in (">", ">=", "<", "<=", "==", "!="):
            op = self.next()[1]
            node = ("bin", op, node, self.parse_add())
        return node

    def parse_add(self):
        node = self.parse_mul()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            op = self.next()[1]
            node = ("bin", op, node, self.parse_mul())
        return node

    def parse_mul(self):
        node = self.parse_unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
            op = self.next()[1]
            node = ("bin", op, node, self.parse_unary())
        return node

    def parse_unary(self):
        if self.peek() == ("op", "-"):
            self.next()
            return ("neg", self.parse_unary())
        return self.parse_primary()

    def parse_primary(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExprError("수식이 너무 깊게 중첩되었습니다")
        kind, text = self.peek()
        try:
            if kind == "num":
                self.next()
                return ("num", float(text))
            if kind == "tag":
                self.next()
                name = text[1:-1].strip()
                if not name:
                    raise ExprError("빈 태그 참조 {}")
                return ("tag", name)
            if kind == "op" and text == "(":
                self.next()
                node = self.parse_cmp()
                self.expect("op", ")")
                return node
            if kind == "name":
                self.next()
                fname = text.lower()
                if self.peek() == ("op", "("):
                    self.next()
                    args = []
                    if self.peek() != ("op", ")"):
                        args.append(self.parse_cmp())
                        while self.peek() == ("op", ","):
                            self.next()
                            args.append(self.parse_cmp())
                    self.expect("op", ")")
                    if fname not in _FUNCS:
                        raise ExprError(f"알 수 없는 함수: {text}() (사용 가능: {', '.join(sorted(_FUNCS))})")
                    lo, hi = _FUNC_ARITY[fname]
                    if len(args) < lo or (hi is not None and len(args) > hi):
                        raise ExprError(f"{fname}() 인자 개수 오류 ({len(args)}개, 허용 {lo}~{hi if hi else '∞'}개)")
                    return ("call", fname, args)
                raise ExprError(f"알 수 없는 이름: {text!r} (값을 참조하려면 {{태그명}} 형식 사용)")
            raise ExprError(f"예상치 못한 토큰: {text!r}")
        finally:
            self.depth -= 1


def parse(src: str):
    """수식을 AST로 파싱. 실패 시 ExprError."""
    if not src or not src.strip():
        raise ExprError("수식이 비어 있습니다")
    return _Parser(_tokenize(src)).parse()


# ───────────────────────── 평가 ─────────────────────────

_FUNCS: dict[str, Callable[[list[float]], float]] = {
    "min": lambda a: min(a),
    "max": lambda a: max(a),
    "avg": lambda a: sum(a) / len(a),
    "abs": lambda a: abs(a[0]),
    "sqrt": lambda a: math.sqrt(a[0]) if a[0] >= 0 else math.nan,
    "floor": lambda a: math.floor(a[0]),
    "ceil": lambda a: math.ceil(a[0]),
    "round": lambda a: float(round(a[0])) if len(a) == 1 else round(a[0], int(a[1])),
    "pow": lambda a: math.pow(a[0], a[1]),
    "clamp": lambda a: min(max(a[0], a[1]), a[2]),
    "if": lambda a: a[1] if a[0] != 0 else a[2],
}
_FUNC_ARITY = {
    "min": (1, None), "max": (1, None), "avg": (1, None),
    "abs": (1, 1), "sqrt": (1, 1), "floor": (1, 1), "ceil": (1, 1),
    "round": (1, 2), "pow": (2, 2), "clamp": (3, 3), "if": (3, 3),
}


def eval_ast(node, resolve: Callable[[str], float]) -> float:
    """AST 평가. resolve(태그명) → float (없으면 ExprError)."""
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "tag":
        return resolve(node[1])
    if kind == "neg":
        return -eval_ast(node[1], resolve)
    if kind == "bin":
        op = node[1]
        a = eval_ast(node[2], resolve)
        b = eval_ast(node[3], resolve)
        if op == "+": return a + b
        if op == "-": return a - b
        if op == "*": return a * b
        if op == "/": return a / b if b != 0 else math.inf * (1 if a >= 0 else -1)
        if op == "%": return a % b if b != 0 else math.nan
        if op == ">": return 1.0 if a > b else 0.0
        if op == ">=": return 1.0 if a >= b else 0.0
        if op == "<": return 1.0 if a < b else 0.0
        if op == "<=": return 1.0 if a <= b else 0.0
        if op == "==": return 1.0 if a == b else 0.0
        if op == "!=": return 1.0 if a != b else 0.0
        raise ExprError(f"알 수 없는 연산자: {op}")
    if kind == "call":
        _, fname, arg_nodes = node
        fn = _FUNCS.get(fname)
        if fn is None:
            raise ExprError(f"알 수 없는 함수: {fname}()")
        args = [eval_ast(a, resolve) for a in arg_nodes]
        lo, hi = _FUNC_ARITY[fname]
        if len(args) < lo or (hi is not None and len(args) > hi):
            raise ExprError(f"{fname}() 인자 개수 오류 ({len(args)}개, 허용 {lo}~{hi if hi else '∞'}개)")
        try:
            return fn(args)
        except (ValueError, OverflowError):
            return math.nan
    raise ExprError("알 수 없는 AST 노드")


def referenced_tags(node) -> set[str]:
    """AST 내 {태그명} 참조 집합."""
    out: set[str] = set()

    def walk(n):
        if n[0] == "tag":
            out.add(n[1])
        elif n[0] == "bin":
            walk(n[2]); walk(n[3])
        elif n[0] == "neg":
            walk(n[1])
        elif n[0] == "call":
            for a in n[2]:
                walk(a)

    walk(node)
    return out


def compile_expression(src: str):
    """파싱 + 검증. 성공 시 (ast, 참조 태그명 집합) 반환."""
    ast = parse(src)
    return ast, referenced_tags(ast)
