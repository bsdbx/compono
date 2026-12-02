"""Number formatting for the preview and the exported component."""

import json
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal, localcontext
from functools import cache
from typing import Final
from unicodedata import category

from babel.numbers import get_currency_precision, get_currency_symbol, list_currencies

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
    literal,
    number,
    text,
)
from compono.graph.sockets import ChoiceType, NumberType, TextType
from compono.graph.values import JS_WHITESPACE, Value

TEXT: Final = TextType()
MODES: Final = ChoiceType(options=("Decimal", "Currency", "Percent", "Compact"))
CURRENCY: Final = Input("currency", "Currency", TEXT, "USD")
CURRENCY_ERROR: Final = "Currency needs a three-letter code, such as USD"
NUMBER_ERROR: Final = "Format Number needs a finite number"
SUFFIXES: Final = ("", "K", "M", "B", "T")


def _sockets(context: SocketsContext) -> Sockets:
    mode = context.wired_values.get("mode") or context.typed.get("mode")
    inputs = (
        Input("mode", "Format", MODES, "Decimal"),
        Input("number", "Number", NumberType(), 0),
    )
    return Sockets(
        inputs=(*inputs, CURRENCY) if mode == "Currency" else inputs,
        inactive_inputs=() if mode == "Currency" else (CURRENCY,),
        outputs=(Output("text", "Text", TEXT),),
    )


def _trim_fraction(written: str) -> str:
    return written.rstrip("0").rstrip(".") if "." in written else written


def _compact(value: Decimal) -> str:
    scale = min(max(0, value.adjusted() // 3), len(SUFFIXES) - 1)
    scaled = value.scaleb(-3 * scale).quantize(Decimal("0.1"))
    if scaled.copy_abs() >= 1000 and scale < len(SUFFIXES) - 1:
        scale += 1
        scaled = value.scaleb(-3 * scale).quantize(Decimal("0.1"))
    return f"{_trim_fraction(format(scaled, 'f'))}{SUFFIXES[scale]}"


def _currency_format(code: str) -> tuple[str, int]:
    symbol = get_currency_symbol(code, locale="en_US")
    space = "\u00a0" if not category(symbol[-1]).startswith("S") else ""
    return symbol + space, get_currency_precision(code)


@cache  # type: ignore[misc]  # Typeshed's cache decorator has an Any signature.
def _currency_data() -> str:
    # Export only the currency formats that differ from a code with two decimal places.
    data: dict[str, tuple[str, int]] = {}
    for code in sorted(list_currencies()):
        prefix, digits = _currency_format(code)
        if prefix != f"{code}\u00a0" or digits != 2:
            data[code] = (prefix, digits)
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


def _currency_code(value: Code) -> str:
    if isinstance(value, Js):
        return f"({_currency_data()}[currency] ?? [`${{currency}}\u00a0`, 2])"
    code = value.strip(JS_WHITESPACE).upper() if isinstance(value, str) else ""
    return json.dumps(_currency_format(code or "USD"), ensure_ascii=False)


def _format(context: EvaluateContext) -> Mapping[str, Value]:
    raw = number(context.inputs["number"])
    value = Decimal(str(0 if raw is None else raw))
    if not value.is_finite():
        raise NodeError(NUMBER_ERROR)

    with localcontext(prec=max(28, value.adjusted() + 10), rounding=ROUND_HALF_UP):
        match context.inputs["mode"]:
            case "Currency":
                currency = (
                    text(context.inputs["currency"]).strip(JS_WHITESPACE) or "USD"
                )
                if (
                    len(currency) != 3
                    or not currency.isascii()
                    or not currency.isalpha()
                ):
                    raise NodeError(CURRENCY_ERROR)
                prefix, digits = _currency_format(currency.upper())
                sign = "-" if value.is_signed() else ""
                return {"text": f"{sign}{prefix}{value.copy_abs():,.{digits}f}"}
            case "Percent":
                return {"text": f"{value * 100:,.0f}%"}
            case "Compact":
                return {"text": _compact(value)}
            case _:
                return {"text": _trim_fraction(f"{value:,.3f}")}


def _format_code(context: CodeContext) -> Mapping[str, Code]:
    mode = context.inputs["mode"]
    value = js_of(context.inputs["number"])
    currency = context.inputs.get("currency")
    if (
        isinstance(mode, Js)
        and "currency" not in context.inputs
        and context.inactive_input
    ):
        currency = context.inactive_input("currency")
    written = (
        "((value, mode, currency) => { value ??= 0; "
        f"if (value - value !== 0) throw new RangeError({literal(NUMBER_ERROR)}); "
        'if (mode === "Currency") { currency = currency?.trim() || "USD"; '
        f"if (!/^[A-Za-z]{{3}}$/u.test(currency)) throw new RangeError({literal(CURRENCY_ERROR)}); "
        "currency = currency.toUpperCase(); "
        f"const [prefix, digits] = {_currency_code(currency)}; "
        'const number = new globalThis.Intl.NumberFormat("en-US", '
        "{minimumFractionDigits: digits, maximumFractionDigits: digits}).format(globalThis.Math.abs(value)); "
        'return (1 / value < 0 ? "-" : "") + prefix + number; } '
        'const options = mode === "Percent" ? {style: "percent"} : mode === "Compact" '
        '? {notation: "compact", maximumFractionDigits: 1, useGrouping: false} : {}; '
        'return new globalThis.Intl.NumberFormat("en-US", options).format(value); '
        f"}})({value}, {js_of(mode)}, {js_of(currency)})"
    )
    return {"text": Js(written, nothing=False)}


FORMAT_NUMBER: Final = NodeType(
    type="format-number",
    name="Format Number",
    category="Text",
    sockets=_sockets,
    evaluate=_format,
    code=_format_code,
)
