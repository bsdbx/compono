"""The values that travel along wires, and their JSON."""

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from pydantic import JsonValue

from compono.graph.interaction import Action, Emit, StateCell, Update
from compono.graph.sockets import (
    ActionType,
    AnyType,
    BooleanType,
    ChoiceType,
    DateType,
    ElementType,
    ListType,
    NothingType,
    NumberType,
    ObjectType,
    SlotType,
    SocketType,
    StateType,
    TextType,
    common_type,
    name_of,
)

# Characters removed by JavaScript's trim methods, including the byte order mark.
JS_WHITESPACE: Final = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005"
    "\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)

type AttributeValue = str | int | float | bool


@dataclass(frozen=True)
class Element:
    """Rendered markup: a tag, its class name, attributes and children."""

    # Empty for a fragment: the children without an element around them
    tag: str
    class_name: str = ""
    # By HTML attribute name. True is an attribute that's just there, like hidden
    attributes: tuple[tuple[str, AttributeValue], ...] = ()
    children: tuple[Element | str, ...] = ()
    # React's key, which tells siblings apart
    key: str = ""
    interaction: str = ""
    actions: tuple[tuple[str, Action], ...] = ()
    controlled: bool = False
    style: tuple[tuple[str, str], ...] = ()
    # Which node the Preview can select. The component is absent for the open graph.
    source: tuple[str, str | None] | None = field(default=None, compare=False)


# Lists use immutable tuples so the same value can safely feed more than one wire.
type Value = (
    None
    | bool
    | int
    | float
    | str
    | datetime
    | Element
    | StateCell
    | Action
    | dict[str, Value]
    | tuple[Value, ...]
)


def type_of(value: Value) -> SocketType:
    """Infer a socket type from the shape of data."""
    match value:
        case dict():
            return ObjectType(
                fields={name: type_of(item) for name, item in value.items()}
            )
        case tuple():
            item: SocketType = NothingType() if value else AnyType()
            for entry in value:
                item = common_type(item, type_of(entry))
            return ListType(item=item)
        case bool():
            return BooleanType()
        case int() | float():
            return NumberType(integer=float(value).is_integer())
        case str():
            return TextType()
        case datetime():
            return DateType()
        case Element():
            return ElementType()
        case StateCell():
            return StateType(value_kind=value.kind)
        case Update() | Emit():
            return ActionType()
        case None:
            return NothingType()


def number_text(value: float) -> str:
    """Use the same thresholds and exponent spelling as JavaScript's number strings."""
    if value == 0:
        return "0"
    decimal = Decimal(repr(value))
    if -6 <= decimal.adjusted() < 21:
        plain = format(decimal, "f")
        return plain.rstrip("0").rstrip(".") if "." in plain else plain
    coefficient, _, exponent = format(decimal.normalize(), "e").partition("e")
    return f"{coefficient}e{int(exponent):+d}"


def iso_date(value: datetime) -> str:
    return (
        value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    )


def from_json(json: JsonValue, socket_type: SocketType) -> Value:
    """The value that JSON stands for in a socket of the type, such as a value typed in on a node. Raises ValueError if it doesn't fit."""
    # Nothing fits everywhere
    if json is None:
        return None

    match socket_type:
        case BooleanType():
            if isinstance(json, bool):
                return json
        case NumberType():
            if isinstance(json, int | float) and not isinstance(json, bool):
                return _number(json, socket_type)
        case TextType():
            if isinstance(json, str):
                return json
        case ChoiceType():
            if isinstance(json, str) and json in socket_type.options:
                return json
        case ObjectType():
            if isinstance(json, dict):
                if not socket_type.fields:
                    return _any(json)
                return {
                    name: from_json(json.get(name), field)
                    for name, field in socket_type.fields.items()
                }
        case ListType():
            if isinstance(json, list):
                return tuple(from_json(item, socket_type.item) for item in json)
        case DateType():
            if isinstance(json, str):
                return _date(json)
        case AnyType():
            return _any(json)
        case ElementType() | SlotType() | StateType() | ActionType() | NothingType():
            # Made by nodes, never typed in
            pass

    raise ValueError(f"isn't {_article(name_of(socket_type))}")


def _number(number: float, socket_type: NumberType) -> int | float:
    if not math.isfinite(number):
        raise ValueError("isn't a number")
    if socket_type.integer:
        if not float(number).is_integer():
            raise ValueError("isn't a whole number")
        number = int(number)
    if socket_type.minimum is not None and number < socket_type.minimum:
        raise ValueError(f"is less than {socket_type.minimum:g}")
    if socket_type.maximum is not None and number > socket_type.maximum:
        raise ValueError(f"is more than {socket_type.maximum:g}")
    return number


def _date(text: str) -> datetime:
    try:
        date = datetime.fromisoformat(text)
    except ValueError as error:
        raise ValueError("isn't a date") from error
    # A date without a time zone is in UTC
    if date.tzinfo is None:
        date = date.replace(tzinfo=UTC)
    return date.astimezone(UTC)


def _any(json: JsonValue) -> Value:
    if isinstance(json, dict):
        return {name: _any(item) for name, item in json.items()}
    if isinstance(json, list):
        return tuple(map(_any, json))
    return json


def _article(name: str) -> str:
    return f"an {name}" if name[0] in "AEIOU" else f"a {name}"


def to_json(value: Value, *, include_source: bool = False) -> JsonValue:
    """The value as JSON, as the API answers it."""
    match value:
        case Element():
            return {
                "tag": value.tag,
                "key": value.key,
                "className": value.class_name,
                "attributes": dict(value.attributes),
                "children": [
                    child
                    if isinstance(child, str)
                    else to_json(child, include_source=include_source)
                    for child in value.children
                ],
                **({"style": dict(value.style)} if value.style else {}),
                **(
                    {"source": list(value.source)}
                    if include_source and value.source
                    else {}
                ),
                **({"interaction": value.interaction} if value.interaction else {}),
                **({"controlled": True} if value.controlled else {}),
                **(
                    {
                        "actions": {
                            name: to_json(action) for name, action in value.actions
                        }
                    }
                    if value.actions
                    else {}
                ),
            }
        case StateCell():
            return {"id": value.id, "type": value.kind, "initial": value.initial}
        case Update():
            return {
                "kind": "update",
                "state": to_json(value.state),
                "mode": value.mode,
                "value": value.value,
            }
        case Emit():
            return {
                "kind": "emit",
                "callback": to_json(value.callback),
                "value": value.value,
                "useEvent": value.use_event,
            }
        case datetime():
            return value.isoformat()
        case dict():
            return {name: to_json(item) for name, item in value.items()}
        case tuple():
            return [to_json(item) for item in value]
        case _:
            return value
