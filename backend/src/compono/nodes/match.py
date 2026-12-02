"""Choose one typed result by a Text or Choice key."""

from collections.abc import Mapping, Sequence
from typing import Final
from urllib.parse import quote, unquote

from compono.graph.model import ObjectField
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
    known,
    literal,
)
from compono.graph.sockets import (
    AnyType,
    ChoiceType,
    NothingType,
    SocketType,
    TextType,
    common_type,
)
from compono.graph.values import Value


def _cases(
    fields: Sequence[ObjectField], selector: SocketType
) -> tuple[tuple[str, str], ...]:
    if isinstance(selector, ChoiceType):
        options = {name: None for name in selector.options}
        return tuple(("choice:" + quote(name, safe=""), name) for name in options)
    cases: list[tuple[str, str]] = []
    ids = {"value", "default"}
    names: set[str] = set()
    for field in fields:
        if not field.name or field.id in ids or field.name in names:
            raise NodeError("Match cases need unique names and sockets")
        cases.append((field.id, field.name))
        ids.add(field.id)
        names.add(field.name)
    return tuple(cases)


def _sockets(context: SocketsContext) -> Sockets:
    source = context.wired.get("value")
    selector = source if isinstance(source, ChoiceType) else TextType()
    cases = _cases(context.fields, selector)
    result: SocketType | None = None
    for id_ in ("default", *(id_ for id_, _ in cases)):
        socket = context.wired.get(id_)
        if socket is not None and not isinstance(socket, AnyType | NothingType):
            if result is None:
                result = socket
            elif result.kind == socket.kind:
                result = common_type(result, socket)
    result = result if result is not None else TextType()
    active = {id_ for id_, _ in cases}
    inactive = {
        field.id: field.name
        for field in context.fields
        if field.id not in active and field.id not in {"value", "default"}
    }
    for id_ in context.wired:
        if id_.startswith("choice:") and id_ not in active:
            inactive.setdefault(id_, unquote(id_[7:]))
    return Sockets(
        inputs=(
            Input("value", "Value", selector, allow_stale_value=True),
            *(Input(id_, name, result, allow_stale_value=True) for id_, name in cases),
            Input("default", "Default", result, allow_stale_value=True),
        ),
        inactive_inputs=tuple(
            Input(id_, name, AnyType(), allow_stale_value=True)
            for id_, name in inactive.items()
        ),
        outputs=(Output("result", "Result", result),),
    )


def _selected(value: Value, cases: tuple[tuple[str, str], ...]) -> str:
    return next((id_ for id_, name in cases if name == value), "default")


def _evaluate(context: EvaluateContext) -> Mapping[str, Value]:
    key = _selected(
        context.inputs["value"], _cases(context.fields, context.input_sockets[0].type)
    )
    return {"result": context.inputs[key]}


def _code(context: CodeContext) -> Mapping[str, Code]:
    selector = context.inputs["value"]
    cases = _cases(context.fields, context.input_sockets[0].type)
    if not isinstance(selector, Js):
        return {"result": context.inputs[_selected(known(selector), cases)]}
    write = context.expression_of or js_of
    branches = ", ".join(
        f"[{literal(name)}, () => ({write(context.inputs[id_]) or 'null'})]"
        for id_, name in cases
    )
    fallback = write(context.inputs["default"]) or "null"
    return {
        "result": Js(
            "((value, cases, fallback) => (new globalThis.Map(cases).get(value) ?? fallback)())"
            f"({js_of(selector)}, [{branches}], () => ({fallback}))"
        )
    }


MATCH: Final = NodeType(
    type="match",
    name="Match",
    category="Logic",
    sockets=_sockets,
    evaluate=_evaluate,
    code=_code,
    accepts_unselected_choices=("value",),
)
NODE_TYPES: Final = (MATCH,)
