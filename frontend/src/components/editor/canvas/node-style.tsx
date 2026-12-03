import { ChevronRight } from "lucide-react";
import { Accordion } from "radix-ui";
import { STYLE_SECTIONS, type StyleKey } from "../element-style";
import { ColorField } from "./color-field";
import { useCanvas } from "./context";
import { ChoiceField, NumberField } from "./fields";
import { type GraphNode, setStyle } from "./graph";

export function NodeStyle({ node }: { node: GraphNode }) {
  const canvas = useCanvas();
  const style = node.style ?? {};
  const evaluated = canvas.evaluated.get(node.id)?.outputs.element;
  const hasClass = canvas.graph.wires.some(
    (wire) => wire.to.node === node.id && wire.to.socket === "class",
  )
    ? typeof evaluated === "object" &&
      evaluated !== null &&
      "className" in evaluated &&
      typeof evaluated.className === "string" &&
      evaluated.className.trim() !== ""
    : typeof node.values.class === "string" && node.values.class.trim() !== "";
  const flex = style.display === "flex" || style.display === "inline-flex";
  function change(key: StyleKey, value: string | number | undefined) {
    canvas.edit(
      (graph) => setStyle(graph, node.id, key, value),
      `style:${node.id}:${key}`,
    );
  }

  return (
    <section aria-label="Style" className="px-4 py-1 text-sm">
      {hasClass && (
        <p className="py-3 text-muted-foreground text-xs">
          Class name takes priority over these settings.
        </p>
      )}
      <Accordion.Root type="single" collapsible defaultValue="Appearance">
        {Object.entries(STYLE_SECTIONS).map(([section, fields]) => (
          <Accordion.Item
            key={section}
            value={section}
            className="border-border border-b last:border-b-0"
          >
            <Accordion.Header className="-mx-1.5">
              <Accordion.Trigger className="group flex h-9 w-full cursor-pointer items-center justify-between gap-2 rounded-md px-1.5 text-left font-medium text-foreground/85 hover:bg-highlight hover:text-foreground active:bg-accent focus-visible:outline focus-visible:outline-foreground/35 motion-safe:transition-colors">
                {section}
                <ChevronRight
                  aria-hidden
                  className="size-3.5 shrink-0 text-muted-foreground group-hover:text-foreground group-data-[state=open]:rotate-90 motion-safe:transition-[color,transform]"
                />
              </Accordion.Trigger>
            </Accordion.Header>
            <Accordion.Content className="overflow-hidden motion-safe:data-[state=closed]:animate-accordion-close motion-safe:data-[state=open]:animate-accordion-open">
              <div className="space-y-1 pb-2">
                {fields
                  .filter((field) => !("flex" in field) || flex)
                  .map((field) => {
                    const value = style[field.key];
                    return (
                      <div
                        key={field.key}
                        className="grid min-h-7 grid-cols-[minmax(0,1fr)_minmax(7rem,42%)] items-center gap-2"
                      >
                        <span className="min-w-0 text-muted-foreground text-sm">
                          {field.label}
                        </span>
                        {"options" in field ? (
                          <ChoiceField
                            label={field.label}
                            value={typeof value === "string" ? value : ""}
                            options={["", ...Object.keys(field.options)]}
                            names={{ "": "Default", ...field.options }}
                            className="justify-between"
                            onChange={(next) =>
                              change(field.key, next || undefined)
                            }
                          />
                        ) : "color" in field ? (
                          <ColorField
                            label={field.label}
                            value={
                              typeof value === "string" ? value : undefined
                            }
                            onChange={(next) => change(field.key, next)}
                          />
                        ) : (
                          <div className="relative min-w-0">
                            <NumberField
                              label={field.label}
                              value={typeof value === "number" ? value : null}
                              placeholder="0"
                              showLabel={false}
                              className="pr-7 tabular-nums [&>input]:text-right"
                              onChange={(next) => {
                                if (
                                  next === undefined ||
                                  (typeof next === "number" &&
                                    Number.isInteger(next) &&
                                    next >= 0 &&
                                    next <= 4096)
                                )
                                  change(field.key, next);
                              }}
                            />
                            <span
                              aria-hidden="true"
                              className="pointer-events-none absolute inset-y-0 right-2 flex items-center text-subtle-foreground text-xs"
                            >
                              px
                            </span>
                          </div>
                        )}
                      </div>
                    );
                  })}
              </div>
            </Accordion.Content>
          </Accordion.Item>
        ))}
      </Accordion.Root>
    </section>
  );
}
