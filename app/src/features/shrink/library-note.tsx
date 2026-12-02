import { Button } from "@/components/ui/button";
import { type Tool, useDownloadTool } from "@/lib/engine";
import { size } from "@/lib/format";

/** Mado's JPEG XL library in its list of downloads (engine/src/mado/downloads.json). */
export const LIBRARY = "libjxl";

function coming(tool: Tool | undefined): boolean {
  return tool?.state === "downloading" || tool?.state === "unpacking";
}

/**
 * Mado's JPEG XL library on its way, as a model's download shows on a picture's page: what it is,
 * how big, and its progress; or why it didn't come, with Try again. Shrinking exactly needs it, so
 * Mado fetches it as the review opens, and Shrink waits for it.
 */
export function LibraryNote({ tool }: { tool: Tool | undefined }) {
  const download = useDownloadTool();
  const percent = tool?.size ? Math.round((tool.done / tool.size) * 100) : 0;
  const weight = tool?.size ? ` (${size(tool.size)})` : "";
  return (
    <section
      aria-label="Mado's JPEG XL library"
      className="flex max-w-180 flex-col gap-2 rounded-6 border border-dash border-dashed p-3"
    >
      <p className="text-13 leading-normal">
        {tool?.state === "failed"
          ? `Mado couldn't get its JPEG XL library, libjxl${weight}.`
          : `Exact needs libjxl${weight}, JPEG XL's own library, which Mado downloads the first time you shrink pictures exactly, as the installer's first page listed. Shrink waits for it.`}
      </p>
      {coming(tool) ? (
        <div className="flex flex-col gap-1">
          <span className="font-mono text-12 text-fg-muted">
            {tool?.state === "unpacking" ? "Checking it…" : `Downloading · ${percent}%`}
          </span>
          <div
            role="progressbar"
            aria-label="Downloading Mado's JPEG XL library"
            aria-valuenow={percent}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-1.5 overflow-hidden rounded-3 bg-track"
          >
            <div
              className="h-full bg-accent transition-[width] duration-320 ease-mado"
              style={{ width: `${percent}%` }}
            />
          </div>
        </div>
      ) : (
        tool?.state !== "ready" && (
          <span className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={download.isPending || !tool}
              onClick={() => download.mutate({ path: `/tools/${LIBRARY}/download` })}
            >
              {tool?.state === "failed" ? "Try again" : "Get it now"}
            </Button>
          </span>
        )
      )}
      {tool?.state === "failed" && tool.problem && (
        <p role="alert" className="text-12 text-broken-fg">
          {tool.problem}
        </p>
      )}
    </section>
  );
}
