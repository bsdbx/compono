"""Select and inspect fields of an Object."""

from collections.abc import Mapping
from typing import Final

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Group,
    Input,
    Js,
    NodeType,
    Output,
    Sockets,
    SocketsContext,
    js_of,
    literal,
)
from compono.graph.sockets import (
    AnyType,
    BooleanType,
    ChoiceType,
    ObjectType,
    SocketType,
    TextType,
)
from compono.graph.values import Value

OBJECT: Final = ObjectType(fields={})
CATEGORY: Final = "Objects"


def _shape(context: SocketsContext) -> ObjectType:
    socket = context.wired.get("object")
    return socket if isinstance(socket, ObjectType) else OBJECT


def _paths(
    socket: ObjectType, parents: tuple[str, ...] = ()
) -> dict[str, tuple[tuple[str, ...], SocketType]]:
    found: dict[str, tuple[tuple[str, ...], SocketType]] = {}
    for name, field in socket.fields.items():
        path = (*parents, name)
        label = ".".join(
            part.replace("\\", "\\\\").replace(".", "\\.") for part in path
        )
        found[label] = (path, field)
        if isinstance(field, ObjectType):
            found.update(_paths(field, path))
    return found


def _get_sockets(context: SocketsContext) -> Sockets:
    shape = _shape(context)
    paths = _paths(shape)
    choice = context.typed.get("field")
    result = (
        paths[choice][1]
        if isinstance(choice, str) and choice in paths and "field" not in context.wired
        else AnyType()
    )
    return Sockets(
        inputs=(
            Input("object", "Object", shape, wire_only=True),
            Input(
                "field",
                "Field",
                ChoiceType(options=tuple(paths)),
                allow_stale_value=True,
            ),
        ),
        outputs=(Output("value", "Value", result),),
    )


def _get(context: EvaluateContext) -> Mapping[str, Value]:
    field = context.inputs["field"]
    source = context.input_sockets[0].type
    if not isinstance(source, ObjectType) or not isinstance(field, str):
        return {"value": None}
    parts, _ = _paths(source).get(field, ((), AnyType()))
    value = context.inputs["object"] if parts else None
    for key in parts:
        value = value.get(key) if isinstance(value, dict) else None
    return {"value": value}


def _get_code(context: CodeContext) -> Mapping[str, Code]:
    source = context.input_sockets[0].type
    paths = (
        {name: path for name, (path, _) in _paths(source).items()}
        if isinstance(source, ObjectType)
        else {}
    )
    write = context.expression_of or js_of
    return {
        "value": Js(
            "((object, field, paths) => { const path = new globalThis.Map(paths).get(field); "
            "if (!path) return null; for (const name of path) { if (!object || !globalThis.Object.hasOwn(object, name)) return null; object = object[name]; } return object ?? null; })"
            f"({write(context.inputs['object']) or 'null'}, {js_of(context.inputs['field'])}, {literal(tuple(paths.items()))})"
        )
    }


GET_FIELD: Final = NodeType(
    type="get-field",
    name="Get Field",
    category=CATEGORY,
    sockets=_get_sockets,
    evaluate=_get,
    code=_get_code,
)


def _has(context: EvaluateContext) -> Mapping[str, Value]:
    source, key = context.inputs["object"], context.inputs["key"]
    return {"has": isinstance(source, dict) and isinstance(key, str) and key in source}


def _has_code(context: CodeContext) -> Mapping[str, Code]:
    write = context.expression_of or js_of
    return {
        "has": Js(
            f"globalThis.Object.hasOwn(({write(context.inputs['object']) or 'null'}) ?? {{}}, ({js_of(context.inputs['key'])}) ?? '')",
            nothing=False,
        )
    }


HAS_FIELD: Final = NodeType(
    type="has-field",
    name="Has Field",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("object", "Object", OBJECT, wire_only=True),
            Input("key", "Key", TextType(), ""),
        ),
        outputs=(Output("has", "Has", BooleanType()),),
    ),
    evaluate=_has,
    code=_has_code,
)


def _pick_sockets(context: SocketsContext) -> Sockets:
    shape = _shape(context)
    selected = {
        value: shape.fields[value]
        for key, value in context.typed.items()
        if key.startswith("fields/")
        and key not in context.wired
        and isinstance(value, str)
        and value in shape.fields
    }
    return Sockets(
        inputs=(Input("object", "Object", shape, wire_only=True),),
        groups=(
            Group(
                "fields",
                "Keep fields",
                ChoiceType(options=tuple(shape.fields)),
                item_label="Field",
                allow_stale_value=True,
            ),
        ),
        outputs=(Output("object", "Object", ObjectType(fields=selected)),),
    )


def _pick(context: EvaluateContext) -> Mapping[str, Value]:
    source = context.inputs["object"]
    if not isinstance(source, dict):
        return {"object": {}}
    return {
        "object": {
            key: source[key]
            for key in context.groups["fields"]
            if isinstance(key, str) and key in source
        }
    }


def _pick_code(context: CodeContext) -> Mapping[str, Code]:
    write = context.expression_of or js_of
    fields = ", ".join(js_of(field) or "null" for field in context.groups["fields"])
    return {
        "object": Js(
            "((object, keys) => globalThis.Object.fromEntries(keys.filter(key => typeof key === 'string' && globalThis.Object.hasOwn(object ?? {}, key)).map(key => [key, object[key]])))"
            f"({write(context.inputs['object']) or 'null'}, [{fields}])",
            nothing=False,
        )
    }


PICK_FIELDS: Final = NodeType(
    type="pick-fields",
    name="Pick Fields",
    category=CATEGORY,
    sockets=_pick_sockets,
    evaluate=_pick,
    code=_pick_code,
)
NODE_TYPES: Final = (GET_FIELD, HAS_FIELD, PICK_FIELDS)
