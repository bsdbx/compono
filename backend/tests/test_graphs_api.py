"""Tests of the graph engine through the API, with node types made for the tests."""

from collections.abc import Callable, Mapping

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, JsonValue, TypeAdapter
from sqlalchemy.orm import Session

from compono import auth
from compono.api.graphs import Evaluated, GeneratedCode, NodeTypeInfo
from compono.graph.node_types import (
    EvaluateContext,
    Group,
    Input,
    NodeError,
    NodeType,
    Output,
    Property,
    Sockets,
)
from compono.graph.sockets import (
    BooleanType,
    ChoiceType,
    ElementType,
    NumberType,
    TextType,
)
from compono.graph.values import Element, Value
from compono.nodes.component import new_graph

NUMBER = NumberType()
TEXT = TextType()


def number(value: Value) -> float:
    assert isinstance(value, int | float) and not isinstance(value, bool)
    return value


def element(context: EvaluateContext) -> Mapping[str, Value]:
    text = context.inputs["text"]
    assert isinstance(text, str)
    tag = context.properties["tag"]
    assert isinstance(tag, str)
    children = tuple(
        child for child in context.groups["children"] if isinstance(child, Element)
    )
    return {
        "element": Element(tag=tag, children=(text, *children) if text else children)
    }


def broken_sockets(_: object) -> Sockets:
    raise NodeError("Sockets need a value")


TEST_TYPES = {
    node_type.type: node_type
    for node_type in [
        NodeType(
            type="add",
            name="Add",
            category="Math",
            sockets=lambda _: Sockets(
                inputs=(Input("a", "A", NUMBER, 0), Input("b", "B", NUMBER, 1)),
                outputs=(Output("sum", "Sum", NUMBER),),
            ),
            evaluate=lambda context: {
                "sum": number(context.inputs["a"]) + number(context.inputs["b"])
            },
        ),
        NodeType(
            type="element",
            name="Element",
            category="Elements",
            properties=(
                Property("tag", "Tag", ChoiceType(options=("div", "span")), "div"),
            ),
            sockets=lambda _: Sockets(
                inputs=(Input("text", "Text", TEXT, ""),),
                groups=(Group("children", "Children", ElementType()),),
                outputs=(Output("element", "Element", ElementType()),),
            ),
            evaluate=element,
        ),
        NodeType(
            type="broken",
            name="Broken",
            category="Test",
            sockets=broken_sockets,
            evaluate=lambda _: {},
        ),
    ]
}

nodes_listed = TypeAdapter(list[NodeTypeInfo])


class Error(BaseModel):
    detail: str


@pytest.fixture()
def signed_in(
    client: TestClient,
    session: Session,
    use_node_types: Callable[[Mapping[str, NodeType]], None],
) -> TestClient:
    """The client, signed in, with the test's node types."""
    account = auth.create_account(
        session, "Mira Kovalenko", "mira@acme.dev", "correct horse battery staple"
    )
    client.cookies["session"] = auth.sign_in(session, account)
    use_node_types(TEST_TYPES)
    return client


def node(node_id: str, node_type: str, **fields: JsonValue) -> JsonValue:
    return {"id": node_id, "type": node_type, **fields}


def wire(wire_id: str, start: str, end: str) -> JsonValue:
    start_node, start_socket = start.split(".", 1)
    end_node, end_socket = end.split(".", 1)
    return {
        "id": wire_id,
        "from": {"node": start_node, "socket": start_socket},
        "to": {"node": end_node, "socket": end_socket},
    }


def test_the_graph_engine_needs_a_session(client: TestClient) -> None:
    empty: JsonValue = {}
    for response in [
        client.get("/api/node-types"),
        client.post("/api/evaluate", json=empty),
    ]:
        assert response.status_code == 401
        assert Error.model_validate_json(response.text).detail == "no_session"


def test_the_node_types_say_what_a_new_node_has(signed_in: TestClient) -> None:
    response = signed_in.get("/api/node-types")

    assert response.status_code == 200
    listed = {info.type: info for info in nodes_listed.validate_json(response.text)}
    assert list(listed) == ["add", "element", "broken"]
    add = listed["add"]
    assert (add.name, add.category, add.properties) == ("Add", "Math", [])
    assert [(each.id, each.label, each.default) for each in add.sockets.inputs] == [
        ("a", "A", 0),
        ("b", "B", 1),
    ]
    assert add.sockets.outputs[0].type == NUMBER
    tag = listed["element"].properties[0]
    assert (tag.id, tag.default, tag.type) == (
        "tag",
        "div",
        ChoiceType(options=("div", "span")),
    )
    assert [group.id for group in listed["element"].sockets.groups] == ["children"]
    # Sockets it can't work out yet are none
    assert listed["broken"].sockets.inputs == []


def test_a_new_components_graph_evaluates_to_nothing(signed_in: TestClient) -> None:
    empty: JsonValue = {}
    response = signed_in.post("/api/evaluate", json=empty)

    assert response.status_code == 200
    evaluated = Evaluated.model_validate_json(response.text)
    assert (evaluated.nodes, evaluated.wires, evaluated.rendered) == ({}, {}, None)
    assert 0 <= evaluated.milliseconds < 1000


def test_evaluating_a_graph(signed_in: TestClient) -> None:
    graph: JsonValue = {
        "format": 1,
        "nodes": [
            node("sum", "add", values={"a": 2}),
            node(
                "badge", "element", properties={"tag": "span"}, values={"text": "New"}
            ),
            node("card", "element", groups={"children": ["c1"]}),
            node("after", "add"),
            node("ghost", "zebra"),
            node("waiting", "add"),
        ],
        "wires": [
            wire("w1", "badge.element", "card.children/c1"),
            wire("w2", "badge.element", "after.a"),
            wire("w3", "ghost.value", "waiting.a"),
        ],
    }

    response = signed_in.post("/api/evaluate", json=graph)

    assert response.status_code == 200
    evaluated = Evaluated.model_validate_json(response.text)
    assert evaluated.nodes["sum"].outputs == {"sum": 3}
    assert evaluated.nodes["card"].outputs == {
        "element": {
            "tag": "div",
            "key": "",
            "className": "",
            "attributes": {},
            "children": [
                {
                    "tag": "span",
                    "key": "",
                    "className": "",
                    "attributes": {},
                    "children": ["New"],
                }
            ],
        }
    }
    assert evaluated.wires == {"w2": "Element can't go into Number"}
    assert evaluated.nodes["after"].outputs == {"sum": 1}
    assert evaluated.nodes["ghost"].error == "There's no zebra node"
    assert evaluated.nodes["waiting"].skipped
    assert evaluated.nodes["waiting"].outputs == {}
    assert [group.id for group in evaluated.nodes["card"].sockets.groups] == [
        "children"
    ]


def test_a_graph_in_another_format_is_refused(signed_in: TestClient) -> None:
    refused: list[JsonValue] = [
        {"format": 2},
        {"nodes": [{"id": "a"}]},
        {"wires": [{"id": "w"}]},
    ]
    for graph in refused:
        assert signed_in.post("/api/evaluate", json=graph).status_code == 422


@pytest.fixture()
def signed_in_with_compono_nodes(client: TestClient, session: Session) -> TestClient:
    """The client, signed in, with Compono's own node types."""
    account = auth.create_account(
        session, "Mira Kovalenko", "mira@acme.dev", "correct horse battery staple"
    )
    client.cookies["session"] = auth.sign_in(session, account)
    return client


def test_compono_node_types_say_where_they_belong(
    signed_in_with_compono_nodes: TestClient,
) -> None:
    response = signed_in_with_compono_nodes.get("/api/node-types")

    listed = {info.type: info for info in nodes_listed.validate_json(response.text)}
    assert [(info.type, info.category, info.single) for info in listed.values()] == [
        ("component-input", "Component", True),
        ("component-output", "Component", True),
        ("element", "Elements", False),
        ("fragment", "Component", False),
        ("svg-element", "Elements", False),
        ("input", "Elements", False),
        ("textarea", "Elements", False),
        ("checkbox", "Elements", False),
        ("select", "Elements", False),
        ("boolean", "Values", False),
        ("number", "Values", False),
        ("text", "Values", False),
        ("choice", "Values", False),
        ("object", "Objects", False),
        ("break-object", "Objects", False),
        ("set-field", "Objects", False),
        ("merge-objects", "Objects", False),
        ("nothing", "Values", False),
        ("json", "Objects", False),
        ("get-field", "Objects", False),
        ("has-field", "Objects", False),
        ("pick-fields", "Objects", False),
        ("switch", "Logic", False),
        ("compare", "Logic", False),
        ("boolean-math", "Logic", False),
        ("default", "Logic", False),
        ("check", "Logic", False),
        ("number-check", "Logic", False),
        ("convert", "Logic", False),
        ("math", "Logic", False),
        ("clamp", "Logic", False),
        ("match", "Logic", False),
        ("join", "Text", False),
        ("text-length", "Text", False),
        ("slice", "Text", False),
        ("case", "Text", False),
        ("trim", "Text", False),
        ("pad", "Text", False),
        ("repeat", "Text", False),
        ("search", "Text", False),
        ("replace", "Text", False),
        ("pattern", "Text", False),
        ("format-number", "Text", False),
        ("encode-url", "Text", False),
        ("plural", "Text", False),
        ("date", "Date", False),
        ("date-part", "Date", False),
        ("date-math", "Date", False),
        ("format-date", "Date", False),
        ("date-difference", "Date", False),
        ("relative-time", "Date", False),
        ("list", "Lists", False),
        ("range", "Lists", False),
        ("list-length", "Lists", False),
        ("get-item", "Lists", False),
        ("slice-list", "Lists", False),
        ("concat-lists", "Lists", False),
        ("map", "Lists", False),
        ("filter", "Lists", False),
        ("sort", "Lists", False),
        ("find-item", "Lists", False),
        ("aggregate", "Lists", False),
        ("render-list", "Lists", False),
        ("for-each", "Lists", False),
        ("repeat-input", "Lists", False),
        ("repeat-output", "Lists", False),
        ("state", "Interaction", False),
        ("update-state", "Interaction", False),
        ("emit-event", "Interaction", False),
    ]
    assert [(each.id, each.on_node) for each in listed["number"].properties] == [
        ("subtype", False),
        ("value", True),
    ]
    sockets = listed["set-field"].sockets
    assert [(each.id, each.label) for each in sockets.inputs] == [
        ("object", "Object"),
        ("field", "Field Name"),
        ("value", "Value"),
    ]
    assert sockets.inputs[1].type == ChoiceType(options=())
    assert sockets.outputs[0].label == "Object"
    boolean_math = listed["boolean-math"].sockets
    assert [(each.id, each.type, each.default) for each in boolean_math.inputs] == [
        ("op", ChoiceType(options=("And", "Or", "Not")), "And"),
        ("a", BooleanType(), False),
        ("b", BooleanType(), False),
    ]
    assert [(each.label, each.type) for each in boolean_math.outputs] == [
        ("Result", BooleanType())
    ]
    assert [(each.id, each.wire_only) for each in listed["default"].sockets.inputs] == [
        ("value", True),
        ("fallback", False),
    ]
    check = listed["check"].sockets
    assert check.inputs[0].type == ChoiceType(options=("Is nothing", "Is not nothing"))
    assert check.inputs[0].default == "Is nothing"
    assert check.inputs[1].wire_only
    assert check.outputs[0].type == BooleanType()
    number_check = listed["number-check"].sockets
    assert [(each.id, each.type, each.default) for each in number_check.inputs] == [
        ("op", ChoiceType(options=("Is integer", "Is finite")), "Is integer"),
        ("value", NumberType(), None),
    ]
    assert not number_check.inputs[1].wire_only
    assert number_check.outputs[0].type == BooleanType()
    convert = listed["convert"].sockets
    assert convert.inputs[0].wire_only
    assert (convert.inputs[1].id, convert.inputs[1].label) == ("to", "To")
    assert convert.inputs[1].type == ChoiceType(options=("Number", "Text", "Boolean"))
    assert convert.inputs[1].default == "Number"
    assert convert.outputs[0].type == NumberType()
    join = listed["join"].sockets
    assert [(each.id, each.type, each.default) for each in join.inputs] == [
        ("separator", TEXT, ""),
    ]
    assert [(group.id, group.type, group.item_label) for group in join.groups] == [
        ("items", TEXT, "Item"),
    ]
    assert [(each.label, each.type) for each in join.outputs] == [("Text", TEXT)]
    slice_node = listed["slice"].sockets
    assert [(each.id, each.type, each.default) for each in slice_node.inputs] == [
        ("text", TEXT, ""),
        ("start", NumberType(integer=True), 0),
        ("end", NumberType(integer=True), None),
    ]
    assert [(each.label, each.type) for each in slice_node.outputs] == [("Text", TEXT)]
    case = listed["case"].sockets
    assert case.inputs[0].type == ChoiceType(
        options=("Upper", "Lower", "Capitalize first")
    )
    assert case.inputs[0].default == "Upper"
    trim = listed["trim"].sockets
    assert [(each.label, each.type, each.default) for each in trim.inputs] == [
        ("Side", ChoiceType(options=("Both", "Start", "End")), "Both"),
        ("Text", TEXT, ""),
    ]
    assert [(each.label, each.type) for each in trim.outputs] == [("Text", TEXT)]
    pad = listed["pad"].sockets
    assert [(each.label, each.type, each.default) for each in pad.inputs] == [
        ("Side", ChoiceType(options=("Start", "End")), "Start"),
        ("Text", TEXT, ""),
        ("Length", NumberType(integer=True, minimum=0, maximum=100_000), 0),
        ("Fill", TEXT, " "),
    ]
    assert [(each.label, each.type) for each in pad.outputs] == [("Text", TEXT)]
    assert [(group.id, group.before) for group in listed["element"].sockets.groups] == [
        ("children", "class")
    ]


def test_evaluating_says_what_the_component_renders(
    signed_in_with_compono_nodes: TestClient,
) -> None:
    empty = signed_in_with_compono_nodes.post("/api/evaluate", json=new_graph())
    rendering: JsonValue = {
        "format": 1,
        "nodes": [
            node("output", "component-output"),
            node("title", "element", values={"tag": "h3", "text": "Pro"}),
        ],
        "wires": [wire("w1", "title.element", "output.render")],
    }

    response = signed_in_with_compono_nodes.post("/api/evaluate", json=rendering)

    assert Evaluated.model_validate_json(empty.text).rendered is None
    assert Evaluated.model_validate_json(response.text).rendered == {
        "tag": "h3",
        "key": "",
        "className": "",
        "attributes": {},
        "children": ["Pro"],
        "source": ["title", None],
    }


@pytest.mark.parametrize("blocked", [False, True])
def test_only_refused_wires_on_the_render_path_block_rendering(
    signed_in_with_compono_nodes: TestClient, blocked: bool
) -> None:
    wires = [
        wire("render", "root.element", "output.render"),
        wire("child", "title.element", "root.children/title"),
        wire("loose-wire", "flag.value", "loose.text"),
    ]
    if blocked:
        wires.append(wire("title-wire", "flag.value", "title.text"))
    graph: JsonValue = {
        "nodes": [
            node("output", "component-output"),
            node("root", "element", groups={"children": ["title"]}),
            node("title", "element", values={"tag": "h3", "text": "Pro"}),
            node("flag", "boolean"),
            node("loose", "element"),
        ],
        "wires": wires,
    }

    response = signed_in_with_compono_nodes.post("/api/evaluate", json=graph)

    assert response.status_code == 200
    evaluated = Evaluated.model_validate_json(response.text)
    assert evaluated.wires["loose-wire"] == "Boolean can't go into Text"
    assert evaluated.render_error_wire == ("title-wire" if blocked else None)
    assert (evaluated.rendered is None) == blocked


@pytest.mark.parametrize("operation", ["Not", "Or"])
def test_boolean_math_only_uses_b_for_binary_operations(
    signed_in_with_compono_nodes: TestClient, operation: str
) -> None:
    graph: JsonValue = {
        "nodes": [
            node("choice", "choice", properties={"value": operation}),
            node("text", "text", properties={"value": "Invalid"}),
            node("math", "boolean-math", values={"a": True}),
            node("element", "element", exposed=["hidden"], values={"text": "Visible"}),
            node("output", "component-output"),
        ],
        "wires": [
            wire("operator", "choice.value", "math.op"),
            wire("b", "text.value", "math.b"),
            wire("result", "math.result", "element.hidden"),
            wire("render", "element.element", "output.render"),
        ],
    }
    response = signed_in_with_compono_nodes.post("/api/evaluate", json=graph)

    assert response.status_code == 200
    evaluated = Evaluated.model_validate_json(response.text)
    assert evaluated.render_error_wire == (None if operation == "Not" else "b")
    assert (evaluated.rendered is not None) == (operation == "Not")
    assert ("b" in [item.id for item in evaluated.nodes["math"].sockets.inputs]) == (
        operation != "Not"
    )


def test_code_needs_a_session(client: TestClient) -> None:
    body: JsonValue = {"name": "Card", "graph": {}}
    response = client.post("/api/code", json=body)

    assert response.status_code == 401


def test_a_component_as_code(signed_in_with_compono_nodes: TestClient) -> None:
    rendering: JsonValue = {
        "nodes": [
            node("output", "component-output"),
            node("title", "element", values={"tag": "h3", "text": "Pro"}),
        ],
        "wires": [wire("w1", "title.element", "output.render")],
    }

    body: JsonValue = {"name": "pricing card", "graph": rendering}
    response = signed_in_with_compono_nodes.post("/api/code", json=body)

    assert response.status_code == 200
    assert GeneratedCode.model_validate_json(response.text) == GeneratedCode(
        filename="PricingCard.jsx",
        code=(
            "export default function PricingCard() {\n"
            "  return (\n"
            "    <h3>Pro</h3>\n"
            "  );\n"
            "}\n"
        ),
        errors=[],
    )


def test_a_component_in_error_says_why_it_isnt_code(
    signed_in_with_compono_nodes: TestClient,
) -> None:
    broken: JsonValue = {
        "nodes": [
            node("output", "component-output"),
            node("title", "element", values={"tag": "h7"}),
        ],
        "wires": [wire("w1", "title.element", "output.render")],
    }

    body: JsonValue = {"name": "Card", "graph": broken}
    response = signed_in_with_compono_nodes.post("/api/code", json=body)

    assert GeneratedCode.model_validate_json(response.text) == GeneratedCode(
        filename="Card.jsx",
        code=None,
        errors=["Element: A value typed in isn't a Choice"],
    )
