import { type PointerEvent, type ReactNode, type RefObject, useLayoutEffect, useRef } from "react";
import { type PictureDetails, pictureAddress, usePictureImage } from "@/lib/engine";
import { stem } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useDescribed } from "./caption";

export type Zoom = "fit" | "100" | "400";

const SCALE = { fit: 0, "100": 1, "400": 4 } as const;

/**
 * The picture, large, on the grey behind pictures: fitted to the space (its view the size of a
 * screen), or at 100% or 400% (the picture itself at full size), where dragging it moves round
 * it. A picture that can't be shown says why, in the engine's words.
 */
export function Stage({
  picture,
  zoom,
  problem,
}: {
  picture: PictureDetails;
  zoom: Zoom;
  problem: (why: string) => ReactNode;
}) {
  const view = usePictureImage(pictureAddress(picture, "view"));
  const full = usePictureImage(zoom === "fit" ? null : pictureAddress(picture, "full"));
  const name = stem(picture.name);
  const described = useDescribed(picture.id);

  const why = (zoom === "fit" ? view.problem : (full.problem ?? view.problem)) ?? null;
  if (why && !(zoom === "fit" ? view.address : (full.address ?? view.address))) {
    return <>{problem(why)}</>;
  }
  if (zoom === "fit") {
    return (
      <div className="relative min-h-60 flex-1 overflow-hidden rounded-6 bg-behind">
        {view.address ? (
          <img
            src={view.address}
            alt={name}
            aria-description={described}
            draggable={false}
            className="absolute inset-0 size-full animate-fade-in object-contain"
          />
        ) : (
          <Waiting />
        )}
      </div>
    );
  }
  return (
    <Zoomed
      address={full.address ?? view.address}
      name={name}
      described={described}
      width={picture.width ?? 0}
      height={picture.height ?? 0}
      scale={SCALE[zoom]}
      whole={full.address !== null}
      bringing={picture.raw ? developing(picture) : undefined}
    />
  );
}

/** What a camera RAW's full size says while it's developed: a big one takes a while. */
function developing(picture: PictureDetails): string {
  const megapixels = ((picture.width ?? 0) * (picture.height ?? 0)) / 1e6;
  return megapixels >= HUGE
    ? `Developing the RAW at full size: ${Math.round(megapixels)} megapixels take a while…`
    : "Developing the RAW at full size…";
}

const HUGE = 60; // megapixels: past this, developing a RAW at full size takes many seconds

/** A picture larger than its space: scrolled, or dragged, to see round it. `area` and `onScroll`
 * let two of them move together, side by side. */
export function Zoomed(props: {
  address: string | null;
  name: string;
  /** Its caption, for a screen reader (the name is its alt). */
  described?: string;
  width: number;
  height: number;
  scale: number;
  whole: boolean;
  /** What it says while the picture at full size is on its way. */
  bringing?: string;
  area?: RefObject<HTMLDivElement | null>;
  onScroll?: () => void;
}) {
  const own = useRef<HTMLDivElement>(null);
  const area = props.area ?? own;
  const dragging = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  // At 100% a pixel of the picture is a pixel of the screen, however Windows scales the window.
  const ratio = typeof window === "undefined" ? 1 : window.devicePixelRatio || 1;
  const width = (props.width * props.scale) / ratio;
  const height = (props.height * props.scale) / ratio;

  // Zooming starts at the picture's middle.
  useLayoutEffect(() => {
    const here = area.current;
    if (!here || props.scale === 0) return;
    here.scrollLeft = (here.scrollWidth - here.clientWidth) / 2;
    here.scrollTop = (here.scrollHeight - here.clientHeight) / 2;
  }, [props.scale, area]);

  function grab(event: PointerEvent<HTMLDivElement>) {
    const here = area.current;
    if (!here || event.button !== 0) return;
    here.setPointerCapture(event.pointerId);
    dragging.current = {
      x: event.clientX,
      y: event.clientY,
      left: here.scrollLeft,
      top: here.scrollTop,
    };
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const here = area.current;
    const from = dragging.current;
    if (!here || !from) return;
    here.scrollLeft = from.left - (event.clientX - from.x);
    here.scrollTop = from.top - (event.clientY - from.y);
  }

  return (
    <div
      ref={area}
      onScroll={props.onScroll}
      onPointerDown={grab}
      onPointerMove={move}
      onPointerUp={() => {
        dragging.current = null;
      }}
      onPointerCancel={() => {
        dragging.current = null;
      }}
      className="relative min-h-60 flex-1 cursor-grab touch-none overflow-auto rounded-6 bg-behind active:cursor-grabbing"
    >
      <div
        className="grid min-h-full min-w-full place-items-center"
        style={{ width: "max-content" }}
      >
        {props.address ? (
          <img
            src={props.address}
            alt={props.name}
            aria-description={props.described}
            draggable={false}
            className="max-w-none select-none [image-rendering:pixelated]"
            style={{ width, height }}
          />
        ) : (
          <Waiting />
        )}
      </div>
      {!props.whole && props.address && (
        <span
          role="status"
          className="absolute top-3 left-3 rounded-4 bg-black/70 px-2.5 py-1 font-semibold text-12 text-white"
        >
          {props.bringing ?? "Bringing the picture at full size…"}
        </span>
      )}
    </div>
  );
}

/** The picture is on its way. */
function Waiting() {
  return (
    <span
      role="status"
      aria-label="Loading the picture"
      className="absolute inset-0 grid place-items-center"
    >
      <span aria-hidden="true" className={cn("size-2.5 rounded-full", "status-working")} />
    </span>
  );
}
