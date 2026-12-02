"""Nodes that decide: Switch, Compare, Boolean Math, Default and Check."""

from collections.abc import Callable, Mapping
from datetime import datetime
from math import isfinite
from operator import is_none, is_not_none
from typing import Final

from compono.graph.node_types import (
    Choose,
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
    boolean,
    expression,
    js_of,
    known,
    literal,
    text,
)
from compono.graph.sockets import (
    AnyType,
    BooleanType,
    ChoiceType,
    DateType,
    NothingType,
    NumberType,
    SocketType,
    TextType,
    common_type,
)
from compono.graph.values import Element, Value
from compono.nodes.dates import JS_READ_DATE

CATEGORY: Final = "Logic"

BOOLEAN: Final = BooleanType()


def _following(context: SocketsContext, *inputs: str) -> SocketType:
    """Infer a shared type for compatible wired alternatives."""
    types = (
        socket
        for name in inputs
        if (socket := context.wired.get(name)) is not None
        and not isinstance(socket, AnyType | NothingType)
    )
    result: SocketType = next(types, AnyType())
    for socket in types:
        if result.kind == socket.kind:
            result = common_type(result, socket)
    return result


def _switch_sockets(context: SocketsContext) -> Sockets:
    # True, False and Result share a type.
    value = _following(context, "true", "false")
    return Sockets(
        inputs=(
            Input("condition", "Condition", BOOLEAN, True),
            Input("true", "True", value, None),
            Input("false", "False", value, None),
        ),
        outputs=(Output("result", "Result", value),),
    )


def _switch(context: EvaluateContext) -> Mapping[str, Value]:
    chosen = "true" if boolean(context.inputs["condition"]) else "false"
    return {"result": context.inputs[chosen]}


def _may_be_nothing(code: Code) -> bool:
    if isinstance(code, Choose):
        return _may_be_nothing(code.then) or _may_be_nothing(code.otherwise)
    return code is None or (isinstance(code, Js) and code.may_be_nothing)


def _switch_code(context: CodeContext) -> Mapping[str, Code]:
    condition = context.inputs["condition"]
    yes = context.inputs["true"]
    no = context.inputs["false"]
    if not isinstance(condition, Js):
        return {"result": yes if boolean(known(condition)) else no}

    # Nothing is false, as it is in JavaScript, unless it falls back to true
    test = (
        expression(condition)
        if condition.nothing and condition.fallback not in (None, False)
        else condition.code
    )
    then, otherwise = js_of(yes), js_of(no)
    if then is None or otherwise is None:
        return {"result": Choose(Js(test), yes, no)}

    return {
        "result": Js(
            f"({test} ? {then} : {otherwise})",
            nothing=_may_be_nothing(yes) or _may_be_nothing(no),
        )
    }


SWITCH: Final = NodeType(
    type="switch",
    name="Switch",
    category=CATEGORY,
    sockets=_switch_sockets,
    evaluate=_switch,
    code=_switch_code,
)

# By name, each comparison and its JavaScript
COMPARISONS: Final = {
    "Equal": "===",
    "Not equal": "!==",
    "Less": "<",
    "Less or equal": "<=",
    "Greater": ">",
    "Greater or equal": ">=",
}
EQUALITY: Final = ("Equal", "Not equal")
COMPARABLE_KINDS: Final = ("boolean", "number", "text", "choice", "date")
COMPARABLE: Final = AnyType(allowed_kinds=COMPARABLE_KINDS)


def _compare_sockets(context: SocketsContext) -> Sockets:
    operands = [context.wired.get(side) for side in ("a", "b")]
    value = next(
        (
            socket
            for socket in operands
            if socket is not None and socket.kind in COMPARABLE_KINDS
        ),
        COMPARABLE,
    )
    if isinstance(value, NumberType):
        value = NumberType()
    elif isinstance(value, TextType):
        value = TextType()
    elif isinstance(value, ChoiceType):
        options = {
            option: None
            for socket in operands
            if isinstance(socket, ChoiceType)
            for option in socket.options
        }
        value = ChoiceType(options=tuple(options))

    comparisons = (
        EQUALITY if isinstance(value, BooleanType | ChoiceType) else tuple(COMPARISONS)
    )
    default = False if isinstance(value, BooleanType) else None
    return Sockets(
        inputs=(
            Input(
                "op",
                "Comparison",
                ChoiceType(options=comparisons),
                "Equal",
                allow_stale_value=True,
            ),
            Input("a", "A", value, default, allow_stale_value=True),
            Input("b", "B", value, default, allow_stale_value=True),
        ),
        outputs=(Output("result", "Result", BOOLEAN),),
    )


def _order(a: Value, b: Value) -> int | None:
    """-1, 0 or 1 as a is less than, equal to or more than b, for two numbers, texts or dates."""
    if (
        isinstance(a, int | float)
        and isinstance(b, int | float)
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        return (a > b) - (a < b)

    if isinstance(a, str) and isinstance(b, str):
        # JavaScript compares strings by UTF-16 code units.
        left, right = (value.encode("utf-16-be", "surrogatepass") for value in (a, b))
        return (left > right) - (left < right)

    if isinstance(a, datetime) and isinstance(b, datetime):
        return (a > b) - (a < b)

    return None


def _compare(context: EvaluateContext) -> Mapping[str, Value]:
    comparison = text(context.inputs["op"]) or "Equal"
    if comparison not in COMPARISONS:
        raise NodeError("Choose a comparison")
    a, b = context.inputs["a"], context.inputs["b"]
    if isinstance(a, Element | dict) or isinstance(b, Element | dict):
        raise NodeError("Compare needs Boolean, Number, Text, Choice or Date values")
    if (
        a is not None
        and b is not None
        and type(a) is not type(b)
        and not (type(a) in (int, float) and type(b) in (int, float))
    ):
        raise NodeError("Compare needs two values of the same kind")
    if comparison == "Equal":
        return {"result": a == b}

    if comparison == "Not equal":
        return {"result": a != b}

    # Nothing is neither less nor more than anything
    if a is None or b is None:
        return {"result": False}

    order = _order(a, b)
    if order is None:
        raise NodeError(f"{comparison} needs two numbers, two texts or two dates")

    results = {
        "Less": order < 0,
        "Less or equal": order <= 0,
        "Greater": order > 0,
        "Greater or equal": order >= 0,
    }
    return {"result": results[comparison]}


def _operand(code: Code) -> str:
    written = js_of(code)
    if written is None:
        raise NodeError("Compare can't compare elements in code")

    return written


_DATE_COMPARE_SETUP: Final = (
    JS_READ_DATE
    + "const instant = (value) => { const date = read(value); if (!date) return null; "
    'const fraction = typeof value === "string" ? /:[0-9]{2}\\.([0-9]+)/u.exec(value)?.[1] : ""; '
    # JavaScript Date has millisecond resolution, while stored Date props can have microseconds.
    'return date.toISOString().slice(0, -1) + (fraction ?? "").padEnd(6, "0").slice(3, 6); }; '
    "const a = instant(left), b = instant(right); "
)


def _comparison_test(name: str) -> str:
    operator = COMPARISONS[name]
    if name in EQUALITY:
        return f"(a ?? null) {operator} (b ?? null)"
    return f"a != null && b != null && a {operator} b"


def _runtime_compare(
    comparison: Js, sides: tuple[Code, Code], options: tuple[str, ...], dates: bool
) -> Js:
    left, right = map(_operand, sides)
    cases = " ".join(
        f"op === {literal(name)} ? ({_comparison_test(name)}) :"
        for name in options
        if name != "Equal"
    )
    result = f"{cases} {_comparison_test('Equal')}"
    arguments = f"({expression(comparison)}, {left}, {right})"
    if dates:
        source = f"((op, left, right) => {{ {_DATE_COMPARE_SETUP}return {result}; }})"
    else:
        source = f"((op, a, b) => {result})"
    return Js(source + arguments, nothing=False)


def _compare_code(context: CodeContext) -> Mapping[str, Code]:
    comparison = context.inputs["op"]
    sides = (context.inputs["a"], context.inputs["b"])
    dates = any(isinstance(socket.type, DateType) for socket in context.input_sockets)
    if isinstance(comparison, Js):
        operation = next(
            socket.type for socket in context.input_sockets if socket.id == "op"
        )
        assert isinstance(operation, ChoiceType)
        return {"result": _runtime_compare(comparison, sides, operation.options, dates)}

    name = text(known(comparison)) or "Equal"
    operator = COMPARISONS[name]
    equality = name in EQUALITY
    if dates:
        left, right = map(_operand, sides)
        return {
            "result": Js(
                f"((left, right) => {{ {_DATE_COMPARE_SETUP}return {_comparison_test(name)}; }})({left}, {right})",
                nothing=False,
            )
        }
    if equality:
        # Nothing is null here, and undefined too in JavaScript
        a, b = (
            f"({side.code} ?? null)"
            if isinstance(side, Js) and side.may_be_nothing
            else _operand(side)
            for side in sides
        )
        return {"result": Js(f"({a} {operator} {b})", nothing=False)}

    # Nothing is neither less nor more than anything, though JavaScript orders null as 0
    if any(side is None for side in sides):
        return {"result": False}

    a, b = (_operand(side) for side in sides)
    checks = [
        f"{_operand(side)} != null"
        for side in sides
        if isinstance(side, Js) and side.may_be_nothing
    ]
    return {
        "result": Js(
            f"({' && '.join([*checks, f'{a} {operator} {b}'])})", nothing=False
        )
    }


COMPARE: Final = NodeType(
    type="compare",
    name="Compare",
    category=CATEGORY,
    sockets=_compare_sockets,
    evaluate=_compare,
    code=_compare_code,
)

BOOLEAN_OPERATIONS: Final = ("And", "Or", "Not")
BOOLEAN_OPERATION: Final = Input(
    "op", "Operation", ChoiceType(options=BOOLEAN_OPERATIONS), "And"
)
BOOLEAN_A: Final = Input("a", "A", BOOLEAN, False)
BOOLEAN_B: Final = Input("b", "B", BOOLEAN, False)


def _boolean_math_sockets(context: SocketsContext) -> Sockets:
    operation = context.typed.get("op")
    wired = context.wired_values.get("op")
    if (
        isinstance(wired, str)
        and wired in BOOLEAN_OPERATIONS
        and isinstance(context.wired.get("op"), ChoiceType | AnyType)
    ):
        operation = wired

    inputs = (BOOLEAN_OPERATION, BOOLEAN_A)
    unary = operation == "Not"
    return Sockets(
        inputs=inputs if unary else (*inputs, BOOLEAN_B),
        outputs=(Output("result", "Result", BOOLEAN),),
        inactive_inputs=(BOOLEAN_B,) if unary else (),
    )


def _boolean_math(context: EvaluateContext) -> Mapping[str, Value]:
    operation = context.inputs["op"]
    a = boolean(context.inputs["a"])
    if operation == "Not":
        return {"result": not a}
    b = boolean(context.inputs["b"])
    return {"result": (a or b) if operation == "Or" else (a and b)}


def _boolean_operand(value: Code) -> str:
    if isinstance(value, Js):
        written = expression(value)
        return f"({written} ?? false)" if value.may_be_nothing else written
    if value is None or isinstance(value, bool):
        return literal(boolean(value))
    raise NodeError("Expected a Boolean input")


def _boolean_math_code(context: CodeContext) -> Mapping[str, Code]:
    operation = context.inputs["op"]
    a = _boolean_operand(context.inputs["a"])
    if operation == "Not":
        return {"result": Js(f"!({a})", nothing=False)}

    b_value = context.inputs.get("b")
    if (
        isinstance(operation, Js)
        and "b" not in context.inputs
        and context.inactive_input
    ):
        b_value = context.inactive_input("b")
    b = _boolean_operand(b_value)
    if isinstance(operation, Js):
        code = (
            '((op, a, b) => op === "Not" ? !a : op === "Or" ? a || b() : a && b())'
            f"({expression(operation)}, {a}, () => ({b}))"
        )
    else:
        operator = "||" if operation == "Or" else "&&"
        code = f"({a} {operator} {b})"
    return {"result": Js(code, nothing=False)}


BOOLEAN_MATH: Final = NodeType(
    type="boolean-math",
    name="Boolean Math",
    category=CATEGORY,
    sockets=_boolean_math_sockets,
    evaluate=_boolean_math,
    code=_boolean_math_code,
)


def _default_sockets(context: SocketsContext) -> Sockets:
    value = _following(context, "value", "fallback")
    return Sockets(
        inputs=(
            Input("value", "Value", value, wire_only=True),
            Input(
                "fallback",
                "Fallback",
                value,
                False if isinstance(value, BooleanType) else None,
                allow_stale_value=True,
            ),
        ),
        outputs=(Output("result", "Result", value),),
    )


def _default(context: EvaluateContext) -> Mapping[str, Value]:
    value = context.inputs["value"]
    return {"result": context.inputs["fallback"] if value is None else value}


def _default_code(context: CodeContext) -> Mapping[str, Code]:
    value = context.inputs["value"]
    fallback = context.inputs["fallback"]
    if value is None:
        return {"result": fallback}
    if fallback is None or not _may_be_nothing(value):
        return {"result": value}

    expression_of = context.expression_of or js_of
    primary, backup = expression_of(value), expression_of(fallback)
    if primary is None or backup is None:
        raise NodeError("Can't export Default's inputs")
    return {"result": Js(f"({primary} ?? {backup})", nothing=_may_be_nothing(fallback))}


DEFAULT: Final = NodeType(
    type="default",
    name="Default",
    category=CATEGORY,
    sockets=_default_sockets,
    evaluate=_default,
    code=_default_code,
    accepts_unselected_choices=("value", "fallback"),
)

PRESENCE_CHECKS: Final = ("Is nothing", "Is not nothing")
EMPTY_CHECKS: Final = ("Is empty", "Is not empty")
NUMBER_CHECKS: Final = ("Is zero", "Is positive", "Is negative")
NUMBER_PREDICATES: Final = ("Is integer", "Is finite")
CHECKS_BY_KIND: Final[Mapping[str, tuple[str, ...]]] = {
    "text": EMPTY_CHECKS,
    "object": EMPTY_CHECKS,
    "number": NUMBER_CHECKS,
    "boolean": ("Is true", "Is false"),
}

# The same predicates in the preview and in exported JavaScript, where the input is `value`.
_SIZE: Final = (
    '(typeof value === "string" ? value.length : '
    'value != null && typeof value === "object" ? Object.keys(value).length : null)'
)
_IS_INTEGER: Final[tuple[Callable[[Value], bool], str]] = (
    lambda value: (
        type(value) is int or (isinstance(value, float) and value.is_integer())
    ),
    "Number.isInteger(value)",
)
CHECKS: Final[Mapping[str, tuple[Callable[[Value], bool], str]]] = {
    "Is nothing": (is_none, "value == null"),
    "Is not nothing": (is_not_none, "value != null"),
    "Is empty": (
        lambda value: isinstance(value, str | dict) and not value,
        f"{_SIZE} === 0",
    ),
    "Is not empty": (
        lambda value: isinstance(value, str | dict) and bool(value),
        f"{_SIZE} > 0",
    ),
    "Is zero": (
        lambda value: type(value) in (int, float) and value == 0,
        "value === 0",
    ),
    "Is positive": (
        lambda value: (
            isinstance(value, int | float) and not isinstance(value, bool) and value > 0
        ),
        'typeof value === "number" && value > 0',
    ),
    "Is negative": (
        lambda value: (
            isinstance(value, int | float) and not isinstance(value, bool) and value < 0
        ),
        'typeof value === "number" && value < 0',
    ),
    "Is whole": _IS_INTEGER,
    "Is integer": _IS_INTEGER,
    "Is finite": (
        lambda value: (
            type(value) is int or (isinstance(value, float) and isfinite(value))
        ),
        "Number.isFinite(value)",
    ),
    "Is true": (lambda value: value is True, "value === true"),
    "Is false": (lambda value: value is False, "value === false"),
}


def _check_sockets(context: SocketsContext) -> Sockets:
    value = context.wired.get("value", AnyType())
    options = (*PRESENCE_CHECKS, *CHECKS_BY_KIND.get(value.kind, ()))
    if isinstance(value, NumberType) and not value.integer:
        options += ("Is whole",)
    return Sockets(
        inputs=(
            Input(
                "op",
                "Check",
                ChoiceType(options=options),
                "Is nothing",
                allow_stale_value=True,
            ),
            Input("value", "Value", value, wire_only=True),
        ),
        outputs=(Output("result", "Result", BOOLEAN),),
    )


def _check_options(sockets: tuple[Input, ...]) -> tuple[str, ...]:
    choice = next((socket.type for socket in sockets if socket.id == "op"), None)
    return choice.options if isinstance(choice, ChoiceType) else PRESENCE_CHECKS


def _check_operation(value: Code, options: tuple[str, ...]) -> str:
    return value if isinstance(value, str) and value in options else options[0]


def _check(context: EvaluateContext) -> Mapping[str, Value]:
    operation = _check_operation(
        context.inputs["op"], _check_options(context.input_sockets)
    )
    return {"result": CHECKS[operation][0](context.inputs["value"])}


def _check_code(context: CodeContext) -> Mapping[str, Code]:
    operation = context.inputs["op"]
    value = context.inputs["value"]
    expression_of = context.expression_of or js_of
    written = expression_of(value)
    if written is None:
        raise NodeError("Can't export Check's value")

    options = _check_options(context.input_sockets)
    if isinstance(operation, Js):
        default, *other = options
        tests = " ".join(
            f"operation === {literal(option)} ? ({CHECKS[option][1]}) :"
            for option in other
        )
        code = (
            f"((operation, value) => {tests} {CHECKS[default][1]})"
            f"({expression(operation)}, {written})"
        )
    else:
        predicate = CHECKS[_check_operation(operation, options)][1]
        code = f"((value) => {predicate})({written})"
    return {"result": Js(code, nothing=False)}


CHECK: Final = NodeType(
    type="check",
    name="Check",
    category=CATEGORY,
    sockets=_check_sockets,
    evaluate=_check,
    code=_check_code,
    accepts_unselected_choices=("value",),
)

NUMBER_CHECK: Final = NodeType(
    type="number-check",
    name="Number Check",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("op", "Check", ChoiceType(options=NUMBER_PREDICATES), "Is integer"),
            Input("value", "Value", NumberType()),
        ),
        outputs=(Output("result", "Result", BOOLEAN),),
    ),
    evaluate=_check,
    code=_check_code,
)

NODE_TYPES: Final = (SWITCH, COMPARE, BOOLEAN_MATH, DEFAULT, CHECK, NUMBER_CHECK)
