import { expect, test } from "vitest";
import { applyPreviewAction, type PreviewAction } from "./preview-runtime";

test("an emitted text change updates the parent and a reset removes the preview override", () => {
  const state = { id: '["search"]', type: "text", initial: "" } as const;
  const update: PreviewAction = {
    kind: "update",
    state,
    mode: "event",
    value: null,
  };
  const emit: PreviewAction = {
    kind: "emit",
    callback: update,
    useEvent: true,
    value: null,
  };
  const values = applyPreviewAction({}, emit, "Pro");
  expect(values).toEqual({ [state.id]: "Pro" });
  expect(applyPreviewAction(values, emit, true)).toBe(values);
  expect(
    applyPreviewAction(values, { ...update, mode: "reset" }, null),
  ).toEqual({});
});

test("a toggle reads current state and leaves other component instances alone", () => {
  const state = {
    id: '["first","open"]',
    type: "boolean",
    initial: false,
  } as const;
  const other = '["second","open"]';
  const toggle: PreviewAction = {
    kind: "update",
    state,
    mode: "toggle",
    value: null,
  };
  const opened = applyPreviewAction({ [other]: true }, toggle, null);
  expect(opened).toEqual({ [state.id]: true, [other]: true });
  expect(applyPreviewAction(opened, toggle, null)).toEqual({
    [state.id]: false,
    [other]: true,
  });
});
