"""Build inline SVG from editable elements and shapes."""

from collections.abc import Mapping
from typing import Final

from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Group,
    Input,
    Js,
    Jsx,
    NodeError,
    NodeType,
    Output,
    Property,
    Sockets,
    SocketsContext,
    expression,
    literal,
    text,
)
from compono.graph.sockets import (
    BooleanType,
    ChoiceType,
    ElementType,
    NumberType,
    TextType,
)
from compono.graph.values import Element, Value
from compono.nodes._markup import (
    TaggedAttribute,
    aria_flag,
    aria_flag_code,
    attributes_of,
    element_children,
    jsx_children,
    optional_text,
    selected_tag,
    style_code,
    tagged_code,
    visual_style,
)

CONTAINERS: Final = ("svg", "g")
SHAPES: Final = ("path", "circle", "ellipse", "rect", "line", "polyline", "polygon")
TAGS: Final = (*CONTAINERS, *SHAPES)
TAG: Final = ChoiceType(options=TAGS)
TEXT: Final = TextType()
NUMBER: Final = NumberType()
SIZE: Final = NumberType(minimum=0)
ELEMENT: Final = ElementType()
CHILDREN: Final = Group("children", "Children", ELEMENT, before="class")

FIELDS: Final = (
    TaggedAttribute(Input("viewBox", "View box", TEXT, "0 0 24 24"), ("svg",)),
    TaggedAttribute(Input("width", "Width", SIZE, 24), ("svg", "rect")),
    TaggedAttribute(Input("height", "Height", SIZE, 24), ("svg", "rect")),
    TaggedAttribute(Input("d", "Path data", TEXT), ("path",)),
    TaggedAttribute(Input("cx", "Center X", NUMBER, 12), ("circle", "ellipse")),
    TaggedAttribute(Input("cy", "Center Y", NUMBER, 12), ("circle", "ellipse")),
    TaggedAttribute(Input("r", "Radius", SIZE, 10), ("circle",)),
    TaggedAttribute(Input("x", "X", NUMBER), ("rect",)),
    TaggedAttribute(Input("y", "Y", NUMBER), ("rect",)),
    TaggedAttribute(Input("rx", "Radius X", SIZE), ("ellipse", "rect")),
    TaggedAttribute(Input("ry", "Radius Y", SIZE), ("ellipse", "rect")),
    TaggedAttribute(Input("x1", "Start X", NUMBER), ("line",)),
    TaggedAttribute(Input("y1", "Start Y", NUMBER), ("line",)),
    TaggedAttribute(Input("x2", "End X", NUMBER), ("line",)),
    TaggedAttribute(Input("y2", "End Y", NUMBER), ("line",)),
    TaggedAttribute(Input("points", "Points", TEXT), ("polyline", "polygon")),
    TaggedAttribute(Input("fill", "Fill", TEXT), TAGS),
    TaggedAttribute(Input("stroke", "Stroke", TEXT), TAGS),
    TaggedAttribute(Input("stroke-width", "Stroke width", SIZE), TAGS),
    TaggedAttribute(
        Input(
            "stroke-linecap",
            "Line cap",
            ChoiceType(options=("butt", "round", "square")),
        ),
        TAGS,
    ),
    TaggedAttribute(
        Input(
            "stroke-linejoin",
            "Line join",
            ChoiceType(options=("miter", "round", "bevel")),
        ),
        TAGS,
    ),
    TaggedAttribute(
        Input("fill-rule", "Fill rule", ChoiceType(options=("nonzero", "evenodd"))),
        TAGS,
    ),
    TaggedAttribute(Input("transform", "Transform", TEXT), TAGS),
)


def _sockets(context: SocketsContext) -> Sockets:
    tag = selected_tag(context, TAG, "svg")
    container = tag in CONTAINERS
    return Sockets(
        inputs=(
            Input("tag", "Tag", TAG, "svg"),
            *(field.socket for field in FIELDS if tag in field.tags),
            Input("class", "Class name", TEXT, ""),
        ),
        groups=(CHILDREN,) if container else (),
        outputs=(Output("element", "Element", ELEMENT),),
        inactive_inputs=tuple(
            field.socket for field in FIELDS if tag not in field.tags
        ),
        inactive_groups=() if container else (CHILDREN,),
    )


def _evaluate(context: EvaluateContext) -> Mapping[str, Value]:
    tag = text(context.inputs["tag"])
    if tag not in TAGS:
        raise NodeError(f"There's no {tag} SVG tag")
    attributes = attributes_of(context.inputs, FIELDS)
    label = text(context.properties["aria-label"])
    hidden = aria_flag(context.properties["aria-hidden"])
    if label:
        attributes += (("aria-label", label),)
    if hidden is not None:
        attributes += (("aria-hidden", hidden),)
    class_name = text(context.inputs["class"])
    return {
        "element": Element(
            tag=tag,
            class_name=class_name,
            attributes=attributes,
            children=element_children(context.groups.get("children", ())),
            key=text(context.properties["key"]),
            style=visual_style(context.style, class_name),
            source=(context.node_id, context.runtime.component),
        )
    }


def _code(context: CodeContext) -> Mapping[str, Code]:
    tag = context.inputs["tag"]
    fields = tagged_code(context, FIELDS, tag)
    rows = context.groups.get("children", ())
    if isinstance(tag, Js):
        if "children" not in context.groups and context.inactive_group:
            rows = context.inactive_group("children")
        written_tag: str | Js = Js(
            f'((tag) => {literal(TAGS)}.includes(tag) ? tag : "svg")({expression(tag)})'
        )
    else:
        assert isinstance(tag, str)
        written_tag = tag
    return {
        "element": Jsx(
            tag=written_tag,
            attributes=(
                ("key", optional_text(context.properties["key"])),
                ("class", optional_text(context.inputs["class"])),
                ("style", style_code(context.style, context.inputs["class"])),
                *((name, value) for _, name, value in fields if isinstance(tag, str)),
                ("aria-label", optional_text(context.properties["aria-label"])),
                ("aria-hidden", aria_flag_code(context.properties["aria-hidden"])),
            ),
            children=jsx_children(rows),
            tag_attributes=fields if isinstance(tag, Js) else (),
            childless_tags=SHAPES if isinstance(tag, Js) else (),
        )
    }


SVG_ELEMENT: Final = NodeType(
    type="svg-element",
    name="SVG Element",
    category="Elements",
    properties=(
        Property("key", "Key", TEXT, ""),
        Property("aria-label", "Accessible label", TEXT, ""),
        Property("aria-hidden", "Hide from assistive technology", BooleanType()),
    ),
    sockets=_sockets,
    evaluate=_evaluate,
    code=_code,
)

NODE_TYPES: Final = (SVG_ELEMENT,)
