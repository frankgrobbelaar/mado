import { useId } from "react";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { CaptionsNote, ReadingNote } from "@/features/library/search-results";
import {
  type SearchState,
  type Settings,
  type Tool,
  useDownloadTool,
  useSaveSettings,
  useSearchState,
  useSettings,
} from "@/lib/engine";
import { languages, size } from "@/lib/format";
import { Panel } from "./panel";

const READERS = [
  { value: "auto", label: "As this PC suits" },
  { value: "fast", label: "Fast" },
  { value: "best", label: "Best" },
] as const;

/**
 * Search, in Settings › General, as no board draws it, in the Saving panel's pattern: how far
 * reading the library has got (with Pause), and which reader reads the words in pictures: Fast,
 * Windows' own, with nothing to download; Best, PP-OCRv6, a download; or as this PC suits (Best on
 * a graphics card). Changing it reads the words again in the background. And captions: a
 * sentence for every picture, written by Florence-2 once search has read the library, on till
 * turned off, which stops writing and keeps what was written (the switch says so), with how far
 * writing has got, as reading's.
 */
export function SearchPanel() {
  const settings = useSettings();
  const save = useSaveSettings();
  const state = useSearchState().data;
  const stored = settings.data;
  const change = (part: Partial<Settings>) =>
    stored && save.mutate({ path: "/settings", body: { ...stored, ...part } });
  const words = state?.words;
  const tags = words?.languages ?? [];
  const best = words?.model;
  const describer = state?.describer;
  const captionsId = useId();
  const download = useDownloadTool();
  const model = state?.captions.model ?? null;
  // Florence-2 to get now, as the owner asks: not here yet while captions are on, or a download
  // that didn't finish (even one refused before).
  const getModel =
    model && state?.captions.on && (model.state === "missing" || model.state === "failed")
      ? model
      : null;
  return (
    <Panel
      title="Search"
      note="Mado reads your library in the background, so a search finds pictures by what they show and by the words in them, as well as by name. It all stays on this PC."
    >
      <div className="flex flex-col gap-1.5">
        <span className="font-semibold text-14">Reading your library</span>
        {state && describer?.state !== "ready" ? (
          <span className="text-13 text-fg-muted">
            Its reader of pictures, SigLIP ({size(describer?.size ?? 0)}), comes the first time you
            search your library, as the installer's first page listed.
          </span>
        ) : (
          state && <ReadingNote state={state} always />
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-2.5 border-rule border-t pt-3">
        <span className="flex min-w-0 flex-[1_1_300px] flex-col gap-0.5">
          <span className="font-semibold text-14">Words in pictures</span>
          <span className="text-13 text-fg-muted">
            {wordsText(stored?.wordsReader ?? "auto", words?.reader ?? "best", tags)}
          </span>
          {best && (
            <span className="font-mono text-12 text-fg-faint">
              Best: PP-OCRv6 small, {size(best.size)}
              {bestState(best)}
              {best.state === "ready" && words?.place === "processor" && ", on the processor"}
            </span>
          )}
        </span>
        <Segmented
          label="Words in pictures"
          value={stored?.wordsReader ?? "auto"}
          options={READERS}
          onChange={(wordsReader) => change({ wordsReader })}
        />
      </div>
      <div className="flex flex-col gap-2 border-rule border-t pt-3">
        <div className="flex items-center gap-3.5">
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <label htmlFor={captionsId} className="cursor-pointer font-semibold text-14">
              Captions
            </label>
            <span className="text-13 text-fg-muted">
              A sentence for every picture, saying what it shows, on its page and found by search.
              Mado writes them in English once your library is read, and they can be wrong. Off,
              Mado writes no more and keeps those it wrote.
            </span>
            {state?.captions.model && (
              <span className="font-mono text-12 text-fg-faint">
                Florence-2 base, {size(state.captions.model.size)}
                {captionsModelState(state)}
              </span>
            )}
            {model?.state === "failed" && model.problem && (
              <span role="alert" className="text-13 text-broken-fg">
                {model.problem}
              </span>
            )}
          </span>
          {getModel && (
            <Button
              size="sm"
              className="font-medium"
              disabled={download.isPending}
              onClick={() => download.mutate({ path: `/tools/${getModel.id}/download` })}
            >
              {getModel.state === "failed" ? "Try again" : "Get it"}
            </Button>
          )}
          <Switch
            id={captionsId}
            checked={stored?.captions ?? true}
            disabled={!stored}
            onCheckedChange={(captions) => change({ captions })}
          />
        </div>
        {state && <CaptionsNote state={state} always />}
      </div>
      {save.isError && (
        <p role="alert" className="text-13 text-broken-fg">
          {save.error.message}
        </p>
      )}
    </Panel>
  );
}

/** Where Florence-2's download has got, and where it reads. */
function captionsModelState(state: SearchState): string {
  const model = state.captions.model;
  if (!model) return "";
  switch (model.state) {
    case "ready":
      return state.captions.place === "processor" ? ", here, on the processor" : ", here";
    case "downloading":
    case "unpacking":
      return `, downloading: ${Math.round((model.done / Math.max(model.size, 1)) * 100)}%`;
    case "failed":
      return ", didn't download";
    default:
      return state.captions.on
        ? ", downloaded the first time you search your library"
        : ", downloaded once captions are on";
  }
}

/** Where Best's download has got. */
function bestState(model: Tool): string {
  switch (model.state) {
    case "ready":
      return ", here";
    case "downloading":
    case "unpacking":
      return `, downloading: ${Math.round((model.done / Math.max(model.size, 1)) * 100)}%`;
    case "failed":
      return ", didn't download: a search in the Library has Try again";
    default:
      return ", downloaded when it's first needed";
  }
}

/** What the chosen reader of words does here. */
function wordsText(
  chosen: Settings["wordsReader"],
  reader: "fast" | "best",
  tags: string[],
): string {
  const windows =
    tags.length > 0
      ? `Fast is Windows' own reader: nothing to download, but it reads only the languages Windows has (here ${languages(tags)}).`
      : "Fast is Windows' own reader, but Windows has no language to read words in here.";
  const best =
    "Best reads small print, and Greek, Chinese and Japanese too, whatever languages Windows has.";
  const now =
    chosen === "auto"
      ? ` As this PC suits, that's ${reader === "best" ? "Best" : "Fast"}.`
      : " Changing it reads the words again, in the background.";
  return `${windows} ${best}${now}`;
}
