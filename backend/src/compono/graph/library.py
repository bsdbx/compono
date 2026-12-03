"""A project's saved components as node types."""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Final
from uuid import UUID

from pydantic import ValidationError

from compono.graph.evaluate import evaluate
from compono.graph.model import Graph
from compono.graph.node_types import (
    COMPONENT_TYPE_PREFIX,
    EvaluateContext,
    Input,
    NodeError,
    NodeType,
    Output,
    Sockets,
    SocketsContext,
)
from compono.graph.sockets import ActionType, ElementType
from compono.graph.values import Value, from_json
from compono.nodes.component import COMPONENT_INPUT, render_path

COMPONENT_OUTPUT_ID: Final = "element"


def component_type(component_id: UUID) -> str:
    return f"{COMPONENT_TYPE_PREFIX}{component_id}"


def with_components(
    node_types: Mapping[str, NodeType],
    components: Iterable[tuple[UUID, str, dict[str, object]]],
    current: UUID,
) -> Mapping[str, NodeType]:
    """Use the saved graphs for this request, tracking the components being evaluated."""
    types = dict(node_types)
    active = {component_type(current)}

    def instance(kind: str, name: str, graph: Graph) -> NodeType:
        def sockets(_: SocketsContext) -> Sockets:
            # Apply the same checks as when editing this component's props.
            COMPONENT_INPUT.sockets(
                SocketsContext(properties={}, wired={}, typed={}, props=graph.props)
            )
            return Sockets(
                inputs=tuple(
                    Input(
                        prop.id,
                        prop.name,
                        prop.type,
                        from_json(prop.default, prop.type),
                        wire_only=isinstance(prop.type, ElementType | ActionType),
                    )
                    for prop in graph.props
                ),
                outputs=(Output(COMPONENT_OUTPUT_ID, "Element", ElementType()),),
            )

        def render(context: EvaluateContext) -> Mapping[str, Value]:
            if kind in active:
                raise NodeError(
                    f"Using {name} here creates a circular component reference"
                )
            active.add(kind)
            try:
                result = evaluate(
                    graph,
                    types,
                    prop_values=context.inputs,
                    iterations=context.iterations,
                    runtime=replace(
                        context.runtime.at(context.node_id),
                        component=kind.removeprefix(COMPONENT_TYPE_PREFIX),
                    ),
                )
            finally:
                active.remove(kind)
            path = render_path(graph, result.wires, result.inactive_wires)
            if path.refused:
                raise NodeError(next(iter(path.refused.values())))
            for node_id, node in result.nodes.items():
                if node_id in path.nodes and node.error is not None:
                    raise NodeError(node.error)
            return {
                COMPONENT_OUTPUT_ID: None
                if path.output is None
                else result.nodes[path.output.id].inputs.get("render")
            }

        return NodeType(
            type=kind,
            name=name,
            category="Components",
            sockets=sockets,
            evaluate=render,
            accepts_unselected_choices=tuple(prop.id for prop in graph.props),
            component_graph=graph,
            code_always=True,
        )

    for component_id, name, stored in components:
        try:
            graph = Graph.model_validate(stored)
        except ValidationError:
            continue
        kind = component_type(component_id)
        types[kind] = instance(kind, name, graph)
    return types
