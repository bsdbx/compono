"""Parse JSON objects and stringify values."""

import json
from collections.abc import Mapping
from datetime import datetime
from math import isfinite
from typing import Final, cast

from pydantic import JsonValue

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Input,
    Js,
    NodeError,
    NodeType,
    Output,
    Property,
    Sockets,
    SocketsContext,
    expression,
    js_of,
    text,
)
from compono.graph.sockets import (
    AnyType,
    BooleanType,
    ChoiceType,
    NothingType,
    NumberType,
    ObjectType,
    SocketType,
    TextType,
)
from compono.graph.values import Value, number_text

MODES: Final = ChoiceType(options=("Parse", "Stringify"))
TEXT: Final = TextType()
SOURCE: Final = Input("text", "Text", TEXT, "")
VALUE: Final = Input(
    "value",
    "Value",
    AnyType(allowed_kinds=("boolean", "number", "text", "choice", "object", "date")),
    wire_only=True,
)
MAX_DEPTH: Final = 32


def _read(value: JsonValue, depth: int = 0) -> Value:
    if depth > MAX_DEPTH:
        raise ValueError("JSON is nested too deeply")
    match value:
        case dict():
            return {
                _unicode(name): _read(item, depth + 1) for name, item in value.items()
            }
        case list():
            return tuple(_read(item, depth + 1) for item in value)
        case str():
            _unicode(value)
        case float() if not isfinite(value):
            raise ValueError("JSON needs finite numbers")
    return value


def _unicode(value: str) -> str:
    value.encode("utf-8")
    return value


def _parse(source: str) -> dict[str, Value] | None:
    try:
        raw = cast(JsonValue, json.loads(source, parse_int=float))
        if isinstance(raw, dict):
            return {_unicode(name): _read(value, 1) for name, value in raw.items()}
    except ValueError, RecursionError:
        pass
    return None


def _shape(value: Value) -> SocketType:
    match value:
        case dict():
            return ObjectType(
                fields={name: _shape(item) for name, item in value.items()}
            )
        case bool():
            return BooleanType()
        case int() | float():
            return NumberType(integer=float(value).is_integer())
        case str():
            return TEXT
        case None:
            return NothingType()
        case _:
            return AnyType()


def _sockets(context: SocketsContext) -> Sockets:
    mode = context.wired_values.get("op") or context.properties.get("op")
    if mode == "Stringify":
        return Sockets(
            inputs=(VALUE,),
            inactive_inputs=(SOURCE,),
            outputs=(Output("text", "Text", TEXT),),
        )
    brought = context.wired_values.get("text")
    source = brought if isinstance(brought, str) else context.typed.get("text")
    parsed = _parse(source) if isinstance(source, str) else None
    return Sockets(
        inputs=(SOURCE,),
        inactive_inputs=(VALUE,),
        outputs=(
            Output("object", "Object", _shape(parsed if parsed is not None else {})),
            Output("valid", "Valid", BooleanType()),
        ),
    )


def _key_order(name: str) -> int:
    # JSON.stringify writes array-index keys before the remaining insertion-ordered keys.
    last = 2**32 - 1
    if len(name) > 10 or not name.isascii() or not name.isdecimal():
        return last
    index = int(name)
    return index if index < last and str(index) == name else last


def _stringify(value: Value) -> str:
    match value:
        case None:
            return "null"
        case bool():
            return "true" if value else "false"
        case int() | float():
            return number_text(float(value)) if isfinite(value) else "null"
        case str():
            return json.dumps(value, ensure_ascii=False)
        case datetime():
            return json.dumps(value.isoformat())
        case tuple():
            return "[" + ",".join(map(_stringify, value)) + "]"
        case dict():
            fields = (
                f"{json.dumps(name, ensure_ascii=False)}:{_stringify(value[name])}"
                for name in sorted(value, key=_key_order)
            )
            return "{" + ",".join(fields) + "}"
        case _:
            raise NodeError("JSON can't stringify an Element")


def _evaluate(context: EvaluateContext) -> Mapping[str, Value]:
    if context.properties["op"] == "Stringify":
        return {"text": _stringify(context.inputs["value"])}
    parsed = _parse(text(context.inputs["text"]))
    return {"object": parsed, "valid": parsed is not None}


def _code(context: CodeContext) -> Mapping[str, Code]:
    operation = context.properties["op"]
    stringify = (
        f'({expression(operation)}) === "Stringify"'
        if isinstance(operation, Js)
        else None
    )
    if "value" in context.inputs:
        value = js_of(context.inputs["value"])
        if value is None:
            raise NodeError("JSON can't stringify an Element")
        written = (
            f"globalThis.JSON.stringify({value} ?? null, (_, value) => value ?? null)"
        )
        return {
            "text": Js(
                f"({stringify} ? {written} : null)" if stringify else written,
                nothing=stringify is not None,
            )
        }

    source = js_of(context.inputs["text"])
    parsed = (
        "((source) => { const clean = (text) => !/[\\uD800-\\uDFFF]/u.test(text); "
        f"const valid = (value, depth = 0) => depth <= {MAX_DEPTH} && ("
        'typeof value === "number" ? globalThis.Number.isFinite(value) : '
        'typeof value === "string" ? clean(value) : value === null || typeof value !== "object" || '
        "globalThis.Object.entries(value).every(([key, item]) => clean(key) && valid(item, depth + 1))); "
        'try { const value = globalThis.JSON.parse(source ?? ""); '
        'return value && typeof value === "object" && !globalThis.Array.isArray(value) && valid(value) ? value : null; '
        f"}} catch {{ return null; }} }})({source})"
    )
    return {
        "object": Js(f"({stringify} ? null : {parsed})" if stringify else parsed),
        "valid": Js(
            f"(!({stringify}) && {parsed} !== null)"
            if stringify
            else f"({parsed} !== null)",
            nothing=False,
        ),
    }


JSON: Final = NodeType(
    type="json",
    name="JSON",
    category="Objects",
    properties=(Property("op", "Operation", MODES, "Parse"),),
    sockets=_sockets,
    evaluate=_evaluate,
    code=_code,
)

NODE_TYPES: Final = (JSON,)
