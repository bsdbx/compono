"""Tests of Compono's node types: the component's, elements and values."""

import math
import pkgutil
from datetime import UTC, datetime

import pytest
from pydantic import JsonValue

import compono.nodes
from compono.graph.evaluate import Evaluation, evaluate
from compono.graph.model import Graph
from compono.graph.node_types import EvaluateContext, NodeError
from compono.graph.sockets import (
    BooleanType,
    ChoiceType,
    ElementType,
    ListType,
    NothingType,
    NumberType,
    ObjectType,
    SlotType,
    SocketType,
    TextType,
    name_of,
)
from compono.graph.values import Element, Value
from compono.nodes import NODE_TYPES
from compono.nodes.component import new_graph
from compono.nodes.elements import ELEMENT_NODE

TEXT = TextType()
LINK = TextType(link=True)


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


def prop(
    prop_id: str, name: str, socket_type: JsonValue, **fields: JsonValue
) -> JsonValue:
    return {"id": prop_id, "name": name, "type": socket_type, **fields}


def run(
    nodes: list[JsonValue],
    wires: list[JsonValue] | None = None,
    props: list[JsonValue] | None = None,
) -> Evaluation:
    stored: dict[str, JsonValue] = {
        "format": 1,
        "props": props or [],
        "nodes": nodes,
        "wires": wires or [],
    }
    return evaluate(Graph.model_validate(stored), NODE_TYPES)


def output(evaluation: Evaluation, node_id: str, socket: str = "value") -> Value:
    return evaluation.nodes[node_id].outputs.get(socket)


@pytest.mark.parametrize("class_name", ["", " \n ", "rounded-lg"])
def test_element_visual_style_respects_class_name(class_name: str) -> None:
    rendered = output(
        run(
            [
                node(
                    "card",
                    "element",
                    values={"class": class_name},
                    style={"padding": 16, "borderWidth": 0, "color": "#009988"},
                )
            ]
        ),
        "card",
        "element",
    )
    assert isinstance(rendered, Element)
    assert dict(rendered.style) == (
        {}
        if class_name.strip()
        else {
            "padding": "16px",
            "borderWidth": "0px",
            "color": "#009988",
            "borderStyle": "solid",
        }
    )


def test_every_module_of_node_types_is_listed() -> None:
    modules = {
        module.name
        for module in pkgutil.iter_modules(compono.nodes.__path__)
        if not module.name.startswith("_")
    }

    assert modules == {
        module.__name__.rpartition(".")[2] for module in compono.nodes.MODULES
    }


def test_the_node_types_and_their_categories() -> None:
    assert [(each.type, each.category) for each in NODE_TYPES.values()] == [
        ("component-input", "Component"),
        ("component-output", "Component"),
        ("element", "Elements"),
        ("fragment", "Component"),
        ("svg-element", "Elements"),
        ("input", "Elements"),
        ("textarea", "Elements"),
        ("checkbox", "Elements"),
        ("select", "Elements"),
        ("boolean", "Values"),
        ("number", "Values"),
        ("text", "Values"),
        ("choice", "Values"),
        ("object", "Objects"),
        ("break-object", "Objects"),
        ("set-field", "Objects"),
        ("merge-objects", "Objects"),
        ("nothing", "Values"),
        ("json", "Objects"),
        ("get-field", "Objects"),
        ("has-field", "Objects"),
        ("pick-fields", "Objects"),
        ("switch", "Logic"),
        ("compare", "Logic"),
        ("boolean-math", "Logic"),
        ("default", "Logic"),
        ("check", "Logic"),
        ("number-check", "Logic"),
        ("convert", "Logic"),
        ("math", "Logic"),
        ("clamp", "Logic"),
        ("match", "Logic"),
        ("join", "Text"),
        ("text-length", "Text"),
        ("slice", "Text"),
        ("case", "Text"),
        ("trim", "Text"),
        ("pad", "Text"),
        ("repeat", "Text"),
        ("search", "Text"),
        ("replace", "Text"),
        ("pattern", "Text"),
        ("format-number", "Text"),
        ("encode-url", "Text"),
        ("plural", "Text"),
        ("date", "Date"),
        ("date-part", "Date"),
        ("date-math", "Date"),
        ("format-date", "Date"),
        ("date-difference", "Date"),
        ("relative-time", "Date"),
        ("list", "Lists"),
        ("range", "Lists"),
        ("list-length", "Lists"),
        ("get-item", "Lists"),
        ("slice-list", "Lists"),
        ("concat-lists", "Lists"),
        ("map", "Lists"),
        ("filter", "Lists"),
        ("sort", "Lists"),
        ("find-item", "Lists"),
        ("aggregate", "Lists"),
        ("render-list", "Lists"),
        ("for-each", "Lists"),
        ("repeat-input", "Lists"),
        ("repeat-output", "Lists"),
        ("state", "Interaction"),
        ("update-state", "Interaction"),
        ("emit-event", "Interaction"),
    ]


def test_saved_template_nodes_are_reported_as_unsupported() -> None:
    evaluation = run(
        [
            node("old", "template", properties={"template": "Hi {name}!"}),
            node("title", "element", values={"tag": "h3"}),
        ],
        [wire("w1", "old.text", "title.text")],
    )

    assert evaluation.nodes["old"].error == "There's no template node"
    assert evaluation.nodes["title"].skipped


def test_match_uses_its_default_when_an_optional_choice_has_no_value() -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node(
                "plan",
                "match",
                values={"choice:monthly": "Monthly", "default": "Select a plan"},
            ),
        ],
        [wire("plan", "input.plan", "plan.value")],
        [prop("plan", "plan", {"kind": "choice", "options": ["monthly", "yearly"]})],
    )
    assert evaluation.wires == {}
    assert output(evaluation, "plan", "result") == "Select a plan"
    assert [socket.label for socket in evaluation.nodes["plan"].sockets.inputs] == [
        "Value",
        "monthly",
        "yearly",
        "Default",
    ]


def test_a_new_component_has_its_input_and_output() -> None:
    graph = Graph.model_validate(new_graph())
    evaluation = evaluate(graph, NODE_TYPES)

    assert [each.type for each in graph.nodes] == [
        "component-input",
        "component-output",
    ]
    assert all(result.error is None for result in evaluation.nodes.values())


PROPS: list[JsonValue] = [
    prop("p1", "title", {"kind": "text"}, default="Pro"),
    prop(
        "p2",
        "price",
        {"kind": "number", "integer": True, "minimum": 0, "maximum": 9999, "step": 1},
        default=24,
        description="Monthly price in dollars",
    ),
    prop("p3", "period", {"kind": "choice", "options": ["month", "year"]}),
    prop("p4", "featured", {"kind": "boolean"}, default=True),
    prop("p5", "ctaHref", {"kind": "text", "link": True}, required=True),
]


def test_component_input_gives_each_prop_its_default_or_nothing() -> None:
    evaluation = run([node("in", "component-input")], props=PROPS)

    result = evaluation.nodes["in"]
    assert [(each.id, each.label) for each in result.sockets.outputs] == [
        ("p1", "title"),
        ("p2", "price"),
        ("p3", "period"),
        ("p4", "featured"),
        ("p5", "ctaHref"),
    ]
    assert result.sockets.outputs[1].type == NumberType(
        integer=True, minimum=0, maximum=9999, step=1
    )
    assert result.outputs == {
        "p1": "Pro",
        "p2": 24,
        "p3": None,
        "p4": True,
        "p5": None,
    }


@pytest.mark.parametrize(
    ("props", "error"),
    [
        (
            [prop("p1", "Title", {"kind": "text"})],
            "Title can't be a prop's name. Start with a lowercase letter, then use letters and digits",
        ),
        (
            [prop("p1", "cta-href", {"kind": "text"})],
            "cta-href can't be a prop's name. Start with a lowercase letter, then use letters and digits",
        ),
        (
            [
                prop("p1", "title", {"kind": "text"}),
                prop("p2", "title", {"kind": "text"}),
            ],
            "Two props are named title",
        ),
        ([prop("p1", "body", {"kind": "slot"})], "body can't be Slot"),
        (
            [prop("p1", "price", {"kind": "number", "maximum": 10}, default=24)],
            "price's default is more than 10",
        ),
    ],
)
def test_props_that_react_cant_take_are_component_inputs_error(
    props: list[JsonValue], error: str
) -> None:
    evaluation = run([node("in", "component-input")], props=props)

    assert evaluation.nodes["in"].error == error


def test_a_component_has_one_input_and_one_output() -> None:
    evaluation = run(
        [
            node("in", "component-input"),
            node("out", "component-output"),
            node("in2", "component-input"),
            node("out2", "component-output"),
        ]
    )

    assert evaluation.nodes["in"].error is None
    assert evaluation.nodes["in2"].error == "A component has one Component Input"
    assert evaluation.nodes["out2"].error == "A component has one Component Output"


def test_component_output_renders_an_element_and_nothing_else() -> None:
    evaluation = run(
        [
            node("title", "text", properties={"value": "Pro"}),
            node("card", "element", values={"text": "Pro"}),
            node("out", "component-output"),
            node("wrong", "component-output"),
        ],
        [
            wire("w1", "card.element", "out.render"),
            wire("w2", "title.value", "out.render"),
        ],
    )

    assert evaluation.nodes["out"].sockets.inputs[0].type == SlotType()
    assert evaluation.nodes["out"].inputs == {
        "render": Element(tag="div", children=("Pro",))
    }
    assert evaluation.wires == {"w2": "Its input already has a wire"}


def test_an_element_puts_its_text_children_and_attributes_together() -> None:
    evaluation = run(
        [
            node("badge", "element", values={"tag": "span", "text": "Most popular"}),
            node("nothing", "nothing"),
            node(
                "card",
                "element",
                values={"text": "Pro", "class": "card"},
                groups={"children": ["c1", "c2"]},
                properties={
                    "id": "pro",
                    "key": "pro",
                    "title": "The Pro plan",
                    "role": "region",
                    "tabindex": 0,
                    "hidden": True,
                },
            ),
        ],
        [
            wire("w1", "badge.element", "card.children/c1"),
            wire("w2", "nothing.value", "card.children/c2"),
        ],
    )

    assert output(evaluation, "card", "element") == Element(
        tag="div",
        class_name="card",
        key="pro",
        attributes=(
            ("id", "pro"),
            ("title", "The Pro plan"),
            ("role", "region"),
            ("tabindex", 0),
            ("hidden", True),
        ),
        # A child that is Nothing isn't rendered
        children=("Pro", Element(tag="span", children=("Most popular",))),
    )


def test_an_elements_sockets_follow_its_tag() -> None:
    evaluation = run(
        [
            node("div", "element"),
            node("link", "element", values={"tag": "a"}),
            node("image", "element", values={"tag": "img"}),
            node("pick", "choice", properties={"value": "a"}),
            node("wired", "element"),
        ],
        [wire("w1", "pick.value", "wired.tag")],
    )

    def inputs(node_id: str) -> list[str]:
        return [each.id for each in evaluation.nodes[node_id].sockets.inputs]

    assert inputs("div") == ["tag", "text", "class"]
    assert [
        (group.id, group.before) for group in evaluation.nodes["div"].sockets.groups
    ] == [("children", "class")]
    assert inputs("link") == ["tag", "href", "text", "class"]
    assert evaluation.nodes["link"].sockets.inputs[1].type == LINK
    # An image has no text or children
    assert inputs("image") == ["tag", "src", "alt", "class"]
    assert evaluation.nodes["image"].sockets.groups == ()
    # A Choice wired in can only be its own value
    assert inputs("wired") == ["tag", "href", "text", "class"]
    assert output(evaluation, "wired", "element") == Element(tag="a")
    assert evaluation.wires == {}


def test_semantic_attributes_follow_the_element_tag() -> None:
    evaluation = run(
        [
            node(
                "button",
                "element",
                values={"tag": "button", "type": "button", "disabled": True},
                properties={"aria-label": "Delete item", "aria-pressed": False},
            ),
            node("label", "element", values={"tag": "label", "for": "name"}),
            node("section", "element", values={"tag": "section", "disabled": True}),
        ]
    )
    assert output(evaluation, "button", "element") == Element(
        "button",
        attributes=(
            ("type", "button"),
            ("disabled", True),
            ("aria-label", "Delete item"),
            ("aria-pressed", "false"),
        ),
    )
    assert output(evaluation, "label", "element") == Element(
        "label", attributes=(("for", "name"),)
    )
    assert output(evaluation, "section", "element") == Element("section")


def test_table_header_only_shows_scope_when_saved_or_wired() -> None:
    result = run(
        [
            node("fresh", "element", values={"tag": "th"}),
            node("saved", "element", values={"tag": "th", "scope": "row"}),
            node("wired", "element", values={"tag": "th"}),
            node("choice", "choice", properties={"value": "col"}),
        ],
        [wire("scope", "choice.value", "wired.scope")],
    )

    assert {socket.id for socket in result.nodes["fresh"].sockets.inputs} == {
        "tag",
        "colspan",
        "rowspan",
        "text",
        "class",
    }
    assert not result.wires
    assert output(result, "saved", "element") == Element(
        "th", attributes=(("scope", "row"),)
    )
    assert output(result, "wired", "element") == Element(
        "th", attributes=(("scope", "col"),)
    )


def test_svg_shapes_keep_their_attributes_and_child_order() -> None:
    evaluation = run(
        [
            node(
                "svg",
                "svg-element",
                groups={"children": ["line", "circle"]},
                properties={"aria-hidden": True},
            ),
            node(
                "line",
                "svg-element",
                values={"tag": "path", "d": "M0 12h24", "stroke-width": 1.5},
            ),
            node("circle", "svg-element", values={"tag": "circle", "r": 4}),
        ],
        [
            wire("w1", "circle.element", "svg.children/circle"),
            wire("w2", "line.element", "svg.children/line"),
        ],
    )
    assert evaluation.wires == {}
    assert evaluation.nodes["line"].sockets.groups == ()
    assert output(evaluation, "svg", "element") == Element(
        "svg",
        attributes=(
            ("viewBox", "0 0 24 24"),
            ("width", 24),
            ("height", 24),
            ("aria-hidden", "true"),
        ),
        children=(
            Element("path", attributes=(("d", "M0 12h24"), ("stroke-width", 1.5))),
            Element("circle", attributes=(("cx", 12), ("cy", 12), ("r", 4))),
        ),
    )


@pytest.mark.parametrize(
    ("options", "default", "tag", "image", "refusal"),
    [
        (
            [],
            None,
            "h2",
            Element(tag="img", attributes=(("src", "/logo.svg"), ("alt", ""))),
            "No choice selected",
        ),
        (
            ["a"],
            None,
            "h2",
            Element(tag="img", attributes=(("src", "/logo.svg"), ("alt", ""))),
            "No choice selected",
        ),
        (["a"], "a", "a", Element(tag="a"), None),
        (["a", "Large"], "a", "a", Element(tag="a"), None),
        (
            ["a", "Large"],
            "Large",
            "h2",
            Element(tag="img", attributes=(("src", "/logo.svg"), ("alt", ""))),
            "Tag can't be Large",
        ),
    ],
)
def test_element_tag_sockets_follow_the_value_of_a_choice_prop(
    options: list[str],
    default: str | None,
    tag: str,
    image: Element,
    refusal: str | None,
) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("heading", "element", values={"tag": "h2"}),
            node("logo", "element", values={"tag": "img", "src": "/logo.svg"}),
        ],
        [wire("w1", "input.p1", "heading.tag"), wire("w2", "input.p1", "logo.tag")],
        [
            prop(
                "p1",
                "tag",
                {"kind": "choice", "options": list(options)},
                default=default,
            )
        ],
    )

    assert evaluation.wires == (
        {} if refusal is None else {"w1": refusal, "w2": refusal}
    )
    assert [each.id for each in evaluation.nodes["heading"].sockets.inputs] == (
        ["tag", "href", "text", "class"] if tag == "a" else ["tag", "text", "class"]
    )
    assert [each.id for each in evaluation.nodes["logo"].sockets.inputs] == (
        ["tag", "href", "text", "class"]
        if tag == "a"
        else ["tag", "src", "alt", "class"]
    )
    assert output(evaluation, "heading", "element") == Element(tag=tag)
    assert output(evaluation, "logo", "element") == image


@pytest.mark.parametrize(
    "link",
    [
        "https://acme.dev/pricing",
        "/pricing",
        "#plans",
        "?plan=pro",
        "mailto:sales@acme.dev",
        "tel:+380441234567",
    ],
)
def test_a_link_that_goes_somewhere_is_kept(link: str) -> None:
    evaluation = run([node("cta", "element", values={"tag": "a", "href": link})])

    element = output(evaluation, "cta", "element")
    assert isinstance(element, Element)
    assert element.attributes == (("href", link),)


def test_changing_element_tags_keeps_inactive_wires_without_using_them() -> None:
    def for_tag(tag: str) -> Evaluation:
        return run(
            [
                node("child", "element", values={"tag": "span", "text": "A child"}),
                node("text", "text", properties={"value": "Some text"}),
                node(
                    "parent",
                    "element",
                    values={"tag": tag, "src": "/image.svg"},
                    groups={"children": ["row"]},
                ),
            ],
            [
                wire("child", "child.element", "parent.children/row"),
                wire("text", "text.value", "parent.text"),
            ],
        )

    image = for_tag("img")
    assert image.wires == {}
    assert image.inactive_wires == {"child", "text"}
    assert output(image, "parent", "element") == Element(
        tag="img", attributes=(("src", "/image.svg"), ("alt", ""))
    )
    section = for_tag("section")
    assert section.wires == {}
    assert section.inactive_wires == set()
    assert output(section, "parent", "element") == Element(
        tag="section", children=("Some text", Element("span", children=("A child",)))
    )


@pytest.mark.parametrize(
    ("tag", "values", "error"),
    [
        ("a", {"href": "javascript:alert(1)"}, "Href can't be a javascript: link"),
        ("a", {"href": "  JavaScript:alert(1)"}, "Href can't be a javascript: link"),
        ("a", {"href": "java\tscript:alert(1)"}, "Href can't be a javascript: link"),
        ("img", {"src": "data:text/html,hi"}, "Src can't be a data: link"),
    ],
)
def test_a_link_that_runs_code_is_refused(
    tag: str, values: dict[str, JsonValue], error: str
) -> None:
    evaluation = run([node("bad", "element", values={"tag": tag, **values})])

    assert evaluation.nodes["bad"].error == error


def test_an_image_has_its_source_and_alternative_text() -> None:
    evaluation = run(
        [
            node(
                "logo",
                "element",
                values={"tag": "img", "src": "/logo.svg", "alt": "Acme"},
            )
        ]
    )

    assert output(evaluation, "logo", "element") == Element(
        tag="img", attributes=(("src", "/logo.svg"), ("alt", "Acme"))
    )


def test_a_tag_that_isnt_html_is_refused() -> None:
    evaluation = run(
        [
            node("typed", "element", values={"tag": "script"}),
            node("pick", "choice", properties={"value": "script"}),
            node("wired", "element"),
        ],
        [wire("w1", "pick.value", "wired.tag")],
    )

    assert evaluation.nodes["typed"].error == "A value typed in isn't a Choice"
    assert evaluation.wires == {"w1": "Tag can't be script"}


def test_a_fragment_groups_children_without_an_element() -> None:
    evaluation = run(
        [
            node("one", "element", values={"text": "One"}),
            node("two", "element", values={"text": "Two"}),
            node(
                "both",
                "fragment",
                groups={"children": ["c2", "c1"]},
                properties={"key": "pair"},
            ),
        ],
        [
            wire("w1", "one.element", "both.children/c1"),
            wire("w2", "two.element", "both.children/c2"),
        ],
    )

    assert output(evaluation, "both", "element") == Element(
        tag="",
        key="pair",
        children=(
            Element(tag="div", children=("Two",)),
            Element(tag="div", children=("One",)),
        ),
    )


def test_value_nodes_give_the_value_set_on_them() -> None:
    evaluation = run(
        [
            node("on", "boolean", properties={"value": True}),
            node("off", "boolean"),
            node("price", "number", properties={"value": 24.5}),
            node("title", "text", properties={"value": "Get started"}),
            node("tag", "choice", properties={"value": "h3"}),
            node("unset", "choice"),
            node("none", "nothing", properties={"value": "undefined"}),
        ]
    )

    assert (output(evaluation, "on"), output(evaluation, "off")) == (True, False)
    assert output(evaluation, "price") == 24.5
    assert output(evaluation, "title") == "Get started"
    assert output(evaluation, "tag") == "h3"
    # No option chosen is Nothing
    assert output(evaluation, "unset") is None
    assert output(evaluation, "none") is None
    types = {
        node_id: evaluation.nodes[node_id].sockets.outputs[0].type
        for node_id in ["on", "price", "title", "tag", "unset", "none"]
    }
    assert types == {
        "on": BooleanType(),
        "price": NumberType(),
        "title": TEXT,
        "tag": ChoiceType(options=("h3",)),
        "unset": ChoiceType(options=()),
        "none": NothingType(),
    }


def test_wired_value_settings_determine_the_output_socket_type() -> None:
    evaluation = run(
        [
            node("mode", "choice", properties={"value": "Integer"}),
            node("link_mode", "choice", properties={"value": "Link"}),
            node("tag", "text", properties={"value": "h3"}),
            node("number", "number", exposed=["subtype"]),
            node("text", "text", exposed=["subtype"], properties={"value": "/plans"}),
            node("choice", "choice", exposed=["value"]),
            node("anchor", "element", values={"tag": "a"}),
        ],
        [
            wire("integer", "mode.value", "number.subtype"),
            wire("link", "link_mode.value", "text.subtype"),
            wire("tag", "tag.value", "choice.value"),
            wire("href", "text.value", "anchor.href"),
        ],
    )
    assert evaluation.wires == {}
    assert evaluation.nodes["number"].sockets.outputs[0].type == NumberType(
        integer=True
    )
    assert evaluation.nodes["text"].sockets.outputs[0].type == LINK
    assert evaluation.nodes["choice"].sockets.outputs[0].type == ChoiceType(
        options=("h3",)
    )
    assert output(evaluation, "anchor", "element") == Element(
        tag="a", attributes=(("href", "/plans"),)
    )


def test_values_set_on_a_node_show_there() -> None:
    on_node = {
        node_type.type: [each.id for each in node_type.properties if each.on_node]
        for node_type in NODE_TYPES.values()
    }

    assert on_node == {
        "component-input": [],
        "component-output": [],
        "element": [],
        "fragment": [],
        "svg-element": [],
        "input": [],
        "textarea": [],
        "checkbox": [],
        "select": [],
        "boolean": ["value"],
        "number": ["value"],
        "text": ["value"],
        "choice": ["value"],
        "object": [],
        "break-object": [],
        "set-field": [],
        "merge-objects": [],
        "nothing": ["value"],
        "json": [],
        "get-field": [],
        "has-field": [],
        "pick-fields": [],
        "switch": [],
        "compare": [],
        "boolean-math": [],
        "default": [],
        "check": [],
        "number-check": [],
        "convert": [],
        "math": [],
        "clamp": [],
        "match": [],
        "join": [],
        "text-length": [],
        "slice": [],
        "case": [],
        "trim": [],
        "pad": [],
        "repeat": [],
        "search": [],
        "replace": [],
        "pattern": [],
        "format-number": [],
        "encode-url": [],
        "plural": [],
        "date": [],
        "date-part": [],
        "date-math": [],
        "format-date": [],
        "date-difference": [],
        "relative-time": [],
        "list": [],
        "range": [],
        "list-length": [],
        "get-item": [],
        "slice-list": [],
        "concat-lists": [],
        "map": [],
        "filter": [],
        "sort": [],
        "find-item": [],
        "aggregate": [],
        "render-list": [],
        "for-each": [],
        "repeat-input": [],
        "repeat-output": [],
        "state": [],
        "update-state": [],
        "emit-event": [],
    }


def test_an_object_builds_its_shape_and_value_from_independent_inputs() -> None:
    evaluation = run(
        [
            node("label", "text", properties={"value": "New"}),
            node(
                "object",
                "object",
                fields=[
                    {"id": "label-id", "name": "label", "type": {"kind": "text"}},
                    {
                        "id": "count-id",
                        "name": "count",
                        "type": {"kind": "number", "integer": True},
                    },
                    {"id": "flag-id", "name": "highlight", "type": {"kind": "boolean"}},
                ],
                values={"label-id": "Old", "count-id": 3},
            ),
            node(
                "outer",
                "object",
                fields=[
                    {
                        "id": "item",
                        "name": "item",
                        "type": {"kind": "object", "fields": {}},
                    }
                ],
            ),
        ],
        [
            wire("w1", "label.value", "object.label-id"),
            wire("w2", "object.value", "outer.item"),
        ],
    )

    sockets = evaluation.nodes["object"].sockets
    assert [(each.id, each.label) for each in sockets.inputs] == [
        ("label-id", "label"),
        ("count-id", "count"),
        ("flag-id", "highlight"),
    ]
    assert sockets.groups == ()
    shape = ObjectType(
        fields={
            "label": TEXT,
            "count": NumberType(integer=True),
            "highlight": BooleanType(),
        }
    )
    assert sockets.outputs[0].type == shape
    assert evaluation.nodes["outer"].sockets.outputs[0].type == ObjectType(
        fields={"item": shape}
    )
    assert output(evaluation, "outer") == {
        "item": {"label": "New", "count": 3, "highlight": False}
    }
    assert evaluation.wires == {}


def test_an_empty_object_has_an_empty_value_and_shape() -> None:
    evaluation = run([node("object", "object")])

    assert output(evaluation, "object") == {}
    assert evaluation.nodes["object"].sockets.outputs[0].type == ObjectType(fields={})


def test_an_object_field_follows_the_connected_type_and_subtype() -> None:
    stored = node(
        "object",
        "object",
        fields=[{"id": "field-id", "name": "field", "type": {"kind": "text"}}],
        values={"field-id": "Local"},
    )
    number = node("number", "number", properties={"value": 3, "subtype": "Integer"})
    link = node("link", "text", properties={"value": "/pricing", "subtype": "Link"})
    for source, start, expected in [
        (number, "number", NumberType(integer=True)),
        (link, "link", LINK),
    ]:
        evaluation = run(
            [stored, source], [wire("wire", f"{start}.value", "object.field-id")]
        )
        sockets = evaluation.nodes["object"].sockets
        assert sockets.inputs[0].type == expected
        assert sockets.outputs[0].type == ObjectType(fields={"field": expected})
        assert evaluation.wires == {}
    assert output(run([stored]), "object") == {"field": "Local"}


def test_break_object_exposes_each_field_with_its_name_type_and_value() -> None:
    nodes = [
        node(
            "object",
            "object",
            fields=[
                {
                    "id": "link",
                    "name": "cta/link",
                    "type": {"kind": "text", "link": True},
                },
                {
                    "id": "count",
                    "name": "count",
                    "type": {"kind": "number", "integer": True},
                },
                {
                    "id": "settings",
                    "name": "settings",
                    "type": {
                        "kind": "object",
                        "fields": {"featured": {"kind": "boolean"}},
                    },
                },
            ],
            values={"link": "/pricing", "count": 3, "settings": {"featured": True}},
        ),
        node("break", "break-object"),
        node("cta", "element", values={"tag": "a"}),
    ]
    assert run(nodes).nodes["break"].sockets.outputs == ()
    evaluation = run(
        nodes,
        [
            wire("object", "object.value", "break.object"),
            wire("href", "break.field:cta%2Flink", "cta.href"),
        ],
    )
    result = evaluation.nodes["break"]
    assert [
        (socket.id, socket.label, socket.type) for socket in result.sockets.outputs
    ] == [
        ("field:cta%2Flink", "cta/link", LINK),
        ("field:count", "count", NumberType(integer=True)),
        ("field:settings", "settings", ObjectType(fields={"featured": BooleanType()})),
    ]
    assert result.outputs == {
        "field:cta%2Flink": "/pricing",
        "field:count": 3,
        "field:settings": {"featured": True},
    }
    assert evaluation.wires == {}
    assert output(evaluation, "cta", "element") == Element(
        tag="a", attributes=(("href", "/pricing"),)
    )


@pytest.mark.parametrize("field", ["removed", "title", ""])
def test_set_field_only_replaces_a_field_present_in_the_input(field: str) -> None:
    original: dict[str, JsonValue] = {"title": "Pricing", "public": True}
    shape = {"title": TEXT, "public": BooleanType()}
    evaluation = run(
        [
            node("source", "component-input"),
            node("rating", "number", properties={"value": 4, "subtype": "Integer"}),
            node("set", "set-field", properties={"field": field}),
            node("break", "break-object"),
        ],
        [
            wire("object", "source.card", "set.object"),
            wire("value", "rating.value", "set.value"),
            wire("updated", "set.value", "break.object"),
        ],
        [
            prop(
                "card",
                "card",
                {
                    "kind": "object",
                    "fields": {
                        "title": {"kind": "text"},
                        "public": {"kind": "boolean"},
                    },
                },
                default=original,
            )
        ],
    )

    values = dict(original)
    if field in shape:
        values[field] = 4
        shape[field] = NumberType(integer=True)
    assert evaluation.wires == {}
    assert output(evaluation, "source", "card") == original
    assert output(evaluation, "set") == values
    sockets = evaluation.nodes["set"].sockets
    assert [item.id for item in sockets.inputs] == ["object", "field", "value"]
    assert sockets.inputs[1].type == ChoiceType(options=("title", "public"))
    assert sockets.outputs[0].label == "Object"
    assert [
        (item.label, item.type) for item in evaluation.nodes["break"].sockets.outputs
    ] == list(shape.items())


@pytest.mark.parametrize("choice", ["subtitle", "obsolete", ""])
def test_set_field_accepts_a_wired_choice_from_the_objects_fields(choice: str) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("selection", "choice", properties={"value": choice}),
            node("set", "set-field", values={"field": "title", "value": "New"}),
        ],
        [
            wire("object", "input.card", "set.object"),
            wire("field", "selection.value", "set.field"),
        ],
        [
            prop(
                "card",
                "card",
                {
                    "kind": "object",
                    "fields": {"title": {"kind": "text"}, "subtitle": {"kind": "text"}},
                },
                default={"title": "Pricing", "subtitle": "Details"},
            ),
        ],
    )

    if choice == "subtitle":
        assert evaluation.wires == {}
        assert output(evaluation, "set") == {"title": "Pricing", "subtitle": "New"}
    else:
        assert "field" in evaluation.wires
        assert output(evaluation, "set") == {"title": "New", "subtitle": "Details"}


@pytest.mark.parametrize("provided", [True, False])
def test_merge_objects_takes_shared_values_and_types_from_override(
    provided: bool,
) -> None:
    evaluation = run(
        [
            node("source", "component-input"),
            node("merge", "merge-objects"),
            node("break", "break-object"),
        ],
        [
            wire("base", "source.base", "merge.base"),
            wire("override", "source.override", "merge.override"),
            wire("merged", "merge.value", "break.object"),
        ],
        [
            prop(
                "base",
                "base",
                {
                    "kind": "object",
                    "fields": {"title": {"kind": "text"}, "rating": {"kind": "text"}},
                },
                default={"title": "Pricing", "rating": "Unrated"},
            ),
            prop(
                "override",
                "override",
                {
                    "kind": "object",
                    "fields": {
                        "rating": {"kind": "number", "integer": True},
                        "link": {"kind": "text", "link": True},
                    },
                },
                default={"rating": 4, "link": "/pricing"} if provided else None,
            ),
        ],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "source", "base") == {
        "title": "Pricing",
        "rating": "Unrated",
    }
    assert output(evaluation, "merge") == {
        "title": "Pricing",
        "rating": 4 if provided else None,
        "link": "/pricing" if provided else None,
    }
    assert [
        (item.label, item.type) for item in evaluation.nodes["break"].sockets.outputs
    ] == [("title", TEXT), ("rating", NumberType(integer=True)), ("link", LINK)]


def test_a_number_can_be_whole() -> None:
    evaluation = run(
        [
            node("whole", "number", properties={"subtype": "Integer", "value": 24.0}),
            node("half", "number", properties={"subtype": "Integer", "value": 2.5}),
            node("price", "element"),
        ],
        [wire("w1", "whole.value", "price.text")],
    )

    assert output(evaluation, "whole") == 24
    assert evaluation.nodes["whole"].sockets.outputs[0].type == NumberType(integer=True)
    assert evaluation.nodes["half"].error == "2.5 isn't a whole number"
    assert evaluation.wires == {"w1": "Integer can't go into Text"}


def test_old_number_presets_load_as_editable_values() -> None:
    evaluation = run(
        [
            node("pi", "number", properties={"constant": "Pi", "value": 1}),
            node("e", "number", properties={"constant": "E"}, exposed=["constant"]),
            node("custom", "number", properties={"constant": "Custom", "value": 4}),
            node("choice", "choice", properties={"value": "Pi"}),
        ],
        [wire("retired", "choice.value", "e.constant")],
    )

    assert output(evaluation, "pi") == math.pi
    assert output(evaluation, "e") == math.e
    assert output(evaluation, "custom") == 4
    assert evaluation.nodes["e"].sockets.inputs == ()
    assert evaluation.wires == {}


def test_a_text_can_be_a_link() -> None:
    evaluation = run(
        [
            node("href", "text", properties={"subtype": "Link", "value": "/pricing"}),
            node("plain", "text", properties={"value": "/pricing"}),
            node("cta", "element", values={"tag": "a"}),
            node("other", "element", values={"tag": "a"}),
        ],
        [
            wire("w1", "href.value", "cta.href"),
            wire("w2", "plain.value", "other.href"),
        ],
    )

    assert evaluation.nodes["href"].sockets.outputs[0].type == LINK
    assert evaluation.wires == {"w2": "Text can't go into Link"}
    element = output(evaluation, "cta", "element")
    assert isinstance(element, Element)
    assert element.attributes == (("href", "/pricing"),)


def test_a_choice_fits_any_choice_that_has_its_value() -> None:
    evaluation = run(
        [
            node("tag", "choice", properties={"value": "h3"}),
            node("heading", "element"),
            node("number", "number"),
            node("other", "element"),
        ],
        [
            wire("w1", "tag.value", "heading.tag"),
            wire("w2", "number.value", "other.tag"),
        ],
    )

    assert output(evaluation, "heading", "element") == Element(tag="h3")
    assert evaluation.wires == {"w2": "Number can't go into Choice"}


def test_a_pricing_card_renders_from_its_props() -> None:
    evaluation = run(
        [
            node("in", "component-input"),
            node("title", "element", values={"tag": "h3", "class": "uppercase"}),
            node(
                "cta",
                "element",
                values={"tag": "a", "text": "Get started", "class": "btn"},
            ),
            node(
                "card",
                "element",
                values={"class": "card"},
                groups={"children": ["c1", "c2"]},
            ),
            node("out", "component-output"),
        ],
        [
            wire("w1", "in.p1", "title.text"),
            wire("w2", "in.p5", "cta.href"),
            wire("w3", "title.element", "card.children/c1"),
            wire("w4", "cta.element", "card.children/c2"),
            wire("w5", "card.element", "out.render"),
        ],
        props=[
            *PROPS[:4],
            prop("p5", "ctaHref", {"kind": "text", "link": True}, default="/signup"),
        ],
    )

    assert evaluation.wires == {}
    assert evaluation.nodes["out"].inputs["render"] == Element(
        tag="div",
        class_name="card",
        children=(
            Element(tag="h3", class_name="uppercase", children=("Pro",)),
            Element(
                tag="a",
                class_name="btn",
                attributes=(("href", "/signup"),),
                children=("Get started",),
            ),
        ),
    )
    assert evaluation.nodes["out"].sockets.inputs[0].type == SlotType()
    assert evaluation.nodes["card"].sockets.outputs[0].type == ElementType()


def test_an_element_refuses_a_tag_that_isnt_html_from_any_wire() -> None:
    # A wire whose type isn't known yet, like Any, can bring any word
    context = EvaluateContext(
        inputs={"tag": "script", "text": "", "class": ""},
        groups={"children": ()},
        properties={
            name: None for name in ["id", "key", "title", "role", "tabindex", "hidden"]
        },
        props=[],
    )

    with pytest.raises(NodeError, match="^There's no script tag$"):
        ELEMENT_NODE.evaluate(context)


def inputs_of(evaluation: Evaluation, node_id: str) -> list[tuple[str, str]]:
    return [
        (each.id, name_of(each.type))
        for each in evaluation.nodes[node_id].sockets.inputs
    ]


def test_a_switch_has_no_type_until_true_or_false_is_wired() -> None:
    unwired = run([node("switch", "switch")])
    wired = run(
        [node("switch", "switch"), node("badge", "element")],
        [wire("w1", "badge.element", "switch.false")],
    )

    assert inputs_of(unwired, "switch") == [
        ("condition", "Boolean"),
        ("true", "Any"),
        ("false", "Any"),
    ]
    assert inputs_of(wired, "switch")[1:] == [("true", "Element"), ("false", "Element")]
    assert name_of(wired.nodes["switch"].sockets.outputs[0].type) == "Element"


def test_an_unselected_choice_does_not_set_the_type_of_a_switch() -> None:
    evaluation = run(
        [
            node("choice", "choice"),
            node("text", "text", properties={"value": "Fallback"}),
            node("switch", "switch", values={"condition": False}),
        ],
        [
            wire("w1", "choice.value", "switch.true"),
            wire("w2", "text.value", "switch.false"),
        ],
    )

    assert evaluation.wires == {"w1": "No choice selected"}
    assert output(evaluation, "switch", "result") == "Fallback"


def test_a_nothing_branch_keeps_the_type_of_the_other_switch_branch() -> None:
    evaluation = run(
        [
            node("nothing", "nothing"),
            node("text", "text", properties={"value": "Fallback"}),
            node("switch", "switch", values={"condition": False}),
        ],
        [
            wire("yes", "nothing.value", "switch.true"),
            wire("no", "text.value", "switch.false"),
        ],
    )
    assert evaluation.wires == {}
    assert evaluation.nodes["switch"].sockets.outputs[0].type == TEXT
    assert output(evaluation, "switch", "result") == "Fallback"


@pytest.mark.parametrize(
    ("kind", "first", "second"),
    [("switch", "true", "false"), ("default", "value", "fallback")],
)
def test_alternatives_can_supply_different_choices(
    kind: str, first: str, second: str
) -> None:
    evaluation = run(
        [
            node("one", "choice", properties={"value": "h2"}),
            node("two", "choice", properties={"value": "h3"}),
            node("select", kind),
        ],
        [
            wire("first", "one.value", f"select.{first}"),
            wire("second", "two.value", f"select.{second}"),
        ],
    )
    assert evaluation.wires == {}
    assert evaluation.nodes["select"].sockets.outputs[0].type == ChoiceType(
        options=("h2", "h3")
    )
    assert output(evaluation, "select", "result") == "h2"


@pytest.mark.parametrize(
    ("condition", "result"), [({}, "Most popular"), ({"condition": False}, "Plain")]
)
def test_a_switch_gives_true_or_false_by_its_condition(
    condition: dict[str, JsonValue], result: str
) -> None:
    evaluation = run(
        [
            node("label", "text", properties={"value": "x"}),
            node(
                "switch",
                "switch",
                values={**condition, "true": "Most popular", "false": "Plain"},
            ),
        ],
        # Wired from Text, so True and False are Text to type in
        [wire("w1", "label.value", "switch.true")],
    )

    assert output(evaluation, "switch", "result") == (
        "x" if result == "Most popular" else result
    )


def test_a_switch_condition_is_on_until_set_and_nothing_leaves_it_so() -> None:
    evaluation = run(
        [
            node("nothing", "nothing"),
            node("yes", "text", properties={"value": "yes"}),
            node("no", "text", properties={"value": "no"}),
            node("switch", "switch"),
        ],
        [
            wire("w1", "yes.value", "switch.true"),
            wire("w2", "no.value", "switch.false"),
            # A wire that brings Nothing counts as no wire
            wire("w3", "nothing.value", "switch.condition"),
        ],
    )

    assert output(evaluation, "switch", "result") == "yes"


@pytest.mark.parametrize(
    ("comparison", "a", "b", "result"),
    [
        ("Equal", 24, 24, True),
        ("Not equal", 24, 24, False),
        ("Less", 9.5, 10, True),
        ("Less or equal", 10, 10, True),
        ("Greater", "b", "a", True),
        ("Less", "😀", "\ue000", True),
        ("Greater or equal", "a", "b", False),
        ("Less", None, 10, False),
        ("Equal", None, None, True),
    ],
)
def test_compare(comparison: str, a: JsonValue, b: JsonValue, result: bool) -> None:
    kind: JsonValue = {"kind": "text"} if isinstance(a, str) else {"kind": "number"}
    evaluation = run(
        [
            node("input", "component-input"),
            node("compare", "compare", values={"op": comparison, "b": b}),
        ],
        [wire("w1", "input.p1", "compare.a")],
        [prop("p1", "value", kind, default=a)],
    )

    assert output(evaluation, "compare", "result") is result


def test_compare_falls_back_to_equality_for_booleans() -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("compare", "compare", values={"op": "Less", "b": True}),
        ],
        [wire("w1", "input.p1", "compare.a")],
        [prop("p1", "on", {"kind": "boolean"}, default=False)],
    )

    assert inputs_of(evaluation, "compare") == [
        ("op", "Choice"),
        ("a", "Boolean"),
        ("b", "Boolean"),
    ]
    assert evaluation.nodes["compare"].sockets.inputs[0].type == ChoiceType(
        options=("Equal", "Not equal")
    )
    assert output(evaluation, "compare", "result") is False


def test_compare_refuses_element_and_object_operands() -> None:
    evaluation = run(
        [
            node("element", "element"),
            node("object", "object"),
            node("compare", "compare"),
        ],
        [
            wire("a", "element.element", "compare.a"),
            wire("b", "object.value", "compare.b"),
        ],
    )

    assert evaluation.wires == {
        "a": "Compare doesn't accept Element",
        "b": "Compare doesn't accept Object",
    }
    assert inputs_of(evaluation, "compare")[1:] == [("a", "Any"), ("b", "Any")]


def test_compare_can_compare_an_integer_to_a_decimal() -> None:
    evaluation = run(
        [
            node("integer", "number", properties={"value": 1, "subtype": "Integer"}),
            node("decimal", "number", properties={"value": 1.5}),
            node("compare", "compare", values={"op": "Less"}),
        ],
        [
            wire("a", "integer.value", "compare.a"),
            wire("b", "decimal.value", "compare.b"),
        ],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "compare", "result") is True


def test_compare_accepts_two_distinct_choices() -> None:
    evaluation = run(
        [
            node("small", "choice", properties={"value": "Small"}),
            node("large", "choice", properties={"value": "Large"}),
            node("compare", "compare", values={"op": "Not equal"}),
        ],
        [wire("a", "small.value", "compare.a"), wire("b", "large.value", "compare.b")],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "compare", "result") is True
    assert evaluation.nodes["compare"].sockets.inputs[0].type == ChoiceType(
        options=("Equal", "Not equal")
    )


@pytest.mark.parametrize(
    ("operation", "results"),
    [
        ("And", (False, False, False, True)),
        ("Or", (False, True, True, True)),
        ("Not", (True, True, False, False)),
    ],
)
def test_boolean_math_with_wired_a(operation: str, results: tuple[bool, ...]) -> None:
    for (a, b), expected in zip(
        [(False, False), (False, True), (True, False), (True, True)],
        results,
        strict=True,
    ):
        evaluation = run(
            [
                node("a", "boolean", properties={"value": a}),
                node("math", "boolean-math", values={"op": operation, "b": b}),
            ],
            [wire("a", "a.value", "math.a")],
        )

        assert evaluation.wires == {}
        assert output(evaluation, "math", "result") is expected
        assert (("b", "Boolean") in inputs_of(evaluation, "math")) == (
            operation != "Not"
        )


@pytest.mark.parametrize(
    ("kind", "value", "fallback", "expected"),
    [
        ({"kind": "text"}, None, "Untitled", "Untitled"),
        ({"kind": "text"}, "Custom title", "Untitled", "Custom title"),
        ({"kind": "text"}, "", "Untitled", ""),
        ({"kind": "number"}, 0, 5, 0),
        ({"kind": "boolean"}, False, True, False),
        ({"kind": "choice", "options": ["Small", "Large"]}, None, "Small", "Small"),
    ],
)
def test_default_uses_fallback_only_for_nothing(
    kind: JsonValue, value: JsonValue, fallback: JsonValue, expected: Value
) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("default", "default", values={"fallback": fallback}),
        ],
        [wire("value", "input.value", "default.value")],
        [prop("value", "value", kind, default=value)],
    )

    assert evaluation.wires == {}
    result = output(evaluation, "default", "result")
    assert result == expected and type(result) is type(expected)
    assert evaluation.nodes["default"].sockets.outputs[0].type == (
        evaluation.nodes["input"].sockets.outputs[0].type
    )


def test_a_fallback_wire_can_set_the_type_when_value_has_no_type() -> None:
    nodes = [
        node("default", "default", values={"value": "Ignored local value"}),
        node("missing", "nothing"),
        node("text", "text", properties={"value": "Untitled"}),
    ]
    assert inputs_of(run(nodes), "default") == [("value", "Any"), ("fallback", "Any")]
    evaluation = run(
        nodes,
        [
            wire("value", "missing.value", "default.value"),
            wire("fallback", "text.value", "default.fallback"),
        ],
    )

    assert evaluation.wires == {}
    assert inputs_of(evaluation, "default") == [("value", "Text"), ("fallback", "Text")]
    assert output(evaluation, "default", "result") == "Untitled"


def test_default_uses_the_value_type_to_check_the_fallback() -> None:
    evaluation = run(
        [node("text", "text"), node("number", "number"), node("default", "default")],
        [
            wire("value", "text.value", "default.value"),
            wire("fallback", "number.value", "default.fallback"),
        ],
    )

    assert evaluation.wires == {"fallback": "Number can't go into Text"}


@pytest.mark.parametrize(
    ("kind", "extra"),
    [
        ({"kind": "text"}, ("Is empty", "Is not empty")),
        ({"kind": "object", "fields": {}}, ("Is empty", "Is not empty")),
        ({"kind": "boolean"}, ("Is true", "Is false")),
        ({"kind": "number"}, ("Is zero", "Is positive", "Is negative", "Is whole")),
        (
            {"kind": "number", "integer": True},
            ("Is zero", "Is positive", "Is negative"),
        ),
        ({"kind": "choice", "options": ["Small", "Large"]}, ()),
    ],
)
def test_check_offers_predicates_for_the_wired_type(
    kind: JsonValue, extra: tuple[str, ...]
) -> None:
    evaluation = run(
        [node("input", "component-input"), node("check", "check")],
        [wire("value", "input.value", "check.value")],
        [prop("value", "value", kind)],
    )

    assert evaluation.wires == {}
    assert evaluation.nodes["check"].sockets.inputs[0].type == ChoiceType(
        options=("Is nothing", "Is not nothing", *extra)
    )
    assert output(evaluation, "check", "result") is True


@pytest.mark.parametrize(
    ("kind", "value", "operation", "expected"),
    [
        ({"kind": "text"}, "", "Is empty", True),
        ({"kind": "text"}, " ", "Is empty", False),
        ({"kind": "text"}, None, "Is empty", False),
        ({"kind": "text"}, None, "Is not empty", False),
        ({"kind": "object", "fields": {}}, {}, "Is empty", True),
        (
            {"kind": "object", "fields": {"key": {"kind": "text"}}},
            {"key": None},
            "Is not empty",
            True,
        ),
        ({"kind": "boolean"}, False, "Is false", True),
        ({"kind": "boolean"}, None, "Is false", False),
        ({"kind": "boolean"}, False, "Is not nothing", True),
        ({"kind": "boolean"}, None, "Is empty", True),
        ({"kind": "number"}, 0, "Is zero", True),
        ({"kind": "number"}, -2.5, "Is negative", True),
        ({"kind": "number"}, 2.5, "Is positive", True),
        ({"kind": "number"}, 2.5, "Is whole", False),
    ],
)
def test_check_distinguishes_missing_and_present_values(
    kind: JsonValue, value: JsonValue, operation: str, expected: bool
) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("check", "check", values={"op": operation}),
        ],
        [wire("value", "input.value", "check.value")],
        [prop("value", "value", kind, default=value)],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "check", "result") is expected


@pytest.mark.parametrize(
    ("operation", "value", "expected"),
    [
        ("Is integer", 2.5, False),
        ("Is integer", -2.0, True),
        ("Is integer", None, False),
        ("Is finite", 2.5, True),
        ("Is finite", 0, True),
        ("Is finite", None, False),
    ],
)
def test_number_check_evaluates_typed_numbers(
    operation: str, value: JsonValue, expected: bool
) -> None:
    evaluation = run(
        [node("check", "number-check", values={"op": operation, "value": value})]
    )

    assert evaluation.wires == {}
    assert output(evaluation, "check", "result") is expected


def test_number_check_uses_a_wired_number_over_the_local_value() -> None:
    evaluation = run(
        [
            node("number", "number", properties={"subtype": "Integer", "value": 2}),
            node("check", "number-check", values={"value": 2.5}),
        ],
        [wire("value", "number.value", "check.value")],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "check", "result") is True


def test_join_uses_order_and_skips_only_nothing() -> None:
    nodes = [
        node("input", "component-input"),
        node("middle", "text", properties={"value": "Pricing"}),
        node(
            "join",
            "join",
            groups={
                "items": ["first", "absent", "middle", "empty", "last", "untouched"]
            },
            values={
                "separator": "/",
                "items/last": "Pro",
                "items/first": "Home",
                "items/middle": "Old",
                "items/empty": "",
            },
        ),
    ]
    evaluation = run(
        nodes,
        [
            wire("middle", "middle.value", "join.items/middle"),
            wire("absent", "input.missing", "join.items/absent"),
        ],
        [prop("missing", "missing", {"kind": "text"})],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "join", "text") == "Home/Pricing//Pro"
    assert output(run(nodes), "join", "text") == "Home/Old//Pro"
    assert output(run([node("join", "join")]), "join", "text") == ""


@pytest.mark.parametrize(
    ("value", "length"),
    [("Pro plan", 8), ("", 0), (" 👋 ", 3), ("e\u0301", 2), (None, 0)],
)
def test_text_length_counts_code_points(value: JsonValue, length: int) -> None:
    evaluation = run([node("count", "text-length", values={"text": value})])

    assert output(evaluation, "count", "length") == length
    assert evaluation.nodes["count"].sockets.outputs[0].type == NumberType(
        integer=True, minimum=0
    )


@pytest.mark.parametrize(("value", "length"), [("👋👋", 2), ("", 0), (None, 8)])
def test_wired_text_length_uses_the_typed_value_when_the_wire_is_nothing(
    value: JsonValue, length: int
) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("count", "text-length", values={"text": "Pro plan"}),
        ],
        [wire("text", "input.value", "count.text")],
        [prop("value", "value", {"kind": "text"}, default=value)],
    )

    assert evaluation.wires == {}
    assert output(evaluation, "count", "length") == length


@pytest.mark.parametrize(
    ("source", "start", "end", "expected"),
    [
        ("Pro plan", 0, 3, "Pro"),
        ("Pro plan", -4, None, "plan"),
        ("Pro plan", None, -5, "Pro"),
        ("Pro plan", 0, 0, ""),
        ("Pro plan", -99, 99, "Pro plan"),
        ("Pro plan", 4, 2, ""),
        ("🙂Pro🙂", 1, -1, "Pro"),
        ("🙂Pro🙂", 0, 1, "🙂"),
    ],
)
def test_slice_uses_exclusive_end_and_code_point_indexes(
    source: str, start: int | None, end: int | None, expected: str
) -> None:
    evaluation = run(
        [node("slice", "slice", values={"text": source, "start": start, "end": end})]
    )

    assert output(evaluation, "slice", "text") == expected


def test_slice_requires_whole_numbers_for_indexes() -> None:
    evaluation = run(
        [node("slice", "slice", values={"text": "Pro plan", "start": 2.5})]
    )

    assert evaluation.nodes["slice"].error == "A value typed in isn't a whole number"


@pytest.mark.parametrize(
    ("mode", "source", "expected"),
    [
        ("Upper", "pro plan", "PRO PLAN"),
        ("Lower", "PRO Plan", "pro plan"),
        ("Capitalize first", "pro PLAN", "Pro PLAN"),
        ("Capitalize first", "ßeta plan", "SSeta plan"),
        ("Capitalize first", "", ""),
    ],
)
def test_case_transforms_the_text(mode: str, source: str, expected: str) -> None:
    evaluation = run([node("case", "case", values={"op": mode, "text": source})])

    assert output(evaluation, "case", "text") == expected


@pytest.mark.parametrize(
    ("mode", "source", "expected"),
    [
        ("Both", "\t \ufeffPro  plan \u00a0\n", "Pro  plan"),
        ("Start", "\t \ufeffPro  plan \u00a0\n", "Pro  plan \u00a0\n"),
        ("End", "\t \ufeffPro  plan \u00a0\n", "\t \ufeffPro  plan"),
        ("Both", "\t \ufeff", ""),
        ("Both", " \x1c ", "\x1c"),
    ],
)
def test_trim_removes_whitespace_from_the_chosen_edges(
    mode: str, source: str, expected: str
) -> None:
    evaluation = run([node("trim", "trim", values={"op": mode, "text": source})])

    assert output(evaluation, "trim", "text") == expected


@pytest.mark.parametrize(
    ("side", "source", "length", "fill", "expected"),
    [
        ("Start", "7", 2, "0", "07"),
        ("End", "Total", 10, ".", "Total....."),
        ("Start", "🚀", 4, "🙂x", "🙂x🙂🚀"),
        ("End", "Total", 4, ".", "Total"),
        ("End", "7", 3, "", "7"),
    ],
)
def test_pad_repeats_fill_to_the_target_length(
    side: str, source: str, length: int, fill: str, expected: str
) -> None:
    evaluation = run(
        [
            node(
                "pad",
                "pad",
                values={"op": side, "text": source, "length": length, "fill": fill},
            ),
        ]
    )

    assert output(evaluation, "pad", "text") == expected


def test_pad_rejects_an_oversized_wired_length() -> None:
    evaluation = run(
        [node("input", "component-input"), node("pad", "pad")],
        [wire("length", "input.length", "pad.length")],
        [
            prop(
                "length", "length", {"kind": "number", "integer": True}, default=100_001
            )
        ],
    )

    assert (
        evaluation.nodes["pad"].error
        == "Length must be a whole number from 0 to 100000"
    )


def test_repeat_uses_a_wired_count_and_bounds_the_result() -> None:
    evaluation = run(
        [
            node("count", "number", properties={"subtype": "Integer", "value": 4}),
            node("small", "repeat", values={"text": "na"}),
            node("large", "repeat", values={"text": "na", "count": 100_000}),
        ],
        [wire("count", "count.value", "small.count")],
    )
    assert output(evaluation, "small", "text") == "nananana"
    assert (
        evaluation.nodes["large"].error == "Repeat can produce up to 100000 characters"
    )


@pytest.mark.parametrize(
    ("mode", "needle", "label", "expected"),
    [
        ("Includes", "plan", "Found", True),
        ("Starts with", "🚀", "Found", True),
        ("Ends with", "Plan", "Found", False),
        ("Index of", "plan", "Index", 5),
        ("Index of", "missing", "Index", -1),
    ],
)
def test_search_uses_the_selected_operation(
    mode: str, needle: str, label: str, expected: Value
) -> None:
    evaluation = run(
        [
            node(
                "find",
                "search",
                values={"text": "🚀Pro plan", "search": needle},
                properties={"op": mode},
            )
        ]
    )
    assert evaluation.nodes["find"].sockets.outputs[0].label == label
    assert output(evaluation, "find", "result") == expected


@pytest.mark.parametrize(
    ("mode", "find", "replacement", "all_matches", "expected"),
    [
        ("Plain text", "plan", "tier", False, "Pro tier plan"),
        ("Plain text", "plan", "$&", True, "Pro $& $&"),
        ("Pattern", r"\s+", "-", True, "Pro-plan-plan"),
        ("Pattern", r"\s+", "-", False, "Pro-plan plan"),
        ("Pattern", r"$", "!", True, "Pro plan plan!"),
        ("Pattern", "[]", "!", True, "Pro plan plan"),
        ("Pattern", "[^]", "!", True, "!" * 13),
    ],
)
def test_replace_handles_literal_text_and_patterns(
    mode: str, find: str, replacement: str, all_matches: bool, expected: str
) -> None:
    evaluation = run(
        [
            node(
                "replace",
                "replace",
                values={
                    "mode": mode,
                    "text": "Pro plan plan",
                    "find": find,
                    "replacement": replacement,
                },
                properties={"all": all_matches},
            )
        ]
    )
    assert output(evaluation, "replace", "text") == expected


@pytest.mark.parametrize(
    ("mode", "pattern", "expected"),
    [
        ("Test", r"\d+", True),
        ("First match", r"\d+", "1042"),
        ("First match", r"^\d+", None),
        ("First match", r"\uD83D\uDE80", "🚀"),
        ("First match", "[^]", "O"),
        ("First match", "[]", None),
    ],
)
def test_pattern_tests_or_extracts_the_first_match(
    mode: str, pattern: str, expected: Value
) -> None:
    evaluation = run(
        [
            node(
                "match",
                "pattern",
                values={"text": "Order 🚀 1042", "pattern": pattern},
                properties={"op": mode},
            )
        ]
    )
    assert output(evaluation, "match", "result") == expected


@pytest.mark.parametrize("pattern", ["[", "(?=Order)", r"(Order)\1"])
def test_invalid_patterns_report_a_node_error(pattern: str) -> None:
    evaluation = run([node("match", "pattern", values={"pattern": pattern})])
    assert evaluation.nodes["match"].error == "Invalid or unsupported pattern"


@pytest.mark.parametrize(
    ("mode", "value", "currency", "expected"),
    [
        ("Decimal", 1299.42, "", "1,299.42"),
        ("Currency", 1299, "USD", "$1,299.00"),
        ("Currency", 1299.5, "jpy", "¥1,300"),
        ("Percent", 0.42, "", "42%"),
        ("Compact", 12500, "", "12.5K"),
        ("Compact", 999999, "", "1M"),
    ],
)
def test_format_number_uses_a_fixed_format_and_only_shows_currency_when_needed(
    mode: str, value: float, currency: str, expected: str
) -> None:
    evaluation = run(
        [
            node(
                "formatted",
                "format-number",
                values={"mode": mode, "number": value, "currency": currency},
            )
        ]
    )
    inputs = {each.id for each in evaluation.nodes["formatted"].sockets.inputs}
    assert inputs == (
        {"mode", "number", "currency"} if mode == "Currency" else {"mode", "number"}
    )
    assert output(evaluation, "formatted", "text") == expected


def test_json_infers_fields_and_preserves_nested_arrays_when_stringifying() -> None:
    source = '{"title":"Pro","2":true,"1":3,"options":["annual",null]}'
    evaluation = run(
        [
            node("parse", "json", values={"text": source}),
            node("fields", "break-object"),
            node("stringify", "json", properties={"op": "Stringify"}),
        ],
        [
            wire("fields", "parse.object", "fields.object"),
            wire("stringify", "parse.object", "stringify.value"),
        ],
    )
    assert output(evaluation, "parse", "valid") is True
    assert output(evaluation, "fields", "field:title") == "Pro"
    sockets = {
        socket.id: socket.type for socket in evaluation.nodes["fields"].sockets.outputs
    }
    assert sockets["field:options"] == ListType(item=TEXT)
    assert (
        output(evaluation, "stringify", "text")
        == '{"1":3,"2":true,"title":"Pro","options":["annual",null]}'
    )


@pytest.mark.parametrize(
    "source", ["{", "[]", "null", '{"bad":NaN}', r'{"bad":"\uD800"}']
)
def test_json_parse_reports_invalid_object_text_without_a_node_error(
    source: str,
) -> None:
    evaluation = run([node("parse", "json", values={"text": source})])
    assert output(evaluation, "parse", "object") is None
    assert output(evaluation, "parse", "valid") is False
    assert evaluation.nodes["parse"].error is None


def test_list_nodes_infer_fields_and_preserve_items_through_transforms() -> None:
    evaluation = run(
        [
            node(
                "json",
                "json",
                properties={"op": "Parse array"},
                values={
                    "text": '[{"name":"Free","price":0},{"name":"Plus","price":10},{"name":"Pro","price":20}]'
                },
            ),
            node("filter", "filter", values={"field": "price", "op": "Is truthy"}),
            node("sort", "sort", values={"field": "price", "order": "Descending"}),
            node("map", "map", values={"field": "name"}),
            node("slice", "slice-list", values={"start": -1}),
            node(
                "list",
                "list",
                groups={"items": ["second", "first"]},
                values={"items/first": "Alpha", "items/second": "Beta"},
            ),
            node("concat", "concat-lists"),
            node("length", "list-length"),
            node("at", "get-item", values={"index": 1}),
            node("missing", "get-item", values={"index": 10}),
        ],
        [
            wire("json", "json.list", "filter.list"),
            wire("filter", "filter.list", "sort.list"),
            wire("sort", "sort.list", "map.list"),
            wire("map", "map.list", "slice.list"),
            wire("left", "slice.list", "concat.a"),
            wire("right", "list.list", "concat.b"),
            wire("length", "concat.list", "length.list"),
            wire("index", "concat.list", "at.list"),
            wire("missing", "concat.list", "missing.list"),
        ],
    )
    assert evaluation.wires == {}
    assert output(evaluation, "concat", "list") == ("Plus", "Beta", "Alpha")
    assert output(evaluation, "length", "length") == 3
    assert output(evaluation, "at", "item") == "Beta"
    assert output(evaluation, "missing", "item") is None
    assert evaluation.nodes["at"].sockets.outputs[0].type == TEXT


def test_range_handles_descending_values_and_limits_allocations() -> None:
    evaluation = run(
        [
            node("descending", "range", values={"start": 10, "end": 1, "step": -3}),
            node("zero", "range", values={"step": 0}),
            node("large", "range", values={"end": 1_000_000}),
        ]
    )
    assert output(evaluation, "descending", "list") == (10, 7, 4)
    assert evaluation.nodes["zero"].error == "Range Step must not be zero"
    assert evaluation.nodes["large"].error == "Range can produce up to 10000 items"


def test_auto_list_widens_integer_items_to_decimal_for_a_decimal_wire() -> None:
    evaluation = run(
        [
            node("integer", "number", properties={"subtype": "Integer", "value": 2}),
            node("decimal", "number", properties={"value": 2.5}),
            node("auto", "list", groups={"items": ["a", "b"]}),
            node(
                "strict",
                "list",
                properties={"item_type": "Integer"},
                groups={"items": ["a"]},
            ),
        ],
        [
            wire("int", "integer.value", "auto.items/a"),
            wire("decimal", "decimal.value", "auto.items/b"),
            wire("rejected", "decimal.value", "strict.items/a"),
        ],
    )
    assert evaluation.nodes["auto"].sockets.outputs[0].type == ListType(
        item=NumberType()
    )
    assert output(evaluation, "auto", "list") == (2, 2.5)
    assert evaluation.wires == {"rejected": "Number can't go into Integer"}


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            {"text": "2026-11-09T18:30:00+02:00"},
            datetime(2026, 11, 9, 16, 30, tzinfo=UTC),
        ),
        ({"text": "2026-02-29"}, None),
        ({"text": "0001-01-01T00:00+02:00"}, None),
        (
            {
                "mode": "From parts",
                "year": 2026,
                "month": 11,
                "day": 9,
                "hour": 18,
                "minute": 30,
            },
            datetime(2026, 11, 9, 18, 30, tzinfo=UTC),
        ),
        ({"mode": "From parts", "year": 2026, "month": 11, "day": 31}, None),
        (
            {"mode": "From timestamp", "timestamp": -1},
            datetime(1969, 12, 31, 23, 59, 59, 999000, tzinfo=UTC),
        ),
    ],
)
def test_date_constructs_strict_utc_values(
    values: JsonValue, expected: datetime | None
) -> None:
    evaluation = run([node("date", "date", values=values)])
    assert output(evaluation, "date", "date") == expected
    if isinstance(values, dict) and "text" in values:
        assert output(evaluation, "date", "valid") is (expected is not None)
    else:
        assert [socket.id for socket in evaluation.nodes["date"].sockets.outputs] == [
            "date"
        ]


def test_date_nodes_wire_together_with_calendar_months_and_utc_formatting() -> None:
    evaluation = run(
        [
            node("from", "date", values={"text": "2024-01-31T18:30+02:00"}),
            node("math", "date-math", values={"unit": "Months", "amount": 1}),
            node("part", "date-part", values={"part": "Weekday"}),
            node("format", "format-date", values={"mode": "ISO"}),
            node("difference", "date-difference", values={"unit": "Months"}),
        ],
        [
            wire("math", "from.date", "math.date"),
            wire("part", "math.date", "part.date"),
            wire("format", "math.date", "format.date"),
            wire("from", "math.date", "difference.from"),
            wire("to", "from.date", "difference.to"),
        ],
    )
    assert output(evaluation, "part") == 4
    assert output(evaluation, "format", "text") == "2024-02-29T16:30:00.000Z"
    assert output(evaluation, "difference") == -1
    assert evaluation.nodes["difference"].sockets.outputs[0].label == "Months"


@pytest.mark.parametrize(
    ("mode", "valid"),
    [("From text", True), ("From parts", False), ("From timestamp", True)],
)
def test_a_date_with_a_wired_source_keeps_its_valid_output(
    mode: str, valid: bool
) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node(
                "date",
                "date",
                values={"text": "2024-02-29", "year": 2026, "month": 2, "day": 29},
            ),
            node("result", "element", exposed=["hidden"]),
        ],
        [
            wire("mode", "input.mode", "date.mode"),
            wire("valid", "date.valid", "result.hidden"),
        ],
        [
            prop(
                "mode",
                "mode",
                {
                    "kind": "choice",
                    "options": ["From text", "From parts", "From timestamp"],
                },
                default=mode,
            ),
        ],
    )
    assert evaluation.wires == {}
    assert output(evaluation, "date", "valid") is valid
    assert output(evaluation, "result", "element") == Element(
        "div", attributes=(("hidden", True),) if valid else ()
    )


def test_format_date_keeps_the_base_locale_when_an_extension_is_supplied() -> None:
    evaluation = run(
        [
            node("date", "date", values={"text": "2024-02-29T16:30Z"}),
            node(
                "format",
                "format-date",
                values={"mode": "Date and time", "locale": "en-US-u-hc-h23"},
            ),
        ],
        [wire("date", "date.date", "format.date")],
    )
    assert output(evaluation, "format", "text") == "February 29, 2024, 4:30 PM"


@pytest.mark.parametrize(
    ("kind", "value", "target", "socket", "expected"),
    [
        ({"kind": "text"}, "\ufeff +2.5e1 ", "Number", NumberType(), 25.0),
        ({"kind": "text"}, "12px", "Number", NumberType(), None),
        ({"kind": "text"}, "  ", "Number", NumberType(), None),
        ({"kind": "text"}, "1e309", "Number", NumberType(), None),
        ({"kind": "text"}, "2.5", "Text", NumberType(), 2.5),
        ({"kind": "boolean"}, False, "Number", NumberType(integer=True), 0),
        ({"kind": "boolean"}, True, "Text", NumberType(integer=True), 1),
        ({"kind": "number"}, -0.0, "Text", TEXT, "0"),
        ({"kind": "number"}, 0.000001, "Text", TEXT, "0.000001"),
        ({"kind": "number"}, 0.0000001, "Text", TEXT, "1e-7"),
        (
            {"kind": "date"},
            "2026-11-09T18:30:00+02:00",
            "Text",
            TEXT,
            "2026-11-09T16:30:00.000Z",
        ),
        ({"kind": "date"}, None, "Text", TEXT, None),
        (
            {"kind": "date"},
            "2026-11-09",
            "Boolean",
            BooleanType(),
            True,
        ),
        ({"kind": "text"}, "false", "Boolean", BooleanType(), True),
        ({"kind": "text"}, "", "Boolean", BooleanType(), False),
        ({"kind": "number"}, 0, "Boolean", BooleanType(), False),
        ({"kind": "choice", "options": ["1"]}, None, "Number", NumberType(), None),
    ],
)
def test_convert_scalars(
    kind: JsonValue, value: JsonValue, target: str, socket: SocketType, expected: Value
) -> None:
    evaluation = run(
        [
            node("input", "component-input"),
            node("convert", "convert", values={"to": target}),
        ],
        [wire("value", "input.value", "convert.value")],
        [prop("value", "value", kind, default=value)],
    )

    assert evaluation.wires == {}
    result = output(evaluation, "convert", "result")
    assert result == expected and type(result) is type(expected)
    assert evaluation.nodes["convert"].sockets.outputs[0].type == socket


@pytest.mark.parametrize(
    ("kind", "options"),
    [
        ({"kind": "text"}, ("Number", "Boolean")),
        ({"kind": "number"}, ("Text", "Boolean")),
        ({"kind": "boolean"}, ("Number",)),
        ({"kind": "date"}, ("Boolean", "Text")),
    ],
)
def test_convert_offers_only_targets_that_change_the_wired_type(
    kind: JsonValue, options: tuple[str, ...]
) -> None:
    evaluation = run(
        [node("input", "component-input"), node("convert", "convert")],
        [wire("value", "input.value", "convert.value")],
        [prop("value", "value", kind)],
    )

    assert evaluation.nodes["convert"].sockets.inputs[1].type == ChoiceType(
        options=options
    )
    assert evaluation.nodes["convert"].sockets.outputs[0].label == options[0]


def test_convert_preserves_saved_targets_when_they_still_apply() -> None:
    stored: dict[str, JsonValue] = {
        "nodes": [
            node("convert", "convert", properties={"to": "Decimal"}, exposed=["to"])
        ],
    }
    graph = Graph.model_validate(stored)

    assert graph.nodes[0].values == {"to": "Number"}
    assert not graph.nodes[0].properties
    assert not graph.nodes[0].exposed


def test_convert_checks_object_truthiness_without_coercing_objects_to_text() -> None:
    evaluation = run(
        [
            node("object", "object"),
            node("boolean", "convert", values={"to": "Text"}),
        ],
        [
            wire("boolean", "object.value", "boolean.value"),
        ],
    )

    assert output(evaluation, "boolean", "result") is True
    assert evaluation.wires == {}
    assert evaluation.nodes["boolean"].sockets.inputs[1].type == ChoiceType(
        options=("Boolean",)
    )
    assert (
        output(
            run([node("absent", "convert", values={"to": "Boolean"})]),
            "absent",
            "result",
        )
        is False
    )
