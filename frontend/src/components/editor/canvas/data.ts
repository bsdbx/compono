import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { use, useEffect, useMemo, useState } from "react";
import { evaluateGraph, generateCode, listNodeTypes } from "@/api/client";
import { listNodeTypesOptions } from "@/api/queries";
import type {
  Evaluated,
  GeneratedCode,
  NodeTypeInfo,
  StateValue,
} from "@/api/types";
import { ComponentLibraryContext, isComponentNode } from "../component-node";
import type { Graph } from "./graph";

function useLibrary() {
  const library = use(ComponentLibraryContext);
  const sources = library?.components?.filter(
    (component) => component.id !== library.path.component_id,
  );
  return {
    path: library?.path,
    revision: sources?.map(({ id, name, updated_at }) => [
      id,
      name,
      updated_at,
    ]),
  };
}

/** Built-in node types and the saved components available in this project. */
export function useNodeTypes(): ReadonlyMap<string, NodeTypeInfo> | undefined {
  const { path, revision } = useLibrary();
  const builtIn = useQuery({ ...listNodeTypesOptions(), staleTime: Infinity });
  const project = useQuery({
    queryKey: ["projectNodeTypes", path, revision],
    enabled: path !== undefined && Boolean(revision?.length),
    queryFn: async ({ signal }) =>
      (await listNodeTypes({ path, signal, throwOnError: true })).data,
    staleTime: Infinity,
  });
  const data = project.data ?? builtIn.data;
  return useMemo(
    () =>
      data === undefined
        ? undefined
        : new Map(data.map((nodeType) => [nodeType.type, nodeType])),
    [data],
  );
}

/** How long a graph has to stay the same before it's evaluated, so that typing asks once. */
export const EVALUATE_DELAY = 120;

/** Display labels and layout do not change the graph's evaluation or generated code. */
function meaning(graph: Graph) {
  return {
    ...graph,
    nodes: graph.nodes.map(
      ({
        position: _,
        name: _name,
        socketNames: _socketNames,
        width: _width,
        collapsed: _collapsed,
        unexposed: _unexposed,
        propertyOrder: _propertyOrder,
        ...node
      }) => node,
    ),
  };
}

function usesLibrary(graph: ReturnType<typeof meaning> | undefined) {
  return graph?.nodes.some(
    ({ type }) => isComponentNode(type) || type === "for-each",
  );
}

function useSettled<T>(value: T, delay: number): T {
  const key = JSON.stringify(value);
  const [settled, setSettled] = useState({ key, value });
  useEffect(() => {
    if (key === settled.key) {
      return;
    }
    const timer = setTimeout(() => setSettled({ key, value }), delay);
    return () => clearTimeout(timer);
  }, [key, value, delay, settled.key]);
  return settled.value;
}

/** The API's evaluation of the graph, again whenever what it depends on changes. Moving nodes doesn't. */
export function useEvaluation(
  graph: Graph | undefined,
  state?: Record<string, StateValue>,
): Evaluated | undefined {
  const settled = useSettled(graph && meaning(graph), EVALUATE_DELAY);
  const library = useLibrary();
  const path = usesLibrary(settled) ? library.path : undefined;
  const { data } = useQuery({
    queryKey: ["evaluate", settled, path, path && library.revision, state],
    queryFn: async ({ signal }) => {
      const { data } = await evaluateGraph({
        path,
        body: {
          ...(settled as unknown as Graph),
          ...(state ? { preview_state: state } : {}),
        },
        signal,
        throwOnError: true,
      });
      return data;
    },
    enabled: settled !== undefined,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    ...(state ? { gcTime: 0 } : {}),
  });
  return data;
}

/** The component as a JSX file, from the API, again whenever its name or what its graph means changes. */
export function useGeneratedCode(
  graph: Graph | undefined,
  name: string,
): GeneratedCode | undefined {
  const settled = useSettled(graph && meaning(graph), EVALUATE_DELAY);
  const library = useLibrary();
  const path = usesLibrary(settled) ? library.path : undefined;
  const { data } = useQuery({
    queryKey: ["code", name, settled, path, path && library.revision],
    queryFn: async () => {
      const { data } = await generateCode({
        path,
        body: { name, graph: settled as unknown as Graph },
        throwOnError: true,
      });
      return data;
    },
    enabled: settled !== undefined,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
  return data;
}
