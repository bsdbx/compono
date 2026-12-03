"""Shared helpers for nodes that produce HTML and SVG markup."""

from collections.abc import Mapping
from dataclasses import dataclass

from compono.graph.node_types import (
    Code,
    CodeContext,
    Input,
    Js,
    NodeError,
    SocketsContext,
    boolean,
    expression,
    known,
    literal,
    markup,
    text,
)
from compono.graph.sockets import ChoiceType, accepts
from compono.graph.styles import ElementStyle
from compono.graph.values import JS_WHITESPACE, AttributeValue, Element, Value


@dataclass(frozen=True)
class TaggedAttribute:
    socket: Input
    tags: tuple[str, ...]


def selected_tag(context: SocketsContext, choices: ChoiceType, default: str) -> str:
    """Use the wired tag when known, otherwise the tag in the node's field."""
    wired = context.wired.get("tag")
    value = context.wired_values.get("tag")
    if (
        isinstance(value, str)
        and value in choices.options
        and wired is not None
        and (isinstance(wired, ChoiceType) or accepts(choices, wired))
    ):
        return value
    typed = context.typed.get("tag")
    return typed if isinstance(typed, str) else default


def text_code(value: Js) -> str:
    return value.code if value.fallback in (None, "") else expression(value)


def optional_text(value: Code) -> Code:
    if isinstance(value, Js):
        return Js(f"{text_code(value)} || undefined")
    return text(known(value)) or None


def visual_style(
    style: ElementStyle | None, class_name: str
) -> tuple[tuple[str, str], ...]:
    return style.declarations() if style and not class_name.strip(JS_WHITESPACE) else ()


def style_code(style: ElementStyle | None, class_name: Code) -> Code:
    if not isinstance(class_name, Js):
        return {
            name: value for name, value in visual_style(style, text(known(class_name)))
        } or None
    declarations: dict[str, Value] = {
        name: value for name, value in visual_style(style, "")
    }
    if not declarations:
        return None
    return Js(
        f"(({expression(class_name)}) ?? '').trim() ? undefined : {literal(declarations)}"
    )


def aria_flag(value: Value) -> str | None:
    return None if value is None else ("true" if boolean(value) else "false")


def aria_flag_code(value: Code) -> Code:
    if isinstance(value, Js):
        return Js(
            f"((value) => value == null ? undefined : String(value))({expression(value)})"
        )
    return aria_flag(known(value))


def element_children(values: tuple[Value, ...]) -> tuple[Element, ...]:
    return tuple(child for child in values if isinstance(child, Element))


def jsx_children(values: tuple[Code, ...]) -> tuple[Code, ...]:
    return tuple(child for child in values if isinstance(child, Js) or markup(child))


def _attribute(value: Value, label: str) -> AttributeValue | None:
    if value is None or value is False or value == "":
        return None
    if isinstance(value, (str, int, float)):
        return value
    raise NodeError(f"{label} needs a text, number or Boolean value")


def attributes_of(
    inputs: Mapping[str, Value], fields: tuple[TaggedAttribute, ...]
) -> tuple[tuple[str, AttributeValue], ...]:
    return tuple(
        (field.socket.id, value)
        for field in fields
        if (value := _attribute(inputs.get(field.socket.id), field.socket.label))
        is not None
    )


def _attribute_code(value: Code, socket: Input) -> Code:
    if isinstance(value, Js):
        return optional_text(value) if socket.type.kind in {"text", "choice"} else value
    return _attribute(known(value), socket.label)


def input_code(context: CodeContext, name: str, tag: Code) -> Code:
    if isinstance(tag, Js) and name not in context.inputs and context.inactive_input:
        return context.inactive_input(name)
    return context.inputs.get(name)


def tagged_code(
    context: CodeContext, fields: tuple[TaggedAttribute, ...], tag: Code
) -> tuple[tuple[tuple[str, ...], str, Code], ...]:
    return tuple(
        (field.tags, field.socket.id, value)
        for field in fields
        if (isinstance(tag, Js) or tag in field.tags)
        and (
            value := _attribute_code(
                input_code(context, field.socket.id, tag), field.socket
            )
        )
        is not None
    )
