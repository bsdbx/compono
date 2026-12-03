import "@xyflow/react/dist/style.css";
import {
  applyNodeChanges,
  Background,
  BackgroundVariant,
  type Connection,
  type ConnectionLineComponentProps,
  ConnectionMode,
  type Edge,
  type EdgeChange,
  type FinalConnectionState,
  getBezierPath,
  type NodeChange,
  type OnConnectStartParams,
  Position,
  ReactFlow,
  ReactFlowProvider,
  SelectionMode,
  useConnection,
  useReactFlow,
  useStoreApi,
  ViewportPortal,
} from "@xyflow/react";
import {
  use,
  useCallback,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";
import type { NodeTypeInfo, Wire } from "@/api/types";
import {
  ComponentLibraryContext,
  componentNodeType,
  isComponentNode,
} from "@/components/editor/component-node";
import type { Content, Draft } from "@/components/editor/draft";
import type { PropertiesTab } from "@/components/editor/element-style";
import {
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
} from "@/components/ui/dropdown-menu";
import { socketColor } from "./accepts";
import { AddNodeMenu, type Choice } from "./add-node-menu";
import { useBoxSelection } from "./box-selection";
import {
  CanvasContext,
  type CanvasState,
  inputType,
  type Menu,
  outputType,
  type ResizePreview,
  useCanvas,
} from "./context";
import { useEvaluation, useNodeTypes } from "./data";
import { dissolveNodes } from "./dissolve";
import {
  addNode,
  connect,
  crossesRepeatZone,
  disconnect,
  disconnectNodes,
  duplicateNodes,
  type Graph,
  groupDrop,
  moveNodes,
  newNode,
  newRepeatZone,
  placeInZones,
  pruneDisconnectedRows,
  REPEAT_INPUT,
  REPEAT_OUTPUT,
  readGraph,
  removeNodes,
  repeatBounds,
  repeatZones,
  type SocketType,
  setNodeWidth,
  toggleCollapsed,
  type XY,
} from "./graph";
import { History } from "./history";
import { findNodes, renameMatches } from "./node-find";
import { NodeFindPanel } from "./node-find-panel";
import { NODE_DEFAULT_WIDTH } from "./node-size";
import { GRID_GAP, type SnapGuide, snapPositions } from "./node-snap";
import { type CanvasNode, NodeView } from "./node-view";
import { PropertiesPanel, PropertiesPlaceholder } from "./panel";
import { MENU_ITEM, MENU_SEPARATOR, PointerMenu } from "./pointer-menu";
import { useNodeSnapping } from "./use-node-snapping";
import {
  connectionEnds,
  flowHandle,
  graphHandle,
  groupDestination,
} from "./wiring";

const NODE_VIEWS = { graph: NodeView };
// A stable prop lets queued fit commands keep their own nodes and animation options.
const INITIAL_VIEW = { maxZoom: 1, padding: 0.3 };

/** Where the Add node menu opens, and the output a wire was dragged from, if it was. */
type Adding = {
  x: number;
  y: number;
  at: XY;
  from?: { node: string; socket: string; type: SocketType; start: XY };
  embedded?: boolean;
};

type Placement = {
  graph: Graph;
  nodes: ReadonlySet<string>;
  anchor: XY;
  position: XY;
  guides?: readonly SnapGuide[];
  centered?: string;
  before: ReadonlySet<string>;
  libraryComponent?: string;
};

/** The wire being dragged, in the color of the socket it comes from. */
function ConnectionLine({
  fromX,
  fromY,
  toX,
  toY,
  fromPosition,
  toPosition,
  fromHandle,
  toHandle,
  pointer,
}: ConnectionLineComponentProps<CanvasNode>) {
  const canvas = useCanvas();
  const flow = useReactFlow<CanvasNode>();
  // Insertion gaps cover the row's width; their center is only a drop target, not a socket.
  if (groupDrop(graphHandle(toHandle?.id)?.socket ?? "")?.before) {
    const { x, y, zoom } = flow.getViewport();
    toX = (pointer.x - x) / zoom;
    toY = (pointer.y - y) / zoom;
  }
  const decoded = graphHandle(fromHandle.id);
  const type = canvas.rewiring
    ? outputType(
        canvas.graph,
        canvas,
        canvas.rewiring.from.node,
        canvas.rewiring.from.socket,
      )
    : fromHandle.type === "source"
      ? outputType(
          canvas.graph,
          canvas,
          fromHandle.nodeId,
          decoded?.socket ?? "",
        )
      : inputType(
          canvas.graph,
          canvas,
          fromHandle.nodeId,
          decoded?.socket ?? "",
        );
  if (canvas.rewiring) {
    const wire = canvas.rewiring;
    const source = flow.getInternalNode(wire.from.node);
    const handle = source?.internals.handleBounds?.source?.find(
      (each) => each.id === flowHandle("source", wire.from.socket),
    );
    if (source && handle) {
      fromX = source.internals.positionAbsolute.x + handle.x + handle.width / 2;
      fromY =
        source.internals.positionAbsolute.y + handle.y + handle.height / 2;
      fromPosition = Position.Right;
      toPosition = Position.Left;
    }
  }
  const [path] = getBezierPath({
    sourceX: fromX,
    sourceY: fromY,
    sourcePosition: fromPosition,
    targetX: toX,
    targetY: toY,
    targetPosition: toPosition,
  });
  return (
    <path d={path} fill="none" stroke={socketColor(type)} strokeWidth={1.5} />
  );
}

function editing(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable ||
      ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) ||
      target.closest(
        '[role="combobox"], [role="menu"], [role="listbox"], [role="dialog"], [data-node-find]',
      ) !== null)
  );
}

function toFlow(
  node: Graph["nodes"][number],
  before?: CanvasNode,
  centered = false,
): CanvasNode {
  return {
    ...before,
    id: node.id,
    type: "graph",
    position: node.position,
    data: {},
    origin: centered ? [0.5, 0.5] : [0, 0],
  };
}

type NodeRequest = { node: string; at: number };

function Flow({
  draft,
  content,
  nodeTypes,
  panel,
  propertiesTab,
  show,
  hidden,
}: {
  draft: Draft;
  content: Content;
  nodeTypes: ReadonlyMap<string, NodeTypeInfo>;
  panel: HTMLElement | null;
  propertiesTab: PropertiesTab;
  show: NodeRequest | undefined;
  hidden: boolean;
}) {
  const flow = useReactFlow<CanvasNode>();
  const store = useStoreApi<CanvasNode>();
  const library = use(ComponentLibraryContext);
  const [rewiring, setRewiring] = useState<Wire>();
  const wireDrag = useRef<{ picked: Wire | undefined; cancelled: boolean }>({
    picked: undefined,
    cancelled: false,
  });
  const wrapper = useRef<HTMLDivElement>(null);
  const pointer = useRef<XY>(undefined);
  const [placement, setPlacement] = useState<Placement>();
  const [resizing, setResizing] = useState<ResizePreview & { node: string }>();
  const savedGraph = useMemo(() => readGraph(content.graph), [content.graph]);
  const graph = useMemo(
    () =>
      placement
        ? moveNodes(
            placement.graph,
            new Map(
              placement.graph.nodes
                .filter((node) => placement.nodes.has(node.id))
                .map((node) => [
                  node.id,
                  {
                    x:
                      node.position.x +
                      placement.position.x -
                      placement.anchor.x,
                    y:
                      node.position.y +
                      placement.position.y -
                      placement.anchor.y,
                  },
                ]),
            ),
          )
        : resizing
          ? setNodeWidth(
              savedGraph,
              resizing.node,
              resizing.width,
              resizing.position,
            )
          : savedGraph,
    [placement, savedGraph, resizing],
  );
  const evaluation = useEvaluation(
    placement?.libraryComponent ? savedGraph : graph,
  );
  const evaluated = useMemo(
    () => new Map(Object.entries(evaluation?.nodes ?? {})),
    [evaluation],
  );
  const [history] = useState(() => new History<Graph>());
  const [nodes, setNodes] = useState<CanvasNode[]>(() =>
    graph.nodes.map((node) => toFlow(node)),
  );
  const dragSnap = useNodeSnapping(flow, setNodes);
  const snapGuides = placement
    ? (placement.guides ?? [])
    : resizing
      ? (resizing.guides ?? [])
      : dragSnap.guides;
  const [selectedWires, setSelectedWires] = useState<ReadonlySet<string>>(
    new Set(),
  );
  const [menu, setMenu] = useState<Menu>();
  const [adding, setAdding] = useState<Adding>();
  const [renaming, setRenaming] = useState<string>();
  const [find, setFind] = useState({ open: false, query: "", index: 0 });
  const beforeFind = useRef<HTMLElement>(undefined);
  const matches = useMemo(
    () => (find.open ? findNodes(savedGraph.nodes, nodeTypes, find.query) : []),
    [savedGraph.nodes, nodeTypes, find.open, find.query],
  );
  const matchIndex = find.index % Math.max(1, matches.length);
  const activeMatch = matches[matchIndex];
  const foundNode = activeMatch?.node;
  const boxSelection = useBoxSelection(
    flow,
    wrapper,
    setNodes,
    setSelectedWires,
  );
  const ignorePlacementClick = useRef(false);

  // Nodes an edit adds, to select once they're on the canvas
  const selectNext = useRef<ReadonlySet<string>>(undefined);

  // React Flow's nodes follow the graph, keeping their selection and measured size
  useEffect(() => {
    const select = selectNext.current;
    selectNext.current = undefined;
    setNodes((current) => {
      const before = new Map(current.map((node) => [node.id, node]));
      return graph.nodes.map((node) => {
        const previous = before.get(node.id);
        const centered = node.id === placement?.centered;
        const origin = centered ? 0.5 : 0;
        const moved =
          previous === undefined ||
          previous.position.x !== node.position.x ||
          previous.position.y !== node.position.y ||
          previous.origin?.[0] !== origin ||
          previous.origin?.[1] !== origin;
        const next = moved ? toFlow(node, previous, centered) : previous;
        return select ? { ...next, selected: select.has(node.id) } : next;
      });
    });
  }, [graph.nodes, placement?.centered]);

  // The preview can request a node before its component has finished loading.
  const lastShown = useRef<NodeRequest>(undefined);
  useEffect(() => {
    if (
      show === undefined ||
      show === lastShown.current ||
      !graph.nodes.some((node) => node.id === show.node)
    ) {
      return;
    }
    lastShown.current = show;
    setNodes((current) =>
      current.map((node) => ({ ...node, selected: node.id === show.node })),
    );
    setSelectedWires(new Set());
    void flow.fitView({
      nodes: [{ id: show.node }],
      maxZoom: 1,
      padding: 0.5,
      duration: 200,
    });
  }, [show, flow, graph.nodes]);

  /** The graph as it is now, even before React has drawn the last change. */
  const latest = useCallback((): Graph => {
    const now = draft.getSnapshot().content;
    return now ? readGraph(now.graph) : graph;
  }, [draft, graph]);

  const save = useCallback(
    (next: Graph) =>
      draft.change({
        graph: next as unknown as Content["graph"],
        screen_sizes: content.screen_sizes,
      }),
    [draft, content.screen_sizes],
  );

  const edit = useCallback(
    (change: (graph: Graph) => Graph, key?: string) => {
      const current = latest();
      const next = pruneDisconnectedRows(current, change(current));
      if (next !== current) {
        history.record(current, key);
        save(next);
      }
    },
    [latest, history, save],
  );

  const closeFind = useCallback(() => {
    setFind((current) => ({ ...current, open: false }));
    if (beforeFind.current?.isConnected)
      beforeFind.current.focus({ preventScroll: true });
  }, []);

  const openFind = useCallback(() => {
    const field = wrapper.current?.querySelector<HTMLInputElement>(
      "[data-node-find] input",
    );
    if (field) field.focus({ preventScroll: true });
    else if (document.activeElement instanceof HTMLElement)
      beforeFind.current = document.activeElement;
    setMenu(undefined);
    setAdding(undefined);
    setFind((current) => ({ ...current, open: true }));
  }, []);

  useEffect(() => {
    function findKeys(event: KeyboardEvent) {
      if (hidden || placement || resizing || event.isComposing) return;
      if (
        (event.ctrlKey || event.metaKey) &&
        !event.altKey &&
        !event.shiftKey &&
        event.key.toLowerCase() === "f"
      ) {
        event.preventDefault();
        event.stopPropagation();
        if (event.repeat) return;
        if (find.open) closeFind();
        else openFind();
      } else if (
        find.open &&
        event.key === "Escape" &&
        event.target instanceof Element &&
        event.target.closest("[data-node-find]")
      ) {
        event.preventDefault();
        event.stopPropagation();
        closeFind();
      }
    }
    window.addEventListener("keydown", findKeys, true);
    return () => window.removeEventListener("keydown", findKeys, true);
  }, [closeFind, find.open, hidden, openFind, placement, resizing]);

  const focusFoundNode = useCallback(
    (id: string) => {
      setNodes((current) =>
        current.map((node) => {
          const selected = node.id === id;
          return Boolean(node.selected) === selected
            ? node
            : { ...node, selected };
        }),
      );
      setSelectedWires((current) => (current.size ? new Set() : current));
      void flow.fitView({
        nodes: [{ id }],
        maxZoom: 1,
        padding: 0.5,
        duration: 180,
      });
    },
    [flow],
  );

  useEffect(() => {
    if (find.query && foundNode && !hidden) focusFoundNode(foundNode);
  }, [find.query, focusFoundNode, foundNode, hidden]);

  function stepFind(direction: -1 | 1) {
    const count = matches.length;
    if (!count) return;
    const index = (matchIndex + direction + count) % count;
    const next = matches[index];
    if (next && next.node === foundNode) focusFoundNode(next.node);
    setFind((current) => ({ ...current, index }));
  }

  function renameFound(replacement: string, all: boolean) {
    if (!activeMatch) return;
    const next = renameMatches(
      latest(),
      nodeTypes,
      find.query,
      replacement,
      all ? undefined : activeMatch,
    );
    edit(() => next.graph);
    setFind((current) => ({ ...current, index: next.index }));
  }

  const undo = useCallback(() => {
    const previous = history.undo(latest());
    if (previous) {
      save(previous);
    }
  }, [history, latest, save]);

  const redo = useCallback(() => {
    const next = history.redo(latest());
    if (next) {
      save(next);
    }
  }, [history, latest, save]);

  const selectAll = useCallback(
    () =>
      setNodes((current) =>
        current.map((node) => ({ ...node, selected: true })),
      ),
    [],
  );

  const deselectAll = useCallback(() => {
    setNodes((current) =>
      current.map((node) => ({ ...node, selected: false })),
    );
    setSelectedWires(new Set());
  }, []);

  const startRename = useCallback(
    (id: string) => {
      const selection = nodes.filter((node) => node.selected);
      if (
        hidden ||
        placement ||
        selection.length !== 1 ||
        selection[0]?.id !== id
      )
        return;
      setMenu(undefined);
      setAdding(undefined);
      setRenaming(id);
    },
    [nodes, hidden, placement],
  );
  const finishRename = useCallback(() => setRenaming(undefined), []);
  const resizeNode = useCallback(
    (id: string, size: ResizePreview | undefined, commit = false) => {
      if (size && commit)
        edit((current) => setNodeWidth(current, id, size.width, size.position));
      setResizing(size && !commit ? { ...size, node: id } : undefined);
      if (size)
        setNodes((current) =>
          current.some((node) => node.id === id && node.selected)
            ? current
            : current.map((node) => ({ ...node, selected: node.id === id })),
        );
    },
    [edit],
  );

  useEffect(() => {
    if (resizing && !savedGraph.nodes.some((node) => node.id === resizing.node))
      setResizing(undefined);
  }, [resizing, savedGraph.nodes]);

  const duplicate = useCallback(
    (ids: string[], linked = false) => {
      const current = latest();
      const allowed = ids.filter((id) => {
        const node = current.nodes.find((node) => node.id === id);
        return node && !nodeTypes.get(node.type)?.single;
      });
      const done = duplicateNodes(current, allowed, { linked });
      if (done.copies.length === 0) return;
      const bounds = wrapper.current?.getBoundingClientRect();
      const anchor = flow.screenToFlowPosition(
        pointer.current ?? {
          x: (bounds?.left ?? 0) + (bounds?.width ?? 0) / 2,
          y: (bounds?.top ?? 0) + (bounds?.height ?? 0) / 2,
        },
      );
      const copies = new Set(done.copies);
      selectNext.current = copies;
      setSelectedWires(new Set());
      setPlacement({
        graph: done.graph,
        nodes: copies,
        anchor,
        position: anchor,
        before: new Set(
          nodes.filter((node) => node.selected).map((node) => node.id),
        ),
      });
      setMenu(undefined);
      setAdding(undefined);
    },
    [latest, nodeTypes, flow, nodes],
  );

  const removeSelection = useCallback(
    (ids: readonly string[], dissolve = false) => {
      const selected = new Set(ids);
      if (selected.size === 0 && selectedWires.size === 0) return;
      edit((current) => {
        // Box selection also selects incident wires; dissolve must keep the boundary wires it reconnects.
        const cut = new Set(
          [...selectedWires].filter(
            (id) =>
              !dissolve ||
              !current.wires.some(
                (wire) =>
                  wire.id === id &&
                  (selected.has(wire.from.node) || selected.has(wire.to.node)),
              ),
          ),
        );
        return disconnect(
          dissolve
            ? dissolveNodes(
                current,
                selected,
                { evaluated, nodeTypes },
                new Set(Object.keys(evaluation?.wires ?? {})),
              )
            : removeNodes(current, selected),
          cut,
        );
      });
      setSelectedWires(new Set());
    },
    [edit, selectedWires, evaluated, nodeTypes, evaluation?.wires],
  );

  const disconnectSelection = useCallback(
    (ids: readonly string[]) => {
      edit((current) => disconnectNodes(current, new Set(ids)));
      setSelectedWires(new Set());
    },
    [edit],
  );

  const fitToView = useCallback(() => {
    const all = flow.getNodes();
    const selected = all.filter((node) => node.selected);
    if (all.length === 0) {
      void flow.setCenter(0, 0, { zoom: 1, duration: 250 });
    } else {
      void flow.fitView({
        nodes: selected.length ? selected : all,
        maxZoom: 1,
        padding: 0.3,
        duration: 250,
      });
    }
  }, [flow]);

  const placementAt = useCallback(
    (pending: Placement, position: XY, snap: boolean) => {
      const positions = new Map<string, XY>();
      for (const node of pending.graph.nodes) {
        if (!pending.nodes.has(node.id)) continue;
        positions.set(node.id, {
          x: node.position.x + position.x - pending.anchor.x,
          y: node.position.y + position.y - pending.anchor.y,
        });
      }
      if (pending.centered) {
        const node = flow.getInternalNode(pending.centered);
        const element = wrapper.current?.querySelector<HTMLElement>(
          `.react-flow__node[data-id="${CSS.escape(pending.centered)}"]`,
        );
        positions.set(pending.centered, {
          x:
            position.x -
            (node?.measured.width ??
              element?.offsetWidth ??
              NODE_DEFAULT_WIDTH) /
              2,
          y:
            position.y -
            (node?.measured.height ?? element?.offsetHeight ?? 0) / 2,
        });
      }
      return snap
        ? snapPositions(flow, positions)
        : { positions, offset: { x: 0, y: 0 }, guides: [] };
    },
    [flow],
  );

  const movePlacement = useCallback(
    (pending: Placement, position: XY, snapping: boolean): Placement => {
      const snapped = snapping
        ? placementAt(pending, position, true)
        : undefined;
      return {
        ...pending,
        position: snapped
          ? {
              x: position.x + snapped.offset.x,
              y: position.y + snapped.offset.y,
            }
          : position,
        guides: snapped?.guides ?? [],
      };
    },
    [placementAt],
  );

  const cancelLibraryPlacement = useCallback(() => {
    if (!placement?.libraryComponent) return;
    selectNext.current = placement.before;
    setPlacement(undefined);
  }, [placement]);

  useEffect(() => {
    if (placement?.libraryComponent) return;
    function preview(point: XY, snapping: boolean) {
      if (!placement) return;
      const position = flow.screenToFlowPosition(point);
      setPlacement(
        (current) => current && movePlacement(current, position, snapping),
      );
    }

    const remember = (event: PointerEvent) => {
      pointer.current = { x: event.clientX, y: event.clientY };
      preview(pointer.current, event.ctrlKey);
    };
    const modifier = (event: KeyboardEvent) => {
      if (event.key === "Control" && pointer.current)
        preview(pointer.current, event.ctrlKey);
    };
    const blur = () => {
      if (pointer.current) preview(pointer.current, false);
    };
    const place = (event: PointerEvent) => {
      if (!placement) return;
      if (
        !(event.target instanceof Node) ||
        !wrapper.current?.contains(event.target)
      ) {
        selectNext.current = placement.before;
        setPlacement(undefined);
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      ignorePlacementClick.current = true;
      if (event.button === 0) {
        const position = flow.screenToFlowPosition({
          x: event.clientX,
          y: event.clientY,
        });
        const { positions } = placementAt(placement, position, event.ctrlKey);
        edit(() => placeInZones(placement.graph, positions));
        selectNext.current = placement.nodes;
      } else {
        selectNext.current = placement.before;
      }
      setPlacement(undefined);
    };
    document.addEventListener("pointermove", remember, true);
    document.addEventListener("pointerdown", place, true);
    window.addEventListener("keydown", modifier);
    window.addEventListener("keyup", modifier);
    window.addEventListener("blur", blur);
    return () => {
      document.removeEventListener("pointermove", remember, true);
      document.removeEventListener("pointerdown", place, true);
      window.removeEventListener("keydown", modifier);
      window.removeEventListener("keyup", modifier);
      window.removeEventListener("blur", blur);
    };
  }, [placement, flow, edit, movePlacement, placementAt]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (hidden || editing(event.target) || resizing) {
        return;
      }
      const key = event.key.toLowerCase();
      const command = event.metaKey || event.ctrlKey;
      if (key === "escape" && placement) {
        event.preventDefault();
        selectNext.current = placement.before;
        setPlacement(undefined);
      } else if (placement) {
        return;
      } else if (key === "f2" && !command && !event.shiftKey && !event.altKey) {
        event.preventDefault();
        const selection = nodes.filter((node) => node.selected);
        if (selection.length === 1 && selection[0])
          startRename(selection[0].id);
      } else if (key === "h" && !command && !event.shiftKey && !event.altKey) {
        event.preventDefault();
        if (event.repeat) return;
        edit((current) =>
          toggleCollapsed(
            current,
            new Set(
              nodes.filter((node) => node.selected).map((node) => node.id),
            ),
          ),
        );
      } else if (key === "d" && !command && (event.shiftKey || event.altKey)) {
        event.preventDefault();
        const ids = nodes
          .filter((node) => node.selected)
          .map((node) => node.id);
        if (event.shiftKey) duplicate(ids, event.altKey);
        else disconnectSelection(ids);
      } else if (
        (key === "delete" || key === "backspace" || (key === "x" && command)) &&
        !event.altKey &&
        !event.shiftKey &&
        (key === "x" || !command)
      ) {
        event.preventDefault();
        removeSelection(
          nodes.filter((node) => node.selected).map((node) => node.id),
          key !== "delete",
        );
      } else if (key === "a" && !command && !event.shiftKey) {
        event.preventDefault();
        if (event.altKey) deselectAll();
        else selectAll();
      } else if (event.altKey) {
        return;
      } else if (key === "a" && event.shiftKey && !command) {
        event.preventDefault();
        const bounds = wrapper.current?.getBoundingClientRect();
        if (!bounds) return;
        const point = pointer.current;
        const inside =
          point &&
          point.x >= bounds.left &&
          point.x <= bounds.right &&
          point.y >= bounds.top &&
          point.y <= bounds.bottom;
        const origin = inside
          ? point
          : {
              x: bounds.left + bounds.width / 2,
              y: bounds.top + bounds.height / 2,
            };
        setMenu(undefined);
        setAdding({
          x: origin.x - bounds.left,
          y: origin.y - bounds.top,
          at: flow.screenToFlowPosition(origin),
        });
      } else if (key === "f" && !command && !event.shiftKey && !placement) {
        event.preventDefault();
        fitToView();
      } else if (placement || !command) {
        return;
      } else if (key === "z" && !event.shiftKey) {
        event.preventDefault();
        undo();
      } else if ((key === "z" && event.shiftKey) || key === "y") {
        event.preventDefault();
        redo();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    undo,
    redo,
    selectAll,
    deselectAll,
    edit,
    duplicate,
    removeSelection,
    disconnectSelection,
    startRename,
    nodes,
    hidden,
    fitToView,
    placement,
    resizing,
    flow,
  ]);

  const refused = useMemo(
    () => new Set(Object.keys(evaluation?.wires ?? {})),
    [evaluation],
  );

  const canvas: CanvasState = useMemo(
    () => ({
      graph,
      nodeTypes,
      evaluated,
      refused,
      edit,
      openMenu: setMenu,
      renaming,
      startRename,
      finishRename,
      find: find.open ? { query: find.query, active: activeMatch } : undefined,
      resizeNode,
      rewiring,
    }),
    [
      graph,
      nodeTypes,
      evaluated,
      refused,
      edit,
      renaming,
      startRename,
      finishRename,
      find.open,
      find.query,
      activeMatch,
      resizeNode,
      rewiring,
    ],
  );

  // The input a wire is being dragged onto: a wire already in it is the one it replaces
  const replacing = useConnection<CanvasNode, string | undefined>(
    (connection) =>
      connection.inProgress && connection.toHandle?.type === "target"
        ? `${connection.toHandle.nodeId}\n${graphHandle(connection.toHandle.id)?.socket}`
        : undefined,
  );

  // Wires whose sockets are on the canvas
  const edges: Edge[] = graph.wires.flatMap((wire) => {
    if (wire.id === rewiring?.id) return [];
    const out = outputType(graph, canvas, wire.from.node, wire.from.socket);
    const into = inputType(graph, canvas, wire.to.node, wire.to.socket);
    if (out === undefined || into === undefined) {
      return [];
    }

    const red = refused.has(wire.id);
    const replaced =
      replacing === `${wire.to.node}\n${wire.to.socket}` &&
      !wire.to.socket.includes("/");
    const selected = selectedWires.has(wire.id);
    return [
      {
        id: wire.id,
        source: wire.from.node,
        sourceHandle: flowHandle("source", wire.from.socket),
        target: wire.to.node,
        targetHandle: flowHandle("target", wire.to.socket),
        selected,
        ...(red
          ? {
              ariaLabel: evaluation?.wires[wire.id] ?? "Refused",
              className: "refused",
            }
          : {}),
        style: {
          stroke: red ? "var(--error)" : socketColor(out),
          strokeWidth: selected ? 2.5 : 1.5,
          ...(replaced ? { strokeDasharray: "5 4", opacity: 0.6 } : {}),
        },
      },
    ];
  });

  function onNodesChange(changes: NodeChange<CanvasNode>[]) {
    setNodes((current) => applyNodeChanges(changes, current));
  }

  function onEdgesChange(changes: EdgeChange[]) {
    setSelectedWires((current) => {
      const next = new Set(current);
      for (const change of changes) {
        if (change.type === "select") {
          if (change.selected) {
            next.add(change.id);
          } else {
            next.delete(change.id);
          }
        } else if (change.type === "remove") {
          next.delete(change.id);
        }
      }
      return next;
    });
  }

  function onConnect(connection: Connection) {
    const drag = wireDrag.current;
    if (drag.cancelled || drag.picked) return;
    const ends = connectionEnds(connection);
    if (ends) {
      edit((current) => connectTo(current, ends.from, ends.to));
    }
  }

  function connectTo(
    current: Graph,
    from: Wire["from"],
    to: Wire["to"],
    id?: string,
  ) {
    return connect(
      current,
      from,
      groupDestination(current, to),
      id,
      outputType(current, canvas, from.node, from.socket),
    );
  }

  function onConnectStart(
    _: MouseEvent | TouchEvent,
    handle: OnConnectStartParams,
  ) {
    const socket = graphHandle(handle.handleId);
    const picked =
      socket?.type === "target"
        ? latest().wires.find(
            (wire) =>
              wire.to.node === handle.nodeId &&
              wire.to.socket === socket.socket,
          )
        : undefined;
    wireDrag.current = { picked, cancelled: false };
    setRewiring(picked);
    setAdding(undefined);
    setMenu(undefined);
  }

  useEffect(() => {
    function cancel(event: KeyboardEvent | Event) {
      if (event instanceof KeyboardEvent && event.key !== "Escape") return;
      if (!store.getState().connection.inProgress) return;
      wireDrag.current.cancelled = true;
      setRewiring(undefined);
      store.getState().cancelConnection();
      if (event instanceof KeyboardEvent) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }
    window.addEventListener("keydown", cancel, true);
    window.addEventListener("blur", cancel);
    return () => {
      window.removeEventListener("keydown", cancel, true);
      window.removeEventListener("blur", cancel);
    };
  }, [store]);

  function at(clientX: number, clientY: number) {
    const box = wrapper.current?.getBoundingClientRect();
    return {
      x: clientX - (box?.left ?? 0),
      y: clientY - (box?.top ?? 0),
      at: flow.screenToFlowPosition({ x: clientX, y: clientY }),
    };
  }

  function componentPlacement(id: string, position: XY): Placement | undefined {
    if (placement)
      return placement.libraryComponent === id ? placement : undefined;
    if (
      !library ||
      id === library.path.component_id ||
      !library.components?.some((component) => component.id === id)
    )
      return;
    const node = newNode(componentNodeType(id), position);
    return {
      graph: addNode(latest(), node),
      nodes: new Set([node.id]),
      anchor: position,
      position,
      centered: node.id,
      before: new Set(selected),
      libraryComponent: id,
    };
  }

  const placeLibraryComponent = useEffectEvent(
    (id: string, point: XY, snap: boolean, drop: boolean) => {
      if (
        !wrapper.current?.contains(document.elementFromPoint(point.x, point.y))
      ) {
        cancelLibraryPlacement();
        return;
      }
      const position = flow.screenToFlowPosition(point);
      const pending = componentPlacement(id, position);
      if (!pending) return;
      if (!placement || drop) selectNext.current = pending.nodes;
      if (drop) {
        setSelectedWires(new Set());
        const { positions } = placementAt(pending, position, snap);
        edit(() => placeInZones(pending.graph, positions));
        setPlacement(undefined);
        return;
      }
      if (!placement) {
        setMenu(undefined);
        setAdding(undefined);
      }
      setPlacement(movePlacement(pending, position, snap));
    },
  );
  const cancelComponentDrag = useEffectEvent(cancelLibraryPlacement);
  const dragging = library?.dragging;
  const setDragging = library?.setDragging;

  useEffect(() => {
    if (!dragging || !setDragging) return;
    if (hidden) {
      cancelComponentDrag();
      setDragging(undefined);
      return;
    }

    const { component, pointer, source, start, onDrag } = dragging;
    const root = document.documentElement;
    const controller = new AbortController();
    const options = { signal: controller.signal, capture: true };
    let active = false;
    let point = start;

    function cleanup() {
      controller.abort();
      if (active) delete root.dataset.componentDragging;
      if (source.hasPointerCapture(pointer))
        source.releasePointerCapture(pointer);
    }

    function cancel() {
      cleanup();
      cancelComponentDrag();
      setDragging?.(undefined);
    }

    function move(event: PointerEvent) {
      if (event.pointerId !== pointer) return;
      if (!(event.buttons & 1) || !source.isConnected) return cancel();
      point = { x: event.clientX, y: event.clientY };
      if (!active) {
        if (Math.hypot(point.x - start.x, point.y - start.y) < 4) return;
        active = true;
        onDrag();
        source.setPointerCapture(pointer);
        root.dataset.componentDragging = "";
      }
      event.preventDefault();
      placeLibraryComponent(component, point, event.ctrlKey, false);
    }

    function release(event: PointerEvent) {
      if (event.pointerId !== pointer || event.button !== 0) return;
      if (active) {
        placeLibraryComponent(
          component,
          { x: event.clientX, y: event.clientY },
          event.ctrlKey,
          true,
        );
      }
      cleanup();
      setDragging?.(undefined);
    }

    function losePointer(event: PointerEvent) {
      if (event.pointerId === pointer) cancel();
    }

    function key(event: KeyboardEvent) {
      if (event.key === "Escape" && active) {
        event.preventDefault();
        event.stopImmediatePropagation();
        cancel();
      } else if (event.key === "Control" && active) {
        placeLibraryComponent(component, point, event.ctrlKey, false);
      }
    }

    window.addEventListener("pointermove", move, options);
    window.addEventListener("pointerup", release, options);
    window.addEventListener("pointercancel", losePointer, options);
    source.addEventListener("lostpointercapture", losePointer, options);
    window.addEventListener("keydown", key, options);
    window.addEventListener("keyup", key, options);
    window.addEventListener("blur", cancel, options);
    return cleanup;
  }, [dragging, hidden, setDragging]);

  // A wire dropped on the canvas offers the nodes that take it
  function onConnectEnd(
    event: MouseEvent | TouchEvent,
    state: FinalConnectionState,
  ) {
    const { picked, cancelled } = wireDrag.current;
    wireDrag.current = { picked: undefined, cancelled: false };
    setRewiring(undefined);
    if (cancelled) return;
    if (picked) {
      const target = state.toHandle;
      const socket = graphHandle(target?.id);
      if (
        state.isValid &&
        target?.type === "target" &&
        socket?.type === "target"
      ) {
        const destination = { node: target.nodeId, socket: socket.socket };
        if (
          destination.node === picked.to.node &&
          destination.socket === picked.to.socket
        )
          return;
        edit((current) =>
          current.wires.some((wire) => wire.id === picked.id)
            ? connectTo(
                disconnect(current, new Set([picked.id])),
                picked.from,
                destination,
                picked.id,
              )
            : current,
        );
      } else if (
        !target &&
        event.target instanceof Node &&
        wrapper.current?.contains(event.target) &&
        !editing(event.target)
      ) {
        edit((current) => disconnect(current, new Set([picked.id])));
      }
      return;
    }
    const handle = state.fromHandle;
    const socket = graphHandle(handle?.id);
    if (
      state.from === null ||
      state.isValid ||
      state.toHandle ||
      handle?.type !== "source" ||
      !socket
    ) {
      return;
    }
    const type = outputType(graph, canvas, handle.nodeId, socket.socket);
    const point = "changedTouches" in event ? event.changedTouches[0] : event;
    if (type === undefined || point === undefined) {
      return;
    }
    setAdding({
      ...at(point.clientX, point.clientY),
      from: {
        node: handle.nodeId,
        socket: socket.socket,
        type,
        start: state.from,
      },
    });
  }

  function onChoose({ nodeType, input }: Choice) {
    if (adding === undefined) {
      return;
    }
    const position = pointer.current
      ? flow.screenToFlowPosition(pointer.current)
      : adding.at;
    const pair =
      nodeType.type === REPEAT_INPUT
        ? newRepeatZone({ x: position.x - 390, y: position.y - 40 })
        : undefined;
    const node = pair?.[0] ?? newNode(nodeType.type, position);
    const from = adding.from;
    const current = latest();
    const added = pair
      ? { ...current, nodes: [...current.nodes, ...pair] }
      : placeInZones(addNode(current, node), new Map([[node.id, position]]));
    const placing = new Set(pair?.map((node) => node.id) ?? [node.id]);
    const next =
      from && input
        ? connect(
            added,
            { node: from.node, socket: from.socket },
            { node: node.id, socket: input },
            undefined,
            from.type,
          )
        : added;
    setPlacement({
      graph: next,
      nodes: placing,
      anchor: position,
      position,
      ...(pair ? {} : { centered: node.id }),
      before: new Set(selected),
    });
    selectNext.current = placing;
    setAdding(undefined);
    setMenu(undefined);
  }

  // A graph has one of some nodes, like Component Input
  const unavailable = new Set(
    [...nodeTypes.values()]
      .filter(
        (nodeType) =>
          nodeType.single &&
          graph.nodes.some((node) => node.type === nodeType.type),
      )
      .map((nodeType) => nodeType.type),
  );
  const selected = nodes.filter((node) => node.selected).map((node) => node.id);
  const addableTypes = [...nodeTypes.values()].filter(
    (nodeType) =>
      !isComponentNode(nodeType.type) &&
      nodeType.type !== REPEAT_OUTPUT &&
      nodeType.type !== "for-each",
  );
  const positionsOnCanvas = new Map(
    nodes.map((node) => [node.id, node.position]),
  );
  const visibleZones = repeatZones(graph.nodes).map(({ entry, exit }) => ({
    id: entry.id,
    bounds: repeatBounds(
      { ...entry, position: positionsOnCanvas.get(entry.id) ?? entry.position },
      { ...exit, position: positionsOnCanvas.get(exit.id) ?? exit.position },
    ),
  }));

  function menuItems(open: Menu) {
    switch (open.kind) {
      case "canvas":
        return (
          <>
            <DropdownMenuSub
              open={adding?.embedded === true}
              onOpenChange={(isOpen) =>
                setAdding(
                  isOpen
                    ? { ...at(open.x, open.y), embedded: true }
                    : undefined,
                )
              }
            >
              <DropdownMenuSubTrigger
                className={MENU_ITEM}
                aria-keyshortcuts="Shift+A"
              >
                <span className="flex-1">Add node</span>
                <DropdownMenuShortcut keys={["Shift", "A"]} />
              </DropdownMenuSubTrigger>
              {/* Allow for the row's 4px inset and the parent's 1px outer ring before the 4px gap. */}
              <DropdownMenuSubContent
                sideOffset={9}
                alignOffset={-5}
                onFocusOutside={(event) => {
                  // Crossing the gap can briefly focus the parent menu before search receives focus.
                  if (
                    event.target instanceof HTMLElement &&
                    event.target.dataset.slot === "dropdown-menu-content"
                  ) {
                    event.preventDefault();
                  }
                }}
                className="w-auto overflow-visible bg-transparent p-0 shadow-none ring-0"
              >
                <AddNodeMenu
                  embedded
                  x={0}
                  y={0}
                  nodeTypes={addableTypes}
                  unavailable={unavailable}
                  onChoose={onChoose}
                  onClose={() => setAdding(undefined)}
                />
              </DropdownMenuSubContent>
            </DropdownMenuSub>
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={openFind}
              aria-keyshortcuts="Control+F Meta+F"
            >
              Find
              <DropdownMenuShortcut keys={["Ctrl", "F"]} />
            </DropdownMenuItem>
            <DropdownMenuSeparator className={MENU_SEPARATOR} />
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={selectAll}
              aria-keyshortcuts="A"
            >
              Select all
              <DropdownMenuShortcut keys={["A"]} />
            </DropdownMenuItem>
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={deselectAll}
              aria-keyshortcuts="Alt+A"
            >
              Deselect all
              <DropdownMenuShortcut keys={["Alt", "A"]} />
            </DropdownMenuItem>
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={fitToView}
              aria-keyshortcuts="F"
            >
              Fit to view
              <DropdownMenuShortcut keys={["F"]} />
            </DropdownMenuItem>
          </>
        );
      case "node": {
        // A right click on a selected node acts on the whole selection
        const ids = selected.includes(open.node) ? selected : [open.node];
        const canDuplicate = graph.nodes.some(
          (node) => ids.includes(node.id) && !nodeTypes.get(node.type)?.single,
        );
        return (
          <>
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={() => duplicate(ids)}
              disabled={!canDuplicate}
              aria-keyshortcuts="Shift+D"
            >
              Duplicate
              <DropdownMenuShortcut keys={["Shift", "D"]} />
            </DropdownMenuItem>
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={() => duplicate(ids, true)}
              disabled={!canDuplicate}
              aria-keyshortcuts="Shift+Alt+D"
            >
              Duplicate linked
              <DropdownMenuShortcut keys={["Shift", "Alt", "D"]} />
            </DropdownMenuItem>
            <DropdownMenuItem
              className={MENU_ITEM}
              disabled={ids.length !== 1}
              onSelect={() => startRename(open.node)}
              aria-keyshortcuts="F2"
            >
              Rename
              <DropdownMenuShortcut keys={["F2"]} />
            </DropdownMenuItem>
            <DropdownMenuItem
              className={MENU_ITEM}
              onSelect={() => disconnectSelection(ids)}
              aria-keyshortcuts="Alt+D"
            >
              Disconnect all
              <DropdownMenuShortcut keys={["Alt", "D"]} />
            </DropdownMenuItem>
            <DropdownMenuSeparator className={MENU_SEPARATOR} />
            <DropdownMenuItem
              variant="destructive"
              className={MENU_ITEM}
              onSelect={() => removeSelection(ids)}
              aria-keyshortcuts="Delete"
            >
              Delete
              <DropdownMenuShortcut keys={["Del"]} />
            </DropdownMenuItem>
            <DropdownMenuItem
              variant="destructive"
              className={MENU_ITEM}
              onSelect={() => removeSelection(ids, true)}
              aria-keyshortcuts="Control+X Meta+X Backspace"
            >
              Dissolve
              <DropdownMenuShortcut keys={["Ctrl", "X"]} />
            </DropdownMenuItem>
          </>
        );
      }
    }
  }

  return (
    <CanvasContext value={canvas}>
      {/* The properties panel is in the right column, beside the canvas */}
      {panel
        ? createPortal(
            <PropertiesPanel selected={selected} tab={propertiesTab} />,
            panel,
          )
        : null}
      <div
        ref={wrapper}
        className="relative h-full w-full"
        {...boxSelection.handlers}
        onPointerDownCapture={(event) => {
          ignorePlacementClick.current = false;
          boxSelection.handlers.onPointerDownCapture(event);
        }}
        onContextMenuCapture={(event) => {
          if (ignorePlacementClick.current) {
            event.preventDefault();
            event.stopPropagation();
            ignorePlacementClick.current = false;
          }
        }}
        onClickCapture={(event) => {
          if (ignorePlacementClick.current) {
            event.stopPropagation();
            ignorePlacementClick.current = false;
          } else boxSelection.handlers.onClickCapture(event);
        }}
      >
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 z-4"
          style={{
            background:
              "radial-gradient(ellipse at center, transparent 45%, rgb(0 0 0 / 0.16) 100%)",
          }}
        />
        <ReactFlow<CanvasNode>
          className={placement ? "[&_*]:cursor-grabbing!" : undefined}
          proOptions={{ hideAttribution: true }}
          nodes={nodes}
          edges={edges}
          nodeTypes={NODE_VIEWS}
          onNodesChange={onNodesChange}
          nodesDraggable={!placement}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          onConnectStart={onConnectStart}
          connectionMode={ConnectionMode.Loose}
          isValidConnection={(connection) => {
            const ends = connectionEnds(connection, wireDrag.current.picked);
            return (
              !wireDrag.current.cancelled &&
              Boolean(
                ends && !crossesRepeatZone(graph, ends.from.node, ends.to.node),
              )
            );
          }}
          onConnectEnd={onConnectEnd}
          connectionLineComponent={ConnectionLine}
          // A wire into a socket that just appeared draws once React Flow has measured the socket
          onError={(code, message) => {
            if (code !== "008") {
              console.warn(message);
            }
          }}
          // The Add node menu stays where it opened, so moving the canvas closes it
          onMoveStart={() => setAdding(undefined)}
          onNodeDragStart={dragSnap.start}
          onNodeDrag={dragSnap.move}
          onNodeDragStop={(event, _, moved) => {
            const positions = dragSnap.finish(event, moved);
            edit((current) => placeInZones(current, positions));
          }}
          onDelete={({ nodes: removed, edges: cut }) =>
            edit((current) =>
              disconnect(
                removeNodes(current, new Set(removed.map((node) => node.id))),
                new Set(cut.map((wire) => wire.id)),
              ),
            )
          }
          onPaneContextMenu={(event) => {
            event.preventDefault();
            setMenu({ kind: "canvas", x: event.clientX, y: event.clientY });
          }}
          onNodeContextMenu={(event, node) => {
            event.preventDefault();
            // A right click selects the node, unless it's already in the selection
            if (!node.selected) {
              setNodes((current) =>
                current.map((each) => ({
                  ...each,
                  selected: each.id === node.id,
                })),
              );
              setSelectedWires(new Set());
            }
            setMenu({
              kind: "node",
              x: event.clientX,
              y: event.clientY,
              node: node.id,
            });
          }}
          colorMode="dark"
          style={{ background: "transparent" }}
          fitView
          fitViewOptions={INITIAL_VIEW}
          minZoom={0.2}
          maxZoom={2}
          selectionOnDrag
          selectionKeyCode={null}
          selectionMode={SelectionMode.Partial}
          panOnDrag={[1]}
          panOnScroll
          multiSelectionKeyCode={["Shift", "Meta", "Control"]}
          // The canvas handles Delete and Backspace separately so Backspace can dissolve.
          deleteKeyCode={null}
        >
          {visibleZones.length > 0 && (
            <ViewportPortal>
              {visibleZones.map(({ id, bounds }) => (
                <div
                  key={id}
                  data-repeat-zone={id}
                  className="pointer-events-none absolute -z-10 rounded-xl border border-slate-500/40 bg-slate-500/10"
                  style={{
                    left: bounds.left,
                    top: bounds.top,
                    width: bounds.right - bounds.left,
                    height: bounds.bottom - bounds.top,
                  }}
                />
              ))}
            </ViewportPortal>
          )}
          <Background
            variant={BackgroundVariant.Dots}
            gap={GRID_GAP}
            size={1}
            color="var(--input)"
          />
          {snapGuides.length > 0 ? (
            <ViewportPortal>
              <svg
                aria-hidden
                width={1}
                height={1}
                className="pointer-events-none absolute inset-0 z-10 overflow-visible stroke-selection/65"
              >
                {snapGuides.map(({ axis, at, from, to }) => (
                  <line
                    key={`${axis}:${at}`}
                    data-snap-guide={axis}
                    x1={axis === "x" ? at : from}
                    x2={axis === "x" ? at : to}
                    y1={axis === "y" ? at : from}
                    y2={axis === "y" ? at : to}
                    strokeLinecap={from === to ? "round" : undefined}
                    strokeWidth={from === to ? 3 : undefined}
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
              </svg>
            </ViewportPortal>
          ) : null}
          {/* The wire dropped on the canvas waits for its node, dashed */}
          {adding?.from ? (
            <ViewportPortal>
              <svg
                aria-hidden
                width={1}
                height={1}
                className="pointer-events-none absolute top-0 left-0 overflow-visible"
              >
                <path
                  d={
                    getBezierPath({
                      sourceX: adding.from.start.x,
                      sourceY: adding.from.start.y,
                      sourcePosition: Position.Right,
                      targetX: adding.at.x,
                      targetY: adding.at.y,
                      targetPosition: Position.Left,
                    })[0]
                  }
                  fill="none"
                  stroke={socketColor(adding.from.type)}
                  strokeWidth={1.5}
                  strokeDasharray="5 4"
                />
              </svg>
            </ViewportPortal>
          ) : null}
        </ReactFlow>
        {boxSelection.box ? (
          <div
            aria-hidden
            className="react-flow absolute inset-0 z-5 pointer-events-none"
          >
            <div
              className="react-flow__selection absolute"
              style={{
                left: boxSelection.box.x,
                top: boxSelection.box.y,
                width: boxSelection.box.width,
                height: boxSelection.box.height,
              }}
            />
          </div>
        ) : null}
        {placement ? (
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 z-10 cursor-grabbing"
          />
        ) : null}
        {menu ? (
          <PointerMenu
            x={menu.x}
            y={menu.y}
            className={menu.kind === "node" ? "w-64" : ""}
            onCloseAutoFocus={(event) => {
              // Keep the field focused when the menu starts an edit or opens Find.
              if (
                wrapper.current?.querySelector(
                  'input[aria-label="Node name"], [data-node-find] input',
                )
              )
                event.preventDefault();
            }}
            onClose={() => {
              setMenu(undefined);
              setAdding((current) => (current?.embedded ? undefined : current));
            }}
          >
            {menuItems(menu)}
          </PointerMenu>
        ) : null}
        {adding && !adding.embedded ? (
          <AddNodeMenu
            x={adding.x}
            // A dropped wire meets the menu's edge just below its top
            y={adding.from ? adding.y - 11 : adding.y}
            nodeTypes={addableTypes}
            unavailable={unavailable}
            from={adding.from?.type}
            onChoose={onChoose}
            onClose={() => setAdding(undefined)}
          />
        ) : null}
        {find.open && !hidden ? (
          <NodeFindPanel
            query={find.query}
            index={matchIndex}
            count={matches.length}
            onQuery={(query) => setFind({ open: true, query, index: 0 })}
            onStep={stepFind}
            onRename={renameFound}
            onClose={closeFind}
          />
        ) : null}
      </div>
    </CanvasContext>
  );
}

/** The open component's graph: nodes to add, wire, select, move and delete, with undo and redo. */
export function Canvas({
  draft,
  panel = null,
  propertiesTab = "node",
  show,
  hidden = false,
}: {
  draft: Draft;
  /** Where the properties panel goes */
  panel?: HTMLElement | null;
  propertiesTab?: PropertiesTab;
  /** A node to select and bring into view */
  show?: NodeRequest | undefined;
  /** Out of sight while the code shows, keeping its history and selection */
  hidden?: boolean;
}) {
  const { content } = useSyncExternalStore(
    draft.subscribe,
    draft.getSnapshot,
    draft.getSnapshot,
  );
  const nodeTypes = useNodeTypes();
  if (content === undefined || nodeTypes === undefined) {
    return panel
      ? createPortal(<PropertiesPlaceholder tab={propertiesTab} />, panel)
      : null;
  }
  return (
    <ReactFlowProvider>
      <Flow
        draft={draft}
        content={content}
        nodeTypes={nodeTypes}
        panel={panel}
        propertiesTab={propertiesTab}
        show={show}
        hidden={hidden}
      />
    </ReactFlowProvider>
  );
}
