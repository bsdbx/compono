"""URL encoding and locale-aware plural selection."""

from collections.abc import Mapping
from re import search
from typing import Final
from urllib.parse import quote, unquote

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
    js_of,
    literal,
    number,
    text,
)
from compono.graph.sockets import ChoiceType, NumberType, TextType
from compono.graph.values import Value
from compono.nodes.dates import DEFAULT_LOCALE, _locale

TEXT: Final = TextType()
COUNT: Final = NumberType()
ENDINGS: Final = ("zero", "one", "two", "few", "many", "other")


def _encode(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    try:
        if context.inputs["op"] == "Decode":
            if search(r"%(?![0-9a-fA-F]{2})", source):
                raise ValueError
            result = unquote(source, errors="strict")
        else:
            result = quote(source, safe="-_.!~*'()")
    except ValueError as error:
        raise NodeError("Invalid URL text") from error
    return {"text": result}


def _encode_code(context: CodeContext) -> Mapping[str, Code]:
    op = js_of(context.inputs["op"])
    source = js_of(context.inputs["text"])
    return {
        "text": Js(
            f'((op, value) => op === "Decode" ? globalThis.decodeURIComponent(value ?? "") : globalThis.encodeURIComponent(value ?? ""))({op}, {source})',
            nothing=False,
        )
    }


ENCODE_URL: Final = NodeType(
    type="encode-url",
    name="Encode URL",
    category="Text",
    sockets=lambda _: Sockets(
        inputs=(
            Input(
                "op", "Operation", ChoiceType(options=("Encode", "Decode")), "Encode"
            ),
            Input("text", "Text", TEXT, ""),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=_encode,
    code=_encode_code,
)


def _plural(context: EvaluateContext) -> Mapping[str, Value]:
    locale = _locale(text(context.inputs["locale"]))
    count = abs(number(context.inputs["count"]) or 0)
    rule = (
        locale.ordinal_form if context.inputs["op"] == "Ordinal" else locale.plural_form
    )
    category = rule(count)
    return {"text": text(context.inputs[category]) or text(context.inputs["other"])}


def _plural_code(context: CodeContext) -> Mapping[str, Code]:
    args = ", ".join(
        js_of(context.inputs[key]) or "null"
        for key in ("op", "count", "locale", *ENDINGS)
    )
    return {
        "text": Js(
            "((op, count, locale, zero, one, two, few, many, other) => { "
            f"const fallback = {literal(DEFAULT_LOCALE)}; "
            'const options = {type: op === "Ordinal" ? "ordinal" : "cardinal", maximumFractionDigits: 20}; '
            'const requested = locale?.trim().replaceAll("_", "-").split(/-[a-zA-Z0-9]-/u, 1)[0] || fallback; '
            "let rules; try { rules = new globalThis.Intl.PluralRules(globalThis.Intl.PluralRules.supportedLocalesOf(requested)[0] ?? fallback, options); } "
            "catch { rules = new globalThis.Intl.PluralRules(fallback, options); } "
            'return ({zero, one, two, few, many, other})[rules.select(count ?? 0)] || other || ""; '
            f"}})({args})",
            nothing=False,
        )
    }


PLURAL: Final = NodeType(
    type="plural",
    name="Plural",
    category="Text",
    sockets=lambda _: Sockets(
        inputs=(
            Input(
                "op", "Mode", ChoiceType(options=("Cardinal", "Ordinal")), "Cardinal"
            ),
            Input("count", "Count", COUNT, 1),
            Input("locale", "Locale", TEXT, ""),
            *(Input(category, category.capitalize(), TEXT, "") for category in ENDINGS),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    evaluate=_plural,
    code=_plural_code,
)
NODE_TYPES: Final = (ENCODE_URL, PLURAL)
