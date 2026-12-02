"""Numeric calculations and bounds."""

import math
from collections.abc import Callable, Mapping
from typing import Final

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Input,
    Js,
    NodeError,
    NodeType,
    Output,
    Sockets,
    SocketsContext,
    js_of,
    number,
)
from compono.graph.sockets import ChoiceType, NumberType
from compono.graph.values import Value

NUMBER: Final = NumberType()
INTEGER: Final = NumberType(integer=True)


def _round(value: float) -> int:
    lower = math.floor(value)
    return lower + (value - lower >= 0.5)


BINARY: Final[Mapping[str, tuple[Callable[[float, float], float], str]]] = {
    "Add": (lambda a, b: a + b, "a + b"),
    "Subtract": (lambda a, b: a - b, "a - b"),
    "Multiply": (lambda a, b: a * b, "a * b"),
    "Divide": (lambda a, b: a / b, "a / b"),
    "Modulo": (math.fmod, "a % b"),
    "Power": (math.pow, "a ** b"),
    "Min": (min, "globalThis.Math.min(a, b)"),
    "Max": (max, "globalThis.Math.max(a, b)"),
}
UNARY: Final[Mapping[str, tuple[Callable[[float], float], str]]] = {
    "Round": (_round, "globalThis.Math.round(a)"),
    "Floor": (math.floor, "globalThis.Math.floor(a)"),
    "Ceil": (math.ceil, "globalThis.Math.ceil(a)"),
    "Absolute": (abs, "globalThis.Math.abs(a)"),
}
OP: Final = Input("op", "Operation", ChoiceType(options=(*BINARY, *UNARY)), "Add")
A: Final = Input("a", "A", NUMBER, 0)
B: Final = Input("b", "B", NUMBER, 1)


def _sockets(context: SocketsContext) -> Sockets:
    op = context.wired_values.get("op") or context.typed.get("op")
    unary = isinstance(op, str) and op in UNARY
    result = (
        INTEGER
        if "op" not in context.wired and op in ("Round", "Floor", "Ceil")
        else NUMBER
    )
    return Sockets(
        inputs=(OP, A) if unary else (OP, A, B),
        inactive_inputs=(B,) if unary else (),
        outputs=(Output("result", "Result", result),),
    )


def _math(context: EvaluateContext) -> Mapping[str, Value]:
    a = float(number(context.inputs["a"]) or 0)
    b = number(context.inputs.get("b"))
    op = context.inputs["op"]
    try:
        if isinstance(op, str) and op in UNARY:
            result = UNARY[op][0](a)
        else:
            function = (
                BINARY.get(op, BINARY["Add"]) if isinstance(op, str) else BINARY["Add"]
            )
            result = function[0](a, 1 if b is None else float(b))
        if not math.isfinite(result):
            raise ValueError
    except (ArithmeticError, ValueError) as error:
        raise NodeError("Math needs a finite result") from error
    return {"result": 0 if result == 0 else result}


def _math_code(context: CodeContext) -> Mapping[str, Code]:
    right = context.inputs.get("b")
    if (
        "b" not in context.inputs
        and isinstance(context.inputs["op"], Js)
        and context.inactive_input
    ):
        right = context.inactive_input("b")
    branches = " ".join(
        f'case "{name}": result = {source}; break;'
        for name, (_, source) in (*BINARY.items(), *UNARY.items())
    )
    op, left, right_source = map(
        js_of, (context.inputs["op"], context.inputs["a"], right)
    )
    return {
        "result": Js(
            "((op, a, b) => { a ??= 0; b ??= 1; let result; "
            f"switch (op) {{ {branches} default: result = a + b; }} "
            'if (!globalThis.Number.isFinite(result)) throw new RangeError("Math needs a finite result"); '
            f"return result || 0; }})({op}, {left}, {right_source})",
            nothing=False,
        )
    }


MATH: Final = NodeType(
    type="math",
    name="Math",
    category="Logic",
    sockets=_sockets,
    evaluate=_math,
    code=_math_code,
)


def _clamp(context: EvaluateContext) -> Mapping[str, Value]:
    value = number(context.inputs["value"])
    lower = number(context.inputs["min"])
    upper = number(context.inputs["max"])
    lower = 0 if lower is None else lower
    upper = 1 if upper is None else upper
    if lower > upper:
        raise NodeError("Min must be less than or equal to Max")
    return {"result": max(lower, min(upper, 0 if value is None else value))}


def _clamp_code(context: CodeContext) -> Mapping[str, Code]:
    args = ", ".join(
        js_of(context.inputs[name]) or "null" for name in ("value", "min", "max")
    )
    return {
        "result": Js(
            "((value, min, max) => { min ??= 0; max ??= 1; "
            'if (min > max) throw new RangeError("Min must be less than or equal to Max"); '
            f"return globalThis.Math.max(min, globalThis.Math.min(max, value ?? 0)); }})({args})",
            nothing=False,
        )
    }


CLAMP: Final = NodeType(
    type="clamp",
    name="Clamp",
    category="Logic",
    sockets=lambda _: Sockets(
        inputs=(
            Input("value", "Value", NUMBER, 0),
            Input("min", "Min", NUMBER, 0),
            Input("max", "Max", NUMBER, 1),
        ),
        outputs=(Output("result", "Result", NUMBER),),
    ),
    evaluate=_clamp,
    code=_clamp_code,
)

NODE_TYPES: Final = (MATH, CLAMP)
