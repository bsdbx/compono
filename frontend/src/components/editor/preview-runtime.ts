import type { StateKind, StateValue } from "@/api/types";

export type PreviewEvent = "click" | "change" | "submit";
export type PreviewState = Record<string, StateValue>;
export type PreviewAction =
  | {
      kind: "update";
      mode: "set" | "event" | "toggle" | "reset";
      state: { id: string; type: StateKind; initial: StateValue };
      value: StateValue;
    }
  | {
      kind: "emit";
      callback: PreviewAction | null;
      value: StateValue;
      useEvent: boolean;
    };

export const PREVIEW_EVENTS: readonly PreviewEvent[] = [
  "click",
  "change",
  "submit",
];

export function isStateValue(value: unknown): value is StateValue {
  return (
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean" ||
    (typeof value === "number" && Number.isFinite(value))
  );
}

function fits(kind: StateKind, value: StateValue): boolean {
  return (
    value === null ||
    (kind === "integer"
      ? typeof value === "number" && Number.isInteger(value)
      : typeof value === (kind === "text" ? "string" : kind))
  );
}

export function applyPreviewAction(
  values: PreviewState,
  action: PreviewAction,
  payload: StateValue,
): PreviewState {
  while (action.kind === "emit") {
    if (!action.callback) return values;
    payload = action.useEvent ? payload : action.value;
    action = action.callback;
  }
  const { id, type, initial } = action.state;
  if (action.mode === "reset") {
    if (!Object.hasOwn(values, id)) return values;
    const next = { ...values };
    delete next[id];
    return next;
  }
  const stored = values[id];
  const current = stored !== undefined && fits(type, stored) ? stored : initial;
  const value =
    action.mode === "toggle"
      ? !current
      : action.mode === "event"
        ? payload
        : action.value;
  return fits(type, value) && !Object.is(current, value)
    ? { ...values, [id]: value }
    : values;
}
