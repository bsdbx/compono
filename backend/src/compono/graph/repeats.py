"""Repeat Zone membership and the rules for wires crossing a zone boundary."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Final

from compono.graph.model import Node
from compono.graph.node_types import NodeError, number
from compono.graph.values import Element, Value

REPEAT_INPUT: Final = "repeat-input"
REPEAT_OUTPUT: Final = "repeat-output"


@dataclass(frozen=True)
class Zone:
    entry: Node
    exit: Node
    members: frozenset[str]

    @property
    def variable_ids(self) -> tuple[str, ...]:
        return tuple(field.id for field in self.entry.fields)


def zones_of(nodes: Iterable[Node]) -> dict[str, Zone]:
    """Complete, uniquely paired zones indexed by their exit node."""
    declared = {node.id: node for node in nodes}
    inside: dict[str, set[str]] = {}
    exits: dict[str, list[Node]] = {}
    for node in declared.values():
        if node.zone is None:
            continue
        if node.type == REPEAT_OUTPUT:
            exits.setdefault(node.zone, []).append(node)
        elif node.type != REPEAT_INPUT:
            inside.setdefault(node.zone, set()).add(node.id)
    result: dict[str, Zone] = {}
    for entry_id, pair in exits.items():
        entry = declared.get(entry_id)
        if entry is not None and entry.type == REPEAT_INPUT and len(pair) == 1:
            exit_ = pair[0]
            result[exit_.id] = Zone(entry, exit_, frozenset(inside.get(entry_id, ())))
    return result


def crosses_zone(source: Node, target: Node) -> bool:
    if source.type == REPEAT_OUTPUT:
        return False
    origin = source.id if source.type == REPEAT_INPUT else source.zone
    destination = None if target.type == REPEAT_INPUT else target.zone
    return origin is not None and origin != destination


def carry_value(previous: Value, updated: Value) -> Value:
    """Keep a growing preview fragment shallow when it appends each iteration."""
    if (
        not isinstance(previous, Element)
        or previous.tag
        or previous.key
        or not isinstance(updated, Element)
        or updated.tag
        or updated.key
    ):
        return updated
    children = tuple(
        part
        for child in updated.children
        for part in (previous.children if child is previous else (child,))
    )
    return replace(updated, children=children)


def loop_items(inputs: Mapping[str, Value]) -> tuple[tuple[Value, ...], int]:
    if "iterations" in inputs:
        count = number(inputs["iterations"])
        if count is None:
            return (), 1
        if count < 0 or count % 1:
            raise NodeError("Iterations must be a nonnegative whole number")
        return (), int(count)
    value = inputs.get("list")
    if value is None:
        return (), 0
    if not isinstance(value, tuple):
        raise NodeError("Repeat Zone expects a List")
    return value, len(value)
