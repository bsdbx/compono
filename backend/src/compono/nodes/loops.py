"""Render a library component for every item in a List."""

from collections.abc import Mapping
from dataclasses import replace
from math import isfinite
from typing import Final

from compono.graph.model import Prop
from compono.graph.node_types import (
    MAX_ITERATIONS,
    Code,
    CodeContext,
    EvaluateContext,
    Input,
    Js,
    Jsx,
    NodeError,
    NodeType,
    Output,
    Property,
    Sockets,
    SocketsContext,
    js_of,
    known,
    literal,
)
from compono.graph.sockets import AnyType, ElementType, ListType, TextType
from compono.graph.values import Element, Value, from_json, number_text
from compono.nodes.lists import ANY_LIST, CATEGORY, items


def _sockets(context: SocketsContext) -> Sockets:
    wired = context.wired.get("list")
    return Sockets(
        inputs=(
            Input(
                "list",
                "List",
                wired if isinstance(wired, ListType) else ANY_LIST,
                wire_only=True,
            ),
        ),
        outputs=(Output("element", "Fragment", ElementType()),),
    )


def _target(types: Mapping[str, NodeType], chosen: Value) -> NodeType | None:
    if not chosen:
        return None
    target = types.get(chosen) if isinstance(chosen, str) else None
    if target is None or target.component_graph is None:
        raise NodeError("The For Each component is missing or unavailable")
    return target


def _binding(item: Value, index: int, rule: Value) -> Value:
    if rule == "item":
        return item
    if rule == "index":
        return index
    if isinstance(rule, str) and rule.startswith("field:") and isinstance(item, dict):
        return item.get(rule[6:])
    return None


def _defaults(props: list[Prop]) -> dict[str, Value]:
    try:
        return {prop.id: from_json(prop.default, prop.type) for prop in props}
    except ValueError as error:
        raise NodeError(f"A component prop's default {error}") from error


def _bound_values(
    defaults: Mapping[str, Value], rules: Mapping[str, Value], item: Value, index: int
) -> dict[str, Value]:
    values = dict(defaults)
    for name in defaults:
        if (value := _binding(item, index, rules.get(name))) is not None:
            values[name] = value
    return values


def _key(item: Value, field: Value, index: int) -> str:
    value = (
        item.get(field)
        if isinstance(field, str) and field and isinstance(item, dict)
        else None
    )
    if isinstance(value, str):
        return f"key:{value}"
    if (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and isfinite(value)
    ):
        return f"key:{number_text(float(value))}"
    return f"index:{index}"


def _evaluate(context: EvaluateContext) -> Mapping[str, Value]:
    target = _target(context.node_types, context.properties["component"])
    if target is None:
        return {"element": Element("")}
    assert target.component_graph is not None
    defaults = _defaults(target.component_graph.props)
    configured = context.properties["bindings"]
    rules = configured if isinstance(configured, dict) else {}
    values = items(context.inputs["list"])
    context.iterations.consume(len(values))
    children: list[Element] = []
    used: set[str] = set()
    for index, item in enumerate(values):
        key = _key(item, context.properties["key_field"], index)
        if key in used:
            raise NodeError("For Each key field contains duplicate values")
        used.add(key)
        passed = _bound_values(defaults, rules, item, index)
        try:
            child = target.evaluate(
                replace(
                    context,
                    inputs=passed,
                    runtime=context.runtime.at(context.node_id),
                    node_id=key,
                )
            ).get("element")
        except NodeError as error:
            raise NodeError(f"Item {index + 1}: {error}") from error
        if isinstance(child, Element):
            children.append(Element("", key=key, children=(child,)))
    return {"element": Element("", children=tuple(children))}


def _binding_code(rule: Value, default: Value) -> Code:
    if rule == "index":
        return Js("index", nothing=False)
    if rule == "item":
        return Js("item", fallback=default)
    if isinstance(rule, str) and rule.startswith("field:"):
        field = literal(rule[6:])
        return Js(
            f"(item != null && globalThis.Object.hasOwn(item, {field}) ? item[{field}] : null)",
            fallback=default,
        )
    return default


def _code(context: CodeContext) -> Mapping[str, Code]:
    target = _target(context.node_types, known(context.properties["component"]))
    if target is None:
        return {"element": Jsx("")}
    render = context.render_iteration
    assert target.component_graph is not None and render is not None
    defaults = _defaults(target.component_graph.props)
    configured = known(context.properties["bindings"])
    rules = configured if isinstance(configured, dict) else {}
    bindings = {
        name: _binding_code(rules.get(name), default)
        for name, default in defaults.items()
    }
    values = items(context.input_values.get("list"))
    sample = _bound_values(defaults, rules, values[0] if values else None, 0)
    preview, budget = render(target.type, bindings, sample, Js("key", nothing=False))
    field = known(context.properties["key_field"])
    key_value = _binding_code(
        f"field:{field}" if isinstance(field, str) and field else None, None
    )
    source = (context.expression_of or js_of)(context.inputs["list"]) or "null"
    code = (
        "((list) => { list ??= []; "
        f'if (list.length > {budget}) throw new RangeError("A render can use up to {MAX_ITERATIONS} loop items"); '
        f"{budget} -= list.length; "
        "const used = new globalThis.Set(); return list.map((item, index) => { "
        f"const value = {js_of(key_value)}; "
        "const key = typeof value === \"string\" || globalThis.Number.isFinite(value) ? 'key:' + value : 'index:' + index; "
        'if (used.has(key)) throw new Error("For Each key field contains duplicate values"); used.add(key); '
        f"return {preview}; }}); }})({source})"
    )
    return {"element": Jsx("", children=(Js(code, nothing=False),))}


FOR_EACH: Final = NodeType(
    type="for-each",
    name="For Each",
    category=CATEGORY,
    sockets=_sockets,
    properties=(
        Property("component", "Component", TextType(), ""),
        Property("bindings", "Bindings", AnyType(), {}),
        Property("key_field", "Key field", TextType(), ""),
    ),
    evaluate=_evaluate,
    code=_code,
    code_always=True,
)

NODE_TYPES: Final = (FOR_EACH,)
