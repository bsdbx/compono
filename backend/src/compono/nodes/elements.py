"""The nodes that make markup: Element, and Fragment."""

from collections.abc import Mapping
from typing import Final

from compono.graph.interaction import Emit, Update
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
    boolean,
    expression,
    js_of,
    known,
    number,
    text,
)
from compono.graph.sockets import (
    ActionType,
    BooleanType,
    ChoiceType,
    ElementType,
    NumberType,
    TextType,
)
from compono.graph.values import AttributeValue, Element, Value
from compono.nodes._markup import (
    TaggedAttribute,
    aria_flag,
    aria_flag_code,
    attributes_of,
    element_children,
    input_code,
    jsx_children,
    optional_text,
    selected_tag,
    style_code,
    tagged_code,
    text_code,
    visual_style,
)

TAGS: Final = (
    "div",
    "span",
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "a",
    "button",
    "img",
    "section",
    "header",
    "footer",
    "main",
    "nav",
    "article",
    "aside",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "small",
    "label",
    "hr",
    "br",
    "figure",
    "figcaption",
    "blockquote",
    "code",
    "kbd",
    "pre",
    "mark",
    "dl",
    "dt",
    "dd",
    "table",
    "caption",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "form",
    "fieldset",
    "legend",
    "details",
    "summary",
)

# Tags that can't have text or children
VOID: Final = frozenset({"img", "hr", "br"})

# The empty role is no role
ROLES: Final = (
    "",
    "alert",
    "article",
    "banner",
    "button",
    "contentinfo",
    "dialog",
    "heading",
    "img",
    "link",
    "list",
    "listitem",
    "main",
    "navigation",
    "none",
    "presentation",
    "region",
    "status",
    "tab",
    "tablist",
    "tabpanel",
)

# The schemes a link may have. Others, like javascript:, run code
SCHEMES: Final = frozenset({"http", "https", "mailto", "tel"})

TEXT: Final = TextType()
LINK: Final = TextType(link=True)
ELEMENT: Final = ElementType()
TAG: Final = ChoiceType(options=TAGS)
HREF: Final = Input("href", "Href", LINK, "")
SRC: Final = Input("src", "Src", LINK, "")
ALT: Final = Input("alt", "Alt", TEXT, "")
CONTENT: Final = Input("text", "Text", TEXT, "")
CHILDREN: Final = Group("children", "Children", ELEMENT, before="class")
EVENTS: Final = {
    "click": (
        "button",
        Input("on-click", "On Click", ActionType(), wire_only=True),
        "onClick",
    ),
    "submit": (
        "form",
        Input("on-submit", "On Submit", ActionType(), wire_only=True),
        "onSubmit",
    ),
}

TAG_ATTRIBUTES: Final = (
    TaggedAttribute(Input("for", "For", TEXT), ("label",)),
    TaggedAttribute(
        Input("type", "Type", ChoiceType(options=("button", "submit", "reset"))),
        ("button",),
    ),
    TaggedAttribute(
        Input("disabled", "Disabled", BooleanType(), False), ("button", "fieldset")
    ),
    TaggedAttribute(Input("open", "Open", BooleanType(), False), ("details",)),
    TaggedAttribute(Input("name", "Group name", TEXT), ("details",)),
    TaggedAttribute(
        Input(
            "scope", "Scope", ChoiceType(options=("col", "row", "colgroup", "rowgroup"))
        ),
        ("th",),
    ),
    TaggedAttribute(
        Input("colspan", "Column span", NumberType(integer=True, minimum=1)),
        ("td", "th"),
    ),
    TaggedAttribute(
        Input("rowspan", "Row span", NumberType(integer=True, minimum=1)), ("td", "th")
    ),
)
ARIA_TEXT: Final = {
    "aria-label": "Accessible label",
    "aria-labelledby": "Labelled by",
    "aria-describedby": "Described by",
    "aria-controls": "Controls",
}
ARIA_FLAGS: Final = {
    "aria-hidden": "Hide from assistive technology",
    "aria-expanded": "Expanded",
    "aria-pressed": "Pressed",
    "aria-selected": "ARIA selected",
}


def _element_sockets(context: SocketsContext) -> Sockets:
    tag = selected_tag(context, TAG, "div")
    has_content = tag not in VOID
    # Keep a saved table header scope or wire usable without offering it on new nodes.
    has_scope = context.typed.get("scope") not in (None, "") or "scope" in context.wired
    conditional = (
        (HREF, tag == "a"),
        (SRC, tag == "img"),
        (ALT, tag == "img"),
        *(
            (
                field.socket,
                tag in field.tags and (field.socket.id != "scope" or has_scope),
            )
            for field in TAG_ATTRIBUTES
        ),
        *((socket, tag == required) for required, socket, _ in EVENTS.values()),
        (CONTENT, has_content),
    )
    return Sockets(
        inputs=(
            Input("tag", "Tag", TAG, "div"),
            *(socket for socket, active in conditional if active),
            Input("class", "Class name", TEXT, ""),
        ),
        groups=(CHILDREN,) if has_content else (),
        outputs=(Output("element", "Element", ELEMENT),),
        inactive_inputs=tuple(socket for socket, active in conditional if not active),
        inactive_groups=() if has_content else (CHILDREN,),
    )


def check_link(link: str, label: str) -> None:
    """Raises NodeError for a link that runs code when it's followed."""
    # The scheme comes before the first colon, unless a /, ? or # comes first
    head = link
    for stop in "/?#":
        head = head.split(stop, 1)[0]
    scheme, colon, _ = head.partition(":")
    # Browsers drop spaces, tabs and line breaks, so "java script:" is javascript:
    scheme = "".join(scheme.split()).lower()
    if colon and scheme not in SCHEMES:
        raise NodeError(f"{label} can't be a {scheme}: link")


def _element(context: EvaluateContext) -> Mapping[str, Value]:
    tag = text(context.inputs["tag"])
    # A Choice wired in can be any word
    if tag not in TAGS:
        raise NodeError(f"There's no {tag} tag")

    attributes: list[tuple[str, AttributeValue]] = []
    for name, label in (("href", "Href"), ("src", "Src")):
        link = text(context.inputs.get(name)).strip()
        if link:
            check_link(link, label)
            attributes.append((name, link))
    if tag == "img":
        attributes.append(("alt", text(context.inputs.get("alt"))))
    attributes.extend(attributes_of(context.inputs, TAG_ATTRIBUTES))

    for name in ("id", "title", "role", *ARIA_TEXT):
        value = text(context.properties[name])
        if value:
            attributes.append((name, value))
    for name in ARIA_FLAGS:
        flag = aria_flag(context.properties[name])
        if flag is not None:
            attributes.append((name, flag))
    tab_index = number(context.properties["tabindex"])
    if tab_index is not None:
        attributes.append(("tabindex", int(tab_index)))
    if boolean(context.properties["hidden"]):
        attributes.append(("hidden", True))

    children: list[Element | str] = []
    content = text(context.inputs.get("text"))
    if content:
        children.append(content)
    children += element_children(context.groups.get("children", ()))
    actions = tuple(
        (event, handler)
        for event, (_, socket, _) in EVENTS.items()
        if isinstance(handler := context.inputs.get(socket.id), Update | Emit)
    )
    class_name = text(context.inputs["class"])

    return {
        "element": Element(
            tag=tag,
            class_name=class_name,
            attributes=tuple(attributes),
            children=tuple(children),
            key=text(context.properties["key"]),
            interaction=context.runtime.key(context.node_id)
            if actions or tag == "details"
            else "",
            actions=actions,
            style=visual_style(context.style, class_name),
            source=(context.node_id, context.runtime.component),
        )
    }


def _element_code(context: CodeContext) -> Mapping[str, Code]:
    """The element in JSX, as _element makes it, with the props' expressions where they go."""
    tag = context.inputs["tag"]

    tag_attributes: list[tuple[tuple[str, ...], str, Code]] = []
    for name, required in (("href", "a"), ("src", "img")):
        link = input_code(context, name, tag)
        if isinstance(link, Js):
            tag_attributes.append(
                ((required,), name, Js(f"{text_code(link)}?.trim() || undefined"))
            )
        elif trimmed := text(known(link)).strip():
            check_link(trimmed, name.capitalize())
            tag_attributes.append(((required,), name, trimmed))
    alt = input_code(context, "alt", tag)
    alt_text = (
        Js(f'({expression(alt)}) ?? ""') if isinstance(alt, Js) else text(known(alt))
    )
    tag_attributes.append((("img",), "alt", alt_text))
    tag_attributes.extend(tagged_code(context, TAG_ATTRIBUTES, tag))
    for event, (required, socket, attribute) in EVENTS.items():
        action = input_code(context, socket.id, tag)
        if action is not None:
            before = "event.preventDefault(); " if event == "submit" else ""
            tag_attributes.append(
                (
                    (required,),
                    attribute,
                    Js(
                        f"((handler) => (event) => {{ {before}handler?.(null); }})({js_of(action)})"
                    ),
                )
            )
    attributes: list[tuple[str, Code]] = [
        (name, value) for tags, name, value in tag_attributes if tag in tags
    ]
    attributes += [
        (name, optional_text(context.properties[name]))
        for name in ("id", "title", "role", *ARIA_TEXT)
    ]
    attributes.extend(
        (name, aria_flag_code(context.properties[name])) for name in ARIA_FLAGS
    )
    tab_index = context.properties["tabindex"]
    if isinstance(tab_index, Js):
        attributes.append(("tabindex", Js(expression(tab_index))))
    else:
        index = number(known(tab_index))
        attributes.append(("tabindex", None if index is None else int(index)))
    hidden = context.properties["hidden"]
    if isinstance(hidden, Js):
        # An attribute that's just there or not: Nothing and false both leave it out
        attributes.append(
            (
                "hidden",
                Js(
                    hidden.code
                    if hidden.fallback in (None, False)
                    else expression(hidden)
                ),
            )
        )
    else:
        attributes.append(("hidden", boolean(known(hidden))))

    children: list[Code] = []
    content = input_code(context, "text", tag)
    if isinstance(content, Js):
        children.append(Js(text_code(content)))
    elif text(known(content)):
        children.append(text(known(content)))
    rows = context.groups.get("children", ())
    if (
        isinstance(tag, Js)
        and "children" not in context.groups
        and context.inactive_group
    ):
        rows = context.inactive_group("children")
    children += jsx_children(rows)

    class_name = context.inputs["class"]
    return {
        "element": Jsx(
            tag=Js(expression(tag)) if isinstance(tag, Js) else text(known(tag)),
            attributes=(
                ("key", optional_text(context.properties["key"])),
                ("class", optional_text(class_name)),
                ("style", style_code(context.style, class_name)),
                *attributes,
            ),
            children=tuple(children),
            tag_attributes=tuple(tag_attributes) if isinstance(tag, Js) else (),
            childless_tags=tuple(sorted(VOID)) if isinstance(tag, Js) else (),
        )
    }


ELEMENT_NODE: Final = NodeType(
    type="element",
    name="Element",
    category="Elements",
    properties=(
        Property("id", "ID", TEXT, ""),
        Property("key", "Key", TEXT, ""),
        Property("title", "Title", TEXT, ""),
        Property("role", "Role", ChoiceType(options=ROLES), ""),
        Property("tabindex", "Tab index", NumberType(integer=True), None),
        Property("hidden", "Hidden", BooleanType(), False),
        *(Property(name, label, TEXT, "") for name, label in ARIA_TEXT.items()),
        *(Property(name, label, BooleanType()) for name, label in ARIA_FLAGS.items()),
    ),
    sockets=_element_sockets,
    evaluate=_element,
    code=_element_code,
)


def _fragment(context: EvaluateContext) -> Mapping[str, Value]:
    # An empty tag: the children, without an element around them
    return {
        "element": Element(
            tag="",
            children=element_children(context.groups["children"]),
            key=text(context.properties["key"]),
        )
    }


def _fragment_code(context: CodeContext) -> Mapping[str, Code]:
    return {
        "element": Jsx(
            tag="",
            attributes=(("key", optional_text(context.properties["key"])),),
            children=jsx_children(context.groups["children"]),
        )
    }


FRAGMENT: Final = NodeType(
    type="fragment",
    name="Fragment",
    category="Component",
    properties=(Property("key", "Key", TEXT, ""),),
    sockets=lambda _: Sockets(
        groups=(Group("children", "Children", ELEMENT),),
        outputs=(Output("element", "Element", ELEMENT),),
    ),
    evaluate=_fragment,
    code=_fragment_code,
)

NODE_TYPES: Final = (ELEMENT_NODE, FRAGMENT)
