import { UserRound } from "lucide-react";
import { useRef } from "react";
import { useNear } from "@/features/library/near";
import { faceAddress, usePictureImage } from "@/lib/engine";
import { cn } from "@/lib/utils";

/**
 * A face as a round picture, from the small square Mado keeps of it (fetched only as it nears
 * the view, as the grid's thumbnails are), or a figure in its place while it comes, when its
 * picture's drive is away, or for a person with no face to show.
 */
export function FaceSquare(props: {
  face: { id: number; version: string } | null;
  className?: string;
}) {
  const box = useRef<HTMLSpanElement>(null);
  const near = useNear(box);
  const image = usePictureImage(props.face && near ? faceAddress(props.face) : null);
  return (
    <span
      ref={box}
      aria-hidden="true"
      className={cn(
        "relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-well text-fg-faint",
        props.className,
      )}
    >
      {image.address ? (
        <img src={image.address} alt="" className="size-full object-cover" />
      ) : (
        <UserRound className="size-1/2" strokeWidth={1.5} />
      )}
    </span>
  );
}

/** A person's face for FaceSquare: the one shown for them, or none. */
export function personFace(person: { face: number | null; faceVersion: string | null }) {
  return person.face !== null && person.faceVersion !== null
    ? { id: person.face, version: person.faceVersion }
    : null;
}
