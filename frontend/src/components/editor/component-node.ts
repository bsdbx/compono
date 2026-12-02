import { createContext } from "react";
import type { ListedComponent } from "@/api/types";
import type { ComponentPath } from "./draft";

const PREFIX = "component:";

export const componentNodeType = (id: string) => PREFIX + id;
export const isComponentNode = (type: string) => type.startsWith(PREFIX);

export type ComponentDrag = {
  component: string;
  pointer: number;
  start: { x: number; y: number };
  source: HTMLAnchorElement;
  onDrag: () => void;
};

export const ComponentLibraryContext = createContext<{
  path: ComponentPath;
  components: readonly ListedComponent[] | undefined;
  dragging: ComponentDrag | undefined;
  setDragging: (drag: ComponentDrag | undefined) => void;
} | null>(null);
