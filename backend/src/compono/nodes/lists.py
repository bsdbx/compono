"""Build, inspect, and transform lists."""

from collections.abc import Mapping
from datetime import datetime
from math import isfinite
from typing import Final

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Group,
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
    literal,
    number,
)
from compono.graph.sockets import (
    AnyType,
    BooleanType,
    ChoiceType,
    DateType,
    ElementType,
    ListType,
    NothingType,
    NumberType,
    ObjectType,
    SocketType,
    TextType,
    accepts,
    common_type,
)
from compono.graph.values import Element, Value
from compono.nodes.dates import JS_READ_DATE

CATEGORY: Final = "Lists"
ANY: Final = AnyType()
ANY_LIST: Final = ListType(item=ANY)
INTEGER: Final = NumberType(integer=True)
MAX_RANGE: Final = 10_000
MAX_SAFE_INTEGER: Final = 2**53 - 1


def items(value: Value) -> tuple[Value, ...]:
    if value is None:
        return ()
    if isinstance(value, tuple):
        return value
    raise NodeError("Expected a List")


def _list_type(context: SocketsContext, name: str = "list") -> ListType:
    incoming = context.wired.get(name)
    return incoming if isinstance(incoming, ListType) else ANY_LIST


def _number(value: Value, default: int = 0) -> int:
    numeric = number(value)
    if numeric is None:
        return default
    if numeric % 1 or abs(numeric) > MAX_SAFE_INTEGER:
        raise NodeError(
            "Expected a whole number within JavaScript’s safe integer range"
        )
    return int(numeric)


def _args(context: CodeContext, *names: str) -> str:
    write = context.expression_of or js_of
    return ", ".join(write(context.inputs[name]) or "null" for name in names)


ITEM_TYPES: Final[Mapping[str, SocketType]] = {
    "Text": TextType(),
    "Decimal": NumberType(),
    "Integer": INTEGER,
    "Boolean": BooleanType(),
    "Date": DateType(),
    "Object": ObjectType(fields={}),
    "Element": ElementType(),
}


def _make_sockets(context: SocketsContext) -> Sockets:
    chosen = context.properties.get("item_type")
    explicit = ITEM_TYPES.get(chosen) if isinstance(chosen, str) else None
    wired = (
        socket
        for name, socket in context.wired.items()
        if name.startswith("items/") and not isinstance(socket, NothingType | AnyType)
    )
    typed_text = any(
        name.startswith("items/") and isinstance(value, str)
        for name, value in context.typed.items()
    )
    item = explicit or next(wired, TextType() if typed_text else ANY)
    if explicit is None:
        for socket in wired:
            if accepts(socket, item) and not accepts(item, socket):
                item = socket
    # Keep the actual Object fields when the selected kind only names an Object.
    if isinstance(explicit, ObjectType):
        incoming = next(
            (
                value
                for value in context.wired.values()
                if isinstance(value, ObjectType)
            ),
            None,
        )
        if incoming is not None:
            item = incoming
    return Sockets(
        groups=(Group("items", "Items", item, item_label="Item"),),
        outputs=(Output("list", "List", ListType(item=item)),),
    )


def _make_code(context: CodeContext) -> Mapping[str, Code]:
    write = context.expression_of or js_of
    values = [item for item in context.groups["items"] if item is not None]
    written = ", ".join(write(value) or "null" for value in values)
    guard = (
        ".filter((item) => item != null)"
        if any(isinstance(value, Js) and value.may_be_nothing for value in values)
        else ""
    )
    return {"list": Js(f"[{written}]{guard}", nothing=False)}


LIST: Final = NodeType(
    type="list",
    name="List",
    category=CATEGORY,
    sockets=_make_sockets,
    properties=(
        Property(
            "item_type", "Item type", ChoiceType(options=("Auto", *ITEM_TYPES)), "Auto"
        ),
    ),
    evaluate=lambda context: {
        "list": tuple(item for item in context.groups["items"] if item is not None)
    },
    code=_make_code,
)


def _range(context: EvaluateContext) -> Mapping[str, Value]:
    start = _number(context.inputs["start"])
    end = _number(context.inputs["end"], 5)
    step = _number(context.inputs["step"], 1)
    if step == 0:
        raise NodeError("Range Step must not be zero")
    distance = end - start if step > 0 else start - end
    if distance > MAX_RANGE * abs(step):
        raise NodeError(f"Range can produce up to {MAX_RANGE} items")
    return {"list": tuple(range(start, end, step))}


def _range_code(context: CodeContext) -> Mapping[str, Code]:
    args = _args(context, "start", "end", "step")
    code = (
        "((start, end, step) => { start ??= 0; end ??= 5; step ??= 1; "
        'if (![start, end, step].every(globalThis.Number.isSafeInteger)) throw new RangeError("Expected whole numbers within the safe integer range"); '
        'if (step === 0) throw new RangeError("Range Step must not be zero"); '
        "const list = []; for (let item = start; step > 0 ? item < end : item > end; item += step) { "
        f'if (list.length === {MAX_RANGE}) throw new RangeError("Range can produce up to {MAX_RANGE} items"); '
        f"list.push(item); }} return list; }})({args})"
    )
    return {"list": Js(code, nothing=False)}


RANGE: Final = NodeType(
    type="range",
    name="Range",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("start", "Start", INTEGER, 0),
            Input("end", "End", INTEGER, 5),
            Input("step", "Step", INTEGER, 1),
        ),
        outputs=(Output("list", "List", ListType(item=INTEGER)),),
    ),
    evaluate=_range,
    code=_range_code,
)


def _list_input(context: SocketsContext) -> Input:
    return Input("list", "List", _list_type(context), wire_only=True)


LIST_LENGTH: Final = NodeType(
    type="list-length",
    name="List Length",
    category=CATEGORY,
    sockets=lambda context: Sockets(
        inputs=(_list_input(context),), outputs=(Output("length", "Length", INTEGER),)
    ),
    evaluate=lambda context: {"length": len(items(context.inputs["list"]))},
    code=lambda context: {
        "length": Js(f"({_args(context, 'list')} ?? []).length", nothing=False)
    },
)


def _get(context: EvaluateContext) -> Mapping[str, Value]:
    values = items(context.inputs["list"])
    index = _number(context.inputs["index"])
    return {"item": values[index] if 0 <= index < len(values) else None}


GET_ITEM: Final = NodeType(
    type="get-item",
    name="Get Item",
    category=CATEGORY,
    sockets=lambda context: Sockets(
        inputs=(_list_input(context), Input("index", "Index", INTEGER, 0)),
        outputs=(Output("item", "Item", _list_type(context).item),),
    ),
    evaluate=_get,
    code=lambda context: {
        "item": Js(
            f"((list, index) => list?.[index ?? 0] ?? null)({_args(context, 'list', 'index')})"
        )
    },
)


def _slice(context: EvaluateContext) -> Mapping[str, Value]:
    start = _number(context.inputs["start"])
    end = context.inputs["end"]
    return {
        "list": items(context.inputs["list"])[
            start : None if end is None else _number(end)
        ]
    }


SLICE_LIST: Final = NodeType(
    type="slice-list",
    name="Slice List",
    category=CATEGORY,
    sockets=lambda context: Sockets(
        inputs=(
            _list_input(context),
            Input("start", "Start", INTEGER, 0),
            Input("end", "End", INTEGER),
        ),
        outputs=(Output("list", "List", _list_type(context)),),
    ),
    evaluate=_slice,
    code=lambda context: {
        "list": Js(
            f"((list, start, end) => (list ?? []).slice(start ?? 0, end ?? undefined))({_args(context, 'list', 'start', 'end')})",
            nothing=False,
        )
    },
)


def _concat_sockets(context: SocketsContext) -> Sockets:
    first, second = (_list_type(context, name) for name in ("a", "b"))
    matched = (
        common_type(first.item, second.item)
        if "a" in context.wired and "b" in context.wired
        else _list_type(context, "a" if "a" in context.wired else "b").item
    )
    return Sockets(
        inputs=(
            Input("a", "A", first, wire_only=True),
            Input("b", "B", second, wire_only=True),
        ),
        outputs=(Output("list", "List", ListType(item=matched)),),
    )


CONCAT_LISTS: Final = NodeType(
    type="concat-lists",
    name="Concat Lists",
    category=CATEGORY,
    sockets=_concat_sockets,
    evaluate=lambda context: {
        "list": items(context.inputs["a"]) + items(context.inputs["b"])
    },
    code=lambda context: {
        "list": Js(
            f"((a, b) => [...(a ?? []), ...(b ?? [])])({_args(context, 'a', 'b')})",
            nothing=False,
        )
    },
)


def _field(context: SocketsContext) -> Input | None:
    item = _list_type(context).item
    if isinstance(item, ObjectType) and item.fields:
        return Input(
            "field",
            "Field",
            ChoiceType(options=tuple(item.fields)),
            next(iter(item.fields)),
            allow_stale_value=True,
        )
    return None


def _project(value: Value, field: Value) -> Value:
    if isinstance(field, str):
        return value.get(field) if isinstance(value, dict) else None
    return value


JS_PROJECT: Final = (
    'const read = (item) => typeof field !== "string" ? item : '
    "item != null && globalThis.Object.hasOwn(item, field) ? item[field] : null; "
)

JS_DATE_KEY: Final = (
    "const dateKey = (value) => { "
    + JS_READ_DATE
    + "const date = read(value); if (!date) return null; "
    'const fraction = typeof value === "string" ? /:[0-9]{2}\\.([0-9]+)/u.exec(value)?.[1] : ""; '
    'return date.toISOString().slice(0, -1) + (fraction ?? "").padEnd(6, "0").slice(3, 6); }; '
)


def _date_projection(context: CodeContext) -> str:
    source = next(
        (socket.type for socket in context.input_sockets if socket.id == "list"), None
    )
    if isinstance(source, ListType):
        if isinstance(source.item, DateType):
            return "true"
        if isinstance(source.item, ObjectType):
            dates = tuple(
                name
                for name, kind in source.item.fields.items()
                if isinstance(kind, DateType)
            )
            if dates:
                return f"{literal(dates)}.includes(field)"
    return "false"


def _map_sockets(context: SocketsContext) -> Sockets:
    field = _field(context)
    source = _list_type(context).item
    chosen = (
        context.wired_values.get("field")
        or context.typed.get("field")
        or (field.default if field else None)
    )
    item = (
        source.fields.get(chosen, ANY)
        if isinstance(source, ObjectType)
        and isinstance(chosen, str)
        and "field" not in context.wired
        else ANY
    )
    return Sockets(
        inputs=(
            Input(
                "list",
                "List",
                ListType(
                    item=source
                    if isinstance(source, ObjectType)
                    else ObjectType(fields={})
                ),
                wire_only=True,
            ),
            *((field,) if field else ()),
        ),
        outputs=(Output("list", "List", ListType(item=item)),),
    )


def _map(context: EvaluateContext) -> Mapping[str, Value]:
    field = context.inputs.get("field")
    return {
        "list": tuple(_project(item, field) for item in items(context.inputs["list"]))
        if field is not None
        else ()
    }


def _map_code(context: CodeContext) -> Mapping[str, Code]:
    if "field" not in context.inputs:
        return {"list": ()}
    return {
        "list": Js(
            "((list, field) => { "
            + JS_PROJECT
            + f"return field == null ? [] : (list ?? []).map(read); }})({_args(context, 'list', 'field')})",
            nothing=False,
        )
    }


MAP: Final = NodeType(
    type="map",
    name="Map",
    category=CATEGORY,
    sockets=_map_sockets,
    evaluate=_map,
    code=_map_code,
)

FILTER_MODES: Final = (
    "Is present",
    "Is truthy",
    "Equals",
    "Does not equal",
    "Contains text",
)
FILTER_OP: Final = Input(
    "op", "Check", ChoiceType(options=FILTER_MODES), FILTER_MODES[0]
)


def _filter_sockets(context: SocketsContext, find: bool = False) -> Sockets:
    source = _list_type(context)
    field = _field(context)
    mode = context.wired_values.get("op") or context.typed.get("op")
    selected = (
        context.wired_values.get("field")
        or context.typed.get("field")
        or (field.default if field else None)
    )
    check = (
        source.item.fields.get(selected, ANY)
        if isinstance(source.item, ObjectType) and isinstance(selected, str)
        else source.item
    )
    match_value = Input(
        "value",
        "Match",
        TextType() if mode == "Contains text" else check,
        allow_stale_value=True,
    )
    compare = mode in ("Equals", "Does not equal", "Contains text")
    return Sockets(
        inputs=(
            FILTER_OP,
            _list_input(context),
            *((field,) if field else ()),
            *((match_value,) if compare else ()),
        ),
        inactive_inputs=() if compare else (match_value,),
        outputs=(
            Output("item", "Item", source.item),
            Output("index", "Index", INTEGER),
            Output("found", "Found", BooleanType()),
        )
        if find
        else (Output("list", "List", source),),
    )


def _matches(value: Value, expected: Value) -> bool:
    if isinstance(value, (dict, tuple, Element)) or isinstance(
        expected, (dict, tuple, Element)
    ):
        return False
    if isinstance(value, bool) != isinstance(expected, bool):
        return False
    return value == expected


def _filter(context: EvaluateContext, find: bool = False) -> Mapping[str, Value]:
    field = context.inputs.get("field")
    mode = context.inputs["op"]
    expected = context.inputs.get("value")

    def include(item: Value) -> bool:
        value = _project(item, field)
        if mode == "Is truthy":
            return isinstance(value, dict | tuple) or bool(value)
        if mode == "Equals":
            return _matches(value, expected)
        if mode == "Does not equal":
            return not _matches(value, expected)
        if mode == "Contains text":
            return isinstance(value, str) and (
                expected is None
                or isinstance(expected, str)
                and expected.lower() in value.lower()
            )
        return value is not None

    values = items(context.inputs["list"])
    if find:
        index = next((index for index, item in enumerate(values) if include(item)), -1)
        return {
            "index": index,
            "item": values[index] if index >= 0 else None,
            "found": index >= 0,
        }
    return {"list": tuple(filter(include, values))}


def _filter_code(context: CodeContext, find: bool = False) -> Mapping[str, Code]:
    mode = context.inputs["op"]
    field = js_of(context.inputs.get("field"))
    value = context.inputs.get("value")
    if (
        isinstance(mode, Js)
        and "value" not in context.inputs
        and context.inactive_input
    ):
        value = context.inactive_input("value")
    args = f"{_args(context, 'list', 'op')}, {field}, {js_of(value) or 'null'}"
    date = _date_projection(context)
    scalar_equal = 'typeof value !== "object" && typeof expected !== "object" && value === expected'
    equality = (
        scalar_equal
        if date == "false"
        else f"{date} ? dateKey(value) === dateKey(expected) : {scalar_equal}"
    )
    search = "findIndex" if find else "filter"
    code = (
        "((list, op, field, expected) => { "
        + JS_PROJECT
        + (JS_DATE_KEY if date != "false" else "")
        + f"list ??= []; const result = list.{search}((item) => {{ const value = read(item) ?? null; "
        'if (op === "Is truthy") return !!value; expected ??= null; '
        'if (op === "Contains text") return typeof value === "string" && value.toLowerCase().includes((expected ?? "").toLowerCase()); '
        f"const equal = value == null || expected == null ? value === expected : {equality}; "
        'return op === "Equals" ? equal : op === "Does not equal" ? !equal : value != null; '
        "}); "
        + (
            "return {item: list[result] ?? null, index: result, found: result >= 0}; "
            if find
            else "return result; "
        )
        + f"}})({args})"
    )
    if find:
        return {
            key: Js(f"{code}.{key}", nothing=key == "item")
            for key in ("item", "index", "found")
        }
    return {"list": Js(code, nothing=False)}


FILTER: Final = NodeType(
    type="filter",
    name="Filter",
    category=CATEGORY,
    sockets=_filter_sockets,
    evaluate=_filter,
    code=_filter_code,
)


SORT_ORDER: Final = Input(
    "order", "Order", ChoiceType(options=("Ascending", "Descending")), "Ascending"
)


def _sort_sockets(context: SocketsContext) -> Sockets:
    field = _field(context)
    return Sockets(
        inputs=(SORT_ORDER, _list_input(context), *((field,) if field else ())),
        outputs=(Output("list", "List", _list_type(context)),),
    )


type _SortKey = tuple[int, float, bytes]


def _sort_key(value: Value) -> _SortKey:
    if isinstance(value, int | float):
        return (0, float(value), b"")
    if isinstance(value, str):
        return (1, 0, value.encode("utf-16-be", errors="surrogatepass"))
    if isinstance(value, datetime):
        return (2, 0, value.isoformat(timespec="microseconds").encode("ascii"))
    return (3, 0, b"")


def _sort(context: EvaluateContext) -> Mapping[str, Value]:
    field = context.inputs.get("field")
    ordered = [
        (_sort_key(_project(item, field)), item)
        for item in items(context.inputs["list"])
    ]

    def key(pair: tuple[_SortKey, Value]) -> _SortKey:
        return pair[0]

    known = sorted(
        (pair for pair in ordered if pair[0][0] < 3),
        key=key,
        reverse=context.inputs["order"] == "Descending",
    )
    return {
        "list": tuple(
            item for _, item in (*known, *(pair for pair in ordered if pair[0][0] == 3))
        )
    }


def _sort_code(context: CodeContext) -> Mapping[str, Code]:
    field = js_of(context.inputs.get("field"))
    date = _date_projection(context)
    key = (
        "read"
        if date == "false"
        else f"((item) => {date} ? dateKey(read(item)) : read(item))"
    )
    code = (
        "((list, order, field) => { "
        + JS_PROJECT
        + (JS_DATE_KEY if date != "false" else "")
        + f"const key = {key}; "
        + 'const rank = (value) => typeof value === "number" || typeof value === "boolean" ? 0 : typeof value === "string" ? 1 : 2; '
        'const direction = order === "Descending" ? -1 : 1; '
        "return [...(list ?? [])].sort((a, b) => { const x = key(a), y = key(b); const i = rank(x), j = rank(y); "
        "if (i === 2 || j === 2) return i - j; return direction * (i - j || (x > y ? 1 : x < y ? -1 : 0)); }); "
        f"}})({_args(context, 'list', 'order')}, {field})"
    )
    return {"list": Js(code, nothing=False)}


SORT: Final = NodeType(
    type="sort",
    name="Sort",
    category=CATEGORY,
    sockets=_sort_sockets,
    evaluate=_sort,
    code=_sort_code,
)


FIND_ITEM: Final = NodeType(
    type="find-item",
    name="Find Item",
    category=CATEGORY,
    sockets=lambda context: _filter_sockets(context, find=True),
    evaluate=lambda context: _filter(context, find=True),
    code=lambda context: _filter_code(context, find=True),
)


def _aggregate(context: EvaluateContext) -> Mapping[str, Value]:
    values = [
        float(value)
        for item in items(context.inputs["list"])
        if (value := number(item)) is not None
    ]
    mode = context.inputs["op"]
    if not values:
        return {"result": 0 if mode == "Sum" else None}
    result = (
        min(values) if mode == "Min" else max(values) if mode == "Max" else _sum(values)
    )
    if mode == "Average":
        result /= len(values)
    if not isfinite(result):
        raise NodeError("Aggregate needs a finite result")
    return {"result": result}


def _sum(values: list[float]) -> float:
    # Use the same accumulation order as the JavaScript exporter.
    result = 0.0
    for value in values:
        result += value
    return result


def _aggregate_code(context: CodeContext) -> Mapping[str, Code]:
    return {
        "result": Js(
            "((list, mode) => { let count = 0, result = 0; "
            "for (const value of list ?? []) { if (value == null) continue; "
            'if (mode === "Min") result = count ? globalThis.Math.min(result, value) : value; '
            'else if (mode === "Max") result = count ? globalThis.Math.max(result, value) : value; '
            "else result += value; count += 1; } "
            'if (!count && mode !== "Sum") return null; if (mode === "Average") result /= count; '
            'if (!globalThis.Number.isFinite(result)) throw new RangeError("Aggregate needs a finite result"); '
            f"return result; }})({_args(context, 'list', 'op')})"
        )
    }


AGGREGATE: Final = NodeType(
    type="aggregate",
    name="Aggregate",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input(
                "op",
                "Operation",
                ChoiceType(options=("Sum", "Average", "Min", "Max")),
                "Sum",
            ),
            Input("list", "List", ListType(item=NumberType()), wire_only=True),
        ),
        outputs=(Output("result", "Result", NumberType()),),
    ),
    evaluate=_aggregate,
    code=_aggregate_code,
)


def _render_list(context: EvaluateContext) -> Mapping[str, Value]:
    return {
        "element": Element(
            "",
            children=tuple(
                item
                for item in items(context.inputs["list"])
                if isinstance(item, Element)
            ),
        )
    }


def _render_list_code(context: CodeContext) -> Mapping[str, Code]:
    value = context.inputs["list"]
    if isinstance(value, Js):
        return {"element": Jsx("", children=(value,))}
    return {
        "element": Jsx(
            "",
            children=tuple(item for item in items(value) if isinstance(item, Element))
            if isinstance(value, tuple)
            else (),
        )
    }


RENDER_LIST: Final = NodeType(
    type="render-list",
    name="Render List",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(Input("list", "List", ListType(item=ElementType()), wire_only=True),),
        outputs=(Output("element", "Element", ElementType()),),
    ),
    evaluate=_render_list,
    code=_render_list_code,
)

NODE_TYPES: Final = (
    LIST,
    RANGE,
    LIST_LENGTH,
    GET_ITEM,
    SLICE_LIST,
    CONCAT_LISTS,
    MAP,
    FILTER,
    SORT,
    FIND_ITEM,
    AGGREGATE,
    RENDER_LIST,
)
