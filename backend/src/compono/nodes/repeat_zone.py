"""The sockets on both ends of a Repeat Zone."""

from collections.abc import Mapping
from typing import Final

from compono.graph.node_types import (
    EvaluateContext,
    Input,
    NodeError,
    NodeType,
    Output,
    Sockets,
    SocketsContext,
)
from compono.graph.repeats import REPEAT_INPUT, REPEAT_OUTPUT, loop_items
from compono.graph.sockets import AnyType, ListType, NumberType
from compono.graph.values import Value

INTEGER: Final = NumberType(integer=True, minimum=0)
COUNT: Final = Input("iterations", "Iterations", INTEGER, 1)


def _entry(context: SocketsContext) -> Sockets:
    wired = context.wired.get("list")
    sequence = wired if isinstance(wired, ListType) else ListType(item=AnyType())
    ids = {field.id for field in context.fields}
    if len(ids) != len(context.fields) or ids & {
        "list",
        "iterations",
        "iteration",
        "item",
    }:
        raise NodeError("Repeat variables need unique socket IDs")
    variables = tuple(
        Input(field.id, field.name, field.type) for field in context.fields
    )
    return Sockets(
        inputs=(
            Input("list", "List", sequence, wire_only=True),
            *((COUNT,) if wired is None else ()),
            *variables,
        ),
        inactive_inputs=(COUNT,) if wired is not None else (),
        outputs=(
            Output("iteration", "Iteration", INTEGER),
            *((Output("item", "Item", sequence.item),) if wired is not None else ()),
            *(Output(field.id, field.name, field.type) for field in context.fields),
        ),
    )


def _entry_values(context: EvaluateContext) -> Mapping[str, Value]:
    values, _ = loop_items(context.inputs)
    return {
        "iteration": 0,
        "item": values[0] if values else None,
        **{field.id: context.inputs[field.id] for field in context.fields},
    }


def _exit(context: SocketsContext) -> Sockets:
    return Sockets(
        inputs=tuple(
            Input(field.id, field.name, field.type, wire_only=True)
            for field in context.fields
        ),
        outputs=tuple(
            Output(field.id, field.name, field.type) for field in context.fields
        ),
    )


NODE_TYPES: Final = (
    NodeType(
        type=REPEAT_INPUT,
        name="Repeat Zone",
        category="Lists",
        sockets=_entry,
        evaluate=_entry_values,
        code_always=True,
    ),
    NodeType(
        type=REPEAT_OUTPUT,
        name="Repeat Output",
        category="Lists",
        sockets=_exit,
        evaluate=lambda _: {},
        code_always=True,
    ),
)
