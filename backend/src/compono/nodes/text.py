"""Nodes that work with text."""

from collections.abc import Callable, Mapping
from typing import Final

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Group,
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
    literal,
    number,
    text,
)
from compono.graph.sockets import (
    AnyType,
    BooleanType,
    ChoiceType,
    NumberType,
    TextType,
)
from compono.graph.values import JS_WHITESPACE, Value
from compono.nodes._number_format import FORMAT_NUMBER
from compono.nodes._patterns import PATTERN, REPLACE

CATEGORY: Final = "Text"
TEXT: Final = TextType()


def _join(context: EvaluateContext) -> Mapping[str, Value]:
    separator = text(context.inputs["separator"])
    items = (text(item) for item in context.groups["items"] if item is not None)
    return {"text": separator.join(items)}


def _text_expression(value: Code) -> str:
    if isinstance(value, Js):
        return expression(value)
    if value is None or isinstance(value, str):
        return literal(text(value))
    raise NodeError("Expected Text")


def _join_code(context: CodeContext) -> Mapping[str, Code]:
    items = [item for item in context.groups["items"] if item is not None]
    if not items:
        return {"text": ""}

    separator = context.inputs["separator"]
    glue = _text_expression(separator)
    if isinstance(separator, Js) and separator.may_be_nothing:
        glue = f'({glue} ?? "")'
    values = f"[{', '.join(map(_text_expression, items))}]"
    if any(isinstance(item, Js) and item.may_be_nothing for item in items):
        values += ".filter((item) => item != null)"
    return {"text": Js(f"{values}.join({glue})", nothing=False)}


JOIN: Final = NodeType(
    type="join",
    name="Join",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(Input("separator", "Separator", TEXT, ""),),
        groups=(Group("items", "Items", TEXT, item_label="Item"),),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=_join,
    code=_join_code,
)


def _characters(value: Code) -> str:
    """Spread a string so JavaScript indexes the same code points as Python."""
    written = _text_expression(value)
    if isinstance(value, Js) and value.may_be_nothing:
        written = f'({written}) ?? ""'
    return f"[...({written})]"


def _length_code(context: CodeContext) -> Mapping[str, Code]:
    value = context.inputs["text"]
    if isinstance(value, Js):
        return {"length": Js(f"{_characters(value)}.length", nothing=False)}
    if value is None or isinstance(value, str):
        return {"length": len(text(value))}
    raise NodeError("Text Length needs a Text input")


TEXT_LENGTH: Final = NodeType(
    type="text-length",
    name="Text Length",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(Input("text", "Text", TEXT, ""),),
        outputs=(Output("length", "Length", NumberType(integer=True, minimum=0)),),
    ),
    evaluate=lambda context: {"length": len(text(context.inputs["text"]))},
    code=_length_code,
)


def _index(value: Code) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise NodeError("Start and End need whole numbers")


def _slice(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    start = _index(context.inputs["start"])
    end = _index(context.inputs["end"])
    return {"text": source[start:end]}


def _slice_code(context: CodeContext) -> Mapping[str, Code]:
    characters = _characters(context.inputs["text"])
    start = context.inputs["start"]
    end = context.inputs["end"]
    bounds = expression(start) if isinstance(start, Js) else literal(_index(start) or 0)
    if isinstance(end, Js):
        stop = expression(end)
        if end.may_be_nothing:
            stop = f"(({stop}) ?? void 0)"
        bounds += f", {stop}"
    elif end is not None:
        bounds += f", {literal(_index(end))}"

    return {"text": Js(f'{characters}.slice({bounds}).join("")', nothing=False)}


SLICE: Final = NodeType(
    type="slice",
    name="Slice",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("text", "Text", TEXT, ""),
            Input("start", "Start", NumberType(integer=True), 0),
            Input("end", "End", NumberType(integer=True)),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=_slice,
    code=_slice_code,
)

type TextModes = Mapping[str, tuple[Callable[[str], str], str]]

CASE_MODES: Final[TextModes] = {
    "Upper": (str.upper, ".toUpperCase()"),
    "Lower": (str.lower, ".toLowerCase()"),
    "Capitalize first": (
        lambda value: value[:1].upper() + value[1:],
        ".replace(/^./su, (first) => first.toUpperCase())",
    ),
}


def _text_mode(value: Code, modes: TextModes) -> str:
    return value if isinstance(value, str) and value in modes else next(iter(modes))


def _apply_mode(context: EvaluateContext, modes: TextModes) -> Mapping[str, Value]:
    transform, _ = modes[_text_mode(context.inputs["op"], modes)]
    return {"text": transform(text(context.inputs["text"]))}


def _mode_code(context: CodeContext, modes: TextModes) -> Mapping[str, Code]:
    value = context.inputs["text"]
    source = _text_expression(value)
    if isinstance(value, Js) and value.may_be_nothing:
        source = f'({source}) ?? ""'
    mode = context.inputs["op"]
    if isinstance(mode, Js):
        default = next(iter(modes))
        checks = " ".join(
            f"mode === {literal(name)} ? value{suffix} :"
            for name, (_, suffix) in modes.items()
            if name != default
        )
        written = (
            f"((mode, value) => {checks} value{modes[default][1]})"
            f"({expression(mode)}, {source})"
        )
    else:
        written = f"({source}){modes[_text_mode(mode, modes)][1]}"
    return {"text": Js(written, nothing=False)}


CASE: Final = NodeType(
    type="case",
    name="Case",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("op", "Case", ChoiceType(options=tuple(CASE_MODES)), "Upper"),
            Input("text", "Text", TEXT, ""),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=lambda context: _apply_mode(context, CASE_MODES),
    code=lambda context: _mode_code(context, CASE_MODES),
)

TRIM_MODES: Final[TextModes] = {
    "Both": (lambda value: value.strip(JS_WHITESPACE), ".trim()"),
    "Start": (lambda value: value.lstrip(JS_WHITESPACE), ".trimStart()"),
    "End": (lambda value: value.rstrip(JS_WHITESPACE), ".trimEnd()"),
}

TRIM: Final = NodeType(
    type="trim",
    name="Trim",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("op", "Side", ChoiceType(options=tuple(TRIM_MODES)), "Both"),
            Input("text", "Text", TEXT, ""),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=lambda context: _apply_mode(context, TRIM_MODES),
    code=lambda context: _mode_code(context, TRIM_MODES),
)

MAX_PAD_LENGTH: Final = 100_000
PAD_LENGTH_ERROR: Final = f"Length must be a whole number from 0 to {MAX_PAD_LENGTH}"
PAD_SIDES: Final = ChoiceType(options=("Start", "End"))


def _pad(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    fill = text(context.inputs["fill"])
    length = number(context.inputs["length"]) or 0
    if not 0 <= length <= MAX_PAD_LENGTH or length % 1 != 0:
        raise NodeError(PAD_LENGTH_ERROR)

    missing = int(length) - len(source)
    if missing <= 0 or not fill:
        return {"text": source}

    copies, tail = divmod(missing, len(fill))
    padding = fill * copies + fill[:tail]
    return {
        "text": source + padding if context.inputs["op"] == "End" else padding + source
    }


def _pad_code(context: CodeContext) -> Mapping[str, Code]:
    source = _text_expression(context.inputs["text"])
    fill = _text_expression(context.inputs["fill"])
    length = context.inputs["length"]
    target = (
        expression(length) if isinstance(length, Js) else literal(_index(length) or 0)
    )
    side = context.inputs["op"]
    at_end = (
        f'{expression(side)} === "End"'
        if isinstance(side, Js)
        else literal(side == "End")
    )

    # Count and slice by code point, as Text Length and Slice do.
    written = (
        '((value, length, fill, atEnd) => { value ??= ""; length ??= 0; fill ??= ""; '
        f"if (length < 0 || length > {MAX_PAD_LENGTH} || length % 1 !== 0) "
        f"throw new RangeError({literal(PAD_LENGTH_ERROR)}); "
        "const missing = length - [...value].length; "
        'if (missing <= 0 || fill === "") return value; '
        "const characters = [...fill]; const tail = missing % characters.length; "
        'const padding = fill.repeat((missing - tail) / characters.length) + characters.slice(0, tail).join(""); '
        "return atEnd ? value + padding : padding + value; "
        f"}})({source}, {target}, {fill}, {at_end})"
    )
    return {"text": Js(written, nothing=False)}


PAD: Final = NodeType(
    type="pad",
    name="Pad",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("op", "Side", PAD_SIDES, "Start"),
            Input("text", "Text", TEXT, ""),
            Input(
                "length",
                "Length",
                NumberType(integer=True, minimum=0, maximum=MAX_PAD_LENGTH),
                0,
            ),
            Input("fill", "Fill", TEXT, " "),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=_pad,
    code=_pad_code,
)

TEXT_LIMIT: Final = 100_000
REPEAT_COUNT_ERROR: Final = f"Count must be a whole number from 0 to {TEXT_LIMIT}"
REPEAT_RESULT_ERROR: Final = f"Repeat can produce up to {TEXT_LIMIT} characters"


def _repeat(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    count = number(context.inputs["count"])
    if count is None:
        count = 1
    if not 0 <= count <= TEXT_LIMIT or count % 1:
        raise NodeError(REPEAT_COUNT_ERROR)
    if len(source) * count > TEXT_LIMIT:
        raise NodeError(REPEAT_RESULT_ERROR)
    return {"text": source * int(count)}


def _repeat_code(context: CodeContext) -> Mapping[str, Code]:
    source = _text_expression(context.inputs["text"])
    count = js_of(context.inputs["count"])
    written = (
        '((value, count) => { value ??= ""; count ??= 1; '
        f"if (!(count >= 0 && count <= {TEXT_LIMIT}) || count % 1 !== 0) "
        f"throw new RangeError({literal(REPEAT_COUNT_ERROR)}); "
        f"if ([...value].length * count > {TEXT_LIMIT}) "
        f"throw new RangeError({literal(REPEAT_RESULT_ERROR)}); "
        f"return value.repeat(count); }})({source}, {count})"
    )
    return {"text": Js(written, nothing=False)}


REPEAT: Final = NodeType(
    type="repeat",
    name="Repeat",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("text", "Text", TEXT, ""),
            Input(
                "count",
                "Count",
                NumberType(integer=True, minimum=0, maximum=TEXT_LIMIT),
                1,
            ),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=_repeat,
    code=_repeat_code,
)

SEARCH_MODES: Final = ChoiceType(
    options=("Includes", "Starts with", "Ends with", "Index of")
)
INDEX: Final = Output("result", "Index", NumberType(integer=True, minimum=-1))
FOUND: Final = Output("result", "Found", BooleanType())
SEARCH_INPUTS: Final = (
    Input("text", "Text", TEXT, ""),
    Input("search", "Search", TEXT, ""),
)


def _search_sockets(context: SocketsContext) -> Sockets:
    mode = context.wired_values.get("op", context.properties.get("op"))
    selector = context.wired.get("op")
    output = INDEX if mode == "Index of" else FOUND
    if isinstance(selector, AnyType) or (
        isinstance(selector, ChoiceType)
        and any(
            (option == "Index of") != (output == INDEX)
            for option in (*selector.options, context.properties.get("op"))
        )
    ):
        output = Output("result", "Result", AnyType())
    return Sockets(inputs=SEARCH_INPUTS, outputs=(output,))


def _search(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    needle = text(context.inputs["search"])
    match context.properties["op"]:
        case "Index of":
            return {"result": source.find(needle)}
        case "Starts with":
            return {"result": source.startswith(needle)}
        case "Ends with":
            return {"result": source.endswith(needle)}
        case _:
            return {"result": needle in source}


def _search_code(context: CodeContext) -> Mapping[str, Code]:
    source = _text_expression(context.inputs["text"])
    needle = _text_expression(context.inputs["search"])
    mode = js_of(context.properties["op"])
    written = (
        '((value, search, mode) => { value ??= ""; search ??= ""; '
        'if (mode === "Starts with") return value.startsWith(search); '
        'if (mode === "Ends with") return value.endsWith(search); '
        'if (mode !== "Index of") return value.includes(search); '
        "const index = value.indexOf(search); "
        "return index === -1 ? -1 : [...value.slice(0, index)].length; "
        f"}})({source}, {needle}, {mode})"
    )
    return {"result": Js(written, nothing=False)}


SEARCH: Final = NodeType(
    type="search",
    name="Search",
    category=CATEGORY,
    sockets=_search_sockets,
    properties=(Property("op", "Operation", SEARCH_MODES, "Includes"),),
    evaluate=_search,
    code=_search_code,
)


NODE_TYPES: Final = (
    JOIN,
    TEXT_LENGTH,
    SLICE,
    CASE,
    TRIM,
    PAD,
    REPEAT,
    SEARCH,
    REPLACE,
    PATTERN,
    FORMAT_NUMBER,
)
