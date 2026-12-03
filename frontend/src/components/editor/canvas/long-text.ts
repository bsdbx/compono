import { styleable } from "../element-style";

/** Fields whose normal values can span several lines. Small identifiers and URLs stay compact. */
const LONG_FIELDS: Readonly<Record<string, readonly string[]>> = {
  element: ["text", "alt"],
  "svg-element": ["d", "points"],
  textarea: ["value", "placeholder"],
  json: ["text"],
  "text-length": ["text"],
  slice: ["text"],
  case: ["text"],
  trim: ["text"],
  pad: ["text"],
  repeat: ["text"],
  search: ["text"],
  replace: ["text", "replacement"],
  pattern: ["text", "pattern"],
};

export function isLongText(type: string, field: string, subtype: unknown) {
  return (
    (type === "text" && field === "value" && subtype !== "Link") ||
    (field === "class" && styleable(type)) ||
    (Object.hasOwn(LONG_FIELDS, type) &&
      LONG_FIELDS[type]?.includes(field) === true)
  );
}
