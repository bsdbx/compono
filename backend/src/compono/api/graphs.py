"""The graph engine: the node types there are, and evaluating a component's graph."""

import time
from collections.abc import Mapping
from operator import is_none, not_
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, JsonValue, StringConstraints

from compono import components
from compono.api.components import COMPONENTS, InComponent
from compono.api.dependencies import Database, SignedIn
from compono.api.projects import InProject
from compono.api.teams import NOT_SIGNED_IN, answers
from compono.api.text import NO_NUL
from compono.code import CodeError, component_name, generate
from compono.graph.evaluate import evaluate
from compono.graph.interaction import Runtime, StateValue
from compono.graph.library import component_type, with_components
from compono.graph.model import Graph
from compono.graph.node_types import NodeError, NodeType, Sockets, SocketsContext
from compono.graph.sockets import SocketType
from compono.graph.values import to_json
from compono.nodes import NODE_TYPES
from compono.nodes.component import render_path

router = APIRouter()


def node_types() -> Mapping[str, NodeType]:
    """Every node type, by type. Tests answer with their own."""
    return NODE_TYPES


type NodeTypes = Annotated[Mapping[str, NodeType], Depends(node_types)]

COMPONENT = f"{COMPONENTS}/{{component_id}}"


def project_node_types(
    access: InProject, current: InComponent, database: Database, types: NodeTypes
) -> Mapping[str, NodeType]:
    return with_components(
        types, components.component_graphs(database, access.project), current.id
    )


type ProjectNodeTypes = Annotated[Mapping[str, NodeType], Depends(project_node_types)]


class InputSocket(BaseModel):
    id: str
    label: str
    type: SocketType
    # What the input uses without a wire or a typed value
    default: JsonValue
    wire_only: bool = Field(default=False, exclude_if=not_)


class GroupSocket(BaseModel):
    """A socket group. Its rows are named like `children/<row id>`."""

    id: str
    label: str
    type: SocketType
    # The input it shows before on the node. None puts it after them all
    before: str | None
    item_label: str | None = Field(default=None, exclude_if=is_none)


class OutputSocket(BaseModel):
    id: str
    label: str
    type: SocketType


class NodeSockets(BaseModel):
    inputs: list[InputSocket]
    groups: list[GroupSocket]
    outputs: list[OutputSocket]


def sockets_of(sockets: Sockets) -> NodeSockets:
    return NodeSockets(
        inputs=[
            InputSocket(
                id=each.id,
                label=each.label,
                type=each.type,
                default=to_json(each.default),
                wire_only=each.wire_only,
            )
            for each in sockets.inputs
        ],
        groups=[
            GroupSocket(
                id=group.id,
                label=group.label,
                type=group.type,
                before=group.before,
                item_label=group.item_label,
            )
            for group in sockets.groups
        ],
        outputs=[
            OutputSocket(id=output.id, label=output.label, type=output.type)
            for output in sockets.outputs
        ],
    )


class NodeProperty(BaseModel):
    id: str
    label: str
    type: SocketType
    default: JsonValue
    # Set on the node next to its output, like a Number's value, not only in the properties panel
    on_node: bool


class NodeTypeInfo(BaseModel):
    """A node type, for the Add node menu, the canvas and the properties panel."""

    type: str
    name: str
    category: str
    # A graph has at most one, like Component Input
    single: bool
    properties: list[NodeProperty]
    # Its sockets as a new node has them: properties as they start, nothing wired
    sockets: NodeSockets


@router.get("/api/node-types", responses=answers(NOT_SIGNED_IN))
def list_node_types(_: SignedIn, types: NodeTypes) -> list[NodeTypeInfo]:
    """Every node type there is."""
    listed: list[NodeTypeInfo] = []
    for node_type in types.values():
        starting = {prop.id: prop.default for prop in node_type.properties}
        try:
            sockets = node_type.sockets(
                SocketsContext(properties=starting, wired={}, typed={}, props=[])
            )
        except NodeError:
            sockets = Sockets()
        listed.append(
            NodeTypeInfo(
                type=node_type.type,
                name=node_type.name,
                category=node_type.category,
                single=node_type.single,
                properties=[
                    NodeProperty(
                        id=prop.id,
                        label=prop.label,
                        type=prop.type,
                        default=to_json(prop.default),
                        on_node=prop.on_node,
                    )
                    for prop in node_type.properties
                ],
                sockets=sockets_of(sockets),
            )
        )
    return listed


@router.get(f"{COMPONENT}/node-types")
def list_component_node_types(
    account: SignedIn, current: InComponent, types: ProjectNodeTypes
) -> list[NodeTypeInfo]:
    return list_node_types(
        account,
        {
            kind: node_type
            for kind, node_type in types.items()
            if kind != component_type(current.id)
        },
    )


class EvaluatedNode(BaseModel):
    """What became of a node."""

    # Its sockets, which can follow its properties and what's wired into it
    sockets: NodeSockets
    # Its outputs' values, by output. Empty if it didn't evaluate
    outputs: dict[str, JsonValue]
    # Why it can't evaluate
    error: str | None
    # Not evaluated, because a node before it has an error
    skipped: bool


class Evaluated(BaseModel):
    """Every node of the graph, by node, and why each refused wire is refused, by wire."""

    nodes: dict[str, EvaluatedNode]
    wires: dict[str, str]
    # A refused wire upstream of Render, if one blocks the preview
    render_error_wire: str | None = None
    # The value wired into Render when its inputs are valid
    rendered: JsonValue
    # How long evaluating took, without the request around it
    milliseconds: float


class PreviewGraph(Graph):
    # Live values are used only for this evaluation. Component content still stores Graph.
    preview_state: dict[str, StateValue] = Field(default_factory=dict, max_length=2_000)


@router.post("/api/evaluate", responses=answers(NOT_SIGNED_IN))
def evaluate_graph(graph: PreviewGraph, _: SignedIn, types: NodeTypes) -> Evaluated:
    """Evaluates a graph: every node's sockets and values, and the wires it refuses."""
    started = time.perf_counter()
    evaluation = evaluate(graph, types, runtime=Runtime(graph.preview_state))
    path = render_path(graph, evaluation.wires, evaluation.inactive_wires)
    milliseconds = (time.perf_counter() - started) * 1000
    rendered = (
        evaluation.nodes[path.output.id].inputs.get("render")
        if path.output is not None and not path.refused
        else None
    )
    return Evaluated(
        nodes={
            node_id: EvaluatedNode(
                sockets=sockets_of(result.sockets),
                outputs={
                    socket: to_json(value) for socket, value in result.outputs.items()
                },
                error=result.error,
                skipped=result.skipped,
            )
            for node_id, result in evaluation.nodes.items()
        },
        wires=dict(evaluation.wires),
        render_error_wire=next(iter(path.refused), None),
        rendered=to_json(rendered, include_source=True),
        milliseconds=milliseconds,
    )


@router.post(f"{COMPONENT}/evaluate")
def evaluate_component_graph(
    graph: PreviewGraph, account: SignedIn, types: ProjectNodeTypes
) -> Evaluated:
    return evaluate_graph(graph, account, types)


class CodeRequest(BaseModel):
    """A component's name, which names the file, and its graph."""

    name: Annotated[str, StringConstraints(max_length=200), NO_NUL]
    graph: Graph


class GeneratedCode(BaseModel):
    """The component as a JSX file, or why it can't be one yet."""

    filename: str
    # None when the render path has an error
    code: str | None
    errors: list[str]


@router.post("/api/code", responses=answers(NOT_SIGNED_IN))
def generate_code(body: CodeRequest, _: SignedIn, types: NodeTypes) -> GeneratedCode:
    """The component as a React component in a JSX file, which renders as the Preview does."""
    try:
        generated = generate(body.graph, types, body.name)
    except CodeError as error:
        return GeneratedCode(
            filename=f"{component_name(body.name)}.jsx", code=None, errors=error.errors
        )

    return GeneratedCode(filename=generated.filename, code=generated.code, errors=[])


@router.post(f"{COMPONENT}/code")
def generate_component_code(
    body: CodeRequest, account: SignedIn, types: ProjectNodeTypes
) -> GeneratedCode:
    return generate_code(body, account, types)
