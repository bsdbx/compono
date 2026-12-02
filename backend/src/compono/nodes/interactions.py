"""Component state and the actions that run in response to events."""

from collections.abc import Mapping
from typing import Final

from compono.graph.interaction import (
    ActionMode,
    Emit,
    StateCell,
    StateValue,
    Update,
    fits_state,
)
from compono.graph.node_types import (
    Code,
    CodeContext,
    EvaluateContext,
    Input,
    Js,
    NodeError,
    NodeType,
    Output,
    Property,
    Sockets,
    SocketsContext,
    boolean,
    js_of,
    text,
)
from compono.graph.sockets import (
    ActionType,
    AnyType,
    BooleanType,
    ChoiceType,
    NumberType,
    SocketType,
    StateKind,
    StateType,
    TextType,
)
from compono.graph.values import Value

ACTION: Final = ActionType()
CATEGORY: Final = "Interaction"
STATE_WIRE: Final = Input("state", "State", StateType(), wire_only=True)
ACTION_OUT: Final = Output("action", "Action", ACTION)
STATE_KINDS: Final[Mapping[str, StateKind]] = {
    "Boolean": "boolean",
    "Text": "text",
    "Number": "number",
    "Integer": "integer",
}
VALUE_TYPES: Final[Mapping[StateKind, SocketType]] = {
    "boolean": BooleanType(),
    "text": TextType(),
    "number": NumberType(),
    "integer": NumberType(integer=True),
}
DEFAULTS: Final[Mapping[StateKind, StateValue]] = {
    "boolean": False,
    "text": "",
    "number": 0,
    "integer": 0,
}


def _kind(value: Value) -> StateKind:
    return STATE_KINDS.get(value, "boolean") if isinstance(value, str) else "boolean"


def _scalar(value: Value) -> StateValue:
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise NodeError("An action payload needs Text, Number or Boolean")


def _state_sockets(context: SocketsContext) -> Sockets:
    kind = _kind(context.wired_values.get("kind", context.properties.get("kind")))
    type_ = VALUE_TYPES[kind]
    return Sockets(
        inputs=(
            Input("initial", "Initial", type_, DEFAULTS[kind], allow_stale_value=True),
        ),
        outputs=(
            Output("value", "Value", type_),
            Output("state", "State", StateType(value_kind=kind)),
        ),
    )


def _state(context: EvaluateContext) -> Mapping[str, Value]:
    kind = _kind(context.properties["kind"])
    initial = _scalar(context.inputs["initial"])
    if not fits_state(kind, initial):
        raise NodeError("Initial value must match the state type")
    cell = StateCell(context.runtime.key(context.node_id), kind, initial)
    return {"value": context.runtime.read(cell), "state": cell}


def _state_code(context: CodeContext) -> Mapping[str, Code]:
    assert context.state_code is not None and isinstance(
        context.outputs[1].type, StateType
    )
    kind = context.outputs[1].type.value_kind
    assert kind is not None
    if isinstance(context.properties["kind"], Js):
        raise NodeError("State type must be chosen in Properties")
    value, reference = context.state_code(kind, context.inputs["initial"])
    return {"value": value, "state": reference}


STATE: Final = NodeType(
    type="state",
    name="State",
    category=CATEGORY,
    properties=(
        Property(
            "kind", "Value type", ChoiceType(options=tuple(STATE_KINDS)), "Boolean"
        ),
    ),
    sockets=_state_sockets,
    evaluate=_state,
    code=_state_code,
    code_always=True,
)

MODES: Final[Mapping[str, ActionMode]] = {
    "Set": "set",
    "Set from event": "event",
    "Toggle": "toggle",
    "Reset": "reset",
}


def _update_sockets(context: SocketsContext) -> Sockets:
    target = context.wired.get("state")
    kind = target.value_kind if isinstance(target, StateType) else None
    options = tuple(
        name for name in MODES if name != "Toggle" or kind in (None, "boolean")
    )
    mode = context.wired_values.get("mode") or context.typed.get("mode")
    setting = mode == "Set" or mode not in options
    value = Input(
        "value",
        "Value",
        VALUE_TYPES[kind]
        if kind is not None
        else AnyType(allowed_kinds=("text", "number", "boolean", "choice")),
        allow_stale_value=True,
    )
    inputs = (
        STATE_WIRE,
        Input(
            "mode",
            "Operation",
            ChoiceType(options=options),
            "Set",
            allow_stale_value=True,
        ),
    )
    return Sockets(
        inputs=(*inputs, value) if setting else inputs,
        inactive_inputs=() if setting else (value,),
        outputs=(ACTION_OUT,),
    )


def _update(context: EvaluateContext) -> Mapping[str, Value]:
    state = context.inputs["state"]
    if not isinstance(state, StateCell):
        return {"action": None}
    mode = MODES.get(text(context.inputs["mode"]), "set")
    value = _scalar(context.inputs.get("value"))
    return {"action": Update(state, mode, value)}


def _update_code(context: CodeContext) -> Mapping[str, Code]:
    state, mode = map(js_of, (context.inputs["state"], context.inputs["mode"]))
    value = context.inputs.get("value")
    if (
        isinstance(context.inputs["mode"], Js)
        and "value" not in context.inputs
        and context.inactive_input
    ):
        value = context.inactive_input("value")
    return {
        "action": Js(
            "((target, op, assigned) => (eventValue) => { "
            "if (op === 'Reset') target?.('reset'); "
            "else if (op === 'Toggle') target?.('toggle'); "
            "else target?.('set', op === 'Set from event' ? eventValue ?? null : assigned); "
            f"}})({state}, {mode}, {js_of(value)})",
            nothing=False,
        )
    }


UPDATE_STATE: Final = NodeType(
    type="update-state",
    name="Update State",
    category=CATEGORY,
    sockets=_update_sockets,
    evaluate=_update,
    code=_update_code,
    code_always=True,
)


def _emit(context: EvaluateContext) -> Mapping[str, Value]:
    callback = context.inputs["callback"]
    return {
        "action": Emit(
            callback if isinstance(callback, Update | Emit) else None,
            _scalar(context.inputs.get("value")),
            boolean(context.properties["use_event"]),
        )
    }


def _emit_code(context: CodeContext) -> Mapping[str, Code]:
    callback = js_of(context.inputs["callback"])
    value = js_of(context.inputs["value"])
    use_event = js_of(context.properties["use_event"])
    return {
        "action": Js(
            "((handler, value, useEvent) => (eventValue) => handler?.(useEvent ? eventValue ?? null : value))"
            f"({callback}, {value}, {use_event})",
            nothing=False,
        )
    }


EMIT_EVENT: Final = NodeType(
    type="emit-event",
    name="Emit Event",
    category=CATEGORY,
    sockets=lambda _: Sockets(
        inputs=(
            Input("callback", "Callback", ACTION, wire_only=True),
            Input(
                "value",
                "Value",
                AnyType(allowed_kinds=("text", "number", "boolean", "choice")),
                wire_only=True,
            ),
        ),
        outputs=(ACTION_OUT,),
    ),
    properties=(Property("use_event", "Use event value", BooleanType(), True),),
    evaluate=_emit,
    code=_emit_code,
    code_always=True,
)

NODE_TYPES: Final = (STATE, UPDATE_STATE, EMIT_EVENT)
