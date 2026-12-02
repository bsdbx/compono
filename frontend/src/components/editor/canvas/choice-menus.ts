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
          "label",
          "br",
          "hr",
        ],
        Lists: ["ul", "ol", "li"],
        Interactive: ["a", "button"],
        Media: ["img"],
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
