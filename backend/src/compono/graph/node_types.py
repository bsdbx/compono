"""What a node type is: its sockets, properties, and how it turns inputs into outputs."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

from pydantic import JsonValue

from compono.graph.interaction import Runtime
from compono.graph.model import Graph, ObjectField, Prop
from compono.graph.sockets import SocketType, StateKind
from compono.graph.styles import ElementStyle
from compono.graph.values import Element, Value, from_json

COMPONENT_TYPE_PREFIX: Final = "component:"
MAX_ITERATIONS: Final = 1_000


@dataclass(frozen=True)
class Input:
    """A socket a node takes a value through. Without a wire it uses the value typed in on the node, or `default`."""

    id: str
    label: str
    type: SocketType
    default: Value = None
    # An inferred socket can leave a local value from a different type in storage.
    allow_stale_value: bool = False
    wire_only: bool = False

    def local_value(self, stored: Mapping[str, JsonValue]) -> Value:
        if self.wire_only or self.id not in stored:
            return self.default
        try:
            return from_json(stored[self.id], self.type)
        except ValueError:
            if self.allow_stale_value:
                return self.default
            raise


@dataclass(frozen=True)
class Group:
    """A socket group: numbered inputs that grow a row at a time, such as an Element's Children."""

    id: str
    label: str
    type: SocketType
    # The input it shows before on the node. None puts it after them all
    before: str | None = None
    # A numbered label such as Item. Other groups use the socket type for their row labels.
    item_label: str | None = None
    allow_stale_value: bool = False


@dataclass(frozen=True)
class Output:
    """A socket a node passes a result through."""

    id: str
    label: str
    type: SocketType


@dataclass(frozen=True)
class Property:
    """A setting from the properties panel. Exposed, it shows as an input and takes a wire."""

    id: str
    label: str
    type: SocketType
    default: Value = None
    # Set on the node next to its output, like a Number's value, not only in the properties panel
    on_node: bool = False


@dataclass(frozen=True)
class Sockets:
    """A node's sockets, which can depend on its properties and on what's wired into it."""

    inputs: tuple[Input, ...] = ()
    groups: tuple[Group, ...] = ()
    outputs: tuple[Output, ...] = ()
    # Inputs retained for other operations but unused in the current preview.
    inactive_inputs: tuple[Input, ...] = ()
    inactive_groups: tuple[Group, ...] = ()


@dataclass(frozen=True)
class SocketsContext:
    """What a node's sockets can depend on."""

    # Its properties, as set or by default
    properties: Mapping[str, Value]
    # The socket type of each wired input's output, by input
    wired: Mapping[str, SocketType]
    # The values typed in on the node, by input, as stored
    typed: Mapping[str, JsonValue]
    # The component's props
    props: Sequence[Prop]
    # The values brought by incoming wires, by input, before checking their types
    wired_values: Mapping[str, Value] = field(default_factory=dict)
    fields: Sequence[ObjectField] = ()
    prop_values: Mapping[str, Value] | None = None
    exposed: Sequence[str] = ()


@dataclass(frozen=True)
class EvaluateContext:
    """What a node computes its outputs from."""

    # By input: the wired value, else the typed one, else the default. None is Nothing
    inputs: Mapping[str, Value]
    # By group: its rows' values, in order
    groups: Mapping[str, tuple[Value, ...]]
    # By property, an exposed one with its wired value
    properties: Mapping[str, Value]
    # The component's props
    props: Sequence[Prop]
    fields: Sequence[ObjectField] = ()
    input_sockets: tuple[Input, ...] = ()
    # Values supplied by an instance of this component.
    prop_values: Mapping[str, Value] | None = None
    node_types: Mapping[str, NodeType] = field(default_factory=dict)
    iterations: Iterations = field(default_factory=lambda: Iterations())
    runtime: Runtime = field(default_factory=Runtime)
    node_id: str = ""
    wired_inputs: frozenset[str] = frozenset()
    style: ElementStyle | None = None


@dataclass
class Iterations:
    """The render budget shared by a graph and the components it calls."""

    remaining: int = MAX_ITERATIONS

    def consume(self, count: int) -> None:
        if count > self.remaining:
            raise NodeError(f"A render can use up to {MAX_ITERATIONS} loop items")
        self.remaining -= count


@dataclass(frozen=True)
class Js:
    """A JavaScript expression: a value that depends on the props, so it's only known when the component renders."""

    code: str
    # What it is when the expression is Nothing, like a value typed in on the node
    fallback: Value = None
    # False for one that's never null or undefined, like a comparison
    nothing: bool = True

    @property
    def may_be_nothing(self) -> bool:
        return self.nothing and self.fallback is None


@dataclass(frozen=True)
class Jsx:
    """A JSX element. Its tag is an expression when it depends on the props, and empty for a fragment."""

    tag: str | Js
    # By HTML attribute name, like class and tabindex
    attributes: tuple[tuple[str, Code], ...] = ()
    children: tuple[Code, ...] = ()
    # Attributes and children whose applicability depends on the runtime tag.
    tag_attributes: tuple[tuple[tuple[str, ...], str, Code], ...] = ()
    childless_tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Choose:
    """One of two values by a condition the props give, where one is an element, which an expression can't hold."""

    condition: Js
    then: Code
    otherwise: Code


# What a socket is in code: a value known now, or one the props give
type Code = Value | Js | Jsx | Choose


@dataclass(frozen=True)
class CodeContext:
    """What a node writes its outputs' code from: as EvaluateContext, with expressions for what depends on the props."""

    inputs: Mapping[str, Code]
    groups: Mapping[str, tuple[Code, ...]]
    properties: Mapping[str, Code]
    fields: Sequence[ObjectField] = ()
    expression_of: Callable[[Code], str] | None = None
    outputs: Sequence[Output] = ()
    # Resolves a preview-inactive input if a runtime operation can use it.
    inactive_input: Callable[[str], Code] | None = None
    inactive_group: Callable[[str], tuple[Code, ...]] | None = None
    input_sockets: tuple[Input, ...] = ()
    input_values: Mapping[str, Value] = field(default_factory=dict)
    node_types: Mapping[str, NodeType] = field(default_factory=dict)
    render_iteration: (
        Callable[[str, Mapping[str, Code], Mapping[str, Value], Js], tuple[str, str]]
        | None
    ) = None
    state_code: Callable[[StateKind, Code], tuple[Js, Js]] | None = None
    wired_inputs: frozenset[str] = frozenset()
    style: ElementStyle | None = None


def object_key(name: str) -> str:
    """A JavaScript object key, including the ordinary field named __proto__."""
    quoted = json.dumps(name, ensure_ascii=False)
    return f"[{quoted}]" if name == "__proto__" else quoted


def literal(value: Value) -> str:
    """A value as a JavaScript literal."""
    match value:
        case None:
            return "null"
        case bool():
            return "true" if value else "false"
        case int() | float():
            return repr(value)
        case str():
            return json.dumps(value, ensure_ascii=False)
        case datetime():
            return json.dumps(value.isoformat())
        case dict():
            fields = ", ".join(
                f"{object_key(name)}: {literal(field)}" for name, field in value.items()
            )
            return f"{{{fields}}}"
        case tuple():
            return f"[{', '.join(map(literal, value))}]"
        case _:
            raise TypeError(f"{value!r} has no literal")


def expression(code: Js) -> str:
    """The expression, falling back to its fallback when it gives Nothing."""
    if code.fallback is None:
        return code.code

    return f"({code.code} ?? {literal(code.fallback)})"


def bare(code: str) -> str:
    """The expression without parentheses around all of it, as it reads inside JSX's braces."""
    if not (code.startswith("(") and code.endswith(")")):
        return code

    depth = 0
    quoted = False
    escaped = False
    for at, character in enumerate(code):
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            # The first parenthesis closes before the end, so they aren't around all of it
            if depth == 0 and at != len(code) - 1:
                return code
    return code[1:-1]


def known(code: Code) -> Value:
    """A value that doesn't depend on the props. Raises TypeError for one that does."""
    match code:
        case Js() | Jsx() | Choose():
            raise TypeError(f"{code!r} depends on the props")
        case _:
            return code


def markup(code: Code) -> bool:
    """Whether the code is an element: JSX, a rendered one, or a choice between them."""
    match code:
        case Jsx() | Element() | Choose():
            return True
        case _:
            return False


def js_of(code: Code) -> str | None:
    """The code as a JavaScript expression, or None for an element, which is JSX."""
    if isinstance(code, Js):
        return expression(code)

    if markup(code):
        return None

    return literal(known(code))


class NodeError(Exception):
    """The node can't evaluate, and the message says why, such as "badge.tone no longer exists"."""


@dataclass(frozen=True)
class NodeType:
    """A kind of node, such as Element or Switch."""

    # Stored in graphs, so it never changes
    type: str
    name: str
    category: str
    sockets: Callable[[SocketsContext], Sockets]
    # The outputs' values, by output. Pure: the same inputs always give the same outputs
    evaluate: Callable[[EvaluateContext], Mapping[str, Value]]
    properties: tuple[Property, ...] = ()
    # A graph has at most one, like Component Input
    single: bool = False
    # Its outputs as code, when its inputs depend on the props. A node without it can only take values known now
    code: Callable[[CodeContext], Mapping[str, Code]] | None = None
    # Inputs that can accept an optional Choice with no selection yet.
    accepts_unselected_choices: tuple[str, ...] = ()
    component_graph: Graph | None = None
    code_always: bool = False


def text(value: Value) -> str:
    """A Text or Choice value. Nothing is empty text."""
    if value is None:
        return ""

    if isinstance(value, str):
        return value

    raise TypeError(f"{value!r} isn't text")


def boolean(value: Value) -> bool:
    """A Boolean value. Nothing is false."""
    if value is None:
        return False

    if isinstance(value, bool):
        return value

    raise TypeError(f"{value!r} isn't a Boolean")


def number(value: Value) -> int | float | None:
    """A Number value, or None for Nothing."""
    if value is None or (
        isinstance(value, int | float) and not isinstance(value, bool)
    ):
        return value

    raise TypeError(f"{value!r} isn't a Number")
