"""Socket types: what a socket accepts or gives. A type is a value, so Number carries its range and Object its fields."""

from operator import is_none
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Discriminator, Field


class _Type(BaseModel):
    model_config = ConfigDict(frozen=True)


class BooleanType(_Type):
    kind: Literal["boolean"] = "boolean"


class NumberType(_Type):
    """A number. Its subtype Integer is a whole number."""

    kind: Literal["number"] = "number"
    integer: bool = False
    minimum: float | None = None
    maximum: float | None = None
    # How much a number field steps by. Only the field uses it
    step: float | None = None


class TextType(_Type):
    """Text. Its subtype Link is an address to go to."""

    kind: Literal["text"] = "text"
    link: bool = False


class ChoiceType(_Type):
    """One of a fixed set of options, such as an HTML tag."""

    kind: Literal["choice"] = "choice"
    options: tuple[str, ...]


class ObjectType(_Type):
    """Named fields, each with a socket type of its own."""

    kind: Literal["object"] = "object"
    fields: dict[str, SocketType]


class ListType(_Type):
    """Ordered values of one inferred item type."""

    kind: Literal["list"] = "list"
    item: SocketType


class DateType(_Type):
    kind: Literal["date"] = "date"


class ElementType(_Type):
    """Rendered markup, such as an HTML element with its children."""

    kind: Literal["element"] = "element"


class SlotType(_Type):
    """Where a component renders. It takes an Element."""

    kind: Literal["slot"] = "slot"


type StateKind = Literal["boolean", "text", "number", "integer"]


class StateType(_Type):
    kind: Literal["state"] = "state"
    value_kind: StateKind | None = None


class ActionType(_Type):
    kind: Literal["action"] = "action"


class NothingType(_Type):
    """No value. A wire that brings Nothing counts as no wire."""

    kind: Literal["nothing"] = "nothing"


class AnyType(_Type):
    """An inferred socket, optionally limited to certain kinds of inputs."""

    kind: Literal["any"] = "any"
    allowed_kinds: tuple[str, ...] | None = Field(default=None, exclude_if=is_none)


type SocketType = Annotated[
    BooleanType
    | NumberType
    | TextType
    | ChoiceType
    | ObjectType
    | ListType
    | DateType
    | ElementType
    | SlotType
    | StateType
    | ActionType
    | NothingType
    | AnyType,
    Discriminator("kind"),
]

ObjectType.model_rebuild()
ListType.model_rebuild()


def accepts(into: SocketType, out: SocketType) -> bool:
    """Whether a wire may run from an output of the type `out` into an input of the type `into`."""
    # Nothing counts as no wire, and an output still Any isn't known yet.
    if isinstance(out, NothingType | AnyType):
        return True

    if isinstance(into, AnyType):
        return into.allowed_kinds is None or out.kind in into.allowed_kinds

    # The place a component renders takes an Element
    if isinstance(into, SlotType):
        return isinstance(out, ElementType)

    # A subtype feeds its type: Integer feeds Number, and Link feeds Text, but not the other way
    if isinstance(into, NumberType):
        return isinstance(out, NumberType) and (out.integer or not into.integer)

    if isinstance(into, TextType):
        return isinstance(out, TextType) and (out.link or not into.link)

    # Fewer options fit into more
    if isinstance(into, ChoiceType):
        return isinstance(out, ChoiceType) and set(out.options) <= set(into.options)

    # An object with every field the input needs, each of a type it accepts
    if isinstance(into, ObjectType):
        return isinstance(out, ObjectType) and all(
            name in out.fields and accepts(field, out.fields[name])
            for name, field in into.fields.items()
        )

    if isinstance(into, ListType):
        return isinstance(out, ListType) and accepts(into.item, out.item)

    if isinstance(into, StateType):
        return isinstance(out, StateType) and (
            into.value_kind is None or into.value_kind == out.value_kind
        )

    # Boolean, Date, Element and Nothing take only themselves
    return type(into) is type(out)


def name_of(socket_type: SocketType) -> str:
    """The type's name, as people read it: Number, Integer, Link..."""
    if isinstance(socket_type, NumberType) and socket_type.integer:
        return "Integer"

    if isinstance(socket_type, TextType) and socket_type.link:
        return "Link"

    if isinstance(socket_type, ListType) and not isinstance(socket_type.item, AnyType):
        return f"List of {name_of(socket_type.item)}"

    return socket_type.kind.capitalize()


def common_type(left: SocketType, right: SocketType) -> SocketType:
    """Describe the values two lists can both contain."""
    if isinstance(left, NothingType):
        return right
    if isinstance(right, NothingType) or right == left:
        return left
    if isinstance(left, AnyType | SlotType) or isinstance(right, AnyType | SlotType):
        return AnyType()
    if isinstance(left, ObjectType) and isinstance(right, ObjectType):
        return ObjectType(
            fields={
                name: common_type(field, right.fields[name])
                for name, field in left.fields.items()
                if name in right.fields
            }
        )
    if isinstance(left, ListType) and isinstance(right, ListType):
        return ListType(item=common_type(left.item, right.item))
    if isinstance(left, ChoiceType) and isinstance(right, ChoiceType):
        options = {option: None for option in (*left.options, *right.options)}
        return ChoiceType(options=tuple(options))
    if accepts(left, right):
        return left
    if accepts(right, left):
        return right
    return AnyType()
