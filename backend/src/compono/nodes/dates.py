"""UTC date construction, arithmetic, and formatting."""

import math
import re
from calendar import monthrange
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Final, Literal, cast

from babel import Locale, UnknownLocaleError
from babel.dates import format_date, format_time, get_month_names
from babel.numbers import format_decimal

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Input,
    Js,
    NodeType,
    Output,
    Property,
    Sockets,
    SocketsContext,
    js_of,
    literal,
    number,
    text,
)
from compono.graph.sockets import (
    AnyType,
    BooleanType,
    ChoiceType,
    DateType,
    NumberType,
    TextType,
)
from compono.graph.values import JS_WHITESPACE, Value, iso_date

CATEGORY: Final = "Date"
DATE_TYPE: Final = DateType()
TEXT: Final = TextType()
INTEGER: Final = NumberType(integer=True)
DATE_IN: Final = Input("date", "Date", DATE_TYPE, wire_only=True)
DATE_OUT: Final = Output("date", "Date", DATE_TYPE)
TEXT_OUT: Final = Output("text", "Text", TEXT)
EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
MILLISECOND: Final = timedelta(milliseconds=1)


def _selected(context: SocketsContext, socket: Input) -> str:
    selected = context.wired_values.get(socket.id) or context.typed.get(socket.id)
    assert isinstance(socket.type, ChoiceType)
    return (
        selected
        if isinstance(selected, str) and selected in socket.type.options
        else text(socket.default)
    )


def _code_args(
    context: CodeContext, names: tuple[str, ...], *, inactive: bool = False
) -> str:
    def value(name: str) -> Code:
        if name in context.inputs:
            return context.inputs[name]
        if inactive and context.inactive_input:
            return context.inactive_input(name)
        return None

    return ", ".join(js_of(value(name)) or "null" for name in names)


def _date(value: Value) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value.replace(microsecond=(value.microsecond // 1_000) * 1_000)


def _integer(value: Value, default: int) -> int:
    numeric = number(value)
    if numeric is None:
        return default
    if numeric % 1 != 0:
        raise ValueError("Expected a whole number")
    return int(numeric)


ISO_INPUT: Final = (
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
    r"(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?"
    r"(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?)?"
)
ISO_PATTERN: Final = re.compile(ISO_INPUT)


def _parse_date(source: str) -> datetime | None:
    source = source.strip(JS_WHITESPACE)
    if ISO_PATTERN.fullmatch(source) is None:
        return None
    date = datetime.fromisoformat(source)
    date = date.replace(microsecond=(date.microsecond // 1_000) * 1_000)
    return date.replace(tzinfo=date.tzinfo or UTC).astimezone(UTC)


MODE: Final = Input(
    "mode",
    "Source",
    ChoiceType(options=("From text", "From parts", "From timestamp")),
    "From text",
)
PART_DEFAULTS: Final = {
    "year": 1970,
    "month": 1,
    "day": 1,
    "hour": 0,
    "minute": 0,
    "second": 0,
}
SOURCE_INPUTS: Final = {
    "From text": (Input("text", "Text", TEXT, ""),),
    "From parts": tuple(
        Input(name, name.title(), INTEGER, value)
        for name, value in PART_DEFAULTS.items()
    ),
    "From timestamp": (Input("timestamp", "Timestamp", INTEGER, 0),),
}


def _date_sockets(context: SocketsContext) -> Sockets:
    mode = _selected(context, MODE)
    show_validity = mode == "From text" or isinstance(
        context.wired.get("mode"), ChoiceType | AnyType
    )
    return Sockets(
        inputs=(MODE, *SOURCE_INPUTS[mode]),
        inactive_inputs=tuple(
            socket
            for name, sockets in SOURCE_INPUTS.items()
            if name != mode
            for socket in sockets
        ),
        outputs=(DATE_OUT, Output("valid", "Valid", BooleanType()))
        if show_validity
        else (DATE_OUT,),
    )


def _make_date(context: EvaluateContext) -> Mapping[str, Value]:
    values = context.inputs
    date: datetime | None
    try:
        if "timestamp" in values:
            date = EPOCH + timedelta(milliseconds=_integer(values["timestamp"], 0))
        elif "year" in values:
            parts = {
                name: _integer(values[name], default)
                for name, default in PART_DEFAULTS.items()
            }
            date = datetime(**parts, tzinfo=UTC)
        else:
            date = _parse_date(text(values["text"]))
    except ValueError, OverflowError:
        date = None
    return {"date": date, "valid": date is not None}


JS_READ_DATE: Final = (
    "const read = (value) => { if (value == null) return null; "
    'if (typeof value === "string" && /^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\\.[0-9]+)?)?$/u.test(value)) '
    'value = value.replace(" ", "T") + "Z"; '
    "const date = new globalThis.Date(value); "
    "return date.getUTCFullYear() >= 1 && date.getUTCFullYear() <= 9999 ? date : null; }; "
)
# Leave dates as ISO strings in exported code, the representation used by Date props.
JS_WRITE_DATE: Final = (
    "const write = (date) => { if (!date) return null; const iso = date.toISOString(); "
    'return iso.endsWith(".000Z") ? iso.slice(0, -5) + "+00:00" : iso.slice(0, -1) + "000+00:00"; }; '
)
JS_PARTS: Final = (
    "const parts = (year, month, day, hour, minute, second, ms = 0) => { "
    "const date = new globalThis.Date(0); date.setUTCFullYear(year, month - 1, day); "
    "date.setUTCHours(hour, minute, second, ms); "
    "return date.getUTCFullYear() === year && year >= 1 && year <= 9999 && "
    "date.getUTCMonth() === month - 1 && date.getUTCDate() === day && "
    "date.getUTCHours() === hour && date.getUTCMinutes() === minute && "
    "date.getUTCSeconds() === second ? date : null; }; "
)


def _make_date_code(context: CodeContext) -> Mapping[str, Code]:
    names = ("mode", "text", "timestamp", *PART_DEFAULTS)
    args = _code_args(context, names, inactive=isinstance(context.inputs["mode"], Js))
    date = (
        "((mode, value, stamp, year, month, day, hour, minute, second) => { "
        + JS_READ_DATE
        + JS_WRITE_DATE
        + JS_PARTS
        + 'if (mode === "From timestamp") { stamp ??= 0; return globalThis.Number.isInteger(stamp) ? write(read(stamp)) : null; } '
        'if (mode === "From parts") return write(parts(year ?? 1970, month ?? 1, day ?? 1, '
        "hour ?? 0, minute ?? 0, second ?? 0)); "
        f'const match = /^{ISO_INPUT}$/u.exec((value ?? "").trim()); '
        "if (!match) return null; "
        "const [, y, m, d, h, min, s, fraction, offset] = match; "
        'const ms = +(fraction ?? "").padEnd(3, "0").slice(0, 3); '
        "const date = parts(+y, +m, +d, +(h ?? 0), +(min ?? 0), +(s ?? 0), ms); "
        'if (!date || !offset || offset === "Z") return write(date); '
        'const minutes = (offset[0] === "-" ? -1 : 1) * (+offset.slice(1, 3) * 60 + +offset.slice(4)); '
        f"return write(read(+date - minutes * 60000)); }})({args})"
    )
    return {"date": Js(date), "valid": Js(f"({date} !== null)", nothing=False)}


DATE: Final = NodeType(
    type="date",
    name="Date",
    category=CATEGORY,
    sockets=_date_sockets,
    evaluate=_make_date,
    code=_make_date_code,
)


PART: Final = Input(
    "part",
    "Part",
    ChoiceType(options=("Year", "Month", "Day", "Weekday", "Hour", "Minute", "Second")),
    "Year",
)


def _part_sockets(context: SocketsContext) -> Sockets:
    selected = _selected(context, PART)
    return Sockets(
        inputs=(PART, DATE_IN), outputs=(Output("value", selected, INTEGER),)
    )


def _part(context: EvaluateContext) -> Mapping[str, Value]:
    date = _date(context.inputs["date"])
    part = text(context.inputs["part"]) or "Year"
    if date is None:
        return {"value": None}
    if part == "Weekday":
        return {"value": date.isoweekday()}
    parts = {
        "Year": date.year,
        "Month": date.month,
        "Day": date.day,
        "Hour": date.hour,
        "Minute": date.minute,
        "Second": date.second,
    }
    return {"value": parts[part]}


def _part_code(context: CodeContext) -> Mapping[str, Code]:
    args = _code_args(context, ("date", "part"))
    written = (
        "((value, part) => { "
        + JS_READ_DATE
        + "const date = read(value); if (!date) return null; "
        "return ({Year: date.getUTCFullYear(), Month: date.getUTCMonth() + 1, Day: date.getUTCDate(), "
        "Weekday: date.getUTCDay() || 7, Hour: date.getUTCHours(), Minute: date.getUTCMinutes(), "
        f'Second: date.getUTCSeconds()}})[part ?? "Year"]; }})({args})'
    )
    return {"value": Js(written)}


DATE_PART: Final = NodeType(
    type="date-part",
    name="Date Part",
    category=CATEGORY,
    sockets=_part_sockets,
    evaluate=_part,
    code=_part_code,
)

UNITS_SECONDS: Final = {
    "Weeks": 604_800,
    "Days": 86_400,
    "Hours": 3_600,
    "Minutes": 60,
    "Seconds": 1,
}
UNIT: Final = Input(
    "unit", "Unit", ChoiceType(options=("Years", "Months", *UNITS_SECONDS)), "Days"
)
OPERATION: Final = Input(
    "op", "Operation", ChoiceType(options=("Add", "Subtract")), "Add"
)
JS_UNITS: Final = literal(
    {name: seconds * 1_000 for name, seconds in UNITS_SECONDS.items()}
)
JS_MONTHS: Final = (
    "const shiftMonths = (date, amount) => { "
    "const target = new globalThis.Date(+date); target.setUTCDate(1); target.setUTCMonth(target.getUTCMonth() + amount + 1, 0); "
    "target.setUTCDate(globalThis.Math.min(date.getUTCDate(), target.getUTCDate())); return target; }; "
)


def _shift_months(date: datetime, amount: int) -> datetime:
    year, month0 = divmod(date.year * 12 + date.month - 1 + amount, 12)
    month = month0 + 1
    return date.replace(
        year=year, month=month, day=min(date.day, monthrange(year, month)[1])
    )


def _math(context: EvaluateContext) -> Mapping[str, Value]:
    date = _date(context.inputs["date"])
    if date is None:
        return {"date": None}
    unit = text(context.inputs["unit"]) or "Days"
    try:
        amount = _integer(context.inputs["amount"], 0)
        if context.inputs["op"] == "Subtract":
            amount = -amount
        if unit in ("Years", "Months"):
            date = _shift_months(date, amount * (12 if unit == "Years" else 1))
        else:
            date += timedelta(seconds=UNITS_SECONDS[unit] * amount)
    except ValueError, OverflowError:
        date = None
    return {"date": date}


def _math_code(context: CodeContext) -> Mapping[str, Code]:
    args = _code_args(context, ("date", "amount", "op", "unit"))
    written = (
        "((value, count, op, unit) => { "
        + JS_READ_DATE
        + JS_WRITE_DATE
        + JS_MONTHS
        + 'const date = read(value); count ??= 0; unit ??= "Days"; '
        "if (!date || !globalThis.Number.isInteger(count)) return null; "
        'const amount = op === "Subtract" ? -count : count; '
        'if (unit === "Years" || unit === "Months") return write(read(+shiftMonths(date, amount * (unit === "Years" ? 12 : 1)))); '
        f"return write(read(+date + amount * {JS_UNITS}[unit])); }})({args})"
    )
    return {"date": Js(written)}


DATE_MATH: Final = NodeType(
    type="date-math",
    name="Date Math",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(OPERATION, UNIT, DATE_IN, Input("amount", "Amount", INTEGER, 0)),
        outputs=(DATE_OUT,),
    ),
    evaluate=_math,
    code=_math_code,
)


def _difference_sockets(context: SocketsContext) -> Sockets:
    unit = _selected(context, UNIT)
    return Sockets(
        inputs=(
            UNIT,
            Input("from", "From", DATE_TYPE, wire_only=True),
            Input("to", "To", DATE_TYPE, wire_only=True),
        ),
        outputs=(Output("value", unit, NumberType()),),
    )


def _difference(context: EvaluateContext) -> Mapping[str, Value]:
    start = _date(context.inputs["from"])
    end = _date(context.inputs["to"])
    if start is None or end is None:
        return {"value": None}
    unit = text(context.inputs["unit"]) or "Days"
    if unit in UNITS_SECONDS:
        elapsed = (end - start) // MILLISECOND
        return {"value": elapsed / (UNITS_SECONDS[unit] * 1_000)}
    first, last = sorted((start, end))
    months = (last.year - first.year) * 12 + last.month - first.month
    if _shift_months(first, months) > last:
        months -= 1
    return {
        "value": (months // (12 if unit == "Years" else 1))
        * (1 if end >= start else -1)
    }


def _difference_code(context: CodeContext) -> Mapping[str, Code]:
    args = _code_args(context, ("from", "to", "unit"))
    written = (
        "((from, to, unit) => { "
        + JS_READ_DATE
        + JS_MONTHS
        + 'const start = read(from), end = read(to); if (!start || !end) return null; unit ??= "Days"; '
        + f"const scale = {JS_UNITS}[unit]; if (scale) return (end - start) / scale; "
        "const [first, last] = end >= start ? [start, end] : [end, start]; "
        "let months = (last.getUTCFullYear() - first.getUTCFullYear()) * 12 + last.getUTCMonth() - first.getUTCMonth(); "
        "if (shiftMonths(first, months) > last) months--; "
        'const count = unit === "Years" ? globalThis.Math.floor(months / 12) : months; '
        "return end < start && count > 0 ? -count : count; "
        f"}})({args})"
    )
    return {"value": Js(written)}


DATE_DIFFERENCE: Final = NodeType(
    type="date-difference",
    name="Date Difference",
    category=CATEGORY,
    sockets=_difference_sockets,
    evaluate=_difference,
    code=_difference_code,
)

FORMAT: Final = Input(
    "mode",
    "Format",
    ChoiceType(options=("Date only", "Date and time", "Time only", "ISO")),
    "Date only",
)
LOCALE: Final = Input("locale", "Locale", TEXT, "")
DEFAULT_LOCALE: Final = "en-GB"
STYLES: Final = ChoiceType(options=("Short", "Medium", "Long", "Full"))
_LOCALE_EXTENSION: Final = re.compile(r"-[a-zA-Z0-9]-")
_PERSIAN_MONTHS: Final = cast(
    Mapping[int, str], get_month_names("wide", locale="fa_IR")
)
_JS_PERSIAN_MONTHS: Final = literal(
    tuple(_PERSIAN_MONTHS[month] for month in range(1, 13))
)


def _format_sockets(context: SocketsContext) -> Sockets:
    iso = _selected(context, FORMAT) == "ISO"
    return Sockets(
        inputs=(FORMAT, DATE_IN) if iso else (FORMAT, DATE_IN, LOCALE),
        inactive_inputs=(LOCALE,) if iso else (),
        outputs=(TEXT_OUT,),
    )


def _locale(name: str) -> Locale:
    base = _LOCALE_EXTENSION.split(
        name.strip(JS_WHITESPACE).replace("_", "-"), maxsplit=1
    )[0]
    try:
        return Locale.parse(base or DEFAULT_LOCALE, sep="-")
    except ValueError, UnknownLocaleError:
        return Locale.parse(DEFAULT_LOCALE, sep="-")


def _format(context: EvaluateContext) -> Mapping[str, Value]:
    value = _date(context.inputs["date"])
    if value is None:
        return {"text": ""}
    mode = context.inputs["mode"]
    if mode == "ISO":
        return {"text": iso_date(value)}
    locale = _locale(text(context.inputs["locale"]))
    style: Literal["short", "medium", "long", "full"]
    match context.properties["style"]:
        case "Short":
            style = "short"
        case "Medium":
            style = "medium"
        case "Full":
            style = "full"
        case _:
            style = "long"
    if mode == "Time only":
        formatted = format_time(value, format="short", locale=locale)
    else:
        formatted = format_date(value, format=style, locale=locale)
        if mode == "Date and time":
            formatted += ", " + format_time(value, format="short", locale=locale)
    return {"text": formatted.replace("\u202f", " ").replace("\u00a0", " ")}


def _format_code(context: CodeContext) -> Mapping[str, Code]:
    args = _code_args(
        context,
        ("date", "mode", "locale"),
        inactive=isinstance(context.inputs["mode"], Js),
    )
    style = js_of(context.properties["style"])
    written = (
        "((value, mode, locale, style) => { "
        + JS_READ_DATE
        + 'const date = read(value); if (!date) return ""; if (mode === "ISO") return date.toISOString(); '
        + f'const fallback = {literal(DEFAULT_LOCALE)}; locale = locale?.trim().replaceAll("_", "-").split(/{_LOCALE_EXTENSION.pattern}/u, 1)[0] || fallback; '
        "try { locale = globalThis.Intl.DateTimeFormat.supportedLocalesOf(locale)[0] ?? fallback; } catch { locale = fallback; } "
        'const plainSpaces = (text) => text.replace(/[\\u00a0\\u202f]/g, " "); '
        "const render = (options) => { const formatter = new globalThis.Intl.DateTimeFormat(locale, "
        '{...options, calendar: "gregory", numberingSystem: "latn", timeZone: "UTC"}); '
        # Babel and Intl can carry different versions of the same locale data.
        'if (/^fa(?:-IR)?$/u.test(locale) && (options.dateStyle === "long" || options.dateStyle === "full")) { '
        f"const month = {_JS_PERSIAN_MONTHS}[date.getUTCMonth()]; "
        'return plainSpaces(formatter.formatToParts(date).map(part => part.type === "month" ? month : part.value).join("")); } '
        "return plainSpaces(formatter.format(date)); }; "
        'const time = () => { const written = render({timeStyle: "short"}); '
        'return /^th(?:-|$)/u.test(locale) && !written.endsWith(" น.") ? written + " น." : written; }; '
        'if (mode === "Time only") return time(); '
        'const day = render({dateStyle: (style ?? "Long").toLowerCase()}); '
        f'return mode === "Date and time" ? day + ", " + time() : day; }})({args}, {style})'
    )
    return {"text": Js(written, nothing=False)}


FORMAT_DATE: Final = NodeType(
    type="format-date",
    name="Format Date",
    category=CATEGORY,
    sockets=_format_sockets,
    properties=(Property("style", "Style", STYLES, "Long"),),
    evaluate=_format,
    code=_format_code,
)


RELATIVE_UNITS: Final = {
    "Years": ("year", 31_536_000),
    "Months": ("month", 2_592_000),
    "Weeks": ("week", 604_800),
    "Days": ("day", 86_400),
    "Hours": ("hour", 3_600),
    "Minutes": ("minute", 60),
    "Seconds": ("second", 1),
}


def _relative(context: EvaluateContext) -> Mapping[str, Value]:
    date = _date(context.inputs["date"])
    reference = _date(context.inputs["reference"])
    if date is None or reference is None:
        return {"text": ""}
    seconds = (date - reference).total_seconds()
    mode = text(context.inputs["unit"])
    if mode == "Auto":
        mode = next(
            (
                name
                for name, (_, size) in RELATIVE_UNITS.items()
                if abs(seconds) >= size
            ),
            "Seconds",
        )
    unit, size = RELATIVE_UNITS.get(mode, RELATIVE_UNITS["Seconds"])
    count = math.floor(abs(seconds) / size + 0.5)
    locale = _locale(text(context.inputs["locale"]))
    fields: Mapping[str, Mapping[str, Mapping[str, str]]] = cast(
        Mapping[str, Mapping[str, Mapping[str, str]]], locale._data["date_fields"]
    )
    direction = fields[unit]["past" if seconds < 0 and count else "future"]
    pattern = direction.get(locale.plural_form(count), direction.get("other", "{0}"))
    # Intl uses locale-specific grouping for longer quantities.
    return {
        "text": pattern.format(format_decimal(count, locale=locale))
        .replace("\u202f", " ")
        .replace("\u00a0", " ")
    }


def _relative_code(context: CodeContext) -> Mapping[str, Code]:
    args = _code_args(context, ("date", "reference", "unit", "locale"))
    units = literal({name: entry for name, entry in RELATIVE_UNITS.items()})
    written = (
        "((value, relativeTo, mode, locale) => { "
        + JS_READ_DATE
        + 'const date = read(value), reference = read(relativeTo); if (!date || !reference) return ""; '
        + f"const units = {units}; const seconds = (date - reference) / 1000; "
        + 'const [unit, size] = (mode === "Auto" ? globalThis.Object.values(units).find(([, size]) => globalThis.Math.abs(seconds) >= size) : units[mode]) ?? units.Seconds; '
        + "const count = (seconds < 0 ? -1 : 1) * globalThis.Math.floor(globalThis.Math.abs(seconds) / size + 0.5) || 0; "
        + f"const fallback = {literal(DEFAULT_LOCALE)}; "
        + 'const requested = locale?.trim().replaceAll("_", "-").split(/-[a-zA-Z0-9]-/u, 1)[0] || fallback; '
        + 'const options = {numberingSystem: "latn"}; let formatter; '
        + "try { formatter = new globalThis.Intl.RelativeTimeFormat(globalThis.Intl.RelativeTimeFormat.supportedLocalesOf(requested)[0] ?? fallback, options); } "
        + "catch { formatter = new globalThis.Intl.RelativeTimeFormat(fallback, options); } "
        + f'return formatter.format(count, unit).replace(/[\\u00a0\\u202f]/g, " "); }})({args})'
    )
    return {"text": Js(written, nothing=False)}


RELATIVE_TIME: Final = NodeType(
    type="relative-time",
    name="Relative Time",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input(
                "unit", "Unit", ChoiceType(options=("Auto", *RELATIVE_UNITS)), "Auto"
            ),
            DATE_IN,
            Input("reference", "Relative to", DATE_TYPE, wire_only=True),
            LOCALE,
        ),
        outputs=(TEXT_OUT,),
    ),
    evaluate=_relative,
    code=_relative_code,
)

NODE_TYPES: Final = (
    DATE,
    DATE_PART,
    DATE_MATH,
    FORMAT_DATE,
    DATE_DIFFERENCE,
    RELATIVE_TIME,
)
