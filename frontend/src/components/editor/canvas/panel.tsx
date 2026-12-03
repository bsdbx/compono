import { ChevronRight, GripVertical, Plus } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { InputSocket, NodeProperty, Prop } from "@/api/types";
import { isComponentNode } from "@/components/editor/component-node";
import {
  type PropertiesTab,
  styleable,
} from "@/components/editor/element-style";
import { Button } from "@/components/ui/button";
import {
  DropdownMenuItem,
  DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { accepts, groupItemLabel, socketTypeName } from "./accepts";
import { type ChoiceMenu, choiceMenuOf } from "./choice-menus";
import { defaultInputsOf, socketsOf, useCanvas, wiredChoices } from "./context";
import { ChoiceField, NumberField, TextField, Toggle } from "./fields";
import {
  addMatchCase,
  addProp,
  addRepeatVariable,
  changeProp,
  duplicateProp,
  expose,
  type GraphNode,
  groupPropertyId,
  inPropertyOrder,
  PROP_NAME,
  placeObjectField,
  placeProp,
  placeRow,
  REPEAT_INPUT,
  REPEAT_OUTPUT,
  removeObjectField,
  removeProp,
  renameObjectField,
  renameSocket,
  reorderedRows,
  type SocketType,
  setProperty,
  setPropertyOrder,
  setValue,
  unexpose,
} from "./graph";
import { isLongText } from "./long-text";
import { NodeNameInput } from "./node-name-input";
import { NodeStyle } from "./node-style";
import { MENU_ITEM, MENU_SEPARATOR, PointerMenu } from "./pointer-menu";
import { useRowDrag } from "./use-row-drag";

const FIELD = "h-7 text-sm";
const ROW_STYLE =
  "flex h-8.5 items-center rounded-md px-1.5 transition-colors duration-100";

const MARKUP_METADATA: Readonly<Record<string, readonly string[]>> = {
  element: ["key", "role", "tabindex"],
  fragment: ["key"],
  "svg-element": ["key"],
  input: ["autocomplete"],
  textarea: ["autocomplete"],
  checkbox: ["autocomplete"],
  select: ["autocomplete"],
};

const FIELD_HINTS: Readonly<Record<string, Readonly<Record<string, string>>>> =
  {
    element: {
      id: "Unique ID",
      key: "React key",
      title: "Tooltip text",
      tabindex: "0 or -1",
      text: "Visible text",
      class: "Tailwind classes",
      href: "Link destination",
      src: "Image URL",
      alt: "Image description",
      for: "Field ID",
      name: "Shared disclosure group",
      "aria-label": "Describe the control",
      "aria-labelledby": "Label element ID",
      "aria-describedby": "Description element ID",
      "aria-controls": "Controlled element ID",
    },
    "svg-element": {
      key: "React key",
      class: "Tailwind classes",
      d: "M5 12h14",
      points: "3,3 12,21 21,3",
      fill: "currentColor or none",
      stroke: "currentColor or none",
      transform: "rotate(45 12 12)",
      "aria-label": "Describe the icon",
    },
    fragment: { key: "React key" },
    text: { value: "Hello" },
    number: { value: "0" },
    choice: { value: "Option value" },
    switch: { true: "When true", false: "When false" },
    compare: { a: "Value to compare", b: "Compare against" },
    default: { fallback: "Default value" },
    join: { separator: "Between items" },
    "text-length": { text: "Text to measure" },
    slice: { text: "Text to slice", end: "End of text" },
    case: { text: "Text to change" },
    trim: { text: "Text to trim" },
    pad: { text: "Text to pad", length: "Target length", fill: "Padding text" },
    repeat: { text: "Text to repeat", count: "Number of copies" },
    search: { text: "Text to search", search: "Text to find" },
    replace: {
      text: "Text to edit",
      find: "Text or pattern",
      replacement: "Empty removes the match",
    },
    pattern: { text: "Text to match", pattern: "\\d+" },
    "format-number": { currency: "Currency code" },
    json: { text: '{"title":"Pro"}' },
    date: { text: "YYYY-MM-DD", timestamp: "Unix milliseconds" },
    "format-date": { locale: "en-GB" },
    range: { end: "Exclusive end" },
    "get-item": { index: "Starts at 0" },
    "slice-list": { end: "End of list" },
  };

const KINDS: Readonly<Record<string, string>> = {
  text: "Text",
  number: "Number",
  boolean: "Boolean",
  choice: "Choice",
  date: "Date",
  object: "Object",
  list: "List",
  element: "Element",
  slot: "Slot",
  nothing: "Nothing",
  any: "Any",
  state: "State",
  action: "Action",
};

/** The kinds of prop a component can take, each as it starts. */
const PROP_TYPES: Readonly<Record<string, SocketType>> = {
  text: { kind: "text" },
  number: { kind: "number" },
  boolean: { kind: "boolean" },
  choice: { kind: "choice", options: [] },
  date: { kind: "date" },
  element: { kind: "element" },
  action: { kind: "action" },
  object: { kind: "object", fields: {} },
  list: { kind: "list", item: { kind: "any" } },
};

const LIST_PROP_ITEMS: Readonly<Record<string, SocketType>> = {
  any: { kind: "any" },
  text: { kind: "text" },
  number: { kind: "number" },
  integer: { kind: "number", integer: true },
  boolean: { kind: "boolean" },
  date: { kind: "date" },
  object: { kind: "object", fields: {} },
};

/** A prop's type in a few words, like Number · Integer. */
function summary(type: SocketType): string {
  const kind = KINDS[type.kind ?? "any"] ?? "Any";
  if (type.kind === "text" && type.link) {
    return `${kind} · Link`;
  }

  if (type.kind === "number" && type.integer) {
    return `${kind} · Integer`;
  }

  if (type.kind === "list") return socketTypeName(type);

  return kind;
}

/** A field for a value of the type, with its label beside it rather than in it. */
function PanelField({
  label,
  type,
  value,
  placeholder,
  menu,
  onChange,
  multiline = false,
}: {
  label: string;
  type: SocketType;
  value: unknown;
  placeholder?: string | undefined;
  menu?: ChoiceMenu | undefined;
  onChange: (value: unknown) => void;
  multiline?: boolean;
}): ReactNode {
  switch (type.kind) {
    case "boolean":
      return (
        <Toggle label={label} value={value === true} onChange={onChange} />
      );
    case "number":
      return (
        <NumberField
          label={label}
          value={typeof value === "number" ? value : null}
          placeholder={placeholder}
          onChange={onChange}
          showLabel={false}
          className={FIELD}
        />
      );
    case "choice":
      return (
        <ChoiceField
          label={label}
          value={typeof value === "string" ? value : ""}
          options={type.options}
          menu={menu}
          onChange={onChange}
          className={FIELD}
        />
      );
    case "text":
    case "date":
      return (
        <TextField
          label={label}
          value={typeof value === "string" ? value : ""}
          placeholder={placeholder}
          onChange={onChange}
          showLabel={false}
          className={FIELD}
          multiline={multiline}
        />
      );
    default:
      return (
        <span className="text-muted-foreground text-sm">
          {KINDS[type.kind ?? "any"]}
        </span>
      );
  }
}

function ExposureAccent({ boxed = false }: { boxed?: boolean }) {
  return (
    <>
      <span className="sr-only">Exposed</span>
      {!boxed && (
        <span
          aria-hidden
          className="pointer-events-none absolute inset-y-0 left-0.5 my-auto h-3.5 w-0.5 rounded-full bg-socket-element"
        />
      )}
    </>
  );
}

function PropertyLabel({
  label,
  count,
}: {
  label: string;
  count?: number | undefined;
}) {
  return (
    <span title={label} className="flex min-w-0 items-baseline gap-1.5">
      <span className="truncate">{label}</span>
      {count !== undefined ? (
        <span className="shrink-0 text-subtle-foreground text-2xs">
          {count}
        </span>
      ) : null}
    </span>
  );
}

/** A labelled row. Its menu, if it has one, opens on a right click. */
function Row({
  label,
  count,
  menu,
  active = false,
  exposed = false,
  boxed = false,
  leading,
  onRename,
  renameLabel = "Child name",
  validateName,
  children,
}: {
  label: string;
  count?: number | undefined;
  menu?: string | undefined;
  active?: boolean;
  exposed?: boolean | undefined;
  boxed?: boolean;
  leading?: ReactNode;
  onRename?: ((name: string) => void) | undefined;
  renameLabel?: string | undefined;
  validateName?: ((name: string) => boolean) | undefined;
  children: ReactNode;
}) {
  const [renaming, setRenaming] = useState(false);

  return (
    <div
      data-menu={menu}
      data-row-drag-surface
      data-exposed={exposed ? "true" : undefined}
      className={cn(
        ROW_STYLE,
        "relative h-auto min-h-8.5 py-0.75",
        !leading && "-mx-1.5",
        active ? "bg-highlight" : "hover:bg-highlight",
      )}
    >
      {exposed && <ExposureAccent boxed={boxed} />}
      {leading}
      {onRename ? (
        renaming ? (
          <NodeNameInput
            name={label}
            label={renameLabel}
            onSave={onRename}
            onDone={() => setRenaming(false)}
            {...(validateName && { validate: validateName })}
          />
        ) : (
          <button
            type="button"
            className="h-full min-w-0 flex-1 cursor-default truncate text-left text-muted-foreground text-sm"
            title={label}
            onDoubleClick={() => setRenaming(true)}
            onKeyDown={(event) => {
              if (event.key !== "F2" && event.key !== "Enter") return;
              event.preventDefault();
              event.stopPropagation();
              setRenaming(true);
            }}
          >
            {label}
          </button>
        )
      ) : (
        <>
          <span className="flex w-21 shrink-0 items-center text-muted-foreground text-sm">
            <PropertyLabel label={label} count={count} />
          </span>
          <div className="flex min-w-0 flex-1 items-center">{children}</div>
        </>
      )}
      {onRename && children && (
        <div className="ml-1.5 w-26 max-w-1/2 shrink-0">{children}</div>
      )}
    </div>
  );
}

type PropertyRow = {
  id: string;
  label: string;
  count?: number;
  menu?: string;
  exposed?: boolean;
  field?: ReactNode;
  before?: string | null;
  details?: ReactNode;
  gripLabel?: string;
  onRename?: (name: string) => void;
  renameLabel?: string;
  validateName?: (name: string) => boolean;
  renderHeader?: (grip: ReactNode) => ReactNode;
};

function PropertyList({
  fields,
  activeMenu,
  onPlace,
  label = "Node property order",
  className,
}: {
  fields: readonly PropertyRow[];
  activeMenu?: string | undefined;
  onPlace: (row: string, before?: string) => void;
  label?: string;
  className?: string;
}) {
  const byId = new Map(fields.map((field) => [field.id, field]));
  const saved = fields.map((field) => field.id);
  const drag = useRowDrag(saved, onPlace);
  const preview = drag.preview;
  const dragged = preview && byId.get(preview.row);
  const draggedBoxed = Boolean(dragged?.details);

  return (
    <div ref={drag.region} className={className} {...drag.handlers}>
      <ol
        ref={drag.list}
        aria-label={label}
        className="-mx-1.5 flex flex-col gap-1.5"
      >
        {drag.rows.map((id) => {
          const row = byId.get(id);
          if (!row) return null;
          const boxed = Boolean(row.details);
          const grip = (
            <button
              type="button"
              aria-label={`Reorder ${row.gripLabel ?? row.label}`}
              aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown"
              title="Drag to reorder (Alt+Up/Down)"
              disabled={saved.length < 2}
              className="mr-1 flex size-5 shrink-0 touch-none cursor-grab items-center justify-center rounded text-subtle-foreground hover:text-foreground active:cursor-grabbing disabled:cursor-default disabled:opacity-40"
              onPointerDown={(event) => {
                const focused = document.activeElement;
                if (
                  event.button === 0 &&
                  focused instanceof HTMLInputElement &&
                  drag.region.current?.contains(focused)
                )
                  focused.blur();
                drag.start(event, id);
              }}
              onKeyDown={(event) => {
                const { key, altKey } = event;
                if (!altKey || (key !== "ArrowUp" && key !== "ArrowDown"))
                  return;
                event.preventDefault();
                event.stopPropagation();
                const index = saved.indexOf(id);
                if (key === "ArrowUp" && index > 0)
                  onPlace(id, saved[index - 1]);
                if (key === "ArrowDown" && index < saved.length - 1)
                  onPlace(id, saved[index + 2]);
              }}
            >
              <GripVertical className="size-3.5" />
            </button>
          );
          return (
            <li
              key={id}
              data-row={id}
              className={cn(
                boxed && "rounded-md border bg-node-group",
                boxed &&
                  (row.exposed
                    ? "border-socket-element/40"
                    : "border-node-group-border"),
                preview?.row === id && "opacity-40",
              )}
            >
              {row.renderHeader ? (
                row.renderHeader(grip)
              ) : (
                <Row
                  label={row.label}
                  count={row.count}
                  menu={row.menu}
                  active={row.menu !== undefined && activeMenu === row.menu}
                  exposed={row.exposed}
                  boxed={boxed}
                  onRename={row.onRename}
                  renameLabel={row.renameLabel}
                  validateName={row.validateName}
                  leading={grip}
                >
                  {row.field}
                </Row>
              )}
              {row.details}
            </li>
          );
        })}
      </ol>
      {preview && dragged
        ? createPortal(
            <div
              aria-hidden
              data-property-drag-preview
              className={cn(
                "pointer-events-none fixed z-100 flex items-center gap-1 rounded-md border bg-card px-1.5 text-foreground text-sm shadow-xl",
                dragged.exposed && draggedBoxed
                  ? "border-socket-element/40"
                  : "border-input",
              )}
              style={{
                left: preview.x,
                top: preview.y,
                width: preview.width,
                height: preview.height,
              }}
            >
              {dragged.exposed && <ExposureAccent boxed={draggedBoxed} />}
              <span className="flex size-5 shrink-0 items-center justify-center">
                <GripVertical className="size-3.5" />
              </span>
              <PropertyLabel label={dragged.label} count={dragged.count} />
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

/** The panel with no node to show, like before the canvas has loaded. */
export function PropertiesPlaceholder({
  many = false,
  tab = "node",
}: {
  many?: boolean;
  tab?: PropertiesTab;
}) {
  return (
    <p className="mt-10.25 px-3.5 text-center text-muted-foreground text-base">
      {tab === "style"
        ? "Pick an element in the preview or select its node on the canvas."
        : many
          ? "Select one node to edit its properties."
          : "Select a node to edit its properties."}
    </p>
  );
}

/** Choice options, typed with commas between them. */
function OptionsField({
  options,
  onChange,
}: {
  options: readonly string[];
  onChange: (options: string[]) => void;
}) {
  const [typed, setTyped] = useState<string>();
  return (
    <TextField
      label="Options"
      value={typed ?? options.join(", ")}
      placeholder="Small, Large"
      showLabel={false}
      className={FIELD}
      onChange={(text) => {
        setTyped(text);
        const next = [
          ...new Set(
            text
              .split(",")
              .map((option) => option.trim())
              .filter(Boolean),
          ),
        ];
        onChange(next);
      }}
      onBlur={() => setTyped(undefined)}
    />
  );
}

function fitsDefault(type: SocketType, value: unknown): boolean {
  if (value === null) return true;
  switch (type.kind) {
    case "list":
      return (
        Array.isArray(value) &&
        value.every((item) => fitsDefault(type.item, item))
      );
    case "object":
      return (
        typeof value === "object" &&
        !Array.isArray(value) &&
        Object.entries(type.fields).every(([key, field]) => {
          const item = (value as Record<string, unknown>)[key];
          return item === undefined || fitsDefault(field, item);
        })
      );
    case "number":
      return (
        typeof value === "number" &&
        Number.isFinite(value) &&
        (!type.integer || Number.isInteger(value)) &&
        (type.minimum == null || value >= type.minimum) &&
        (type.maximum == null || value <= type.maximum)
      );
    case "boolean":
      return typeof value === "boolean";
    case "choice":
      return typeof value === "string" && type.options.includes(value);
    case "date":
      return typeof value === "string" && !Number.isNaN(Date.parse(value));
    case "text":
      return typeof value === "string";
    default:
      return true;
  }
}

function StructuredDefault({
  type,
  value,
  onChange,
}: {
  type: SocketType;
  value: unknown;
  onChange: (value: unknown) => void;
}) {
  const [draft, setDraft] = useState<string>();
  const [invalid, setInvalid] = useState(false);
  const saved = value == null ? "" : JSON.stringify(value);
  return (
    <div className="min-w-0 flex-1">
      <TextField
        label="Default JSON"
        multiline
        value={draft ?? saved}
        placeholder={type.kind === "list" ? "[ … ]" : "{ … }"}
        showLabel={false}
        className={FIELD}
        onChange={(source) => {
          setDraft(source);
          setInvalid(false);
        }}
        onBlur={() => {
          if (draft === undefined) return;
          try {
            const parsed: unknown = draft.trim() ? JSON.parse(draft) : null;
            if (fitsDefault(type, parsed)) {
              onChange(parsed);
              setDraft(undefined);
              return;
            }
          } catch {
            // Keep the typed text available for correction.
          }
          setInvalid(true);
        }}
      />
      {invalid && (
        <p role="alert" className="mt-1 text-error text-xs">
          Enter JSON that matches {socketTypeName(type)}.
        </p>
      )}
    </div>
  );
}

function PropDetails({ prop }: { prop: Prop }) {
  const canvas = useCanvas();
  const type = prop.type as SocketType;
  const change = (field: string, values: Partial<Omit<Prop, "id">>) =>
    canvas.edit(
      (graph) => changeProp(graph, prop.id, values),
      `prop:${prop.id}:${field}`,
    );
  const number = type.kind === "number" ? type : undefined;
  const range = (bound: "minimum" | "maximum" | "step", label: string) => (
    <Row label={label}>
      <NumberField
        label={label}
        value={number?.[bound] ?? null}
        placeholder="–"
        showLabel={false}
        className={FIELD}
        onChange={(value) => {
          if (number && typeof value !== "string") {
            change(bound, { type: { ...number, [bound]: value ?? null } });
          }
        }}
      />
    </Row>
  );
  return (
    <div className="px-2.5 pt-0.5 pb-2">
      <Row label="Type">
        <ChoiceField
          label="Type"
          value={type.kind ?? "any"}
          options={Object.keys(PROP_TYPES)}
          names={KINDS}
          menu={{ search: "Search types" }}
          className={FIELD}
          onChange={(kind) =>
            change("type", {
              type: PROP_TYPES[kind] ?? { kind: "text" },
              default: null,
            })
          }
        />
      </Row>
      {type.kind === "text" ? (
        <Row label="Subtype">
          <ChoiceField
            label="Subtype"
            value={type.link ? "link" : "plain"}
            options={["plain", "link"]}
            names={{ plain: "Plain", link: "Link" }}
            className={FIELD}
            onChange={(subtype) =>
              change("subtype", { type: { ...type, link: subtype === "link" } })
            }
          />
        </Row>
      ) : null}
      {number ? (
        <>
          <Row label="Subtype">
            <ChoiceField
              label="Subtype"
              value={number.integer ? "integer" : "decimal"}
              options={["decimal", "integer"]}
              names={{ decimal: "Decimal", integer: "Integer" }}
              className={FIELD}
              onChange={(subtype) =>
                change("subtype", {
                  type: { ...number, integer: subtype === "integer" },
                })
              }
            />
          </Row>
          {range("minimum", "Min")}
          {range("maximum", "Max")}
          {range("step", "Step")}
        </>
      ) : null}
      {type.kind === "choice" ? (
        <Row label="Options">
          <OptionsField
            options={type.options}
            onChange={(options) =>
              change("options", {
                type: { kind: "choice", options },
                ...(typeof prop.default === "string" &&
                !options.includes(prop.default)
                  ? { default: null }
                  : {}),
              })
            }
          />
        </Row>
      ) : null}
      {type.kind === "list" ? (
        <Row label="Item type">
          <ChoiceField
            label="Item type"
            options={Object.keys(LIST_PROP_ITEMS)}
            names={{ ...KINDS, integer: "Integer" }}
            value={
              type.item.kind === "number" && type.item.integer
                ? "integer"
                : (type.item.kind ?? "any")
            }
            className={FIELD}
            onChange={(item) =>
              change("item", {
                type: {
                  kind: "list",
                  item: LIST_PROP_ITEMS[item] ?? { kind: "any" },
                },
                default: null,
              })
            }
          />
        </Row>
      ) : null}
      <Row label="Required">
        <Toggle
          label="Required"
          value={prop.required === true}
          onChange={(required) => change("required", { required })}
        />
      </Row>
      {type.kind !== "element" && type.kind !== "action" ? (
        <Row label="Default">
          {type.kind === "list" || type.kind === "object" ? (
            <StructuredDefault
              key={JSON.stringify(type)}
              type={type}
              value={prop.default}
              onChange={(value) => change("default", { default: value })}
            />
          ) : (
            <PanelField
              label="Default"
              type={
                type.kind === "choice"
                  ? { ...type, options: ["", ...type.options] }
                  : type
              }
              value={prop.default}
              placeholder="Unset"
              onChange={(value) =>
                change("default", {
                  default: value === "" ? null : (value ?? null),
                })
              }
            />
          )}
        </Row>
      ) : null}
      <Row label="Description">
        <TextField
          label="Description"
          multiline
          value={prop.description ?? ""}
          placeholder="Usage notes"
          showLabel={false}
          className={FIELD}
          onChange={(description) => change("description", { description })}
        />
      </Row>
    </div>
  );
}

/** Component Input's props: each a row that opens to edit it, and one to add another. */
function Props({
  open,
  onOpen,
  menuOn,
}: {
  open: string | undefined;
  onOpen: (id: string | undefined) => void;
  menuOn: string | undefined;
}) {
  const canvas = useCanvas();
  const [renaming, setRenaming] = useState<string>();
  const fields = canvas.graph.props.map((prop): PropertyRow => {
    const type = prop.type as SocketType;
    const expanded = open === prop.id;
    const menuKey = `prop:${prop.id}`;
    const action = expanded ? "Collapse" : "Expand";
    const rename = () => setRenaming(prop.id);
    const nameAvailable = (name: string, graph = canvas.graph) =>
      PROP_NAME.test(name) &&
      !graph.props.some((other) => other.id !== prop.id && other.name === name);
    return {
      id: prop.id,
      label: prop.name,
      details: expanded && <PropDetails prop={prop} />,
      renderHeader: (grip) => (
        <div
          data-row-drag-surface
          data-menu={menuKey}
          className={cn(
            ROW_STYLE,
            "pr-2.5",
            menuOn === menuKey ? "bg-highlight" : "hover:bg-highlight",
          )}
        >
          {grip}
          <div className="flex min-w-0 flex-1 items-baseline gap-2">
            <div className="flex min-w-0 flex-1 items-center gap-1">
              {renaming === prop.id ? (
                <NodeNameInput
                  name={prop.name}
                  label="Prop name"
                  className="field-sizing-content h-5.5 min-w-4 flex-initial leading-5.5"
                  validate={nameAvailable}
                  onSave={(name) =>
                    canvas.edit((graph) => {
                      const current = graph.props.find(
                        (entry) => entry.id === prop.id,
                      );
                      return current &&
                        name !== current.name &&
                        nameAvailable(name, graph)
                        ? changeProp(graph, prop.id, { name })
                        : graph;
                    })
                  }
                  onDone={() => setRenaming(undefined)}
                />
              ) : (
                <button
                  type="button"
                  aria-label={`Rename ${prop.name}`}
                  title={`${prop.name} · Double-click to rename`}
                  className="h-5.5 min-w-0 cursor-text truncate rounded-sm text-left text-sm leading-5.5"
                  onDoubleClick={rename}
                  onClick={(event) => {
                    if (event.detail === 0) rename();
                  }}
                  onKeyDown={(event) => {
                    if (event.key !== "F2") return;
                    event.preventDefault();
                    event.stopPropagation();
                    rename();
                  }}
                >
                  {prop.name}
                </button>
              )}
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                className="size-5.5 cursor-pointer hover:bg-foreground/10 active:bg-foreground/16 aria-expanded:text-foreground"
                aria-label={`${action} ${prop.name} settings`}
                title={`${action} settings`}
                aria-expanded={expanded}
                onClick={() => onOpen(expanded ? undefined : prop.id)}
              >
                <ChevronRight
                  aria-hidden
                  className={cn(
                    "size-3.5 transition-transform duration-150",
                    expanded && "rotate-90",
                  )}
                />
              </Button>
            </div>
            <span className="shrink-0 text-subtle-foreground text-xs leading-5.5">
              {summary(type)}
            </span>
          </div>
        </div>
      ),
    };
  });

  return (
    <div className="flex flex-col gap-1.5">
      {fields.length > 0 && (
        <PropertyList
          fields={fields}
          label="Component prop order"
          onPlace={(row, before) =>
            canvas.edit((graph) => placeProp(graph, row, before))
          }
        />
      )}
      <button
        type="button"
        onClick={() => {
          const id = crypto.randomUUID();
          canvas.edit((graph) => addProp(graph, id));
          onOpen(id);
        }}
        className={cn(
          ROW_STYLE,
          "-mx-1.5 gap-2 text-left text-muted-foreground text-sm hover:bg-highlight hover:text-foreground",
        )}
      >
        <Plus aria-hidden className="size-3.5 shrink-0" />
        Add prop
      </button>
    </div>
  );
}

function ObjectFields({
  node,
  menuOn,
}: {
  node: GraphNode;
  menuOn: string | undefined;
}) {
  const canvas = useCanvas();
  const entries = node.fields ?? [];
  const repeat = node.type === REPEAT_INPUT;
  const match = node.type === "match";
  const sockets = canvas.evaluated.get(node.id)?.sockets.inputs;
  const fields = entries.map((field): PropertyRow => {
    const type =
      sockets?.find((socket) => socket.id === field.id)?.type ?? field.type;
    const typeName =
      type.kind === "number"
        ? type.integer
          ? "Integer"
          : "Decimal"
        : type.kind === "text" && type.link
          ? "Link"
          : (KINDS[type.kind ?? "any"] ?? "Any");
    return {
      id: field.id,
      label: field.name,
      menu: `object-field:${field.id}`,
      renameLabel: repeat
        ? "Variable name"
        : match
          ? "Case name"
          : "Field name",
      validateName: (name) =>
        Boolean(name.trim()) &&
        !entries.some(
          (other) => other.id !== field.id && other.name === name.trim(),
        ),
      onRename: (name) =>
        canvas.edit((graph) =>
          renameObjectField(graph, node.id, field.id, name),
        ),
      field: match ? undefined : (
        <span className="block truncate text-right text-subtle-foreground text-xs">
          {typeName}
        </span>
      ),
    };
  });
  return (
    <PropertyList
      fields={fields}
      activeMenu={menuOn}
      label={
        repeat
          ? "Repeat variable order"
          : match
            ? "Case order"
            : "Object field order"
      }
      onPlace={(row, before) =>
        canvas.edit((graph) => placeObjectField(graph, node.id, row, before))
      }
    />
  );
}

const REPEAT_TYPES: Readonly<Record<string, SocketType>> = {
  element: { kind: "element" },
  number: { kind: "number" },
  integer: { kind: "number", integer: true },
  text: { kind: "text" },
  boolean: { kind: "boolean" },
  list: { kind: "list", item: { kind: "any" } },
  object: { kind: "object", fields: {} },
  date: { kind: "date" },
  any: { kind: "any" },
};

function RepeatVariables({
  node,
  menuOn,
}: {
  node: GraphNode;
  menuOn: string | undefined;
}) {
  const canvas = useCanvas();
  return (
    <section aria-label="Repeat variables" className="px-3.5 pt-3.5 pb-2">
      <ObjectFields node={node} menuOn={menuOn} />
      <div className="mt-2">
        <ChoiceField
          label="Add variable"
          value=""
          options={Object.keys(REPEAT_TYPES)}
          names={{ ...KINDS, "": "Add variable", integer: "Integer" }}
          menu={{ search: "Search variable types" }}
          className={FIELD}
          onChange={(kind) => {
            const type = REPEAT_TYPES[kind];
            if (type)
              canvas.edit((graph) => addRepeatVariable(graph, node.id, type));
          }}
        />
      </div>
    </section>
  );
}

function LoopSettings({ node }: { node: GraphNode }) {
  const canvas = useCanvas();
  const components = [...canvas.nodeTypes.values()].filter((each) =>
    isComponentNode(each.type),
  );
  const selected = String(node.properties.component ?? "");
  const component = components.find((each) => each.type === selected);
  const list = socketsOf(canvas, node.id, node.type).inputs.find(
    (input) => input.id === "list",
  )?.type;
  const item: SocketType = list?.kind === "list" ? list.item : { kind: "any" };
  const fields = item.kind === "object" ? Object.entries(item.fields) : [];
  const keys = fields.filter(
    ([, type]) =>
      type.kind === "number" || type.kind === "text" || type.kind === "choice",
  );
  const sources: { id: string; label: string; type: SocketType }[] = [
    { id: "item", label: "Item", type: item },
    { id: "index", label: "Index", type: { kind: "number", integer: true } },
    ...fields.map(([name, type]) => ({
      id: `field:${name}`,
      label: name,
      type,
    })),
  ];
  const stored = node.properties.bindings;
  const bindings =
    stored && typeof stored === "object" && !Array.isArray(stored)
      ? (stored as Record<string, unknown>)
      : {};
  return (
    <section aria-label="For Each settings" className="px-3.5 pt-3.5 pb-2">
      <Row label="Component">
        <ChoiceField
          label="Component"
          value={selected}
          options={components.map((each) => each.type)}
          names={{
            [selected]: "Unavailable component",
            ...Object.fromEntries(
              components.map((each) => [each.type, each.name]),
            ),
            "": "Choose component",
          }}
          menu={{ optional: true, search: "Search components" }}
          className={FIELD}
          onChange={(value) =>
            canvas.edit((graph) =>
              setProperty(
                setProperty(graph, node.id, "component", value),
                node.id,
                "bindings",
                {},
              ),
            )
          }
        />
      </Row>
      {keys.length > 0 && (
        <Row label="Key field">
          <ChoiceField
            label="Key field"
            value={String(node.properties.key_field ?? "")}
            options={keys.map(([name]) => name)}
            names={{ "": "Index" }}
            menu={{ optional: true, search: "Search fields" }}
            className={FIELD}
            onChange={(value) =>
              canvas.edit((graph) =>
                setProperty(graph, node.id, "key_field", value),
              )
            }
          />
        </Row>
      )}
      {component?.sockets.inputs.map((prop) => {
        const compatible = sources.filter((source) =>
          accepts(prop.type, source.type),
        );
        return (
          <Row key={prop.id} label={prop.label}>
            <ChoiceField
              label={prop.label}
              value={String(bindings[prop.id] ?? "")}
              options={compatible.map((source) => source.id)}
              names={{
                "": "Default",
                ...Object.fromEntries(
                  compatible.map((source) => [source.id, source.label]),
                ),
              }}
              menu={{ optional: true, search: "Search bindings" }}
              className={FIELD}
              onChange={(value) =>
                canvas.edit((graph) =>
                  setProperty(graph, node.id, "bindings", {
                    ...bindings,
                    [prop.id]: value,
                  }),
                )
              }
            />
          </Row>
        );
      })}
    </section>
  );
}

/** The selected node's fields and, for Component Input, the component's public props. */
export function PropertiesPanel({
  selected,
  tab = "node",
}: {
  selected: readonly string[];
  tab?: PropertiesTab;
}) {
  const canvas = useCanvas();
  const toast = useToast();
  const root = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; on: string }>();
  const [open, setOpen] = useState<string>();

  // A right click on a row opens its menu
  useEffect(() => {
    const element = root.current;
    if (element === null) {
      return;
    }

    const onContextMenu = (event: MouseEvent) => {
      const row = (event.target as HTMLElement).closest<HTMLElement>(
        "[data-menu]",
      );
      if (row?.dataset.menu) {
        event.preventDefault();
        setMenu({ x: event.clientX, y: event.clientY, on: row.dataset.menu });
      }
    };
    // A right press on a field doesn't focus it, which would take the focus from its menu
    const onMouseDown = (event: MouseEvent) => {
      if (
        event.button === 2 &&
        (event.target as HTMLElement).closest("[data-menu]")
      ) {
        event.preventDefault();
      }
    };
    element.addEventListener("contextmenu", onContextMenu);
    element.addEventListener("mousedown", onMouseDown);
    return () => {
      element.removeEventListener("contextmenu", onContextMenu);
      element.removeEventListener("mousedown", onMouseDown);
    };
  }, []);

  const node: GraphNode | undefined =
    selected.length === 1
      ? canvas.graph.nodes.find((each) => each.id === selected[0])
      : undefined;
  const nodeType = node && canvas.nodeTypes.get(node.type);
  if (tab === "style" && node && styleable(node.type)) {
    return (
      <div ref={root} className="min-h-0 flex-1 overflow-y-auto">
        <NodeStyle key={node.id} node={node} />
      </div>
    );
  }
  if (tab === "style" || node === undefined || nodeType === undefined) {
    return (
      <div ref={root} className="flex min-h-0 flex-1 flex-col">
        <PropertiesPlaceholder tab={tab} many={selected.length > 1} />
      </div>
    );
  }

  const id = node.id;
  const variables =
    node.type === REPEAT_INPUT
      ? node
      : node.type === REPEAT_OUTPUT
        ? canvas.graph.nodes.find(
            (entry) => entry.id === node.zone && entry.type === REPEAT_INPUT,
          )
        : undefined;
  const incoming = canvas.graph.wires.filter((wire) => wire.to.node === id);
  const wired = new Set(incoming.map((wire) => wire.to.socket));
  const accepted = new Set(
    incoming
      .filter((wire) => !canvas.refused.has(wire.id))
      .map((wire) => wire.to.socket),
  );
  const metadata = MARKUP_METADATA[node.type];
  const properties = (node.type === "for-each" ? [] : nodeType.properties)
    .filter(({ id, default: initial }) => {
      if (!id.startsWith("aria-") && !metadata?.includes(id)) return true;
      // Keep metadata editable when an existing graph uses it.
      const value = node.properties[id];
      return node.exposed.includes(id) || (value != null && value !== initial);
    })
    .toSorted((a, b) => Number(b.on_node) - Number(a.on_node));
  const hints = FIELD_HINTS[node.type];
  const defaults = node.type === "object" ? [] : defaultInputsOf(canvas, node);
  const groups = socketsOf(canvas, id, node.type).groups;
  const wiredLabel = (
    <span className="text-muted-foreground text-sm">Wired</span>
  );
  const setOn = (property: string) => (value: unknown) =>
    canvas.edit(
      (graph) => setProperty(graph, id, property, value),
      `property:${id}:${property}`,
    );

  function propertyField(property: NodeProperty) {
    const value = node?.properties[property.id] ?? property.default;
    const choices =
      node?.type === "choice" && property.on_node
        ? wiredChoices(canvas, id)
        : undefined;
    if (choices && choices.options.length > 0) {
      return (
        <ChoiceField
          label={property.label}
          value={typeof value === "string" ? value : ""}
          options={choices.options}
          menu={choices.menu}
          className={FIELD}
          onChange={setOn(property.id)}
        />
      );
    }
    return (
      <PanelField
        label={property.label}
        type={property.type}
        value={value}
        menu={node && choiceMenuOf(node.type, property.id)}
        placeholder={
          node?.type === "text" &&
          property.id === "value" &&
          node.properties.subtype === "Link"
            ? "Link destination"
            : hints?.[property.id]
        }
        onChange={setOn(property.id)}
        multiline={
          node !== undefined &&
          isLongText(node.type, property.id, node.properties.subtype)
        }
      />
    );
  }

  function inputField(input: InputSocket) {
    if (input.wire_only) return null;
    return (
      <PanelField
        label={input.label}
        type={input.type}
        value={node?.values[input.id] ?? input.default}
        menu={node && choiceMenuOf(node.type, input.id)}
        placeholder={hints?.[input.id]}
        multiline={
          node !== undefined &&
          isLongText(node.type, input.id, node.properties.subtype)
        }
        onChange={(value) =>
          canvas.edit(
            (graph) => setValue(graph, id, input.id, value),
            `value:${id}:${input.id}`,
          )
        }
      />
    );
  }

  const fields = inPropertyOrder<PropertyRow>(
    [
      ...properties.map((property) => {
        const exposed = node.exposed.includes(property.id);
        const kind = exposed ? "exposed" : "property";
        return {
          id: property.id,
          label: property.label,
          menu: `${kind}:${property.id}`,
          exposed,
          field:
            exposed && wired.has(property.id)
              ? wiredLabel
              : propertyField(property),
        };
      }),
      ...defaults.map((input) => {
        const exposed = !node.unexposed?.includes(input.id);
        return {
          id: input.id,
          label: input.label,
          menu: `${exposed ? "input" : "hidden-input"}:${input.id}`,
          exposed,
          field:
            exposed && wired.has(input.id) ? wiredLabel : inputField(input),
        };
      }),
      ...groups.map((group): PropertyRow => {
        const propertyId = groupPropertyId(group.id);
        const exposed = !node.unexposed?.includes(propertyId);
        const editable = group.type.kind === "text";
        const items = (node.groups[group.id] ?? []).filter(
          (row) => editable || (exposed && accepted.has(`${group.id}/${row}`)),
        );
        const visible = new Set(items);
        const itemFields = items.map((row, index): PropertyRow => {
          const socket = `${group.id}/${row}`;
          const defaultLabel = groupItemLabel(group, index);
          const label = node.socketNames?.[socket] ?? defaultLabel;
          return {
            id: row,
            label,
            gripLabel: `${group.item_label ?? group.label} ${index + 1}`,
            ...(group.item_label
              ? { renameLabel: `${group.item_label} name` }
              : {}),
            field: editable
              ? exposed && wired.has(socket)
                ? wiredLabel
                : inputField({
                    id: socket,
                    label,
                    type: group.type,
                    default: "",
                  })
              : null,
            onRename: (name) =>
              canvas.edit((graph) =>
                renameSocket(
                  graph,
                  id,
                  group.id,
                  row,
                  name === defaultLabel ? "" : name,
                ),
              ),
          };
        });
        return {
          id: propertyId,
          before: group.before,
          label: group.label,
          menu: `${exposed ? "group" : "hidden-group"}:${group.id}`,
          exposed,
          count: itemFields.length,
          details: itemFields.length > 0 && (
            <PropertyList
              fields={itemFields}
              label={`${group.label} order`}
              className="py-1 pr-2 pl-5 [&>ol]:gap-0.5"
              onPlace={(row, before) =>
                canvas.edit((graph) =>
                  placeRow(graph, id, group.id, row, before, visible),
                )
              }
            />
          ),
        };
      }),
    ],
    node.propertyOrder,
  );

  function copy(value: unknown) {
    const text =
      typeof value === "string" ? value : JSON.stringify(value ?? "");
    void navigator.clipboard?.writeText(text);
    toast({ title: "Value copied" });
  }

  function menuItems(on: string) {
    // Like property:title: what the row is, and its id
    const at = on.indexOf(":");
    const kind = on.slice(0, at);
    const target = on.slice(at + 1);
    if (kind === "object-field") {
      return (
        <DropdownMenuItem
          className={MENU_ITEM}
          variant="destructive"
          onSelect={() =>
            canvas.edit((graph) =>
              removeObjectField(graph, variables?.id ?? id, target),
            )
          }
        >
          Delete
        </DropdownMenuItem>
      );
    }
    if (kind === "prop") {
      return (
        <>
          <DropdownMenuItem
            className={MENU_ITEM}
            onSelect={() =>
              canvas.edit((graph) => duplicateProp(graph, target))
            }
          >
            Duplicate
          </DropdownMenuItem>
          <DropdownMenuSeparator className={MENU_SEPARATOR} />
          <DropdownMenuItem
            variant="destructive"
            className={MENU_ITEM}
            onSelect={() => canvas.edit((graph) => removeProp(graph, target))}
          >
            Delete
          </DropdownMenuItem>
        </>
      );
    }

    const defaultInput = kind === "input" || kind === "hidden-input";
    const group = kind === "group" || kind === "hidden-group";
    const property = nodeType?.properties.find(
      (property) => property.id === target,
    );
    const origin = group ? "group" : defaultInput ? "input" : "property";
    const value = defaultInput
      ? (node?.values[target] ??
        defaults.find((input) => input.id === target)?.default)
      : (node?.properties[target] ?? property?.default);
    return (
      <>
        {kind === "property" ||
        kind === "hidden-input" ||
        kind === "hidden-group" ? (
          <DropdownMenuItem
            className={MENU_ITEM}
            onSelect={() =>
              canvas.edit((graph) => expose(graph, id, target, origin))
            }
          >
            Expose
          </DropdownMenuItem>
        ) : null}
        {kind === "exposed" || kind === "input" || kind === "group" ? (
          <DropdownMenuItem
            className={MENU_ITEM}
            onSelect={() =>
              canvas.edit((graph) => unexpose(graph, id, target, origin))
            }
          >
            Unexpose
          </DropdownMenuItem>
        ) : null}
        {group ? null : (
          <DropdownMenuItem className={MENU_ITEM} onSelect={() => copy(value)}>
            Copy value
          </DropdownMenuItem>
        )}
      </>
    );
  }

  return (
    <div ref={root} className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        {node.type === "component-input" ? (
          <section aria-label="Props" className="px-3.5 pt-3.5 pb-3">
            <Props open={open} onOpen={setOpen} menuOn={menu?.on} />
          </section>
        ) : null}
        {node.type === "object" && (
          <section aria-label="Object fields" className="px-3.5 pt-3.5 pb-3">
            <ObjectFields key={id} node={node} menuOn={menu?.on} />
          </section>
        )}
        {node.type === "match" &&
          socketsOf(canvas, id, node.type).inputs.find(
            (input) => input.id === "value",
          )?.type.kind !== "choice" && (
            <section aria-label="Match cases" className="px-3.5 pt-3.5 pb-3">
              <ObjectFields key={id} node={node} menuOn={menu?.on} />
              <button
                type="button"
                className={cn(
                  ROW_STYLE,
                  "mt-1 w-full gap-2 text-left text-muted-foreground text-sm hover:bg-highlight hover:text-foreground",
                )}
                onClick={() => canvas.edit((graph) => addMatchCase(graph, id))}
              >
                <Plus aria-hidden className="size-3.5 shrink-0" />
                Add case
              </button>
            </section>
          )}
        {node.type === "for-each" && <LoopSettings node={node} />}
        {variables && (
          <RepeatVariables
            key={variables.id}
            node={variables}
            menuOn={menu?.on}
          />
        )}
        {fields.length > 0 ? (
          <section aria-label="Properties" className="px-3.5 pt-2.5 pb-3">
            <PropertyList
              key={id}
              fields={fields}
              activeMenu={menu?.on}
              onPlace={(row, before) => {
                const saved = fields.map((field) => field.id);
                const order = reorderedRows(saved, row, before);
                if (order !== saved)
                  canvas.edit((graph) => setPropertyOrder(graph, id, order));
              }}
            />
          </section>
        ) : null}
      </div>
      {menu ? (
        <PointerMenu x={menu.x} y={menu.y} onClose={() => setMenu(undefined)}>
          {menuItems(menu.on)}
        </PointerMenu>
      ) : null}
    </div>
  );
}
