"""Repeat Zone evaluation and export through actual saved graphs."""

from pydantic import JsonValue

from compono.code import generate
from compono.graph.evaluate import evaluate
from compono.graph.model import Graph, Node, Wire
from compono.graph.sockets import TextType
from compono.graph.values import Element
from compono.nodes import NODE_TYPES
from compono.nodes.component import render_path


def wire(id_: str, source: str, output: str, target: str, input_: str) -> JsonValue:
    return {
        "id": id_,
        "from": {"node": source, "socket": output},
        "to": {"node": target, "socket": input_},
    }


def card_graph() -> Graph:
    """A list prop provides Item, a Fragment accumulates the rendered cards."""
    stored: dict[str, JsonValue] = {
        "props": [
            {
                "id": "titles",
                "name": "titles",
                "type": {"kind": "list", "item": {"kind": "text"}},
                "default": ["Pro", "Team"],
            }
        ],
        "nodes": [
            {"id": "component-input", "type": "component-input"},
            {
                "id": "entry",
                "type": "repeat-input",
                "fields": [
                    {"id": "result", "name": "Result", "type": {"kind": "element"}}
                ],
                "values": {"iterations": 99},
            },
            {"id": "card", "type": "element", "values": {"tag": "p"}, "zone": "entry"},
            {
                "id": "append",
                "type": "fragment",
                "groups": {"children": ["prior", "current"]},
                "zone": "entry",
            },
            {"id": "exit", "type": "repeat-output", "zone": "entry"},
            {"id": "render", "type": "component-output"},
        ],
        "wires": [
            wire("list", "component-input", "titles", "entry", "list"),
            wire("item", "entry", "item", "card", "text"),
            wire("carry", "entry", "result", "append", "children/prior"),
            wire("next", "card", "element", "append", "children/current"),
            wire("update", "append", "element", "exit", "result"),
            wire("render", "exit", "result", "render", "render"),
        ],
    }
    return Graph.model_validate(stored)


def test_list_drives_count_and_item_through_a_repeat_zone() -> None:
    graph = card_graph()
    result = evaluate(graph, NODE_TYPES)
    assert result.wires == {}
    assert (
        next(
            socket.type
            for socket in result.nodes["entry"].sockets.outputs
            if socket.id == "item"
        )
        == TextType()
    )
    assert [socket.id for socket in result.nodes["entry"].sockets.inputs] == [
        "list",
        "result",
    ]
    first = Element("p", children=("Pro",))
    second = Element("p", children=("Team",))
    assert result.nodes["render"].inputs["render"] == Element(
        "", children=(first, second)
    )
    written = generate(graph, NODE_TYPES, "Plans").code
    assert "repeatItems.length" in written
    assert "for (let iteration" in written
    assert "repeatItems[iteration]" in written
    assert "carryFragment(" in written


def test_repeated_fragments_stay_shallow_for_preview() -> None:
    titles = tuple(map(str, range(350)))
    result = evaluate(card_graph(), NODE_TYPES, prop_values={"titles": titles})
    rendered = result.nodes["render"].inputs["render"]
    assert isinstance(rendered, Element)
    assert rendered.children == tuple(
        Element("p", children=(title,)) for title in titles
    )


def test_invalid_external_wire_blocks_a_repeat_that_uses_its_value() -> None:
    graph = card_graph()
    graph.nodes.extend([Node(id="number", type="number"), Node(id="case", type="case")])
    graph.wires = [each for each in graph.wires if each.id != "item"] + [
        Wire.model_validate(wire("invalid", "number", "value", "case", "text")),
        Wire.model_validate(wire("captured", "case", "text", "card", "text")),
    ]
    result = evaluate(graph, NODE_TYPES)
    assert result.nodes["exit"].error == "Iteration 0: " + result.wires["invalid"]
    assert result.nodes["render"].skipped


def test_zero_repetitions_keep_initial_values_and_skip_body_errors() -> None:
    stored: dict[str, JsonValue] = {
        "nodes": [
            {
                "id": "entry",
                "type": "repeat-input",
                "values": {"iterations": 0, "message": "Start"},
                "fields": [
                    {"id": "message", "name": "Message", "type": {"kind": "text"}}
                ],
            },
            {"id": "broken", "type": "removed-node", "zone": "entry"},
            {"id": "exit", "type": "repeat-output", "zone": "entry"},
            {"id": "title", "type": "element", "values": {"tag": "p"}},
            {"id": "render", "type": "component-output"},
        ],
        "wires": [
            wire("update", "broken", "text", "exit", "message"),
            wire("result", "exit", "message", "title", "text"),
            wire("render", "title", "element", "render", "render"),
        ],
    }
    graph = Graph.model_validate(stored)
    result = evaluate(graph, NODE_TYPES)
    assert [socket.id for socket in result.nodes["entry"].sockets.outputs] == [
        "iteration",
        "message",
    ]
    assert result.nodes["exit"].outputs["message"] == "Start"
    assert "broken" not in render_path(graph, result.wires, result.inactive_wires).nodes
    assert "Start" in generate(graph, NODE_TYPES, "Plans").code


def test_updates_are_simultaneous_and_iteration_starts_from_zero() -> None:
    stored: dict[str, JsonValue] = {
        "nodes": [
            {
                "id": "entry",
                "type": "repeat-input",
                "values": {"iterations": 3, "left": "A", "right": "B"},
                "fields": [
                    {"id": "left", "name": "Left", "type": {"kind": "text"}},
                    {"id": "right", "name": "Right", "type": {"kind": "text"}},
                    {
                        "id": "last",
                        "name": "Last",
                        "type": {"kind": "number", "integer": True},
                    },
                ],
            },
            {"id": "exit", "type": "repeat-output", "zone": "entry"},
            {"id": "outside", "type": "element"},
        ],
        "wires": [
            wire("left", "entry", "right", "exit", "left"),
            wire("right", "entry", "left", "exit", "right"),
            wire("index", "entry", "iteration", "exit", "last"),
            wire("boundary", "entry", "left", "outside", "text"),
        ],
    }
    result = evaluate(Graph.model_validate(stored), NODE_TYPES)
    assert result.nodes["exit"].outputs == {"left": "B", "right": "A", "last": 2}
    assert result.wires == {
        "boundary": "Use Repeat Output to send values out of the zone"
    }
