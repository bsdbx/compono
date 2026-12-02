export type ChoiceMenu = {
  search: string;
  groups?: Readonly<Record<string, readonly string[]>>;
  names?: Readonly<Record<string, string>>;
  optional?: boolean;
  fallback?: string | ((options: readonly string[]) => string);
};

const MENUS: Readonly<Record<string, Readonly<Record<string, ChoiceMenu>>>> = {
  element: {
    tag: {
      search: "Search tags",
      groups: {
        Layout: [
          "div",
          "section",
          "header",
          "footer",
          "main",
          "nav",
          "article",
          "aside",
          "figure",
          "figcaption",
        ],
        Text: [
          "p",
          "span",
          "h1",
          "h2",
          "h3",
          "h4",
          "h5",
          "h6",
          "strong",
          "em",
          "small",
          "br",
          "hr",
          "blockquote",
          "code",
          "kbd",
          "pre",
          "mark",
        ],
        Lists: ["ul", "ol", "li", "dl", "dt", "dd"],
        Tables: [
          "table",
          "caption",
          "thead",
          "tbody",
          "tfoot",
          "tr",
          "th",
          "td",
        ],
        Forms: ["form", "fieldset", "legend", "label"],
        Interactive: ["a", "button", "details", "summary"],
        Media: ["img"],
      },
    },
    type: {
      search: "Search button types",
      optional: true,
      names: { "": "Browser default" },
    },
    scope: {
      search: "Search scopes",
      optional: true,
      names: {
        col: "Column",
        row: "Row",
        colgroup: "Column group",
        rowgroup: "Row group",
      },
    },
    role: {
      search: "Search roles",
      names: { "": "Default (from tag)" },
      groups: {
        General: ["", "none", "presentation"],
        Landmarks: ["banner", "contentinfo", "main", "navigation", "region"],
        Structure: ["article", "heading", "img", "list", "listitem"],
        Interactive: ["button", "dialog", "link", "tab", "tablist", "tabpanel"],
        Status: ["alert", "status"],
      },
    },
  },
  "svg-element": {
    tag: {
      search: "Search SVG tags",
      groups: {
        Containers: ["svg", "g"],
        Shapes: [
          "path",
          "circle",
          "ellipse",
          "rect",
          "line",
          "polyline",
          "polygon",
        ],
      },
    },
    "stroke-linecap": { search: "Search line caps", optional: true },
    "stroke-linejoin": { search: "Search line joins", optional: true },
    "fill-rule": { search: "Search fill rules", optional: true },
  },
  compare: {
    op: {
      search: "Search comparisons",
      fallback: "Equal",
      groups: {
        Equality: ["Equal", "Not equal"],
        Ordering: ["Less", "Less or equal", "Greater", "Greater or equal"],
      },
    },
    a: { search: "Search values", optional: true },
    b: { search: "Search values", optional: true },
  },
  "boolean-math": { op: { search: "Search operations" } },
  math: {
    op: {
      search: "Search operations",
      groups: {
        Arithmetic: [
          "Add",
          "Subtract",
          "Multiply",
          "Divide",
          "Modulo",
          "Power",
        ],
        Range: ["Min", "Max", "Absolute"],
        Rounding: ["Round", "Floor", "Ceil"],
      },
    },
  },
  state: {
    kind: { search: "Search state types", names: { Number: "Decimal" } },
  },
  "update-state": { mode: { search: "Search actions" } },
  input: { type: { search: "Search input types" } },
  default: { fallback: { search: "Search values", optional: true } },
  check: { op: { search: "Search checks", fallback: "Is nothing" } },
  "number-check": { op: { search: "Search checks", fallback: "Is integer" } },
  convert: {
    to: { search: "Search types", fallback: (options) => options[0] ?? "" },
  },
  case: { op: { search: "Search case modes" } },
  trim: { op: { search: "Search sides" } },
  pad: { op: { search: "Search sides" } },
  search: { op: { search: "Search operations" } },
  replace: { mode: { search: "Search modes" } },
  pattern: { op: { search: "Search operations" } },
  "format-number": { mode: { search: "Search formats" } },
  json: { op: { search: "Search operations" } },
  date: { mode: { search: "Search sources" } },
  "date-part": { part: { search: "Search date parts" } },
  "date-math": {
    op: { search: "Search operations" },
    unit: { search: "Search units" },
  },
  "date-difference": { unit: { search: "Search units" } },
  "relative-time": { unit: { search: "Search units" } },
  "encode-url": { op: { search: "Search operations" } },
  plural: { op: { search: "Search plural modes" } },
  "format-date": {
    mode: { search: "Search formats" },
    style: { search: "Search styles" },
  },
  list: { item_type: { search: "Search item types" } },
  map: { field: { search: "Search fields" } },
  filter: {
    op: { search: "Search checks" },
    field: { search: "Search fields" },
  },
  sort: { field: { search: "Search fields" } },
  "find-item": {
    op: { search: "Search checks" },
    field: { search: "Search fields" },
  },
  "get-field": { field: { search: "Search fields", optional: true } },
  aggregate: { op: { search: "Search operations" } },
  number: {
    subtype: { search: "Search subtypes", names: { Number: "Decimal" } },
  },
  text: { subtype: { search: "Search subtypes" } },
  "set-field": { field: { search: "Search fields", optional: true } },
};

export function choiceMenuOf(
  nodeType: string,
  field: string,
): ChoiceMenu | undefined {
  return MENUS[nodeType]?.[field];
}
