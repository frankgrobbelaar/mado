import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Undoable } from "@/lib/history";
import { UndoButtons, useUndoKeys } from "./undo";

function history(overrides: Partial<Undoable> = {}): Undoable {
  return {
    canUndo: true,
    canRedo: true,
    undoLabel: "Warm film at 60%",
    redoLabel: "Grain at 20",
    undo: vi.fn(),
    redo: vi.fn(),
    ...overrides,
  };
}

function Page(props: { history: Undoable; disabled?: boolean; dialogs?: boolean }) {
  useUndoKeys(props.history, { disabled: props.disabled, dialogs: props.dialogs });
  return (
    <>
      <UndoButtons history={props.history} disabled={props.disabled} />
      <input aria-label="Its name" />
      <input aria-label="Keep it" type="checkbox" />
      <div role="dialog" aria-label="A card">
        <button type="button">In the card</button>
      </div>
    </>
  );
}

describe("Undo and Redo", () => {
  it("say what they'd undo or redo when pointed at, and do it when pressed", () => {
    const shown = history();
    render(<Page history={shown} />);
    const undo = screen.getByRole("button", { name: "Undo" });
    const redo = screen.getByRole("button", { name: "Redo" });
    expect(undo).toHaveAttribute("title", "Undo: Warm film at 60%");
    expect(redo).toHaveAttribute("title", "Redo: Grain at 20");
    expect(undo).toHaveAttribute("aria-keyshortcuts", "Control+Z");
    fireEvent.click(undo);
    fireEvent.click(redo);
    expect(shown.undo).toHaveBeenCalledOnce();
    expect(shown.redo).toHaveBeenCalledOnce();
  });

  it("are quiet with nothing to undo or redo", () => {
    render(
      <Page
        history={history({ canUndo: false, canRedo: false, undoLabel: null, redoLabel: null })}
      />,
    );
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Undo" })).toHaveAttribute(
      "title",
      "Nothing to undo",
    );
    expect(screen.getByRole("button", { name: "Redo" })).toHaveAttribute(
      "title",
      "Nothing to redo",
    );
  });

  it("answer Ctrl+Z, and Ctrl+Y or Ctrl+Shift+Z", () => {
    const shown = history();
    render(<Page history={shown} />);
    fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
    expect(shown.undo).toHaveBeenCalledOnce();
    fireEvent.keyDown(document.body, { key: "y", ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "Z", ctrlKey: true, shiftKey: true });
    expect(shown.redo).toHaveBeenCalledTimes(2);
    fireEvent.keyDown(screen.getByRole("checkbox"), { key: "z", ctrlKey: true });
    expect(shown.undo).toHaveBeenCalledTimes(2); // a tick box isn't typed in
  });

  it("leave a text field its own Ctrl+Z, and anything else that already uses the keys", () => {
    const shown = history();
    render(<Page history={shown} />);
    fireEvent.keyDown(screen.getByRole("textbox"), { key: "z", ctrlKey: true });
    const taken = new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true });
    taken.preventDefault = () => undefined;
    Object.defineProperty(taken, "defaultPrevented", { value: true });
    document.body.dispatchEvent(taken);
    expect(shown.undo).not.toHaveBeenCalled();
  });

  it("leave a card open over the page alone, unless the history is the card's", () => {
    const shown = history();
    const { unmount } = render(<Page history={shown} />);
    fireEvent.keyDown(screen.getByRole("button", { name: "In the card" }), {
      key: "z",
      ctrlKey: true,
    });
    expect(shown.undo).not.toHaveBeenCalled();
    unmount();
    render(<Page history={shown} dialogs />);
    fireEvent.keyDown(screen.getByRole("button", { name: "In the card" }), {
      key: "z",
      ctrlKey: true,
    });
    expect(shown.undo).toHaveBeenCalledOnce();
  });

  it("wait while something is on its way that would land as a step of its own", () => {
    const shown = history();
    render(<Page history={shown} disabled />);
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
    expect(shown.undo).not.toHaveBeenCalled();
  });
});
