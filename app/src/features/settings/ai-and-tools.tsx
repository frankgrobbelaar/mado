import { ExternalLink } from "lucide-react";
import { useId, useState } from "react";
import { EmptyState } from "@/components/empty-state";
import { EngineProblem } from "@/components/engine-problem";
import { Loading, PanelSkeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import {
  type Tool,
  type ToolGroup,
  useDataSizes,
  useDownloadTool,
  useRemoveTool,
  useTools,
} from "@/lib/engine";
import { size } from "@/lib/format";
import { openLink } from "@/lib/links";
import { cn } from "@/lib/utils";
import { Panel } from "./panel";

/** The groups, in the order the section lists them, each with where its models are used. */
const GROUPS: readonly { key: ToolGroup; title: string; note: string }[] = [
  {
    key: "bigger",
    title: "Making pictures bigger",
    note: "The Size tab, wallpapers and many at once",
  },
  {
    key: "editing",
    title: "Editing by clicking",
    note: "The Edit tab, and extending on the Size tab",
  },
  { key: "fixing", title: "Fixing and restoring", note: "The Fix tab" },
  { key: "styles", title: "Depth and painting styles", note: "The Depth tab and the Looks tab" },
  { key: "search", title: "Search and People", note: "Nothing they read leaves this PC" },
  { key: "tools", title: "Tools", note: "What Mado reads and writes pictures with" },
];

type Shown = "all" | "here" | "missing";

/** On this PC: downloaded, or come with Mado. What Windows keeps (WebView2) is neither. */
const onThisPc = (tool: Tool) => tool.state === "ready" && tool.when !== "windows";
const notYet = (tool: Tool) => tool.state !== "ready";
const total = (tools: Tool[]) => tools.reduce((sum, tool) => sum + tool.size, 0);

/**
 * Settings › AI and tools: every AI model and tool Mado uses (those that come with it, those it
 * downloads and the one Windows keeps), by what they're for, each with what it does, when it
 * comes, where it stands, its size and its official page; downloading one, and taking one
 * fetched when asked off the PC again. Built to the board the owner approved.
 */
export function AiAndTools() {
  const tools = useTools();
  const sizes = useDataSizes();
  const [shown, setShown] = useState<Shown>("all");
  const listed = tools.data;
  if (!listed) {
    return (
      <>
        <EngineProblem queries={[tools]} />
        <Loading label="Loading the AI models and tools" queries={[tools]}>
          <PanelSkeleton rows={3} />
          <PanelSkeleton rows={4} />
        </Loading>
      </>
    );
  }
  const here = listed.filter(onThisPc);
  const missing = listed.filter(notYet);
  const folder = sizes.data?.folder;
  const groups = GROUPS.map((group) => ({
    ...group,
    tools: listed.filter(
      (tool) =>
        tool.group === group.key &&
        (shown === "all" || (shown === "here" ? onThisPc(tool) : notYet(tool))),
    ),
  })).filter((group) => group.tools.length > 0);
  return (
    <>
      <EngineProblem queries={[tools]} />
      <Panel
        title="What Mado uses"
        note="The small AI models and tools behind each part of Mado, and what each is for. A few come with Mado; the rest come down when they're first needed, are checked against the list Mado ships with, and run on this PC: no picture of yours leaves it."
      >
        <div className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-2.5">
          <Tile
            label="On this PC"
            shape="status-done"
            value={`${here.length} ${here.length === 1 ? "model or tool" : "models and tools"}`}
            detail={`${size(total(here))} in all`}
          />
          <Tile
            label="Not downloaded yet"
            shape="status-waiting"
            value={String(missing.length)}
            detail={
              missing.length
                ? `${size(total(missing))}, each when first needed`
                : "Everything is here"
            }
          />
          <div className="flex flex-col gap-1 rounded-6 bg-tint/6 px-3.5 py-3">
            <span className="font-semibold text-13">Kept in</span>
            <span className="wrap-anywhere font-mono text-12 text-fg-soft">
              {folder ? `${folder}\\tools` : "…"}
            </span>
            <span className="text-12 text-fg-muted">Moves with the data folder</span>
          </div>
        </div>
        <Segmented
          label="Show"
          value={shown}
          onChange={setShown}
          className="self-start"
          options={[
            { value: "all", label: `All ${listed.length}` },
            { value: "here", label: `On this PC ${here.length}` },
            { value: "missing", label: `Not downloaded ${missing.length}` },
          ]}
        />
      </Panel>
      {groups.length === 0 &&
        (shown === "missing" ? (
          <EmptyState title="Everything is here">
            Every AI model and tool Mado uses is on this PC, ready for what it does.
          </EmptyState>
        ) : (
          <EmptyState title="Nothing on this PC yet">
            Each model and tool comes down the first time you ask for what it does.
          </EmptyState>
        ))}
      {groups.map((group) => (
        <Panel
          key={group.key}
          title={group.title}
          action={<span className="text-12 text-fg-muted">{group.note}</span>}
          className="gap-2 pb-1.5"
        >
          <ul className="flex flex-col">
            {group.tools.map((tool) => (
              <ToolRow key={tool.id} tool={tool} />
            ))}
          </ul>
        </Panel>
      ))}
    </>
  );
}

function Tile(props: { label: string; shape: string; value: string; detail: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-6 bg-tint/6 px-3.5 py-3">
      <span className="inline-flex items-center gap-2 font-semibold text-13">
        <span aria-hidden="true" className={cn("size-2.5 shrink-0 rounded-2", props.shape)} />
        {props.label}
      </span>
      <span className="font-semibold text-20 leading-tight">{props.value}</span>
      <span className="font-mono text-12 text-fg-muted">{props.detail}</span>
    </div>
  );
}

/** One model or tool: what it does and when it comes, where it stands, and what can be done. */
function ToolRow({ tool }: { tool: Tool }) {
  const download = useDownloadTool();
  const remove = useRemoveTool();
  const name = useId();
  const status = standing(tool);
  const problem =
    remove.error?.message ??
    download.error?.message ??
    (tool.state === "failed" ? tool.problem : null);
  const fetched = tool.when === "setup" || tool.when === "asked";
  return (
    <li
      aria-labelledby={name}
      className="flex flex-wrap items-start gap-x-4 gap-y-2 border-rule border-t py-3"
    >
      <div className="flex min-w-0 flex-[1_1_380px] flex-col gap-1">
        <span className="flex flex-wrap items-baseline gap-2">
          <span id={name} className="font-semibold text-14">
            {tool.name}
          </span>
          {tool.version && <span className="font-mono text-12 text-fg-faint">{tool.version}</span>}
        </span>
        <p className="max-w-[66ch] text-13 text-fg-soft">
          {tool.purpose} <span className="text-fg-muted">{tool.comes}</span>
        </p>
        <button
          type="button"
          aria-describedby={name}
          onClick={() => void openLink(tool.home)}
          className="press inline-flex cursor-pointer items-center gap-1 self-start rounded-4 font-semibold text-12 text-fg-muted hover:text-fg"
        >
          Official page
          <ExternalLink size={12} aria-hidden="true" />
        </button>
        {problem && (
          <p role="alert" className="text-12 text-broken-fg">
            {problem}
          </p>
        )}
        {remove.isSuccess && tool.state === "missing" && (
          <p role="status" className="text-12 text-fg-muted">
            Taken off this PC.
          </p>
        )}
      </div>
      <div className="flex min-w-40 flex-col items-end gap-1.5">
        <span className={cn("inline-flex items-center gap-2 font-semibold text-13", status.tone)}>
          <span aria-hidden="true" className={cn("size-2.5 shrink-0 rounded-2", status.shape)} />
          {status.words}
        </span>
        {tool.size > 0 && (
          <span className="font-mono text-12 text-fg-muted">{size(tool.size)}</span>
        )}
        {tool.state === "downloading" && (
          <span aria-hidden="true" className="block h-1 w-32 overflow-hidden rounded-full bg-track">
            <span className="block h-full bg-accent" style={{ width: `${share(tool)}%` }} />
          </span>
        )}
        {fetched && (tool.state === "missing" || tool.state === "failed") && (
          <Button
            size="sm"
            aria-describedby={name}
            disabled={download.isPending}
            onClick={() => {
              remove.reset();
              download.mutate({ path: `/tools/${tool.id}/download` });
            }}
          >
            {tool.state === "failed"
              ? "Try again"
              : tool.when === "setup"
                ? "Download it again"
                : "Download"}
          </Button>
        )}
        {tool.when === "asked" && tool.state === "ready" && (
          <Button
            variant="ghost"
            size="sm"
            aria-describedby={name}
            disabled={remove.isPending}
            onClick={() => {
              download.reset();
              remove.mutate({ path: `/tools/${tool.id}` });
            }}
          >
            Remove from this PC
          </Button>
        )}
      </div>
    </li>
  );
}

const share = (tool: Tool) => Math.round((tool.done / (tool.size || 1)) * 100);

/** Where a model or tool stands, by shape first: solid here, pulsing on its way, hollow not
 * here yet, hatched a problem; faint for what Windows keeps. */
function standing(tool: Tool): { words: string; shape: string; tone: string } {
  switch (tool.state) {
    case "ready":
      if (tool.when === "shipped") {
        return { words: "Comes with Mado", shape: "status-done", tone: "text-fg" };
      }
      if (tool.when === "windows") {
        return {
          words: "Part of Windows",
          shape: "status-waiting opacity-50",
          tone: "text-fg-muted",
        };
      }
      return { words: "On this PC", shape: "status-done", tone: "text-fg" };
    case "downloading":
      return { words: `Downloading · ${share(tool)}%`, shape: "status-working", tone: "text-fg" };
    case "unpacking":
      return { words: "Checking…", shape: "status-working", tone: "text-fg" };
    case "failed":
      return { words: "Didn't come", shape: "status-problem", tone: "text-broken-fg" };
    case "missing":
      return tool.when === "setup"
        ? { words: "Missing: Mado needs it", shape: "status-problem", tone: "text-broken-fg" }
        : { words: "Not downloaded yet", shape: "status-waiting", tone: "text-fg-muted" };
  }
}
