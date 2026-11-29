import { Redo2, Undo2 } from "lucide-react";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { typing, type Undoable } from "@/lib/history";
import { cn } from "@/lib/utils";

/**
 * Undo (↶) and Redo (↷), as Picture-Edit draws Undo in its header, with Redo beside it: each says
 * what it would undo or redo when pointed at ("Undo: Warm film at 60%"), and is quiet with
 * nothing to undo or redo. `disabled`: something is on its way that lands as a step of its own
 * (an edit being made, a part being picked), so both wait for it.
 */
export function UndoButtons(props: { history: Undoable; disabled?: boolean; className?: string }) {
  const { history } = props;
  return (
    <span className={cn("flex gap-2", props.className)}>
      <Button
        size="sm"
        aria-label="Undo"
        aria-keyshortcuts="Control+Z"
        title={history.undoLabel ? `Undo: ${history.undoLabel}` : "Nothing to undo"}
        className="w-9 bg-transparent px-0"
        disabled={!history.canUndo || props.disabled}
        onClick={history.undo}
      >
        <Undo2 size={16} aria-hidden="true" />
      </Button>
      <Button
        size="sm"
        aria-label="Redo"
        aria-keyshortcuts="Control+Y Control+Shift+Z"
        title={history.redoLabel ? `Redo: ${history.redoLabel}` : "Nothing to redo"}
        className="w-9 bg-transparent px-0"
        disabled={!history.canRedo || props.disabled}
        onClick={history.redo}
      >
        <Redo2 size={16} aria-hidden="true" />
      </Button>
    </span>
  );
}

/**
 * Ctrl+Z undoes and Ctrl+Y or Ctrl+Shift+Z redoes, anywhere on the page but a text field (which
 * keeps its own Ctrl+Z), or a key something else has taken already. A card open over the page
 * (a Save, a style being picked) is left alone, unless the history is the card's or the card
 * changes it (`dialogs`: a batch's step being changed).
 */
export function useUndoKeys(
  history: Undoable,
  options: { disabled?: boolean; dialogs?: boolean } = {},
) {
  const latest = useRef({ history, ...options });
  latest.current = { history, ...options };
  useEffect(() => {
    function press(event: KeyboardEvent) {
      const { history, disabled, dialogs } = latest.current;
      if (event.defaultPrevented || !event.ctrlKey || event.altKey || event.metaKey) return;
      const key = event.key.toLowerCase();
      const redo = key === "y" || (key === "z" && event.shiftKey);
      if (key !== "z" && !redo) return;
      if (typing(event.target)) return;
      if (!dialogs && overACard(event.target)) return;
      event.preventDefault();
      if (disabled) return;
      if (redo) {
        if (history.canRedo) history.redo();
      } else if (history.canUndo) {
        history.undo();
      }
    }
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
}

/** A key pressed in a card open over the page, or while one is open. */
function overACard(target: EventTarget | null): boolean {
  if (target instanceof Element && target.closest("[role='dialog'], [role='alertdialog']")) {
    return true;
  }
  return document.querySelector("[role='dialog'][data-state='open']") !== null;
}
