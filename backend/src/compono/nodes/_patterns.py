"""Text nodes that search and replace with regular expressions."""

import re
from collections.abc import Iterator, Mapping
from importlib import import_module
from itertools import pairwise
from typing import Final, Protocol, cast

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
    js_of,
    literal,
    text,
)
from compono.graph.sockets import AnyType, BooleanType, ChoiceType, TextType
from compono.graph.values import JS_WHITESPACE, Value


class _Match(Protocol):
    def span(self) -> tuple[int, int]: ...


class _Pattern(Protocol):
    def search(self, source: str) -> _Match | None: ...
    def finditer(self, source: str) -> Iterator[_Match]: ...


class _Options(Protocol):
    log_errors: bool
    max_mem: int


class _Engine(Protocol):
    error: type[Exception]

    def Options(self) -> _Options: ...
    def compile(self, pattern: str, options: _Options) -> _Pattern: ...


# RE2 has no Python typing information. The interface above is the part we use.
_ENGINE: Final = cast(_Engine, import_module("re2"))
_OPTIONS: Final = _ENGINE.Options()
_OPTIONS.log_errors = False
_OPTIONS.max_mem = 1 << 20

TEXT: Final = TextType()
MAX_TEXT: Final = 100_000
MAX_PATTERN: Final = 1_000
TEXT_ERROR: Final = f"Text can have up to {MAX_TEXT} characters"
PATTERN_SIZE_ERROR: Final = f"Pattern can have up to {MAX_PATTERN} characters"
PATTERN_ERROR: Final = "Invalid or unsupported pattern"
REPLACE_ERROR: Final = f"Replace can produce up to {MAX_TEXT} characters"

_TOKENS: Final = re.compile(
    r"\\u[dD][89aAbB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|"
    r"\\(?:u(?:\{[0-9a-fA-F]+\}|[0-9a-fA-F]{4})|x[0-9a-fA-F]{2}|[\s\S])|"
    r"\[\^?\]|\(\?|[.\[\]]"
)
_ESCAPES: Final = frozenset(r"\dDsSwWbBfnrtv^$.*+?()[]{}|/")
_SPACES: Final = "".join(rf"\x{{{ord(char):x}}}" for char in JS_WHITESPACE)
_ALL_CHARACTERS: Final = r"\x{0}-\x{10ffff}"

_JS_PATTERN_COMPILER: Final = (
    "const compilePattern = (pattern, flags) => { "
    f"const invalid = () => {{ throw new SyntaxError({literal(PATTERN_ERROR)}); }}; "
    "let inClass = false; "
    f'for (const match of pattern.matchAll(new globalThis.RegExp({literal(_TOKENS.pattern)}, "gu"))) {{ '
    "const token = match[0]; "
    'if (token === "[") inClass = true; '
    'else if (token === "]" || token === "[]" || token === "[^]") inClass = false; '
    'else if (token === "(?" && !inClass && pattern[match.index + 2] !== ":") invalid(); '
    r'else if (token.length === 2 && token[0] === "\\" '
    f"&& !{literal(''.join(sorted(_ESCAPES)))}.includes(token[1]) "
    '&& !(inClass && token[1] === "-")) invalid(); } '
    "try { return new globalThis.RegExp(pattern, flags); } catch { return invalid(); } }; "
)


def _nonspace_ranges() -> str:
    bounds = [-1, *sorted(map(ord, JS_WHITESPACE)), 0x110000]
    return "".join(
        rf"\x{{{lo + 1:x}}}-\x{{{hi - 1:x}}}"
        for lo, hi in pairwise(bounds)
        if hi - lo > 1
    )


_NONSPACES: Final = _nonspace_ranges()


def _re2_pattern(pattern: str) -> str:
    """Use the common regex syntax, with JavaScript's whitespace and dot semantics."""
    in_class = False

    def translate(match: re.Match[str]) -> str:
        nonlocal in_class
        token = match[0]
        match token:
            case "[]" | "[^]":
                if in_class:
                    in_class = False
                    return r"\[" + token[1:]
                return f"[{'^' if token == '[]' else ''}{_ALL_CHARACTERS}]"
            case "[":
                if in_class:
                    return r"\["
                in_class = True
            case "]":
                in_class = False
            case "." if not in_class:
                return r"[^\n\r\x{2028}\x{2029}]"
            case "(?" if not in_class:
                if pattern[match.end() : match.end() + 1] != ":":
                    raise NodeError(PATTERN_ERROR)
            case r"\s" | r"\S":
                chars = _SPACES if token == r"\s" else _NONSPACES
                return chars if in_class else f"[{chars}]"
            case r"\b" if in_class:
                return r"\x08"
            case _ if token.startswith(r"\u") and token[6:8] == r"\u":
                high, low = int(token[2:6], 16), int(token[8:], 16)
                point = 0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00)
                return rf"\x{{{point:x}}}"
            case _ if token.startswith(r"\u") and len(token) > 2:
                return r"\x{" + token[2:].strip("{}") + "}"
            case _ if token.startswith("\\"):
                if (
                    len(token) == 2
                    and token[1] not in _ESCAPES
                    and not (token == r"\-" and in_class)
                ):
                    raise NodeError(PATTERN_ERROR)
            case _:
                pass
        return token

    return _TOKENS.sub(translate, pattern)


def _compile(pattern: str) -> _Pattern:
    if len(pattern) > MAX_PATTERN:
        raise NodeError(PATTERN_SIZE_ERROR)
    try:
        return _ENGINE.compile(_re2_pattern(pattern), _OPTIONS)
    except (_ENGINE.error, UnicodeError) as error:
        raise NodeError(PATTERN_ERROR) from error


def _pattern(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    if len(source) > MAX_TEXT:
        raise NodeError(TEXT_ERROR)
    pattern = _compile(text(context.inputs["pattern"]))
    match = pattern.search(source)
    if context.properties["op"] != "First match":
        return {"result": match is not None}
    if match is None:
        return {"result": None}
    start, end = match.span()
    return {"result": source[start:end]}


def _pattern_code(context: CodeContext) -> Mapping[str, Code]:
    source = js_of(context.inputs["text"])
    pattern = js_of(context.inputs["pattern"])
    mode = context.properties["op"]
    written = (
        '((value, pattern, mode) => { value ??= ""; pattern ??= ""; '
        f"if ([...value].length > {MAX_TEXT}) throw new RangeError({literal(TEXT_ERROR)}); "
        f"if ([...pattern].length > {MAX_PATTERN}) throw new RangeError({literal(PATTERN_SIZE_ERROR)}); "
        f'{_JS_PATTERN_COMPILER}const match = compilePattern(pattern, "u").exec(value); '
        'return mode === "First match" ? (match?.[0] ?? null) : match !== null; '
        f"}})({source}, {pattern}, {js_of(mode)})"
    )
    return {
        "result": Js(written, nothing=mode == "First match" or isinstance(mode, Js))
    }


PATTERN_MODES: Final = ChoiceType(options=("Test", "First match"))


def _pattern_sockets(context: SocketsContext) -> Sockets:
    mode = context.properties.get("op")
    selector = context.wired.get("op")
    possible = set(selector.options) if isinstance(selector, ChoiceType) else set()
    possible.add("First match" if mode == "First match" else "Test")
    if isinstance(selector, AnyType) or len(possible) > 1:
        result = Output("result", "Result", AnyType())
    elif possible == {"First match"}:
        result = Output("result", "Match", TEXT)
    else:
        result = Output("result", "Matches", BooleanType())
    return Sockets(
        inputs=(Input("text", "Text", TEXT, ""), Input("pattern", "Pattern", TEXT, "")),
        outputs=(result,),
    )


PATTERN: Final = NodeType(
    type="pattern",
    name="Pattern",
    category="Text",
    sockets=_pattern_sockets,
    properties=(Property("op", "Operation", PATTERN_MODES, "Test"),),
    evaluate=_pattern,
    code=_pattern_code,
)


def _substitute(
    source: str, pattern: _Pattern, replacement: str, replace_all: bool
) -> str:
    parts: list[str] = []
    size = len(source)
    end = 0
    previous: tuple[int, int] | None = None
    for match in pattern.finditer(source):
        span = match.span()
        if span == previous:
            continue
        start, stop = span
        size += len(replacement) - (stop - start)
        if size > MAX_TEXT:
            raise NodeError(REPLACE_ERROR)
        parts.extend((source[end:start], replacement))
        end = stop
        previous = span
        if not replace_all:
            break
    parts.append(source[end:])
    return "".join(parts)


def _replace(context: EvaluateContext) -> Mapping[str, Value]:
    source = text(context.inputs["text"])
    find = text(context.inputs["find"])
    replacement = text(context.inputs["replacement"])
    replace_all = context.properties["all"] is True
    if len(source) > MAX_TEXT:
        raise NodeError(TEXT_ERROR)
    if not find:
        return {"text": source}
    if context.inputs["mode"] == "Pattern":
        return {"text": _substitute(source, _compile(find), replacement, replace_all)}

    matches = source.count(find) if replace_all else int(find in source)
    if len(source) + matches * (len(replacement) - len(find)) > MAX_TEXT:
        raise NodeError(REPLACE_ERROR)
    return {"text": source.replace(find, replacement, -1 if replace_all else 1)}


def _replace_code(context: CodeContext) -> Mapping[str, Code]:
    inputs = ", ".join(
        js_of(context.inputs[name]) or '""'
        for name in ("text", "find", "replacement", "mode")
    )
    all_matches = js_of(context.properties["all"])
    written = (
        '((value, find, replacement, mode, all) => { value ??= ""; find ??= ""; replacement ??= ""; '
        "let size = [...value].length; "
        f"if (size > {MAX_TEXT}) throw new RangeError({literal(TEXT_ERROR)}); "
        'if (find === "") return value; '
        'if (mode === "Pattern" && '
        f"[...find].length > {MAX_PATTERN}) throw new RangeError({literal(PATTERN_SIZE_ERROR)}); "
        f'{_JS_PATTERN_COMPILER}const search = mode === "Pattern" ? compilePattern(find, all ? "gu" : "u") : find; '
        "const replacementLength = [...replacement].length; "
        "const substitute = (matched) => { size += replacementLength - [...matched].length; "
        f"if (size > {MAX_TEXT}) "
        f"throw new RangeError({literal(REPLACE_ERROR)}); return replacement; }}; "
        'return all && mode !== "Pattern" ? value.replaceAll(search, substitute) : value.replace(search, substitute); '
        f"}})({inputs}, {all_matches})"
    )
    return {"text": Js(written, nothing=False)}


REPLACE_MODES: Final = ChoiceType(options=("Plain text", "Pattern"))

REPLACE: Final = NodeType(
    type="replace",
    name="Replace",
    category="Text",
    sockets=lambda _: Sockets(
        inputs=(
            Input("mode", "Mode", REPLACE_MODES, "Plain text"),
            Input("text", "Text", TEXT, ""),
            Input("find", "Find", TEXT, ""),
            Input("replacement", "Replace with", TEXT, ""),
        ),
        outputs=(Output("text", "Text", TEXT),),
    ),
    properties=(Property("all", "All", BooleanType(), False),),
    evaluate=_replace,
    code=_replace_code,
)
