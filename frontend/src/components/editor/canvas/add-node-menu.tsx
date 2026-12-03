import { ChevronRight, Search } from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { NodeTypeInfo } from "@/api/types";
import { cn } from "@/lib/utils";
import { isDefaultHiddenInput } from "../element-style";
import { accepts, socketColor } from "./accepts";
import { addRow, OBJECT_FIELD_SOCKET, type SocketType } from "./graph";

/** A node type to add, and the input a wire goes into, when it comes from a wire. */
export type Choice = { nodeType: NodeTypeInfo; input?: string };

type Option = Choice & { label?: string; socket?: SocketType };

/** The input of the node type that takes a wire of the type, if any: an input, or a group's Add row. */
function inputFor(
  nodeType: NodeTypeInfo,
  from: SocketType,
): Option | undefined {
  if (nodeType.type === "object") {
    return {
      nodeType,
      input: OBJECT_FIELD_SOCKET,
      label: "Field",
    };
  }
  const input = nodeType.sockets.inputs.find(
    (each) =>
      !isDefaultHiddenInput(nodeType.type, each.id) && accepts(each.type, from),
  );
  const group = nodeType.sockets.groups.find((each) =>
    accepts(each.type, from),
  );
  if (input && !group?.item_label) {
    return {
      nodeType,
      input: input.id,
      label: input.label,
      socket:
        input.type.kind === "list" && from.kind === "list" ? from : input.type,
    };
  }
  if (group) {
    return {
      nodeType,
      input: addRow(group.id),
      label: group.item_label ?? group.label,
      socket:
        group.type.kind === "list" && from.kind === "list" ? from : group.type,
    };
  }
  return undefined;
}

function Highlight({ text, query }: { text: string; query: string }) {
  const at = query === "" ? -1 : text.toLowerCase().indexOf(query);
  if (at === -1) {
    return text;
  }
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded-xs bg-primary/30 text-inherit">
        {text.slice(at, at + query.length)}
      </mark>
      {text.slice(at + query.length)}
    </>
  );
}

const ROW =
  "flex h-6.5 w-full items-center gap-2 rounded-md px-2 text-left text-sm outline-none";

function OptionRow({
  option,
  query,
  active,
  disabled,
  showCategory,
  onActive,
  onChoose,
}: {
  option: Option;
  query: string;
  active: boolean;
  disabled: boolean;
  showCategory: boolean;
  onActive: () => void;
  onChoose: (choice: Choice) => void;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      aria-disabled={disabled}
      // The graph has one already
      title={
        disabled ? `A component has one ${option.nodeType.name}` : undefined
      }
      onPointerEnter={onActive}
      onClick={() => {
        if (!disabled) {
          onChoose(option);
        }
      }}
      className={cn(
        ROW,
        active ? "bg-highlight" : "",
        disabled ? "cursor-default text-subtle-foreground" : "",
      )}
    >
      <span className="min-w-0 flex-1 truncate">
        <Highlight text={option.nodeType.name} query={query} />
      </span>
      {option.label ? (
        <span className="flex shrink-0 items-center gap-2 text-subtle-foreground">
          <span
            aria-hidden
            className={cn(
              "size-2",
              option.socket?.kind === "list" ? "rounded-[2px]" : "rounded-full",
            )}
            style={{ background: socketColor(option.socket) }}
          />
          {option.label}
        </span>
      ) : showCategory ? (
        <span className="shrink-0 text-subtle-foreground">
          {option.nodeType.category}
        </span>
      ) : null}
    </button>
  );
}

/**
 * Adds a node: by category, by searching, or, from a wire, only the nodes that take it.
 * Arrows move, Enter adds and Escape closes.
 */
export function AddNodeMenu({
  x,
  y,
  nodeTypes,
  unavailable,
  from,
  onChoose,
  onClose,
  embedded = false,
}: {
  x: number;
  y: number;
  nodeTypes: readonly NodeTypeInfo[];
  /** Node types the graph can't have another of, like Component Input */
  unavailable: ReadonlySet<string>;
  /** The type of the output a wire is dragged from */
  from?: SocketType | undefined;
  onChoose: (choice: Choice) => void;
  onClose: () => void;
  embedded?: boolean;
}) {
  const menu = useRef<HTMLDivElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const submenu = useRef<HTMLDivElement>(null);
  const categoryRows = useRef(new Map<string, HTMLButtonElement>());
  const [submenuTop, setSubmenuTop] = useState(0);
  const [search, setSearch] = useState("");
  const [active, setActive] = useState(0);
  const [category, setCategory] = useState<string>();
  const query = search.trim().toLowerCase();

  const alignSubmenu = useCallback(() => {
    const parent =
      category === undefined ? undefined : categoryRows.current.get(category);
    const first = submenu.current?.firstElementChild;
    if (!parent || !first) return;
    const offset =
      parent.getBoundingClientRect().top - first.getBoundingClientRect().top;
    if (Math.abs(offset) > 0.1) setSubmenuTop((top) => top + offset);
  }, [category]);

  useLayoutEffect(alignSubmenu, [alignSubmenu]);

  useEffect(() => {
    if (embedded) return;
    const close = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node)) {
        onClose();
      }
    };
    document.addEventListener("pointerdown", close, true);
    return () => document.removeEventListener("pointerdown", close, true);
  }, [onClose, embedded]);

  const offered: Option[] = (
    from
      ? nodeTypes
          .filter((nodeType) => !unavailable.has(nodeType.type))
          .flatMap((nodeType) => inputFor(nodeType, from) ?? [])
      : nodeTypes.map((nodeType) => ({ nodeType }))
  ).filter((option) => option.nodeType.name.toLowerCase().includes(query));
  const categories = [
    ...new Set(nodeTypes.map((nodeType) => nodeType.category)),
  ];
  // Without a search or a wire, the menu shows categories first
  const browsing = from === undefined && query === "";
  const inCategory = offered.filter(
    (option) => option.nodeType.category === category,
  );
  const list = browsing ? (category ? inCategory : []) : offered;

  function move(by: number) {
    const length = browsing && !category ? categories.length : list.length;
    if (length > 0) {
      setActive((current) => (current + by + length) % length);
    }
  }

  function onKeyDown(event: React.KeyboardEvent) {
    event.stopPropagation();
    if (event.key === "Escape") {
      event.preventDefault();
      if (browsing && category) {
        setActive(categories.indexOf(category));
        setCategory(undefined);
      } else {
        onClose();
      }
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      move(event.key === "ArrowDown" ? 1 : -1);
    } else if (event.key === "ArrowRight" && browsing && !category) {
      event.preventDefault();
      setCategory(categories[active]);
      setActive(0);
    } else if (event.key === "ArrowLeft" && browsing && category) {
      event.preventDefault();
      setActive(categories.indexOf(category));
      setCategory(undefined);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (browsing && !category) {
        setCategory(categories[active]);
        setActive(0);
      } else {
        const chosen = list[active];
        if (chosen && !unavailable.has(chosen.nodeType.type)) {
          onChoose(chosen);
        }
      }
    }
  }

  return (
    <div
      ref={menu}
      role="menu"
      aria-label="Add node"
      onPointerEnter={() => searchInput.current?.focus({ preventScroll: true })}
      onMouseDownCapture={(event) => {
        if (
          event.button === 0 &&
          event.target instanceof Element &&
          event.target.closest("button")
        ) {
          // Choosing with the pointer keeps subsequent typing in the search field.
          event.preventDefault();
          searchInput.current?.focus({ preventScroll: true });
        }
      }}
      style={embedded ? undefined : { left: x, top: y }}
      className={cn(
        "nopan nowheel z-50 flex items-start gap-1",
        embedded ? "relative" : "absolute",
      )}
    >
      {/* Categories are narrower than a list that names each node's category or input */}
      <div
        className={cn(
          "rounded-xl border border-foreground/10 bg-popover p-1 shadow-2xl",
          browsing ? "w-54" : "w-60",
        )}
      >
        <label className="mb-1 flex h-6.5 items-center gap-2 rounded-md px-2">
          <Search className="size-3.5 shrink-0 text-subtle-foreground" />
          <input
            ref={searchInput}
            // biome-ignore lint/a11y/noAutofocus: the menu opens to search right away
            autoFocus
            aria-label="Search nodes"
            placeholder="Search nodes"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setActive(0);
              setCategory(undefined);
            }}
            onKeyDown={onKeyDown}
            className="min-w-0 flex-1 bg-transparent text-sm outline-none"
          />
        </label>
        <div className="max-h-100 overflow-y-auto" onScroll={alignSubmenu}>
          {browsing ? (
            categories.map((name, index) => (
              <button
                key={name}
                ref={(element) => {
                  if (element) categoryRows.current.set(name, element);
                  else categoryRows.current.delete(name);
                }}
                type="button"
                role="menuitem"
                aria-haspopup="menu"
                aria-expanded={category === name}
                onPointerEnter={() => {
                  setCategory(name);
                  setActive(0);
                }}
                onClick={() => setCategory(name)}
                className={cn(
                  ROW,
                  category === name || (!category && index === active)
                    ? "bg-highlight"
                    : "",
                )}
              >
                <span className="flex-1">{name}</span>
                <span className="text-subtle-foreground">
                  {
                    offered.filter((each) => each.nodeType.category === name)
                      .length
                  }
                </span>
                <ChevronRight className="size-3.5 text-subtle-foreground" />
              </button>
            ))
          ) : list.length === 0 ? (
            <p className="px-2 py-3 text-center text-muted-foreground text-sm">
              {from ? "No node takes this wire" : "No nodes found"}
            </p>
          ) : from ? (
            categories.map((name) => {
              const here = list.filter(
                (each) => each.nodeType.category === name,
              );
              return here.length === 0 ? null : (
                <div key={name}>
                  <p className="px-2 pt-1.25 pb-0.5 text-subtle-foreground text-xs">
                    {name}
                  </p>
                  {here.map((option) => (
                    <OptionRow
                      key={option.nodeType.type}
                      option={option}
                      query={query}
                      active={list.indexOf(option) === active}
                      disabled={unavailable.has(option.nodeType.type)}
                      showCategory={!browsing}
                      onActive={() => setActive(list.indexOf(option))}
                      onChoose={onChoose}
                    />
                  ))}
                </div>
              );
            })
          ) : (
            list.map((option, index) => (
              <OptionRow
                key={option.nodeType.type}
                option={option}
                query={query}
                active={index === active}
                disabled={unavailable.has(option.nodeType.type)}
                showCategory={!browsing}
                onActive={() => setActive(index)}
                onChoose={onChoose}
              />
            ))
          )}
        </div>
      </div>
      {browsing && category ? (
        <div
          ref={submenu}
          role="menu"
          aria-label={category}
          style={{ marginTop: submenuTop }}
          className="w-54 rounded-xl border border-foreground/10 bg-popover p-1 shadow-2xl"
        >
          {inCategory.map((option, index) => (
            <OptionRow
              key={option.nodeType.type}
              option={option}
              query={query}
              active={index === active}
              disabled={unavailable.has(option.nodeType.type)}
              showCategory={!browsing}
              onActive={() => setActive(index)}
              onChoose={onChoose}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}
