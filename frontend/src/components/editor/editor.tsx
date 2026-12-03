import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, MousePointer2, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  componentOptions,
  componentQueryKey,
  createComponentMutation,
  projectComponentsOptions,
  projectComponentsQueryKey,
  projectOptions,
  teamOptions,
} from "@/api/queries";
import { SignedIn } from "@/components/account";
import { Canvas } from "@/components/editor/canvas/canvas";
import { PropertiesPlaceholder } from "@/components/editor/canvas/panel";
import { CodeView } from "@/components/editor/code-view";
import {
  type ComponentDrag,
  ComponentLibraryContext,
} from "@/components/editor/component-node";
import { ComponentsPanel } from "@/components/editor/components-panel";
import { Draft } from "@/components/editor/draft";
import type {
  PreviewSource,
  PropertiesTab,
} from "@/components/editor/element-style";
import { Preview, PreviewPlaceholder } from "@/components/editor/preview";
import { ResizeHandle } from "@/components/editor/resize-handle";
import { SaveIndicator } from "@/components/editor/save-indicator";
import { TopBar } from "@/components/editor/top-bar";
import { usePanels } from "@/components/editor/use-panels";
import { Button } from "@/components/ui/button";
import { Toasts, useToast } from "@/components/ui/toast";
import { notFound, useParams, useRouter } from "@/lib/navigation";
import { cn } from "@/lib/utils";

type Params = { team: string; project: string; component?: string };

/** The right column: the Preview, and the properties panel, which the canvas fills in when a component is open. */
function Inspector({
  open,
  draft,
  panel,
  onShowNode,
  onInspectNode,
  width,
  preview,
  componentId,
  tab,
  onTabChange,
}: {
  open: boolean;
  draft: Draft;
  panel: (element: HTMLElement | null) => void;
  onShowNode: (node: string) => void;
  onInspectNode: (source: PreviewSource) => void;
  width: number;
  preview: ReturnType<typeof usePanels>["preview"];
  componentId: string | undefined;
  tab: PropertiesTab;
  onTabChange: (tab: PropertiesTab) => void;
}) {
  const [picking, setPicking] = useState<string>();
  const [pickable, setPickable] = useState(false);
  const cancelPicking = useCallback(() => setPicking(undefined), []);
  useEffect(() => {
    setPicking((before) => (before === componentId ? before : undefined));
  }, [componentId]);
  const inspecting =
    tab === "style" &&
    pickable &&
    picking !== undefined &&
    picking === componentId;
  return (
    <aside
      aria-label="Inspector"
      className="flex min-h-0 shrink-0 flex-col border-border border-l bg-sidebar"
      style={{ width }}
    >
      <div className="shrink-0" style={{ height: preview.height }}>
        {open ? (
          <Preview
            draft={draft}
            componentId={componentId}
            onShowNode={onShowNode}
            inspecting={inspecting}
            onCancelInspect={cancelPicking}
            onInspectReady={setPickable}
            onInspectNode={(source) => {
              cancelPicking();
              onInspectNode(source);
            }}
          />
        ) : (
          <PreviewPlaceholder />
        )}
      </div>
      <ResizeHandle
        label="Resize preview"
        axis="vertical"
        value={preview.height}
        min={preview.min}
        max={preview.max}
        onChange={preview.onChange}
      />
      <section
        aria-label="Properties panel"
        className="flex min-h-0 flex-1 flex-col border-border border-t"
      >
        <header className="flex h-10.5 shrink-0 items-center justify-between gap-2 border-border border-b px-4">
          <h2 className="font-semibold text-base">Properties</h2>
          {open && (
            <fieldset className="flex items-center gap-1">
              <legend className="sr-only">Property sections</legend>
              {(["node", "style"] as const).map((section) => (
                <button
                  key={section}
                  type="button"
                  aria-pressed={tab === section}
                  onClick={() => {
                    if (section === "node") cancelPicking();
                    onTabChange(section);
                  }}
                  className={cn(
                    "h-6 rounded-md px-2 text-sm transition-colors",
                    tab === section
                      ? "bg-accent text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {section === "node" ? "Node" : "Style"}
                </button>
              ))}
              {tab === "style" && (
                <button
                  type="button"
                  aria-label="Pick an element"
                  aria-pressed={inspecting}
                  title={
                    inspecting
                      ? "Cancel picking"
                      : "Pick an element from Preview"
                  }
                  disabled={!pickable}
                  onClick={() =>
                    setPicking(inspecting ? undefined : componentId)
                  }
                  className={cn(
                    "ml-1 grid size-6 shrink-0 place-items-center rounded-md transition-colors disabled:opacity-40",
                    inspecting
                      ? "bg-accent text-foreground"
                      : "text-muted-foreground hover:bg-accent hover:text-foreground",
                  )}
                >
                  <MousePointer2 aria-hidden className="size-3.5" />
                </button>
              )}
            </fieldset>
          )}
        </header>
        {inspecting && (
          <p className="shrink-0 px-4 pt-2 text-muted-foreground text-xs">
            Click an element in Preview
          </p>
        )}
        <div ref={panel} className="flex min-h-0 flex-1 flex-col">
          {open ? null : <PropertiesPlaceholder />}
        </div>
      </section>
    </aside>
  );
}

type View = "graph" | "code";

/** Graph or Code: the open component's canvas, or the file it becomes. */
function ViewToggle({
  view,
  onChange,
}: {
  view: View;
  onChange: (view: View) => void;
}) {
  return (
    <fieldset className="absolute top-3 left-1/2 z-10 flex -translate-x-1/2 gap-0.5 rounded-lg border border-border bg-card p-0.75">
      <legend className="sr-only">View</legend>
      {(["graph", "code"] as const).map((each) => (
        <button
          key={each}
          type="button"
          aria-pressed={view === each}
          onClick={() => onChange(each)}
          className={cn(
            "h-6 rounded-md px-3 text-sm",
            view === each
              ? "bg-accent text-foreground"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {each === "graph" ? "Graph" : "Code"}
        </button>
      ))}
    </fieldset>
  );
}

function EditorContent() {
  const params = useParams<Params>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const toast = useToast();
  const path = { team_url: params.team, project_url: params.project };
  const base = `/${params.team}/${params.project}`;
  const openId = params.component;
  const team = useQuery({
    ...teamOptions({ path: { team_url: params.team } }),
    retry: false,
  });
  const project = useQuery({ ...projectOptions({ path }), retry: false });
  const list = useQuery(projectComponentsOptions({ path }));
  const open = useQuery({
    ...componentOptions({ path: { ...path, component_id: openId ?? "" } }),
    enabled: openId !== undefined,
    retry: false,
  });
  const [draft] = useState(() => new Draft(queryClient));
  // A new component, whose name is selected to type over
  const [named, setNamed] = useState<string>();
  // Where the canvas puts the properties panel
  const [panel, setPanel] = useState<HTMLElement | null>(null);
  // A node the Preview asks the canvas to show, each time anew
  const [show, setShow] = useState<{
    node: string;
    at: number;
    component: string | undefined;
  }>();
  const [view, setView] = useState<View>("graph");
  const [propertiesTab, setPropertiesTab] = useState<PropertiesTab>("node");
  const [dragging, setDragging] = useState<ComponentDrag>();
  const panels = usePanels();
  // The newest first, as a new one is the one to work on
  const components = list.data?.toReversed();
  const newest = components?.[0]?.id;

  const create = useMutation({
    ...createComponentMutation(),
    onSuccess: (created) => {
      queryClient.setQueryData(
        componentQueryKey({ path: { ...path, component_id: created.id } }),
        created,
      );
      void queryClient.invalidateQueries({
        queryKey: projectComponentsQueryKey({ path }),
      });
      setNamed(created.id);
      router.push(`${base}/${created.id}`);
    },
    onError: () =>
      toast({
        icon: <CircleAlert className="text-error" />,
        title: "Couldn’t create a component. Try again.",
      }),
  });

  // Opening the project opens its newest component
  useEffect(() => {
    if (openId === undefined && newest !== undefined) {
      router.replace(`${base}/${newest}`);
    }
  }, [openId, newest, base, router]);

  // A component that isn't there: deleted by someone else, or a wrong address
  const missing = open.isError;
  useEffect(() => {
    if (missing) {
      router.replace(base);
    }
  }, [missing, base, router]);

  // Edits go to the open component, and what isn't saved yet is sent on leaving it
  const loaded = open.data;
  const team_url = params.team;
  const project_url = params.project;
  useEffect(() => {
    if (openId !== undefined && loaded?.id === openId) {
      draft.open({ team_url, project_url, component_id: openId }, loaded);
    } else {
      draft.close();
    }
  }, [draft, openId, loaded, team_url, project_url]);
  useEffect(() => () => draft.close(), [draft]);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (draft.unsaved()) {
        event.preventDefault();
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [draft]);

  if (team.isError || project.isError) {
    // Also a project the account can't see, which the API won't tell apart
    notFound();
  }
  if (team.data === undefined || project.data === undefined) {
    return null;
  }
  const listed = components?.find((component) => component.id === openId);
  const empty = openId === undefined && components?.length === 0;
  const library =
    openId === undefined
      ? null
      : {
          path: { ...path, component_id: openId },
          components: list.data,
          dragging,
          setDragging,
        };

  const editor = (
    <div className="flex h-dvh flex-col overflow-hidden">
      <TopBar
        team={team.data}
        project={project.data}
        component={listed}
        renameNow={named !== undefined && named === listed?.id}
        onRenamed={() => setNamed(undefined)}
      />
      <div ref={panels.container} className="flex min-h-0 flex-1">
        <ComponentsPanel
          team={team.data}
          project={project.data}
          components={components}
          failed={list.isError}
          onRetry={() => void list.refetch()}
          openId={openId}
          onCreate={() => create.mutate({ path, body: {} })}
          creating={create.isPending}
          width={panels.library.width}
          collapsed={panels.library.collapsed}
          onCollapsedChange={panels.library.onCollapsedChange}
          animate={panels.library.animate}
        />
        <ResizeHandle
          label="Resize component library"
          axis="horizontal"
          value={panels.library.width}
          min={panels.library.min}
          max={panels.library.max}
          collapsedSize={panels.library.collapsedSize}
          onChange={panels.library.onChange}
        />
        <main
          className={cn(
            "@container/editor relative min-w-0 flex-1",
            // The canvas draws its own dots, which move with it
            openId === undefined
              ? "bg-[radial-gradient(var(--color-border)_1px,transparent_1px)] bg-size-[18px_18px]"
              : "",
          )}
        >
          {empty ? (
            <div className="flex h-full flex-col items-center justify-center gap-1 text-center">
              <p className="font-medium text-lg">No component open</p>
              <p className="text-muted-foreground text-sm">
                Create a component to start building.
              </p>
              <Button
                size="sm"
                className="mt-3"
                disabled={create.isPending}
                onClick={() => create.mutate({ path, body: {} })}
              >
                <Plus />
                New component
              </Button>
            </div>
          ) : openId !== undefined ? (
            <>
              <ViewToggle view={view} onChange={setView} />
              <div className={cn("h-full", view === "code" ? "hidden" : "")}>
                <Canvas
                  key={openId}
                  draft={draft}
                  panel={panel}
                  propertiesTab={propertiesTab}
                  show={show?.component === openId ? show : undefined}
                  hidden={view === "code"}
                />
              </div>
              {view === "code" ? (
                <div className="absolute inset-0 px-6 pt-14 pb-6">
                  <CodeView draft={draft} name={listed?.name ?? ""} />
                </div>
              ) : null}
            </>
          ) : null}
        </main>
        <ResizeHandle
          label="Resize inspector"
          axis="horizontal"
          reverse
          value={panels.inspector.width}
          min={panels.inspector.min}
          max={panels.inspector.max}
          onChange={panels.inspector.onChange}
        />
        <Inspector
          open={openId !== undefined}
          draft={draft}
          panel={setPanel}
          width={panels.inspector.width}
          preview={panels.preview}
          componentId={openId}
          tab={propertiesTab}
          onTabChange={setPropertiesTab}
          onShowNode={(node) => {
            setView("graph");
            setShow({ node, at: Date.now(), component: openId });
          }}
          onInspectNode={([node, owner]) => {
            const component = owner ?? openId;
            setView("graph");
            setShow({ node, at: Date.now(), component });
            if (
              owner !== null &&
              owner !== openId &&
              components?.some((entry) => entry.id === owner)
            )
              router.push(`${base}/${owner}`);
          }}
        />
      </div>
      <SaveIndicator draft={draft} />
    </div>
  );
  return (
    <ComponentLibraryContext value={library}>{editor}</ComponentLibraryContext>
  );
}

/** A project's editor: the components, the open one's canvas, its Preview and properties. */
export function Editor() {
  return (
    <SignedIn>
      <Toasts>
        <EditorContent />
      </Toasts>
    </SignedIn>
  );
}
