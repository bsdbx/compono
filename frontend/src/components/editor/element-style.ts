export const STYLE_SECTIONS = {
  Layout: [
    {
      key: "display",
      label: "Display",
      options: {
        block: "Block",
        "inline-block": "Inline block",
        flex: "Flex",
        "inline-flex": "Inline flex",
      },
    },
    {
      key: "flexDirection",
      label: "Direction",
      options: { row: "Row", column: "Column" },
      flex: true,
    },
    {
      key: "alignItems",
      label: "Align items",
      options: {
        start: "Start",
        center: "Center",
        end: "End",
        stretch: "Stretch",
      },
      flex: true,
    },
    {
      key: "justifyContent",
      label: "Justify items",
      options: {
        start: "Start",
        center: "Center",
        end: "End",
        "space-between": "Space between",
      },
      flex: true,
    },
    { key: "gap", label: "Gap", pixels: true, flex: true },
    { key: "width", label: "Width", pixels: true },
    { key: "height", label: "Height", pixels: true },
    { key: "maxWidth", label: "Max width", pixels: true },
    { key: "padding", label: "Padding", pixels: true },
    { key: "margin", label: "Margin", pixels: true },
  ],
  Appearance: [
    { key: "backgroundColor", label: "Background", color: true },
    { key: "borderColor", label: "Border color", color: true },
    { key: "borderWidth", label: "Border width", pixels: true },
    { key: "borderRadius", label: "Corner radius", pixels: true },
  ],
  Text: [
    { key: "color", label: "Text color", color: true },
    { key: "fontSize", label: "Font size", pixels: true },
    {
      key: "fontWeight",
      label: "Weight",
      options: {
        "400": "Regular",
        "500": "Medium",
        "600": "Semibold",
        "700": "Bold",
      },
    },
    {
      key: "textAlign",
      label: "Text align",
      options: { left: "Left", center: "Center", right: "Right" },
    },
  ],
} as const;

type StyleField = (typeof STYLE_SECTIONS)[keyof typeof STYLE_SECTIONS][number];
export type StyleKey = StyleField["key"];
export type ElementStyle = Partial<Record<StyleKey, string | number>>;
export type PreviewSource = readonly [node: string, component: string | null];
export type PropertiesTab = "node" | "style";

const fields = Object.values(STYLE_SECTIONS).flat();
const styleKeys = new Set<string>([
  ...fields.map((field) => field.key),
  "borderStyle",
]);
const COLOR = /^#[a-f\d]{6}$/i;

export function isHexColor(value: string) {
  return COLOR.test(value);
}

export function styleable(type: string) {
  return [
    "element",
    "svg-element",
    "input",
    "textarea",
    "select",
    "checkbox",
  ].includes(type);
}

export function isDefaultHiddenInput(type: string, input: string) {
  return input === "class" && styleable(type);
}

export function readElementStyle(value: unknown): ElementStyle {
  if (typeof value !== "object" || value === null) return {};
  const stored = value as Record<string, unknown>;
  const style: ElementStyle = {};
  for (const field of fields) {
    const raw = stored[field.key];
    if ("pixels" in field) {
      if (
        typeof raw === "number" &&
        Number.isInteger(raw) &&
        raw >= 0 &&
        raw <= 4096
      )
        style[field.key] = raw;
    } else if (
      typeof raw === "string" &&
      ("color" in field
        ? isHexColor(raw) || raw === "transparent"
        : Object.hasOwn(field.options, raw))
    )
      style[field.key] = raw;
  }
  return style;
}

export function readPreviewSource(value: unknown): PreviewSource | undefined {
  if (
    Array.isArray(value) &&
    value.length === 2 &&
    typeof value[0] === "string" &&
    value[0] !== "" &&
    (value[1] === null || typeof value[1] === "string")
  )
    return [value[0], value[1]];
}

export function previewStyle(value: unknown) {
  if (typeof value !== "object" || value === null) return "";
  return Object.entries(value)
    .flatMap(([name, css]) =>
      styleKeys.has(name) &&
      typeof css === "string" &&
      /^[a-z\d#.% -]+$/i.test(css)
        ? [
            `${name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}:${css}`,
          ]
        : [],
    )
    .join(";");
}
