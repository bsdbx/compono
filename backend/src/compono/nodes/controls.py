"""Native form controls with typed values and change events."""

from collections.abc import Mapping
from typing import Final

from compono.graph.interaction import Emit, Update
from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Input,
    Js,
    Jsx,
    NodeType,
    Output,
    Property,
    Sockets,
    js_of,
    text,
)
from compono.graph.sockets import (
    ActionType,
    BooleanType,
    ChoiceType,
    ElementType,
    ListType,
    TextType,
)
from compono.graph.values import AttributeValue, Element, Value
from compono.nodes._markup import (
    aria_flag,
    aria_flag_code,
    optional_text,
    style_code,
    visual_style,
)

TEXT: Final = TextType()
BOOLEAN: Final = BooleanType()
ELEMENT: Final = Output("element", "Element", ElementType())
CHANGE: Final = Input("on-change", "On Change", ActionType(), wire_only=True)
CLASS: Final = Input("class", "Class name", TEXT, "")
TEXT_VALUE: Final = Input("value", "Value", TEXT, "")
COMMON_TEXT: Final = {
    "id": "ID",
    "name": "Name",
    "autocomplete": "Autocomplete",
    "aria-label": "Accessible label",
    "aria-describedby": "Described by",
}
COMMON_FLAGS: Final = {"disabled": "Disabled", "required": "Required"}
PROPERTIES: Final = (
    *(Property(name, label, TEXT, "") for name, label in COMMON_TEXT.items()),
    *(Property(name, label, BOOLEAN, False) for name, label in COMMON_FLAGS.items()),
    Property("aria-invalid", "Invalid", BOOLEAN),
)
PLACEHOLDER: Final = Property("placeholder", "Placeholder", TEXT, "")


def _attrs(context: EvaluateContext) -> tuple[tuple[str, AttributeValue], ...]:
    attrs: list[tuple[str, AttributeValue]] = []
    for name in (*COMMON_TEXT, "placeholder"):
        if value := text(context.properties.get(name)):
            attrs.append((name, value))
    for name in COMMON_FLAGS:
        if context.properties[name] is True:
            attrs.append((name, True))
    if (flag := aria_flag(context.properties["aria-invalid"])) is not None:
        attrs.append(("aria-invalid", flag))
    return tuple(attrs)


def _actions(context: EvaluateContext) -> tuple[tuple[str, Update | Emit], ...]:
    action = context.inputs["on-change"]
    return (("change", action),) if isinstance(action, Update | Emit) else ()


def _select_options(value: Value) -> tuple[str, ...]:
    if not isinstance(value, tuple):
        return ()
    return tuple({item: None for item in value if isinstance(item, str) and item})


def _evaluate(kind: str, context: EvaluateContext) -> Mapping[str, Value]:
    attrs = _attrs(context)
    children: tuple[Element | str, ...] = ()
    value = context.inputs["value"]
    if kind == "input":
        attrs += (
            ("type", text(context.inputs["type"]) or "text"),
            ("value", text(value)),
        )
    elif kind == "checkbox":
        attrs += (("type", "checkbox"), ("checked", value is True))
    elif kind == "textarea":
        children = (text(value),)
    else:
        selected = text(value)
        options = _select_options(context.inputs["options"])
        placeholder = text(context.properties["placeholder"])
        children = (
            *(
                (
                    Element(
                        "option",
                        attributes=(
                            ("value", ""),
                            ("disabled", True),
                            ("selected", selected not in options),
                        ),
                        children=(placeholder,),
                    ),
                )
                if placeholder
                else ()
            ),
            *(
                Element(
                    "option",
                    attributes=(("value", option), ("selected", option == selected)),
                    children=(option,),
                )
                for option in options
            ),
        )
        attrs = tuple((name, field) for name, field in attrs if name != "placeholder")
    actions = _actions(context)
    class_name = text(context.inputs["class"])
    return {
        "element": Element(
            "input" if kind == "checkbox" else kind,
            class_name,
            attrs,
            children,
            interaction=context.runtime.key(context.node_id),
            actions=actions,
            controlled="value" in context.wired_inputs and bool(actions),
            style=visual_style(context.style, class_name),
            source=(context.node_id, context.runtime.component),
        )
    }


def _code(kind: str, context: CodeContext) -> Mapping[str, Code]:
    class_name = context.inputs["class"]
    attrs: list[tuple[str, Code]] = [
        ("class", optional_text(class_name)),
        ("style", style_code(context.style, class_name)),
    ]
    attrs.extend(
        (name, optional_text(context.properties.get(name)))
        for name in (*COMMON_TEXT, "placeholder")
        if kind != "select" or name != "placeholder"
    )
    attrs.extend((name, context.properties[name]) for name in COMMON_FLAGS)
    attrs.append(("aria-invalid", aria_flag_code(context.properties["aria-invalid"])))
    callback = context.inputs["on-change"]
    change_source = js_of(callback)
    value = context.inputs["value"]
    controlled = "value" in context.wired_inputs and callback is not None
    children: tuple[Code, ...] = ()
    if kind == "input":
        attrs.append(("type", context.inputs["type"]))
    elif kind == "checkbox":
        attrs.append(("type", "checkbox"))
    elif kind == "select":
        options = js_of(context.inputs["options"])
        placeholder = js_of(context.properties["placeholder"])
        usable_option = 'option => typeof option === "string" && option !== ""'
        children = (
            Js(
                '((items, placeholder) => [ ...(placeholder ? [<option key="" value="" disabled>{placeholder}</option>] : []), '
                f"...globalThis.Array.from(new globalThis.Set((items ?? []).filter({usable_option}))).map(value => <option key={{value}} value={{value}}>{{value}}</option>) ])"
                f"({options}, {placeholder})",
                nothing=False,
            ),
        )
        value = Js(
            f"((value, options, placeholder) => {{ const usable = options?.filter({usable_option}) ?? []; "
            'return usable.includes(value) ? value : placeholder ? "" : usable[0] ?? ""; '
            f"}})({js_of(value)}, {options}, {placeholder})"
        )
    name = (
        ("checked" if controlled else "defaultChecked")
        if kind == "checkbox"
        else ("value" if controlled else "defaultValue")
    )
    if isinstance(value, Js):
        value = Js(f"({js_of(value)}) ?? " + ("false" if kind == "checkbox" else '""'))
    attrs.append((name, value))
    if callback is not None:
        prop = "checked" if kind == "checkbox" else "value"
        attrs.append(
            (
                "onChange",
                Js(
                    f"((handler) => (event) => handler?.(event.currentTarget.{prop}))({change_source})"
                ),
            )
        )
    return {
        "element": Jsx(
            "input" if kind == "checkbox" else kind,
            attributes=tuple(attrs),
            children=children,
        )
    }


def _control(
    id_: str, label: str, inputs: tuple[Input, ...], properties: tuple[Property, ...]
) -> NodeType:
    return NodeType(
        type=id_,
        name=label,
        category="Elements",
        properties=properties,
        sockets=lambda _: Sockets(inputs=(*inputs, CHANGE, CLASS), outputs=(ELEMENT,)),
        evaluate=lambda context: _evaluate(id_, context),
        code=lambda context: _code(id_, context),
        code_always=True,
    )


INPUT: Final = _control(
    "input",
    "Input",
    (
        Input(
            "type",
            "Type",
            ChoiceType(options=("text", "email", "password", "search", "tel", "url")),
            "text",
        ),
        TEXT_VALUE,
    ),
    (*PROPERTIES, PLACEHOLDER),
)
TEXTAREA: Final = _control(
    "textarea", "Textarea", (TEXT_VALUE,), (*PROPERTIES, PLACEHOLDER)
)
CHECKBOX: Final = _control(
    "checkbox", "Checkbox", (Input("value", "Checked", BOOLEAN, False),), PROPERTIES
)
SELECT: Final = _control(
    "select",
    "Select",
    (Input("options", "Options", ListType(item=TEXT), wire_only=True), TEXT_VALUE),
    (*PROPERTIES, PLACEHOLDER),
)
NODE_TYPES: Final = (INPUT, TEXTAREA, CHECKBOX, SELECT)
