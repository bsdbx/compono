import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { StateValue } from "@/api/types";
import { type PreviewSource, readPreviewSource } from "./element-style";
import {
  isStateValue,
  PREVIEW_EVENTS,
  type PreviewEvent,
} from "./preview-runtime";
import {
  type Bounds,
  type Point,
  type PreviewZoom,
  previewScale,
  previewView,
  previewZoom,
} from "./preview-view";

export type { PreviewZoom } from "./preview-view";

const FRAME = `<!doctype html>
<html><head><meta charset="utf-8">
<script async src="https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.3"></script>
<style>
html, body { margin: 0; width: 100%; height: 100%; overflow: clip; color-scheme: dark; background: transparent; }
#preview-content { position: fixed; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; }
#preview-content > * { flex-shrink: 0; }
html[data-panning], html[data-panning] * { cursor: grabbing !important; user-select: none !important; }
html[data-inspecting]:not([data-panning]), html[data-inspecting]:not([data-panning]) * { cursor: crosshair !important; }
html[data-inspecting] [data-compono-source] { pointer-events: auto !important; }
[data-compono-inspect-hover] { outline: 2px solid #8a8ff0 !important; outline-offset: 2px !important; }
</style></head><body><div id="preview-content"></div>
<script>
const root = document.getElementById("preview-content");
let pan, revision = 0, shift = { x: 0, y: 0 }, scheduled = false, previous = "";
let inspecting = false, hovered = null, pressed = null, suppressPointerClick = false;
function send(action, data = {}) { parent.postMessage({ type: "compono:preview-" + action, ...data }, "*"); }
function inspectTarget(element) {
  const target = element instanceof Element ? element.closest("[data-compono-source]") : null;
  return target && root.contains(target) ? target : null;
}
function highlight(element) {
  if (hovered === element) return;
  hovered?.removeAttribute("data-compono-inspect-hover");
  hovered = element;
  hovered?.setAttribute("data-compono-inspect-hover", "");
}
function inspectMode(active) {
  inspecting = active;
  document.documentElement.toggleAttribute("data-inspecting", active);
  if (!active) { pressed = null; highlight(null); }
}
function pickElement(target) {
  const source = target?.getAttribute("data-compono-source");
  if (source) send("inspect", { revision, source });
}
function measure() {
  scheduled = false;
  const rects = [...root.querySelectorAll("*")].flatMap(element =>
    getComputedStyle(element).visibility === "hidden" ? [] : [...element.getClientRects()]);
  for (const node of root.childNodes) {
    if (node.nodeType === Node.TEXT_NODE && node.textContent.trim()) {
      const range = document.createRange(); range.selectNodeContents(node); rects.push(...range.getClientRects());
    }
  }
  const visible = rects.filter(rect => rect.width || rect.height);
  const x = visible.length ? Math.min(...visible.map(rect => rect.left)) - shift.x : innerWidth / 2;
  const y = visible.length ? Math.min(...visible.map(rect => rect.top)) - shift.y : innerHeight / 2;
  const width = visible.length ? Math.max(...visible.map(rect => rect.right)) - shift.x - x : 0;
  const height = visible.length ? Math.max(...visible.map(rect => rect.bottom)) - shift.y - y : 0;
  const bounds = Object.fromEntries(Object.entries({ x, y, width, height }).map(([key, value]) => [key, Math.round(value * 1000) / 1000]));
  const data = { revision, width: innerWidth, height: innerHeight, bounds };
  const key = JSON.stringify(data);
  if (key !== previous) { previous = key; send("bounds", data); }
}
function schedule() { if (!scheduled) { scheduled = true; requestAnimationFrame(measure); } }
const resize = new ResizeObserver(schedule);
function observe() { resize.disconnect(); resize.observe(root); for (const child of root.querySelectorAll("*")) resize.observe(child); }
new MutationObserver(records => {
  if (records.some(record => record.type === "childList")) observe();
  if (records.some(record => record.target !== root || record.type !== "attributes")) schedule();
}).observe(root, { childList: true, subtree: true, attributes: true });
new MutationObserver(schedule).observe(document.head, { childList: true, subtree: true, characterData: true });
function finishPan() {
  const current = pan; if (!current) return;
  pan = undefined;
  document.documentElement.removeAttribute("data-panning");
  if (document.documentElement.hasPointerCapture(current.pointer)) document.documentElement.releasePointerCapture(current.pointer);
  send("pan", { phase: "end" });
}
function replaceContent(html) {
  const active = document.activeElement;
  const id = active?.getAttribute("data-compono-interaction");
  const selection = active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement
    ? [active.selectionStart, active.selectionEnd, active.selectionDirection] : null;
  const selector = "[data-compono-interaction]:not([data-compono-controlled])";
  const local = new Map([...root.querySelectorAll(selector)].map(element => [element.dataset.componoInteraction, element]));
  root.innerHTML = html;
  for (const element of root.querySelectorAll(selector)) {
    const before = local.get(element.dataset.componoInteraction);
    if (element instanceof HTMLInputElement && before instanceof HTMLInputElement) {
      if (element.type === "checkbox" && before.type === "checkbox") {
        if (before.defaultChecked === element.defaultChecked) element.checked = before.checked;
      } else if (element.type !== "checkbox" && before.type !== "checkbox" && before.defaultValue === element.defaultValue) {
        element.value = before.value;
      }
    } else if (element instanceof HTMLTextAreaElement && before instanceof HTMLTextAreaElement && before.defaultValue === element.defaultValue) {
      element.value = before.value;
    } else if (element instanceof HTMLSelectElement && before instanceof HTMLSelectElement) {
      const defaults = select => [...select.options].map(option => [option.value, option.defaultSelected]);
      if (JSON.stringify(defaults(before)) === JSON.stringify(defaults(element))) element.value = before.value;
    } else if (element instanceof HTMLDetailsElement && before instanceof HTMLDetailsElement) {
      const defaultOpen = details => details.hasAttribute("data-compono-default-open");
      if (defaultOpen(before) === defaultOpen(element)) element.open = before.open;
    }
  }
  if (!id) return;
  const next = [...root.querySelectorAll("[data-compono-interaction]")].find(element => element.dataset.componoInteraction === id);
  next?.focus({ preventScroll: true });
  if (selection?.[0] != null && (next instanceof HTMLInputElement || next instanceof HTMLTextAreaElement) && next.selectionStart != null) {
    next.setSelectionRange(...selection);
  }
}
addEventListener("message", event => {
  if (event.source !== parent) return;
  const data = event.data;
  if (data?.type === "compono:preview-html" && typeof data.html === "string") {
    finishPan(); highlight(null); revision = data.revision; replaceContent(data.html); observe(); schedule();
  } else if (data?.type === "compono:preview-view" && Number.isFinite(data.x) && Number.isFinite(data.y)) {
    shift = { x: data.x, y: data.y };
    root.style.transform = "translate(" + shift.x + "px," + shift.y + "px)";
  } else if (data?.type === "compono:preview-inspect-mode") {
    inspectMode(data.active === true);
  }
});
addEventListener("pointerdown", event => {
  if (event.button === 0) {
    suppressPointerClick = inspecting;
    if (inspecting) {
      event.preventDefault();
      pressed = { pointer: event.pointerId, target: inspectTarget(event.target) };
      return;
    }
  }
  if (event.button !== 1) return;
  event.preventDefault(); pan = { pointer: event.pointerId, x: event.screenX, y: event.screenY };
  document.documentElement.setPointerCapture(event.pointerId);
  document.documentElement.setAttribute("data-panning", ""); send("pan", { phase: "start" });
});
addEventListener("pointermove", event => {
  if (inspecting && !pan) highlight(inspectTarget(event.target));
  if (!pan || event.pointerId !== pan.pointer) return;
  event.preventDefault();
  const x = event.screenX - pan.x, y = event.screenY - pan.y;
  pan.x = event.screenX; pan.y = event.screenY; send("pan", { phase: "move", x, y });
});
document.documentElement.addEventListener("pointerleave", () => highlight(null));
addEventListener("pointerup", event => {
  if (inspecting && pressed?.pointer === event.pointerId) {
    const target = inspectTarget(event.target);
    if (pressed.target === target) pickElement(target);
    pressed = null;
  }
  finishPan();
});
addEventListener("pointercancel", event => {
  if (pressed?.pointer === event.pointerId) pressed = null;
  finishPan();
});
addEventListener("lostpointercapture", finishPan);
addEventListener("blur", finishPan);
addEventListener("auxclick", event => { if (event.button === 1) event.preventDefault(); });
function action(element, event, value) {
  if (element?.dataset.componoActions?.split(" ").includes(event)) {
    send("action", { revision, id: element.dataset.componoInteraction, event, value });
  }
}
function submit(event, form, button) {
  if (!form?.matches("[data-compono-actions~='submit']")) return;
  event.preventDefault();
  // The frame's sandbox blocks native submissions before the submit event.
  if (form.noValidate || button?.formNoValidate || form.reportValidity()) action(form, "submit", null);
}
addEventListener("click", event => {
  if (!(event.target instanceof Element)) return;
  if (inspecting || (suppressPointerClick && event.detail > 0)) {
    event.preventDefault();
    // Native disabled controls can send pointer events without ever emitting click.
    // A keyboard click has no pointer event and can select directly.
    if (inspecting && event.detail === 0) pickElement(inspectTarget(event.target));
    return;
  }
  if (event.target.closest("a")) event.preventDefault();
  action(event.target.closest("[data-compono-actions~='click']"), "click", null);
  const button = event.target.closest("button,input");
  if ((button instanceof HTMLButtonElement || button instanceof HTMLInputElement) && button.type === "submit" && !button.disabled) {
    submit(event, button.form, button);
  }
}, true);
addEventListener("input", event => {
  const target = event.target;
  if (target instanceof HTMLTextAreaElement || (target instanceof HTMLInputElement && target.type !== "checkbox")) action(target, "change", target.value);
});
addEventListener("change", event => {
  const target = event.target;
  if (target instanceof HTMLSelectElement) action(target, "change", target.value);
  else if (target instanceof HTMLInputElement && target.type === "checkbox") action(target, "change", target.checked);
});
addEventListener("submit", event => {
  event.preventDefault();
  if (event.target instanceof HTMLFormElement) action(event.target, "submit", null);
});
addEventListener("wheel", event => {
  event.preventDefault();
  if (event.ctrlKey || event.metaKey) send("zoom", { delta: event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? innerHeight : 1) });
}, { passive: false });
addEventListener("keydown", event => {
  if (inspecting && event.key === "Escape") {
    event.preventDefault(); inspectMode(false); send("cancel-inspect"); return;
  }
  const target = event.target;
  if (!inspecting && event.key === "Enter" && !event.isComposing && target instanceof HTMLInputElement && target.type !== "checkbox" && target.form) {
    const button = [...target.form.elements].find(element => (element instanceof HTMLButtonElement || element instanceof HTMLInputElement) && element.type === "submit");
    if (!button?.disabled) submit(event, target.form, button);
  }
  if (event.key.toLowerCase() === "f" && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey &&
      !(target instanceof HTMLElement && (target.isContentEditable || target.closest('input,textarea,select,[role="textbox"],[role="combobox"]')))) {
    event.preventDefault(); event.stopPropagation(); send("center");
  }
});
addEventListener("resize", schedule);
document.fonts.ready.then(schedule);
document.fonts.addEventListener("loadingdone", schedule);
observe(); schedule(); send("ready");
</script></body></html>`;

/** A fixed document behind one bounded camera. Neither document nor panel scrolls. */
export function PreviewFrame({
  html,
  width,
  height = 720,
  zoom = 1,
  componentId,
  centerRequest = 0,
  onZoomChange,
  onScaleChange,
  onAction,
  inspecting = false,
  onInspect,
  onCancelInspect,
}: {
  html: string;
  width: number;
  height?: number;
  zoom?: PreviewZoom;
  componentId?: string | undefined;
  centerRequest?: number;
  onZoomChange?: (zoom: number) => void;
  onScaleChange?: (scale: number) => void;
  onAction?: (id: string, event: PreviewEvent, value: StateValue) => void;
  inspecting?: boolean;
  onInspect?: (source: PreviewSource) => void;
  onCancelInspect?: () => void;
}) {
  const box = useRef<HTMLElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const revision = useRef(0);
  const drag = useRef<{ pointer: number; x: number; y: number }>(undefined);
  const [boxSize, setBoxSize] = useState({ width: 0, height: 0 });
  const [measured, setMeasured] = useState<{ key: string; bounds: Bounds }>();
  const [position, setPosition] = useState<{ key: string; pan: Point }>();
  const [panning, setPanning] = useState(false);
  const sizeKey = `${componentId}:${width}:${height}`;
  const key = `${sizeKey}:${centerRequest}`;
  const content =
    measured?.key === sizeKey ? measured.bounds : { x: 0, y: 0, width, height };
  const scale = previewScale(zoom, boxSize, { width, height });
  const view = previewView(
    boxSize,
    { width, height },
    content,
    position?.key === key ? position.pan : { x: 0, y: 0 },
    scale,
  );
  const live = useRef({
    html,
    box: boxSize,
    size: { width, height },
    content,
    pan: view.pan,
    offset: view.content,
    scale,
    key,
    sizeKey,
    onZoomChange,
    onAction,
    inspecting,
    onInspect,
    onCancelInspect,
  });
  live.current = {
    html,
    box: boxSize,
    size: { width, height },
    content,
    pan: view.pan,
    offset: view.content,
    scale,
    key,
    sizeKey,
    onZoomChange,
    onAction,
    inspecting,
    onInspect,
    onCancelInspect,
  };

  const move = useCallback((x: number, y: number, relative = true) => {
    const now = live.current;
    const next = previewView(
      now.box,
      now.size,
      now.content,
      {
        x: x + (relative ? now.pan.x : 0),
        y: y + (relative ? now.pan.y : 0),
      },
      now.scale,
    ).pan;
    now.pan = next;
    setPosition({ key: now.key, pan: next });
  }, []);

  const sendHtml = useCallback((value: string) => {
    revision.current += 1;
    frame.current?.contentWindow?.postMessage(
      { type: "compono:preview-html", html: value, revision: revision.current },
      "*",
    );
  }, []);

  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => {
      const next = { width: element.clientWidth, height: element.clientHeight };
      setBoxSize((before) =>
        before.width === next.width && before.height === next.height
          ? before
          : next,
      );
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);

  useEffect(() => sendHtml(html), [html, sendHtml]);
  const sendInspectMode = useCallback((active: boolean) => {
    frame.current?.contentWindow?.postMessage(
      { type: "compono:preview-inspect-mode", active },
      "*",
    );
  }, []);
  const sendView = useCallback((offset: Point) => {
    frame.current?.contentWindow?.postMessage(
      { type: "compono:preview-view", ...offset },
      "*",
    );
  }, []);
  useEffect(() => sendInspectMode(inspecting), [inspecting, sendInspectMode]);
  useEffect(() => {
    onScaleChange?.(scale);
  }, [scale, onScaleChange]);
  const contentX = view.content.x;
  const contentY = view.content.y;
  useEffect(() => {
    sendView({ x: contentX, y: contentY });
  }, [contentX, contentY, sendView]);

  useLayoutEffect(() => {
    function receive(event: MessageEvent) {
      if (
        !frame.current?.contentWindow ||
        event.source !== frame.current.contentWindow
      )
        return;
      const data = event.data,
        now = live.current;
      if (data?.type === "compono:preview-ready") {
        sendHtml(now.html);
        sendInspectMode(now.inspecting);
        sendView(now.offset);
      } else if (
        data?.type === "compono:preview-bounds" &&
        data.revision === revision.current &&
        data.width === now.size.width &&
        data.height === now.size.height
      ) {
        const bounds = data.bounds;
        if (
          !bounds ||
          ![bounds.x, bounds.y, bounds.width, bounds.height].every(
            Number.isFinite,
          ) ||
          bounds.width < 0 ||
          bounds.height < 0
        )
          return;
        setMeasured((before) =>
          before?.key === now.sizeKey &&
          JSON.stringify(before.bounds) === JSON.stringify(bounds)
            ? before
            : { key: now.sizeKey, bounds },
        );
      } else if (
        data?.type === "compono:preview-action" &&
        data.revision === revision.current &&
        typeof data.id === "string" &&
        PREVIEW_EVENTS.includes(data.event) &&
        isStateValue(data.value)
      ) {
        now.onAction?.(data.id, data.event, data.value);
      } else if (
        now.inspecting &&
        data?.type === "compono:preview-inspect" &&
        data.revision === revision.current &&
        typeof data.source === "string"
      ) {
        try {
          const source = readPreviewSource(JSON.parse(data.source));
          if (source) now.onInspect?.(source);
        } catch {
          // Ignore malformed picker messages.
        }
      } else if (
        now.inspecting &&
        data?.type === "compono:preview-cancel-inspect"
      ) {
        now.onCancelInspect?.();
      } else if (data?.type === "compono:preview-pan") {
        if (data.phase === "start") setPanning(true);
        else if (data.phase === "end") setPanning(false);
        else if (
          data.phase === "move" &&
          Number.isFinite(data.x) &&
          Number.isFinite(data.y)
        )
          move(data.x, data.y);
      } else if (data?.type === "compono:preview-center") move(0, 0, false);
      else if (
        data?.type === "compono:preview-zoom" &&
        Number.isFinite(data.delta)
      )
        now.onZoomChange?.(previewZoom(now.scale, data.delta));
    }
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [move, sendHtml, sendInspectMode, sendView]);

  function finishPan() {
    const current = drag.current;
    drag.current = undefined;
    setPanning(false);
    if (current && box.current?.hasPointerCapture?.(current.pointer))
      box.current.releasePointerCapture(current.pointer);
  }

  return (
    <section
      ref={box}
      aria-label="Preview viewport"
      data-preview-viewport
      data-pan-x={view.pan.x}
      data-pan-y={view.pan.y}
      // biome-ignore lint/a11y/noNoninteractiveTabindex: F recenters the preview when it has keyboard focus.
      tabIndex={0}
      className={`absolute inset-0 overflow-clip outline-none ${panning ? "cursor-grabbing select-none" : ""}`}
      onPointerDown={(event) => {
        if (event.button !== 1) return;
        event.preventDefault();
        drag.current = {
          pointer: event.pointerId,
          x: event.clientX,
          y: event.clientY,
        };
        event.currentTarget.setPointerCapture(event.pointerId);
        setPanning(true);
      }}
      onPointerMove={(event) => {
        const current = drag.current;
        if (!current || current.pointer !== event.pointerId) return;
        event.preventDefault();
        move(event.clientX - current.x, event.clientY - current.y);
        current.x = event.clientX;
        current.y = event.clientY;
      }}
      onPointerUp={finishPan}
      onPointerCancel={finishPan}
      onLostPointerCapture={finishPan}
    >
      <div
        className="absolute origin-top-left"
        style={{
          left: view.frame.x,
          top: view.frame.y,
          width,
          height,
          transform: `scale(${scale})`,
        }}
      >
        <iframe
          ref={frame}
          title="Preview"
          sandbox="allow-scripts"
          srcDoc={FRAME}
          className="absolute inset-0 border-0"
          style={{ width, height }}
        />
      </div>
      <div
        aria-hidden
        data-preview-bounds
        className="pointer-events-none absolute border border-foreground/20 border-dashed"
        style={{
          left: view.frame.x,
          top: view.frame.y,
          width: width * scale,
          height: height * scale,
        }}
      />
    </section>
  );
}
