"""Values and actions used by a component instance during the preview."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from typing import Literal

from compono.graph.sockets import StateKind

type StateValue = str | bool | int | float | None
type ActionMode = Literal["set", "event", "toggle", "reset"]


def fits_state(kind: StateKind, value: object) -> bool:
    if value is None:
        return True
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "text":
        return isinstance(value, str)
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and (kind != "integer" or float(value).is_integer())
    )


@dataclass(frozen=True)
class StateCell:
    id: str
    kind: StateKind
    initial: StateValue


@dataclass(frozen=True)
class Update:
    state: StateCell
    mode: ActionMode
    value: StateValue = None


@dataclass(frozen=True)
class Emit:
    callback: Update | Emit | None
    value: StateValue
    use_event: bool


type Action = Update | Emit


@dataclass(frozen=True)
class Runtime:
    values: Mapping[str, StateValue] = field(default_factory=dict)
    path: tuple[str, ...] = ()
    component: str | None = None

    def at(self, *path: str) -> Runtime:
        return Runtime(self.values, (*self.path, *path), self.component)

    def key(self, node: str) -> str:
        path: tuple[str, ...] = (*self.path, node)
        return json.dumps(path, ensure_ascii=False, separators=(",", ":"))

    def read(self, state: StateCell) -> StateValue:
        value = self.values.get(state.id, state.initial)
        return value if fits_state(state.kind, value) else state.initial
