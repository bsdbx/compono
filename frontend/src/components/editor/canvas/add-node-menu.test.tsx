import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { NodeTypeInfo } from "@/api/types";
import { AddNodeMenu } from "./add-node-menu";

const text: NodeTypeInfo = {
  type: "text",
  name: "Text",
  category: "Values",
  single: false,
  properties: [],
  sockets: { inputs: [], groups: [], outputs: [] },
};

function showMenu() {
  const choose = vi.fn();
  render(
    <>
      <button type="button">Parent menu</button>
      <AddNodeMenu
        embedded
        x={0}
        y={0}
        nodeTypes={[text]}
        unavailable={new Set()}
        onChoose={choose}
        onClose={() => {}}
      />
    </>,
  );
  return choose;
}

test("entering an open Add Node menu restores focus to its search field", () => {
  showMenu();
  const parent = screen.getByRole("button", { name: "Parent menu" });
  parent.focus();
  fireEvent.pointerOver(screen.getByRole("menu", { name: "Add node" }));
  expect(screen.getByRole("textbox", { name: "Search nodes" })).toHaveFocus();
});

test("mouse category navigation keeps search focused and node choices still click", () => {
  const choose = showMenu();
  const input = screen.getByRole("textbox", { name: "Search nodes" });
  const category = screen.getByRole("menuitem", { name: /Values/ });
  // Browsers focus buttons on mousedown unless the menu cancels that default.
  if (fireEvent.mouseDown(category, { button: 0 })) category.focus();
  fireEvent.click(category);
  expect(input).toHaveFocus();
  fireEvent.change(input, { target: { value: "Tex" } });
  fireEvent.click(screen.getByRole("menuitem", { name: /^Text/ }));
  expect(choose).toHaveBeenCalledWith({ nodeType: text });
});

test("adding Join from a text wire connects it as an item", () => {
  const choose = vi.fn();
  const socket = { kind: "text" } as const;
  const join: NodeTypeInfo = {
    ...text,
    type: "join",
    name: "Join",
    category: "Text",
    sockets: {
      inputs: [
        { id: "separator", label: "Separator", type: socket, default: "" },
      ],
      groups: [
        {
          id: "items",
          label: "Items",
          item_label: "Item",
          type: socket,
          before: null,
        },
      ],
      outputs: [],
    },
  };
  render(
    <AddNodeMenu
      x={0}
      y={0}
      nodeTypes={[join]}
      from={socket}
      unavailable={new Set()}
      onChoose={choose}
      onClose={() => {}}
    />,
  );
  fireEvent.click(screen.getByRole("menuitem", { name: /^Join\s*Item$/ }));
  expect(choose).toHaveBeenCalledWith(
    expect.objectContaining({ nodeType: join, input: "items/+" }),
  );
});

test("a contextual List input uses a rounded square in the incoming item color", () => {
  const getItem: NodeTypeInfo = {
    ...text,
    type: "get-item",
    name: "Get Item",
    category: "Lists",
    sockets: {
      inputs: [
        {
          id: "list",
          label: "List",
          type: { kind: "list", item: { kind: "any" } },
          default: null,
        },
      ],
      groups: [],
      outputs: [],
    },
  };
  render(
    <AddNodeMenu
      x={0}
      y={0}
      nodeTypes={[getItem]}
      from={{ kind: "list", item: { kind: "element" } }}
      unavailable={new Set()}
      onChoose={() => {}}
      onClose={() => {}}
    />,
  );
  const option = screen.getByRole("menuitem", { name: /Get Item\s*List/ });
  const mark = option.querySelector<HTMLElement>('[aria-hidden="true"]');
  expect(mark).toHaveClass("rounded-[2px]");
  expect(mark?.style.background).toBe("var(--socket-element)");
});
