import { ChevronDown } from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import type { StateValue } from "@/api/types";
import { useEvaluation } from "@/components/editor/canvas/data";
import { readGraph } from "@/components/editor/canvas/graph";
import type { Draft } from "@/components/editor/draft";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  type PreviewSource,
  previewStyle,
  readPreviewSource,
} from "./element-style";
import { PreviewFrame, type PreviewZoom } from "./preview-frame";
import {
  applyPreviewAction,
  PREVIEW_EVENTS,
  type PreviewAction,
  type PreviewEvent,
  type PreviewState,
} from "./preview-runtime";
import { screenHeight } from "./preview-size";
import { SizePicker } from "./preview-sizes";
import { previewZoom } from "./preview-view";
import { usePreviewZoom } from "./use-preview-zoom";

const VOID = new Set([
  "area",
  "base",
  "br",
  "col",
  "embed",
  "hr",
  "img",
  "input",
  "link",
  "meta",
  "source",
  "track",
  "wbr",
]);

const escapeHtml = (text: string) =>
  text.replace(
    /[&<>"']/g,
    (character) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        character
      ] ?? character,
  );

/** A rendered value as HTML: an element and its children, with every text and attribute escaped. */
type Bindings = Map<string, Partial<Record<PreviewEvent, PreviewAction>>>;

export function toHtml(value: unknown, bindings?: Bindings): string {
  if (typeof value === "string") {
    return escapeHtml(value);
  }

  if (typeof value === "number") {
    return escapeHtml(String(value));
  }

  if (Array.isArray(value)) {
    return value.map((item) => toHtml(item, bindings)).join("");
  }

  if (typeof value !== "object" || value === null || !("tag" in value)) {
    return "";
  }

  const element = value as {
    tag: unknown;
    className?: unknown;
    attributes?: Record<string, unknown>;
    style?: unknown;
    source?: unknown;
    children?: unknown[];
    interaction?: unknown;
    controlled?: boolean;
    actions?: Partial<Record<PreviewEvent, PreviewAction>>;
  };
  const inner = (element.children ?? [])
    .map((child) => toHtml(child, bindings))
    .join("");
  const tag = String(element.tag);
  // A fragment is only its children
  if (!/^[a-z][a-z0-9-]*$/.test(tag)) {
    return inner;
  }

  const className =
    typeof element.className === "string" && element.className !== ""
      ? ` class="${escapeHtml(element.className)}"`
      : "";
  const attributes = Object.entries(element.attributes ?? {})
    .filter(
      ([name, attribute]) =>
        /^[a-z][a-z0-9-]*$/i.test(name) &&
        !/^on/i.test(name) &&
        name.toLowerCase() !== "style" &&
        !name.toLowerCase().startsWith("data-compono-") &&
        attribute !== false &&
        attribute !== null &&
        attribute !== undefined,
    )
    .map(([name, attribute]) =>
      attribute === true
        ? ` ${name}`
        : ` ${name}="${escapeHtml(String(attribute))}"`,
    )
    .join("");
  const css = previewStyle(element.style);
  const style = css ? ` style="${escapeHtml(css)}"` : "";
  const source = bindings ? readPreviewSource(element.source) : undefined;
  const owner = source
    ? ` data-compono-source="${escapeHtml(JSON.stringify(source))}"`
    : "";
  let interactive = "";
  if (typeof element.interaction === "string" && bindings) {
    interactive = ` data-compono-interaction="${escapeHtml(element.interaction)}"`;
    if (element.controlled) interactive += " data-compono-controlled";
    if (tag === "details" && element.attributes?.open === true) {
      interactive += " data-compono-default-open";
    }
    if (element.actions) {
      const events = PREVIEW_EVENTS.filter((event) => element.actions?.[event]);
      if (events.length) {
        bindings.set(element.interaction, element.actions);
        interactive += ` data-compono-actions="${events.join(" ")}"`;
      }
    }
  }
  // The HTML parser consumes the first newline in these elements.
  const content =
    (tag === "textarea" || tag === "pre") && /^[\r\n]/.test(inner)
      ? `\n${inner}`
      : inner;
  const opening = `<${tag}${className}${attributes}${style}${owner}${interactive}>`;
  return VOID.has(tag) ? opening : `${opening}${content}</${tag}>`;
}

function Box({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative mt-0.5 flex min-h-0 flex-1 flex-col items-center justify-center gap-1 overflow-clip rounded-lg border border-border bg-card px-4 text-center">
      {children}
    </div>
  );
}

function ZoomPicker({
  zoom,
  onChange,
}: {
  zoom: PreviewZoom;
  onChange: (zoom: PreviewZoom) => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={`Preview zoom: ${zoom === "fit" ? "Fit" : `${Math.round(zoom * 100)}%`}`}
          title="Ctrl+wheel to zoom · Middle-drag to pan · F to center"
          className="flex h-7.5 min-w-16 shrink-0 items-center justify-between gap-1 rounded-md border border-border px-1.5 text-sm"
        >
          <span>{zoom === "fit" ? "Fit" : `${Math.round(zoom * 100)}%`}</span>
          <ChevronDown className="size-3 shrink-0 text-muted-foreground" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="min-w-0"
        data-preview-controls
      >
        <DropdownMenuItem
          className={zoom === "fit" ? "bg-accent text-sm" : "text-sm"}
          aria-current={zoom === "fit" ? "true" : undefined}
          onSelect={() => onChange("fit")}
        >
          Fit
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        {[0.25, 0.5, 1, 1.5, 2, 4].map((scale) => (
          <DropdownMenuItem
            key={scale}
            className={zoom === scale ? "bg-accent text-sm" : "text-sm"}
            aria-current={zoom === scale ? "true" : undefined}
            onSelect={() => onChange(scale)}
          >
            {scale * 100}%
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** The Preview before a component is open. */
export function PreviewPlaceholder() {
  return (
    <section
      aria-label="Preview"
      className="flex h-full min-h-0 flex-col px-3 pb-3"
    >
      <h2 className="flex h-10 shrink-0 items-center px-0.5 font-semibold text-sm">
        Preview
      </h2>
      <Box>
        <p className="font-medium text-base">Nothing to render yet</p>
      </Box>
    </section>
  );
}

/** The open component as it renders at a screen size, or the nodes that keep it from rendering. */
export function Preview({
  draft,
  onShowNode,
  onInspectNode,
  onCancelInspect,
  onInspectReady,
  inspecting = false,
  componentId,
}: {
  draft: Draft;
  onShowNode: (node: string) => void;
  onInspectNode?: (source: PreviewSource) => void;
  onCancelInspect?: () => void;
  onInspectReady?: (ready: boolean) => void;
  inspecting?: boolean;
  componentId?: string | undefined;
}) {
  const { content } = useSyncExternalStore(
    draft.subscribe,
    draft.getSnapshot,
    draft.getSnapshot,
  );
  const graph = useMemo(
    () => (content ? readGraph(content.graph) : undefined),
    [content],
  );
  const [session, setSession] = useState<{
    component: string | undefined;
    values?: PreviewState;
  }>({ component: componentId });
  if (session.component !== componentId) setSession({ component: componentId });
  const evaluated = useEvaluation(
    graph,
    session.component === componentId ? session.values : undefined,
  );
  const [zoom, setZoom] = usePreviewZoom(componentId);
  const region = useRef<HTMLElement>(null);
  const actualScale = useRef(1);
  const [centerRequest, setCenterRequest] = useState(0);
  const reportScale = useCallback((scale: number) => {
    actualScale.current = scale;
  }, []);

  useEffect(() => {
    function wheel(event: WheelEvent) {
      const target = event.target;
      if (!(target instanceof Element)) return;
      const controls = target.closest(
        "[data-preview-controls], .preview-size-actions",
      );
      if (!region.current?.contains(target) && !controls) return;
      if (event.ctrlKey || event.metaKey) {
        event.preventDefault();
        event.stopImmediatePropagation();
        const delta =
          event.deltaY *
          (event.deltaMode === 1
            ? 16
            : event.deltaMode === 2
              ? (region.current?.clientHeight ?? 200)
              : 1);
        setZoom((current) =>
          previewZoom(current === "fit" ? actualScale.current : current, delta),
        );
      } else if (!controls) event.preventDefault();
    }
    function key(event: KeyboardEvent) {
      if (event.key === "Escape" && inspecting) {
        event.preventDefault();
        event.stopImmediatePropagation();
        onCancelInspect?.();
        return;
      }
      if (
        event.defaultPrevented ||
        event.key.toLowerCase() !== "f" ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey
      )
        return;
      const target = event.target;
      if (
        target instanceof HTMLElement &&
        (target.isContentEditable ||
          target.closest(
            'input,textarea,select,[role="combobox"],[role="menu"],[role="dialog"]',
          ))
      )
        return;
      if (
        !region.current ||
        !(
          region.current.matches(":hover") ||
          (target instanceof Node && region.current.contains(target))
        )
      )
        return;
      event.preventDefault();
      event.stopImmediatePropagation();
      setCenterRequest((value) => value + 1);
    }
    window.addEventListener("wheel", wheel, { capture: true, passive: false });
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("wheel", wheel, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [inspecting, onCancelInspect, setZoom]);
  const remembered = useMemo(() => {
    try {
      return componentId
        ? (localStorage.getItem(`compono:preview:${componentId}`) ?? undefined)
        : undefined;
    } catch {
      return undefined;
    }
  }, [componentId]);
  const [picked, setPicked] = useState<{
    component: string | undefined;
    name: string;
  }>();
  const pickedName =
    picked?.component === componentId
      ? (picked?.name ?? remembered)
      : remembered;
  function pick(name: string) {
    setPicked({ component: componentId, name });
    try {
      if (componentId)
        localStorage.setItem(`compono:preview:${componentId}`, name);
    } catch {
      /* The selection still works when browser storage is unavailable. */
    }
  }

  const sizes = content?.screen_sizes ?? [];
  const current =
    sizes.find((size) => size.name === pickedName) ?? sizes[0] ?? undefined;
  const wireId = evaluated?.render_error_wire;
  const hasWireError = wireId != null;
  const { html, bindings } = useMemo(() => {
    const bindings: Bindings = new Map();
    return {
      html: hasWireError ? "" : toHtml(evaluated?.rendered, bindings),
      bindings,
    };
  }, [evaluated, hasWireError]);
  const inspectReady =
    current !== undefined && html.includes(' data-compono-source="');
  useEffect(
    () => onInspectReady?.(inspectReady),
    [inspectReady, onInspectReady],
  );
  function handleAction(id: string, event: PreviewEvent, value: StateValue) {
    const action = bindings.get(id)?.[event];
    if (!action) return;
    setSession((previous) => {
      if (previous.component !== componentId) return previous;
      const current = previous.values ?? {};
      const values = applyPreviewAction(current, action, value);
      if (current === values) return previous;
      return Object.keys(values).length
        ? { component: componentId, values }
        : { component: componentId };
    });
  }
  const wire = hasWireError
    ? graph?.wires.find((each) => each.id === wireId)
    : undefined;
  const errorNode = hasWireError
    ? (graph?.nodes.find((node) => node.id === wire?.to.node)?.id ??
      graph?.nodes.find((node) => node.id === wire?.from.node)?.id)
    : Object.entries(evaluated?.nodes ?? {}).find(
        ([, node]) => node.error !== null,
      )?.[0];

  return (
    <section
      ref={region}
      aria-label="Preview"
      className="flex h-full min-h-0 flex-col px-3 pb-3"
    >
      <div className="flex h-10 shrink-0 items-center justify-between gap-1 px-0.5">
        <h2 className="shrink-0 font-semibold text-sm">Preview</h2>
        {current ? (
          <div className="flex min-w-0 items-center gap-1">
            <SizePicker
              key={componentId}
              sizes={sizes}
              current={current}
              onPick={(size) => pick(size.name)}
              onChange={(screen_sizes) => {
                const now = draft.getSnapshot().content;
                if (now) {
                  draft.change({ graph: now.graph, screen_sizes });
                }
              }}
            />
            <ZoomPicker zoom={zoom} onChange={setZoom} />
          </div>
        ) : null}
      </div>
      <Box>
        {evaluated === undefined ? null : html !== "" && current ? (
          <PreviewFrame
            html={html}
            width={current.width}
            height={screenHeight(current)}
            zoom={zoom}
            componentId={componentId}
            centerRequest={centerRequest}
            onZoomChange={setZoom}
            onScaleChange={reportScale}
            onAction={handleAction}
            inspecting={inspecting}
            {...(onInspectNode && { onInspect: onInspectNode })}
            {...(onCancelInspect && { onCancelInspect })}
          />
        ) : hasWireError || errorNode !== undefined ? (
          <>
            <p className="font-medium text-error text-xs">Can’t render</p>
            {errorNode !== undefined && (
              <Button
                size="sm"
                variant="secondary"
                className="mt-1.5"
                onClick={() => onShowNode(errorNode)}
              >
                Show node
              </Button>
            )}
          </>
        ) : (
          <p className="font-medium text-base">Nothing to render yet</p>
        )}
      </Box>
    </section>
  );
}
