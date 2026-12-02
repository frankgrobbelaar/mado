import { ChevronLeft, ChevronRight, Monitor } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { EngineProblem } from "@/components/engine-problem";
import { HeartButton } from "@/components/heart";
import { RawReaderNote, useRawReader } from "@/components/raw-reader";
import { useStatusNote } from "@/components/shell/status-note";
import { Loading, Skeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { UndoButtons, useUndoKeys } from "@/components/undo";
import { DeleteDialog } from "@/features/deleting/delete-dialog";
import { PicturePeople } from "@/features/people/picture-people";
import {
  type DepthRead,
  type DepthStep,
  type Edit,
  type EditingPlaces,
  type EditStep,
  EngineError,
  type FixStep,
  type GainMap,
  type Job,
  type LookStep,
  type PaintStep,
  type Part,
  type PictureDetails,
  type Place,
  type Plan,
  type Quality,
  type Recipe,
  type RestoreStep,
  type Scratches,
  type SizeStep,
  type Stroke,
  shownFrom,
  shownQuery,
  useDepthRead,
  useEdit,
  useFolders,
  useLooks,
  useMarkDamaged,
  useNeighbours,
  usePc,
  usePerson,
  usePicture,
  usePictureJobs,
  usePlan,
  useReadAgain,
  useScratches,
  useSizes,
  useStyles,
  useTools,
} from "@/lib/engine";
import { showInFolder, useExplorer } from "@/lib/explorer";
import { madeWith, size, split, stem, takenOn } from "@/lib/format";
import { type How, type Step, type Undoable, useHistory } from "@/lib/history";
import { useSettled } from "@/lib/settled";
import { cn } from "@/lib/utils";
import { CaptionLine } from "./caption";
import { type Choices, carried, FIRST, forVersion, said, withoutGone } from "./choices";
import { DEPTH_MODEL, hasDepth, readsDepth, withDepth } from "./depth";
import { DepthStage, MotionStage } from "./depth-stage";
import { type DepthMode, DepthTab } from "./depth-tab";
import { EditStage, type EditTool } from "./edit-stage";
import { type Backing, EditTab } from "./edit-tab";
import { bare, NOTHING, tooBig, UNPICKED, usePicking } from "./editing";
import { FixStage } from "./fix-stage";
import { FixTab } from "./fix-tab";
import { fixed, hasFix, NO_FIX } from "./fixes";
import { LooksStage } from "./looks-stage";
import { changes, OnlyOnAPart, ORIGINAL, TOUCHES } from "./looks-tab";
import { MOTION_START, type MotionChoices, type MotionMaker, useMotionMaker } from "./motion";
import { NeighbourStrip } from "./neighbour-strip";
import { LookOnly, WhereItLives } from "./outside";
import { networkOf, painted, styleName } from "./painting";
import {
  hasRestore,
  RESTORE_MODELS,
  restored,
  restoreModels,
  SCRATCH_BRUSH,
  SCRATCH_STROKES,
} from "./restore";
import { SaveHeld } from "./save-section";
import { ScratchStage } from "./scratch-stage";
import { SizeStage } from "./size-stage";
import { sizeName } from "./size-tab";
import { Stage, type Zoom } from "./stage";
import { StylesSection } from "./styles-section";
import { isTool, type Tool, ToolsColumn } from "./tools-column";

// Controls that keep the arrow keys to themselves.
const CONTROLS =
  "input, textarea, select, [role='group'], [role='radiogroup'], [role='dialog'], [role='slider'], [role='tablist']";
const NOT_HERE = "That picture isn't in your library any more.";
const DELETED =
  "You deleted that picture: it waits in quarantine for 30 days, and History puts it back.";
const OWN = "/pictures/"; // the address of a picture's page from outside the library
const AS_IT_IS: Recipe = { edit: null, size: null, look: null }; // saved as it is: nothing made
const HOLD_KEY = "\\"; // held down, it shows the original, as "Hold to see the original" does

const ZOOMS = [
  { value: "fit", label: "Fit" },
  { value: "100", label: "100%" },
  { value: "400", label: "400%" },
] as const;

/**
 * A picture's page, opened from the Library, or from anywhere (dropped, picked, pasted, from File
 * Explorer), in the library or not: the picture large, its facts, and its tools' column. One from
 * outside the library shows where it lives in place of the breadcrumb, with "Add its folder to
 * the library", and has no neighbours; one in a quarantine is opened to look at only. On the Size
 * tab: fitted or at 100% or 400%, the strip of its neighbours in the list it
 * came from (the arrow keys go along it), and with a size chosen the picture as it'd be made: its
 * shape over it, and before and after at full detail when zoomed in. On the Looks tab, as
 * Picture-Looks draws it: the picture with its look, on the whole picture or only a part, and
 * "Hold to see the original". On the Edit tab, as Picture-Edit draws it: parts picked with a
 * click, then erased, cut out, given a look or blurred behind; a brush for what clicking can't
 * pick; and the subject cut out without a click. On the Fix tab: before and after its fixes,
 * fitted or at 100% or 400%, the line between them dragged. What the four tabs set together is one
 * recipe, made by one Save.
 */
export function PicturePage() {
  const id = Number(useParams().id);
  const [query] = useSearchParams();
  const shown = useMemo(() => shownFrom(query), [query]);
  const context = shownQuery(shown);
  const picture = usePicture(id);
  const neighbours = useNeighbours(id, shown);
  const folders = useFolders();
  const navigate = useNavigate();
  const [zoom, setZoom] = useState<Zoom>("fit");
  const [tool, setTool] = useState<Tool>("size");
  const looks = useLooks();
  const styles = useStyles();
  const sizes = useSizes();
  // Every choice that changes what Save makes, on every tab, is a step of the page's one history
  // (choices.ts): Undo and Redo in the header, Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z.
  const history = useHistory<Choices>(FIRST, {
    describe: (before, after) =>
      said(before, after, {
        look: (each) =>
          [...(looks.data?.looks ?? []), ...(looks.data?.yours ?? [])].find(
            (one) => one.id === each,
          )?.name ?? "",
        size: (each) => sizeName(each, sizes.data),
        style: (step) => styleName(step, styles.data),
      }),
  });
  const choices = history.value;
  const { sized, look, paint, pictureStyle, edits, editedOn, strokes, fix, restore, checking } =
    choices;
  const depth = choices.depth;
  const [pointed, setPointed] = useState<LookStep | null>(null);
  const [pointedPaint, setPointedPaint] = useState<PaintStep | null>(null);
  const [held, setHeld] = useState(false);
  const [editedSince, setEditedSince] = useState<number | null>(null);
  const [editTool, setEditTool] = useState<EditTool>("select");
  const [brush, setBrush] = useState(0.04);
  const [eraseQuality, setEraseQuality] = useState<Quality>("fast");
  const [cutQuality, setCutQuality] = useState<Quality>("fast");
  const [backing, setBacking] = useState<Backing>({ behind: "nothing", colour: "#ffffff" });
  const [restoredSince, setRestoredSince] = useState<number | null>(null);
  const [scratchBrush, setScratchBrush] = useState<number>(SCRATCH_BRUSH.first);
  const [restoreNote, setRestoreNote] = useState<string | null>(null);
  const [depthMode, setDepthMode] = useState<DepthMode>("picture");
  const [motion, setMotion] = useState<MotionChoices>(MOTION_START);
  const [smeared, setSmeared] = useState(false);
  const [letGo, setLetGo] = useState<string | null>(null);
  const [shownFor, setShownFor] = useState(id);
  // The render another picture opens in: what's read of the last one says nothing of this one.
  const switching = shownFor !== id;
  // The picture's version the choices were last made for, and the looks and styles they were
  // last checked against.
  const [readVersion, setReadVersion] = useState<string | null>(null);
  const [checkedAgainst, setCheckedAgainst] = useState<[unknown, unknown]>([null, null]);
  const [deleting, setDeleting] = useState(false);
  const location = useLocation();
  const opened = location.state as { fresh?: boolean } | null;
  const own = location.pathname.startsWith(OWN);
  if (shownFor !== id) {
    // Another picture: its history starts afresh from what carries over (the size, the look and
    // the style), so Undo never reaches back into the last picture's choices.
    setShownFor(id);
    setPointed(null);
    setPointedPaint(null);
    setEditedSince(null);
    setSmeared(false);
    setLetGo(null);
    setRestoredSince(null);
    setRestoreNote(null);
    setReadVersion(null);
    setDeleting(false);
    history.reset(carried(choices, Boolean(opened?.fresh)));
  }
  const jobs = usePictureJobs(id);
  // Once its Save is done, the picture is asked for again: one from outside the library, which
  // no scan looks after, may have been replaced.
  const latestJob = jobs.data?.[0];
  const jobSeen = useRef<string | null>(null);
  const refetchPicture = picture.refetch;
  useEffect(() => {
    const now = latestJob ? `${latestJob.id}:${latestJob.state}` : null;
    const before = jobSeen.current;
    jobSeen.current = now;
    if (latestJob?.state === "done" && before !== null && before !== now) void refetchPicture();
  }, [latestJob, refetchPicture]);
  const version = picture.data?.version ?? "";
  // The picture shown, as it is now: an edit coming back for another is let go.
  const shownNow = useRef("");
  shownNow.current = `${id}|${version}`;
  // When the edits and restoring began, so a Save in the original's place asked for since is
  // known to hold them.
  if (edits.length > 0 && editedSince === null) setEditedSince(Date.now());
  if (edits.length === 0 && editedSince !== null) setEditedSince(null);
  if (hasRestore(restore) && restoredSince === null) setRestoredSince(Date.now());
  if (!hasRestore(restore) && restoredSince !== null) setRestoredSince(null);
  // A picture whose file changed: what was made on what it was can't come back, in any step of
  // the history. Edits made on it are let go (when it was Mado's own Save in the original's place
  // they're in it now, so quietly); restoring's colour goes on with it as it is, while scratches'
  // strokes, painted on what it was, go, the scratches found again and the mask to check again
  // (Mado's own Save in its place holds the restoring, so it goes quietly, as edits do).
  if (!switching && picture.data && picture.data.version !== readVersion) {
    const now = picture.data.version;
    setReadVersion(now);
    if (readVersion !== null) {
      const job = jobs.data?.[0];
      const inPlace = savedInPlace(job, restoredSince);
      if (editedOn !== null && editedOn !== now) {
        setSmeared(false);
        setLetGo(
          savedInPlace(job, editedSince)
            ? null
            : `${picture.data.name} changed since Mado read it, so your edits were let go. Start again with it as it is now.`,
        );
      }
      if (hasRestore(restore) && restore.version !== null && restore.version !== now) {
        setRestoreNote(
          !inPlace && restore.scratches
            ? `${picture.data.name} changed since Mado found its scratches, so they were found again on it as it is now: check the mask again.`
            : null,
        );
      }
      history.rewrite((each) => forVersion(each, now, { inPlace }));
    }
  }
  // A look or a style of the owner's deleted meanwhile can't come back: every step naming one has
  // the picture without it, so Undo and Redo never ask for what isn't there.
  if (checkedAgainst[0] !== looks.data || checkedAgainst[1] !== styles.data) {
    setCheckedAgainst([looks.data, styles.data]);
    const known = {
      looks: looks.data
        ? new Set([...looks.data.looks, ...looks.data.yours].map((each) => each.id))
        : null,
      styles: styles.data
        ? new Set(
            [...styles.data.painters, ...styles.data.classics, ...styles.data.yours].map(
              (each) => each.id,
            ),
          )
        : null,
    };
    if (known.looks || known.styles) history.rewrite((each) => withoutGone(each, known));
  }

  /** A choice made on the tab open: a step of the page's history. */
  function choose(part: Partial<Choices> | ((was: Choices) => Partial<Choices>), how: How = {}) {
    history.set((was) => ({ ...was, ...(typeof part === "function" ? part(was) : part) }), {
      where: tool,
      ...how,
    });
  }
  // What's picked is a step too (the Edit tab's for its next edit, the Looks tab's for the parts
  // its look goes on); none picked is none, whatever it was picked on. The outline drawn again for
  // different edits is no one's choice, so it isn't a step.
  const picking = usePicking(id, version, edits, {
    keyedByEdits: true,
    held: choices.editPicked,
    onHeld: (next, why) => {
      const held = next.picked.parts.length ? next : UNPICKED;
      if (why === "refresh") history.quietly((was) => ({ ...was, editPicked: held }));
      else choose(() => ({ editPicked: held }), { where: "edit", merge: null });
    },
  });
  const lookPicking = usePicking(id, version, edits, {
    keyedByEdits: false,
    held: choices.lookPicked,
    onHeld: (next, why) => {
      const held = next.picked.parts.length ? next : UNPICKED;
      if (why === "refresh") history.quietly((was) => ({ ...was, lookPicked: held }));
      else
        choose(() => ({ lookPicked: held }), {
          where: why === "adopt" ? "edit" : "looks",
          merge: null,
          ...(why === "adopt" ? { label: "A look on the parts picked" } : {}),
        });
    },
  });
  const editing = useEdit();
  // The plan follows the look, the fixes and the style once they stop changing (a strength being
  // dragged).
  const settled = useSettled(look, 300);
  const settledFix = useSettled(fix, 300);
  const settledPaint = useSettled(paint, 300);
  const settledDepth = useSettled(depth, 300);
  const settledRestore = useSettled(restore, 300);
  const settling =
    settled !== look ||
    settledFix !== fix ||
    settledPaint !== paint ||
    settledDepth !== depth ||
    settledRestore !== restore;
  // A picture opened next starts with no fixes: the last one's, still settling, never reach it.
  const fixStep = hasFix(fix) && hasFix(settledFix) ? settledFix : null;
  const restoreStep = hasRestore(restore) && hasRestore(settledRestore) ? settledRestore : null;
  const depthStep = hasDepth(depth) && hasDepth(settledDepth) ? settledDepth : null;
  const ready = picture.data?.state === "ready";
  const lookParts = bare(lookPicking.picked.parts);
  const looked = changes(settled)
    ? lookParts.length
      ? { ...settled, parts: lookParts }
      : settled
    : null;
  // The style goes on the parts the look does ("Only on a part" is the Looks tab's); none chosen
  // goes at once, as the fixes do.
  const paintStep = paint ? painted(settledPaint, lookParts) : null;
  const editStep: EditStep | null = edits.length ? { version: editedOn ?? version, edits } : null;
  // Parts a look or a style goes on are tied to the picture as it is, as edits are: a Save that
  // finds it changed saves nothing.
  const onParts = Boolean(looked?.parts?.length || paintStep?.parts?.length);
  const recipeEdit = editStep ?? (onParts ? { version, edits: [] } : null);
  // Nothing chosen is still something to save: the picture as it is, in the format picked (one
  // waiting in a quarantine is only looked at).
  const recipe: Recipe | null =
    ready && (sized || looked || editStep || fixStep || paintStep || depthStep || restoreStep)
      ? restored(
          withDepth(
            fixed({ edit: recipeEdit, size: sized, paint: paintStep, look: looked }, fixStep),
            depthStep,
          ),
          restoreStep,
        )
      : ready && picture.data && !picture.data.aside
        ? AS_IT_IS
        : null;
  const depthing = tool === "depth";
  const depthRead = useDepthRead(
    id,
    depthing && ready ? { version: editedOn ?? version, edits } : null,
  );
  // Kept whatever tab is open: only another picture, or this one changed, lets a 3D photo go.
  const maker = useMotionMaker(
    ready && picture.data ? { id, version: editedOn ?? version } : null,
    edits,
  );
  const tools = useTools();
  const detector = tools.data?.find((each) => each.id === RESTORE_MODELS.detector);
  // What the detector finds, while scratches are on: the stage's mask, the Fix tab's words.
  const scratches = useScratches(
    id,
    ready && restore.scratches && detector?.state === "ready"
      ? { version: editedOn ?? version, edits }
      : null,
  );
  // Restoring as the other tabs' previews show it: once its models are here, and not while its
  // mask is being checked (nothing is filled till then).
  const restoreReady =
    restoreStep !== null &&
    !checking &&
    restoreModels(restoreStep).every(
      (model) => tools.data?.find((each) => each.id === model)?.state === "ready",
    );
  const shownRestore = restoreReady ? restoreStep : null;
  // The scratches' mask is filled only once it's been seen: every tab's Save waits till then (once
  // the detector is here to find them; till then the Fix tab says it waits for its download).
  const unchecked =
    checking && restore.scratches && detector?.state === "ready"
      ? "Save waits till you've checked the scratches' mask on the Fix tab."
      : null;
  const depthModel = tools.data?.find((each) => each.id === DEPTH_MODEL);
  const depthWaiting =
    depthModel && depthModel.state !== "ready" && readsDepth(depth)
      ? `After shows once ${depthModel.name} is downloaded`
      : null;
  const big = picture.data ? tooBig(picture.data) : null;
  const places = usePc().data?.editing;
  const plan = usePlan(id, recipe);
  // What the steps chosen make: never the plan for the picture as it is, still there for a moment
  // as a newly chosen step's plan comes.
  const madePlan = plan.data && !plan.data.asIs ? plan.data : null;
  const parts = picking.picked.parts.length;
  useStatusNote(
    tool === "edit" && parts > 0
      ? `${parts} ${parts === 1 ? "part" : "parts"} picked`
      : tool === "looks" && lookPicking.picked.read !== null && lookParts.length > 0
        ? `${lookParts.length === 1 ? "Part" : "Parts"} picked in ${lookPicking.picked.read.toFixed(1)} s`
        : null,
  );
  // The parts a look goes on, picked on the picture as its edits leave it: drawn again once
  // the edits change.
  const editsKey = JSON.stringify(edits);
  const drawnFor = useRef(editsKey);
  useEffect(() => {
    if (drawnFor.current === editsKey) return;
    drawnFor.current = editsKey;
    lookPicking.refresh();
  });

  /** Restoring changed, on the Fix tab. */
  function changeRestore(step: RestoreStep) {
    choose({ restore: step });
  }

  /** Another tab chosen: not a step. The scratches' mask is the Fix tab's own: leaving it counts
   * as checked, so the other tabs show the picture as Save makes it, its scratches filled. A mask
   * found again while another tab was open waits to be seen there. */
  function chooseTool(next: Tool) {
    setTool(next);
    if (tool === "fix" && next !== "fix") {
      history.quietly((was) => (was.checking ? { ...was, checking: false } : was));
    }
  }

  /** A step undone or redone. One made on another tab shows that tab, so the owner sees what
   * changed rather than have what Save makes change out of sight; what was said of the last edit
   * or the scratches is let go. */
  function moved(step: Step | null) {
    if (!step) return;
    setSmeared(false);
    setLetGo(null);
    setRestoreNote(null);
    editing.reset();
    if (step.where && step.where !== tool && isTool(step.where)) chooseTool(step.where);
  }
  const undoable: Undoable = {
    ...history,
    undo: () => moved(history.undone()),
    redo: () => moved(history.redone()),
  };
  // Undo and Redo wait while an edit is being made or parts are being picked: what comes back is
  // a step of its own, and would land on the page as it was undone.
  const waiting = editing.isPending || picking.pending || lookPicking.pending;
  useUndoKeys(undoable, { disabled: waiting || !picture.data || picture.data.aside });

  /** An edit made, the next step of the picture's recipe; the previews show it once it's made.
   * One that comes back once another picture is open, or this one changed, was made on what's
   * gone: it's let go. The parts it was made from go with it (undoing it brings them back). */
  function apply(edit: Edit, replacing = false) {
    const all = replacing ? [...edits.slice(0, -1), edit] : [...edits, edit];
    const on = editedOn ?? version;
    const madeOn = `${id}|${on}`;
    setSmeared(false);
    editing.mutate(
      { path: `/pictures/${id}/edit`, body: { version: on, edits: all } },
      {
        onSuccess: (facts) => {
          if (shownNow.current !== madeOn) return;
          choose(
            (was) => ({
              edits: all,
              editedOn: on,
              editPicked: UNPICKED,
              strokes: edit.kind === "erase" && edit.strokes.length ? [] : was.strokes,
            }),
            { where: "edit", merge: null },
          );
          setLetGo(null);
          setSmeared(facts.smeared);
        },
      },
    );
  }

  /** Every edit, part picked and stroke let go, as one step Undo takes back. */
  function startAgain() {
    choose(
      { edits: [], editedOn: null, strokes: [], editPicked: UNPICKED },
      { label: "Start again" },
    );
    setSmeared(false);
    picking.cancel();
    editing.reset();
  }
  const to = (other: number) => `/library/pictures/${other}${context ? `?${context}` : ""}`;
  const previous = neighbours.data?.before.at(-1);
  const next = neighbours.data?.after[0];

  // On the Size tab, the arrow keys go to the picture before and after, unless they're moving
  // round a control; the Looks tab, as its board draws it, has no neighbours.
  useEffect(() => {
    if (tool !== "size") return;
    function go(event: KeyboardEvent) {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.closest(CONTROLS)) return;
      const other = event.key === "ArrowLeft" ? previous : event.key === "ArrowRight" ? next : null;
      if (!other) return;
      event.preventDefault();
      void navigate(`/library/pictures/${other.id}${context ? `?${context}` : ""}`, {
        replace: true,
      });
    }
    window.addEventListener("keydown", go);
    return () => window.removeEventListener("keydown", go);
  }, [tool, previous, next, navigate, context]);

  // On the Edit tab, Esc lets go of what's picked, as its board says.
  useEffect(() => {
    if (tool !== "edit") return;
    const clear = picking.clear;
    function letGo(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (event.target instanceof HTMLElement && event.target.closest("[role='dialog']")) return;
      clear();
    }
    window.addEventListener("keydown", letGo);
    return () => window.removeEventListener("keydown", letGo);
  }, [tool, picking.clear]);

  // On the Looks, Edit and Depth tabs, holding the key shows the original, as the button beside
  // the title does on Looks.
  useEffect(() => {
    if (tool !== "looks" && tool !== "edit" && tool !== "depth") return;
    function down(event: KeyboardEvent) {
      // Some keyboards type \ with AltGr, which Windows reports as Ctrl and Alt together.
      const altGr = event.getModifierState("AltGraph");
      if (event.key !== HOLD_KEY || event.metaKey) return;
      if ((event.ctrlKey || event.altKey) && !altGr) return;
      if (event.target instanceof HTMLElement && event.target.closest("input, textarea")) return;
      event.preventDefault();
      setHeld(true);
    }
    function up(event: KeyboardEvent) {
      if (event.key === HOLD_KEY) setHeld(false);
    }
    const letGo = () => setHeld(false);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", letGo);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", letGo);
      setHeld(false);
    };
  }, [tool]);

  // Deleting it is the picture's own, on any tab, asked first; the Delete key does it too. Not a
  // paste (Mado's own copy, let go by itself) nor a picture in a quarantine (set aside already).
  const deletable = Boolean(
    picture.data && !picture.data.aside && !picture.data.pasted && !picture.isError,
  );
  useEffect(() => {
    if (!deletable) return;
    function asked(event: KeyboardEvent) {
      if (event.key !== "Delete" || event.defaultPrevented || event.repeat) return;
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.closest("input, textarea, select, [role='dialog'], [contenteditable='true']"))
        return;
      event.preventDefault();
      setDeleting(true);
    }
    window.addEventListener("keydown", asked);
    return () => window.removeEventListener("keydown", asked);
  }, [deletable]);
  // What this page chose for the picture and hasn't saved: deleting it lets that go.
  const unsaved = joined([
    edits.length === 1 ? "an edit" : edits.length > 1 ? `${edits.length} edits` : null,
    hasFix(fix) ? "its fixes" : null,
    hasRestore(restore) ? "restoring it" : null,
    hasDepth(depth) ? "its depth tools" : null,
  ]);

  // Not there: gone from the library (deleted by the owner, say), or from outside it, moved,
  // deleted or on a drive not connected (the engine says which).
  const deleted = picture.error instanceof EngineError && picture.error.message === DELETED;
  const gone =
    picture.error instanceof EngineError &&
    (picture.error.message === NOT_HERE || deleted || (own && picture.error.status === 404));
  const outside = picture.data?.outside ?? (own && !picture.data);
  const listed =
    shown.folder === null ? undefined : folders.data?.find((f) => f.id === shown.folder);
  const person = usePerson(shown.person ?? null).data;
  const back = shown.person
    ? (person?.name ?? "Their pictures")
    : shown.dir
      ? (shown.dir.split("/").at(-1) ?? shown.dir)
      : (listed?.name ?? "Library");
  const looking = tool === "looks";
  const undoHere = Boolean(picture.data && !picture.data.aside);
  const editingNow = tool === "edit";
  const fixing = tool === "fix";
  const editProblem = editing.isError ? editing.error.message : picking.problem;

  return (
    <div className="-mx-7 -mb-12 flex h-[calc(100vh-4.25rem)]">
      <div className="flex min-w-0 flex-1 flex-col gap-3 px-5.5 pt-4 pb-4">
        <header className="flex flex-wrap items-center gap-x-3.5 gap-y-2.5">
          {picture.data?.outside ? (
            <WhereItLives picture={picture.data} />
          ) : (
            <Button asChild size="sm" className="gap-1.5 pr-2.5 pl-1.5 font-normal">
              <Link to={outside ? "/" : `/library${context ? `?${context}` : ""}`}>
                <ChevronLeft size={16} aria-hidden="true" />
                {outside ? "Home" : back}
              </Link>
            </Button>
          )}
          <div className="flex min-w-0 flex-col gap-0.5">
            <h1 className="truncate font-semibold text-18">
              {picture.data
                ? stem(picture.data.name)
                : gone
                  ? deleted
                    ? "Deleted"
                    : outside
                      ? "Not there any more"
                      : "Not in your library"
                  : "…"}
            </h1>
            {picture.data && (
              <p
                className="font-mono text-12 text-fg-muted"
                title={hdrSaid(picture.data.gainMap) ?? undefined}
              >
                {factsOf(picture.data)}
              </p>
            )}
            {picture.data?.gainMap && !picture.data.gainMap.readable && (
              // Kept narrow, so it wraps under the name rather than push the zoom to a row of its
              // own.
              <p role="note" className="max-w-96 text-12 text-fg-faint leading-normal">
                {picture.data.gainMap.why} Mado shows and saves it as an ordinary picture.
              </p>
            )}
            {picture.data && <CaptionLine key={picture.data.id} picture={picture.data} />}
            {picture.data && !picture.data.outside && (
              <PicturePeople key={`people-${id}`} id={id} />
            )}
          </div>
          {picture.data && !picture.data.aside && !picture.isError && (
            // Its heart, and the wallpaper studio with it chosen: the picture's own, on any tab.
            <span className="flex shrink-0 gap-2">
              <HeartButton picture={picture.data} on="page" />
              <Button
                size="sm"
                aria-label="Make it a wallpaper"
                title="Make it a wallpaper"
                className="w-9 bg-transparent px-0"
                disabled={!ready}
                onClick={() => void navigate(`/wallpaper?picture=${id}`)}
              >
                <Monitor size={16} aria-hidden="true" />
              </Button>
            </span>
          )}
          {undoHere && (
            // Undo and Redo on every tab, where Picture-Edit draws Undo: what any tab chose, one
            // history for the page. Start again stays the Edit tab's.
            <span className="ml-auto flex gap-2">
              <UndoButtons history={undoable} disabled={waiting} />
              {editingNow && (
                <Button
                  size="sm"
                  className="bg-transparent font-medium"
                  disabled={
                    edits.length === 0 && picking.picked.parts.length === 0 && strokes.length === 0
                  }
                  onClick={startAgain}
                >
                  Start again
                </Button>
              )}
            </span>
          )}
          {editingNow ? null : looking ? (
            <HoldButton held={held} onHeld={setHeld} disabled={!ready} quiet={undoHere} />
          ) : (depthing && depthMode === "motion") ||
            (fixing && checking && restore.scratches) ? null : (
            <>
              <Segmented
                label="Zoom"
                value={zoom}
                options={ZOOMS}
                onChange={setZoom}
                className={cn(!undoHere && "ml-auto", "[&_button:not(:first-child)]:font-mono")}
              />
              {depthing && <HoldButton held={held} onHeld={setHeld} disabled={!ready} quiet />}
              {!outside && !fixing && !depthing && (
                <>
                  <Button
                    size="sm"
                    aria-label="Previous picture"
                    className="w-9 bg-transparent px-0"
                    disabled={!previous}
                    onClick={() => previous && void navigate(to(previous.id), { replace: true })}
                  >
                    <ChevronLeft size={16} aria-hidden="true" />
                  </Button>
                  <Button
                    size="sm"
                    aria-label="Next picture"
                    className="w-9 bg-transparent px-0"
                    disabled={!next}
                    onClick={() => next && void navigate(to(next.id), { replace: true })}
                  >
                    <ChevronRight size={16} aria-hidden="true" />
                  </Button>
                </>
              )}
            </>
          )}
        </header>

        {gone ? (
          <Gone
            back={outside ? "/" : `/library${context ? `?${context}` : ""}`}
            replaced={replacedBy(jobs.data?.[0])}
            deleted={deleted}
            outside={outside}
            why={outside && picture.error?.message !== NOT_HERE ? picture.error?.message : null}
          />
        ) : (
          <>
            <EngineProblem queries={[picture]} />
            {!picture.data && (
              <Loading label="Loading the picture" queries={[picture]}>
                <Skeleton className="h-[60vh] rounded-6" />
              </Loading>
            )}
            {picture.data && looking && (
              <LooksOnStage
                picture={picture.data}
                edit={editStep}
                restore={shownRestore}
                fix={fixStep}
                depth={depthStep}
                sized={sized}
                plan={plan.data ?? null}
                look={pointed ?? look}
                paint={pointedPaint ?? paint}
                held={held}
                outline={lookPicking.picked.outline}
                parts={lookParts}
                onPick={(x, y, alt) => big === null && lookPicking.click({ x, y, keep: !alt })}
              />
            )}
            {picture.data && editingNow && (
              <EditOnStage
                picture={picture.data}
                edit={editStep}
                tool={editTool}
                picking={picking}
                pickable={big === null}
                working={
                  editing.isPending
                    ? "Making the edit…"
                    : picking.pending
                      ? picking.picked.read === null
                        ? "Reading the picture…"
                        : "Picking…"
                      : null
                }
                workingOn={
                  editing.isPending
                    ? placeOf(
                        (editing.variables?.body as EditStep | undefined)?.edits.at(-1),
                        places,
                      )
                    : picking.pending
                      ? picking.picked.read === null
                        ? (places?.select ?? null)
                        : "processor"
                      : null
                }
                problem={letGo ?? editProblem}
                strokes={strokes}
                brush={brush}
                held={held}
                onStroke={(stroke) => choose((was) => ({ strokes: [...was.strokes, stroke] }))}
                edited={edits.length > 0}
              />
            )}
            {picture.data && fixing && checking && restore.scratches && (
              <ScratchOnStage
                picture={picture.data}
                edit={editStep}
                scratches={scratches}
                strokes={restore.scratches.strokes}
                brush={scratchBrush}
                card={(plan.data?.scratchPlace ?? plan.data?.place) === "card"}
                note={restoreNote}
                onStroke={(stroke) => {
                  const kept = restore.scratches?.strokes ?? [];
                  if (kept.length >= SCRATCH_STROKES) {
                    setRestoreNote(
                      "That's as many strokes as Mado keeps: fill them in, or clear what you painted and use a bigger brush.",
                    );
                    return;
                  }
                  changeRestore({
                    ...restore,
                    version: picture.data?.version ?? version,
                    scratches: { strokes: [...kept, stroke] },
                  });
                  setRestoreNote(null);
                }}
              />
            )}
            {picture.data && fixing && !(checking && restore.scratches) && (
              <FixOnStage
                picture={picture.data}
                edit={editStep}
                fix={fixStep ?? NO_FIX}
                restore={shownRestore}
                plan={fixStep || restoreStep ? madePlan : null}
                zoom={zoom}
              />
            )}
            {picture.data && depthing && (
              <DepthOnStage
                picture={picture.data}
                edit={editStep}
                restore={shownRestore}
                fix={fixStep}
                depth={depth}
                onDepth={(next) => choose({ depth: next })}
                read={depthRead.data ?? null}
                plan={depthStep ? madePlan : null}
                zoom={zoom}
                held={held}
                waiting={depthWaiting}
                mode={depthMode}
                maker={maker}
              />
            )}
            {picture.data && !looking && !editingNow && !fixing && !depthing && (
              <OnStage
                picture={picture.data}
                edit={editStep}
                restore={shownRestore}
                fix={fixStep}
                depth={depthStep}
                zoom={zoom}
                sized={sized}
                look={looked}
                paint={paintStep}
                plan={sized ? madePlan : null}
                onFocus={(focus) =>
                  choose((was) => ({ sized: was.sized && { ...was.sized, focus } }))
                }
                onDelete={deletable ? () => setDeleting(true) : undefined}
              />
            )}
          </>
        )}

        {picture.data &&
          !outside &&
          neighbours.data &&
          !looking &&
          !editingNow &&
          !fixing &&
          !depthing && (
            <NeighbourStrip
              label={`Pictures in ${back === "Library" ? "your library" : back}`}
              current={picture.data}
              before={neighbours.data.before}
              after={neighbours.data.after}
              to={to}
            />
          )}
      </div>
      {picture.data && deleting && (
        <DeleteDialog
          pictures={[{ id, version: picture.data.version }]}
          unsaved={unsaved}
          onClose={() => setDeleting(false)}
          onDone={(change, plan, partners) => {
            if (change.done === 0) return; // it stayed: the note at the window's foot says why
            // On to the next picture in its list (not one deleted with it), else back to the list.
            const went = new Set(partners ? plan.partnerNames : []);
            const after = neighbours.data?.after ?? [];
            const before = [...(neighbours.data?.before ?? [])].reverse();
            const other = outside
              ? undefined
              : [...after, ...before].find((each) => each.id !== id && !went.has(each.name));
            const list = outside ? "/" : `/library${context ? `?${context}` : ""}`;
            void navigate(other ? to(other.id) : list, { replace: true });
          }}
        />
      )}
      {picture.data?.aside && <LookOnly />}
      {picture.data && !picture.data.aside && (
        <SaveHeld.Provider value={unchecked}>
          <ToolsColumn
            picture={picture.data}
            tool={tool}
            onTool={chooseTool}
            size={sized}
            onSize={(next) => choose({ sized: next })}
            look={look}
            onLook={(next) => choose({ look: next })}
            onPoint={setPointed}
            recipe={recipe}
            plan={plan}
            settling={settling}
            edited={editStep}
            fixed={fixStep}
            restored={shownRestore}
            styles={
              <StylesSection
                picture={picture.data}
                edit={editStep}
                restore={shownRestore}
                paint={paint}
                onPaint={(next) => choose({ paint: next })}
                onPoint={setPointedPaint}
                chosen={pictureStyle}
                onChosen={(next) => choose({ pictureStyle: next })}
                plan={plan.isPlaceholderData ? null : (plan.data ?? null)}
              />
            }
            part={
              <OnlyOnAPart
                parts={lookPicking.picked.parts}
                pending={lookPicking.pending}
                problem={lookPicking.problem}
                tooBig={big}
                onSize={() => chooseTool("size")}
                onRemove={lookPicking.remove}
                onWhole={lookPicking.clear}
              />
            }
            depthed={depthStep}
            depth={
              <DepthTab
                picture={picture.data}
                depth={depth}
                onDepth={(next) => choose({ depth: next })}
                mode={depthMode}
                onMode={setDepthMode}
                read={depthRead.data ?? null}
                readProblem={depthRead.isError ? depthRead.error.message : null}
                recipe={recipe}
                plan={plan.isPlaceholderData ? null : (plan.data ?? null)}
                settling={settling}
                choices={motion}
                onChoices={setMotion}
                maker={maker}
              />
            }
            fix={
              <FixTab
                picture={picture.data}
                fix={fix}
                onFix={(next) => choose({ fix: next })}
                restore={restore}
                onRestore={changeRestore}
                checking={checking}
                onChecking={(next) => choose({ checking: next })}
                scratches={scratches}
                brush={scratchBrush}
                onBrush={setScratchBrush}
                recipe={recipe}
                plan={plan.isPlaceholderData ? null : (plan.data ?? null)}
                settling={settling}
                onSize={() => chooseTool("size")}
              />
            }
            edit={
              <EditTab
                picture={picture.data}
                edit={editStep}
                tooBig={big}
                onSize={() => chooseTool("size")}
                tool={editTool}
                onTool={setEditTool}
                picked={picking.picked}
                onRemove={picking.remove}
                onStep={picking.step}
                edits={edits}
                applying={editing.isPending}
                problem={editProblem}
                onApply={(edit) => apply(edit)}
                smeared={smeared}
                onBest={() => {
                  const last = edits.at(-1);
                  if (last?.kind !== "erase") return;
                  setEraseQuality("best");
                  apply({ ...last, quality: "best" }, true);
                }}
                onLook={() => {
                  lookPicking.adopt(picking.picked);
                  chooseTool("looks");
                }}
                quality={eraseQuality}
                onQuality={setEraseQuality}
                backing={backing}
                onBacking={setBacking}
                brush={brush}
                onBrush={setBrush}
                strokes={strokes}
                onClearBrush={() => choose({ strokes: [] })}
                cutQuality={cutQuality}
                onCutQuality={setCutQuality}
                recipe={recipe}
                plan={plan.isPlaceholderData ? null : (plan.data ?? null)}
                settling={settling}
              />
            }
          />
        </SaveHeld.Provider>
      )}
    </div>
  );
}

/** "HEIC · 4032 × 3024 · 3.1 MB · 12 Nov 2026, 18:42"; an HDR photo's "JPEG · HDR · …". */
function factsOf(picture: PictureDetails): string {
  const parts = [
    picture.format ?? "",
    picture.gainMap?.readable ? "HDR" : "",
    picture.width && picture.height ? `${picture.width} × ${picture.height}` : "",
    size(picture.size),
    takenOn(picture.takenAt),
  ];
  return parts.filter(Boolean).join(" · ");
}

/** What an HDR photo's gain map says, in a sentence: how much brighter it goes on an HDR
 * screen, and that Mado keeps it. */
function hdrSaid(gainMap: GainMap | null): string | null {
  if (!gainMap?.readable || gainMap.stops === null) return null;
  const stops = Number(gainMap.stops.toFixed(1));
  const times = Math.round(2 ** gainMap.stops * 10) / 10;
  return `An HDR photo: on an HDR screen it goes up to ${stops} ${stops === 1 ? "stop" : "stops"} (${times} times) brighter. Mado keeps its gain map through every tool, in JPEG and AVIF.`;
}

/** "Hold to see the original", as the Looks board draws it: the picture without its look while
 * it's held down, by the pointer, Space or Enter (and the \ key, anywhere on the tab). `quiet`:
 * beside the zoom, not pushed to the header's end. */
function HoldButton(props: {
  held: boolean;
  onHeld: (held: boolean) => void;
  disabled: boolean;
  quiet?: boolean;
}) {
  const { onHeld } = props;
  return (
    <Button
      size="sm"
      aria-pressed={props.held}
      aria-keyshortcuts="Backslash"
      title="Or hold the \ key"
      disabled={props.disabled}
      className={cn("touch-none select-none font-medium", !props.quiet && "ml-auto")}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        onHeld(true);
      }}
      onPointerUp={() => onHeld(false)}
      onPointerCancel={() => onHeld(false)}
      onLostPointerCapture={() => onHeld(false)}
      onKeyDown={(event) => {
        if (event.key !== " " && event.key !== "Enter") return;
        event.preventDefault();
        onHeld(true);
      }}
      onKeyUp={(event) => {
        if (event.key === " " || event.key === "Enter") onHeld(false);
      }}
      onBlur={() => onHeld(false)}
    >
      Hold to see the original
    </Button>
  );
}

/** The picture with its look, and the line under it the Looks board draws; or, for one that
 * can't be shown, why, in its place. */
function LooksOnStage(props: {
  picture: PictureDetails;
  edit: EditStep | null;
  restore: RestoreStep | null;
  fix: FixStep | null;
  depth: DepthStep | null;
  sized: SizeStep | null;
  plan: Plan | null;
  look: LookStep;
  /** The painting style shown: the one pointed at, or the one picked; null for none. */
  paint: PaintStep | null;
  held: boolean;
  /** Round the parts the look goes on, as fractions of the picture (×1000). */
  outline: string;
  parts: Part[];
  onPick: (x: number, y: number, alt: boolean) => void;
}) {
  const { picture, plan, look } = props;
  const looks = useLooks();
  const styles = useStyles();
  const tools = useTools();
  const paint = painted(props.paint, props.parts);
  // A style whose network is still to download shows once it's here: till then, the picture
  // without it, and why.
  const network = paint ? networkOf(paint, styles.data) : null;
  const fetching = tools.data?.find((each) => each.id === network && each.state !== "ready");
  const explorer = useExplorer();
  if (picture.state !== "ready") {
    return (
      <Unshown
        picture={picture}
        onShow={() => explorer.run(() => showInFolder(picture.path))}
        problem={explorer.problem}
      >
        {null}
      </Unshown>
    );
  }
  const all = [...(looks.data?.looks ?? []), ...(looks.data?.yours ?? [])];
  const name = all.find((each) => each.id === look.look)?.name ?? "";
  const touched = TOUCHES.filter((touch) => look.touches[touch.name] > 0)
    .map((touch) => touch.label.toLowerCase())
    .join(", ");
  // The style first, as it's made before the look: "After Monet · 80% · Warm film · 60%".
  const style = paint
    ? `${styleName(paint, styles.data)} · ${Math.round(paint.strength * 100)}%`
    : "";
  const label = [
    style,
    look.look === ORIGINAL
      ? style
        ? ""
        : "Original"
      : `${name} · ${Math.round(look.strength * 100)}%`,
    touched,
    props.parts.length > 0 ? `only on ${props.parts.length === 1 ? "a part" : "parts"}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
  // A size shown as the plan decided it, so the picture shown is the one Save makes.
  const decided =
    props.sized && plan
      ? {
          ...props.sized,
          kind: props.sized.kind ?? plan.kind,
          quality: props.sized.quality ?? plan.quality,
          focus: props.sized.focus ?? plan.focus,
        }
      : null;
  return (
    <>
      <LooksStage
        picture={picture}
        edit={props.edit}
        restore={props.restore}
        fix={props.fix}
        depth={props.depth}
        size={decided}
        plan={decided ? plan : null}
        look={changes(look) ? (props.parts.length ? { ...look, parts: props.parts } : look) : null}
        paint={fetching ? null : paint}
        paintPlace={plan?.paintPlace ?? null}
        paintWaits={
          fetching
            ? `The style shows once ${fetching.name} is downloaded, under Painting styles`
            : null
        }
        label={label}
        held={props.held}
        outline={props.outline}
        onPick={props.onPick}
      />
      <p className="flex flex-wrap gap-x-4.5 gap-y-1 text-13 text-fg-muted">
        <span>Every look and style is shown on this picture as you go through them</span>
        <span>Nothing changes until you save</span>
      </p>
    </>
  );
}

/** The picture on the Edit tab, and the line under it, as Picture-Edit draws them: or, for one
 * that can't be shown, why, in its place. */
function EditOnStage(props: {
  picture: PictureDetails;
  edit: EditStep | null;
  tool: EditTool;
  picking: ReturnType<typeof usePicking>;
  /** Parts can be picked: not on a picture too big to edit. */
  pickable: boolean;
  working: string | null;
  workingOn: Place | null;
  problem: string | null;
  strokes: Stroke[];
  brush: number;
  held: boolean;
  edited: boolean;
  onStroke: (stroke: Stroke) => void;
}) {
  const { picture, picking, tool } = props;
  const explorer = useExplorer();
  if (picture.state !== "ready") {
    return (
      <Unshown
        picture={picture}
        onShow={() => explorer.run(() => showInFolder(picture.path))}
        problem={explorer.problem}
      >
        {null}
      </Unshown>
    );
  }
  const read = picking.picked.read;
  return (
    <>
      <EditStage
        picture={picture}
        edit={props.edit}
        tool={props.pickable ? tool : "cutout"}
        picked={picking.picked}
        working={props.working}
        workingOn={props.workingOn}
        problem={props.problem}
        strokes={props.strokes}
        brush={props.brush}
        held={props.held}
        label={props.pickable ? undefined : "Too big to edit"}
        onClick={(x, y, alt) => props.pickable && picking.click({ x, y, keep: !alt })}
        onStep={picking.step}
        onStroke={props.onStroke}
      />
      <p className="flex flex-wrap gap-x-4.5 gap-y-1 text-13 text-fg-muted">
        {tool === "select" && read !== null && (
          <span>
            Mado read the picture in <span className="font-mono text-fg">{read.toFixed(1)} s</span>
            {picking.picked.place === "processor" && " on the processor"}
            {"; every click after that is instant"}
          </span>
        )}
        {tool === "select" && props.pickable && (
          <span>Click to add · Alt-click to take away · Esc to start again</span>
        )}
        {tool === "erase" && props.pickable && (
          <span>Paint over what to erase · Alt to take away</span>
        )}
        {tool === "cutout" && props.pickable && (
          <span>Mado finds the subject itself: no click needed</span>
        )}
        {props.edited && <span>Hold \ to see the original</span>}
      </p>
    </>
  );
}

/** The picture on the Depth tab, with its depth tools, or as a 3D photo: or, for one that can't
 * be shown, why, in its place. */
function DepthOnStage(props: {
  picture: PictureDetails;
  edit: EditStep | null;
  restore: RestoreStep | null;
  fix: FixStep | null;
  depth: DepthStep;
  onDepth: (depth: DepthStep) => void;
  read: DepthRead | null;
  plan: Plan | null;
  zoom: Zoom;
  held: boolean;
  waiting: string | null;
  mode: DepthMode;
  maker: MotionMaker;
}) {
  const { picture } = props;
  const explorer = useExplorer();
  if (picture.state !== "ready") {
    return (
      <Unshown
        picture={picture}
        onShow={() => explorer.run(() => showInFolder(picture.path))}
        problem={explorer.problem}
      >
        {null}
      </Unshown>
    );
  }
  if (props.mode === "motion") return <MotionStage picture={picture} maker={props.maker} />;
  return (
    <DepthStage
      picture={picture}
      edit={props.edit}
      restore={props.restore}
      fix={props.fix}
      depth={props.depth}
      onDepth={props.onDepth}
      focus={props.read?.focus ?? null}
      plan={props.plan}
      zoom={props.zoom}
      held={props.held}
      waiting={props.waiting}
    />
  );
}

/** The picture on the Fix tab, before and after its fixes: or, for one that can't be shown, why,
 * in its place. */
function FixOnStage(props: {
  picture: PictureDetails;
  edit: EditStep | null;
  fix: FixStep;
  restore: RestoreStep | null;
  plan: Plan | null;
  zoom: Zoom;
}) {
  const { picture } = props;
  const explorer = useExplorer();
  if (picture.state !== "ready") {
    return (
      <Unshown
        picture={picture}
        onShow={() => explorer.run(() => showInFolder(picture.path))}
        problem={explorer.problem}
      >
        {null}
      </Unshown>
    );
  }
  return (
    <FixStage
      picture={picture}
      edit={props.edit}
      fix={props.fix}
      restore={props.restore}
      plan={props.plan}
      zoom={props.zoom}
    />
  );
}

/** The scratches' mask on the Fix tab, before anything is filled, and the line under it: the
 * brush paints what Mado missed, Alt takes away what isn't a scratch. */
function ScratchOnStage(props: {
  picture: PictureDetails;
  edit: EditStep | null;
  scratches: Scratches;
  strokes: Stroke[];
  brush: number;
  card: boolean;
  /** Why the strokes painted before were let go, while it says so. */
  note: string | null;
  onStroke: (stroke: Stroke) => void;
}) {
  return (
    <>
      <ScratchStage
        picture={props.picture}
        edit={props.edit}
        scratches={props.scratches}
        strokes={props.strokes}
        brush={props.brush}
        card={props.card}
        onStroke={props.onStroke}
      />
      <p className="flex flex-wrap gap-x-4.5 gap-y-1 text-13 text-fg-muted">
        {props.note ? (
          <span role="status">{props.note}</span>
        ) : (
          <span>Paint over what Mado missed · Alt to take away what isn't a scratch</span>
        )}
        <span>Nothing is filled till you say</span>
      </p>
    </>
  );
}

/** The picture, and the line under it: or, for one that can't be shown, why, in its place. With
 * a size chosen, the picture as it'd be made. */
function OnStage({
  picture,
  edit,
  restore,
  fix,
  depth,
  zoom,
  sized,
  look,
  paint,
  plan,
  onFocus,
  onDelete,
}: {
  picture: PictureDetails;
  edit: EditStep | null;
  restore: RestoreStep | null;
  fix: FixStep | null;
  depth: DepthStep | null;
  zoom: Zoom;
  sized: SizeStep | null;
  look: LookStep | null;
  paint: PaintStep | null;
  plan: Plan | null;
  onFocus: (focus: [number, number]) => void;
  /** Deleting it, asked first: last and apart among its actions (none for a paste). */
  onDelete?: () => void;
}) {
  const explorer = useExplorer();
  const navigate = useNavigate();
  const [copied, setCopied] = useState<{ text: string; problem: boolean } | null>(null);
  const show = () => explorer.run(() => showInFolder(picture.path));
  const copy = () =>
    navigator.clipboard.writeText(picture.path).then(
      () => setCopied({ text: "Copied its path.", problem: false }),
      () => setCopied({ text: "Windows didn't let Mado copy it. Try again.", problem: true }),
    );
  // From outside the library, its folder is in the header, where the breadcrumb would be; a
  // pasted picture has no folder of the owner's yet.
  const actions = (
    <span className="flex flex-wrap gap-2">
      {!picture.outside && (
        // The library's pictures nearest it, by what Mado read of each for search.
        <Button
          size="sm"
          className="font-medium"
          onClick={() => void navigate(`/library?like=${picture.id}`)}
        >
          More like this
        </Button>
      )}
      {!picture.outside && (
        <Button size="sm" className="font-medium" onClick={show}>
          Show in folder
        </Button>
      )}
      {!picture.pasted && (
        <Button variant="ghost" size="sm" className="font-medium" onClick={() => void copy()}>
          Copy path
        </Button>
      )}
      {onDelete && <DeleteButton onDelete={onDelete} />}
    </span>
  );
  if (picture.state !== "ready") {
    return (
      <Unshown picture={picture} onShow={show} problem={explorer.problem} onDelete={onDelete}>
        {null}
      </Unshown>
    );
  }
  return (
    <>
      {sized && plan ? (
        <SizeStage
          picture={picture}
          edit={edit}
          restore={restore}
          fix={fix}
          depth={depth}
          plan={plan}
          size={sized}
          look={look}
          paint={paint}
          zoom={zoom}
          onFocus={onFocus}
        />
      ) : edit ? (
        <EditStage
          picture={picture}
          edit={edit}
          tool="cutout"
          picked={NOTHING}
          working={null}
          problem={null}
          strokes={[]}
          brush={0}
          held={false}
          label="As edited"
          onClick={() => undefined}
          onStep={() => undefined}
          onStroke={() => undefined}
        />
      ) : (
        <Stage
          picture={picture}
          zoom={zoom}
          problem={(why) => (
            <Unshown picture={picture} onShow={show} problem={explorer.problem} onDelete={onDelete}>
              {why}
            </Unshown>
          )}
        />
      )}
      <div className="flex flex-wrap items-center gap-x-4.5 gap-y-1 text-13 text-fg-muted">
        {picture.camera && <span>{picture.camera}</span>}
        <span>{picture.located ? "Carries where it was taken" : "No place in it"}</span>
        {picture.pasted ? (
          <span>Kept in Mado till you save it</span>
        ) : (
          <span className="min-w-0 truncate font-mono text-12">{split(picture.path)[1]}</span>
        )}
        <span className="ml-auto">{actions}</span>
        {explorer.problem && (
          <p role="alert" className="basis-full text-12 text-broken-fg">
            {explorer.problem}
          </p>
        )}
        {copied && (
          <p
            role={copied.problem ? "alert" : "status"}
            className={cn(
              "basis-full text-12",
              copied.problem ? "text-broken-fg" : "text-fg-muted",
            )}
          >
            {copied.text}
          </p>
        )}
      </div>
    </>
  );
}

/** A picture that can't be shown, in its place: a camera RAW waiting for Mado's RAW reader, one
 * that won't open, or one Mado couldn't show (why, in the engine's words). */
/** Deleting a picture, asked first: last among a picture's own actions, apart from them. */
function DeleteButton({ onDelete }: { onDelete: () => void }) {
  return (
    <>
      <span aria-hidden="true" className="h-5 w-px self-center bg-rule" />
      <Button
        size="sm"
        className="font-medium text-danger"
        aria-keyshortcuts="Delete"
        title="Or press the Delete key"
        onClick={onDelete}
      >
        Delete…
      </Button>
    </>
  );
}

function Unshown(props: {
  picture: PictureDetails;
  onShow: () => void;
  problem: string | null;
  /** Deleting it, asked first (a picture that won't open can still go). */
  onDelete?: () => void;
  children: ReactNode;
}) {
  const read = useReadAgain();
  const mark = useMarkDamaged();
  const { picture } = props;
  const waiting = picture.state === "waiting";
  const broken = picture.state === "broken";
  // A RAW's own sentence says why best: damaged, or a camera its reader doesn't know yet.
  const rawProblem = broken && picture.raw ? picture.problem : null;
  return (
    <section
      aria-labelledby="unshown"
      className="flex min-h-60 flex-1 flex-col items-start justify-center gap-3 rounded-6 border border-edge bg-glass px-7 py-6"
    >
      <span className="flex items-start gap-3">
        {broken && (
          <span aria-hidden="true" className="status-problem mt-1 size-4 shrink-0 rounded-3" />
        )}
        <span className="flex flex-col gap-1">
          <h2 id="unshown" className="font-semibold text-15">
            <span className="font-medium font-mono">{picture.name}</span>{" "}
            {waiting ? "waits for Mado's RAW reader" : broken ? "won't open" : "can't be shown"}
          </h2>
          <span className="max-w-150 text-13 text-fg-muted leading-normal">
            {waiting &&
              "A camera RAW. Mado leaves it exactly as it is, and shows it once its reader is here."}
            {broken &&
              (rawProblem ??
                "The file is damaged or was only half copied. Mado left it exactly as it is and carried on with the others.")}
            {!waiting && !broken && props.children}
          </span>
          {broken && picture.problem && !rawProblem && (
            <span className="max-w-150 font-mono text-12 text-fg-faint">{picture.problem}</span>
          )}
        </span>
      </span>
      {waiting && <ReaderWait picture={picture} />}
      <span className="flex flex-wrap gap-2">
        <Button size="sm" className="font-medium" onClick={props.onShow}>
          Show in folder
        </Button>
        {broken && (
          <Button
            size="sm"
            className="font-medium"
            disabled={read.isPending}
            onClick={() => read.mutate({ path: `/pictures/${picture.id}/read` })}
          >
            Try again
          </Button>
        )}
        {broken && !picture.damaged && !picture.outside && (
          <Button
            size="sm"
            variant="ghost"
            disabled={mark.isPending}
            onClick={() => mark.mutate({ path: `/pictures/${picture.id}/damaged` })}
          >
            Mark as damaged
          </Button>
        )}
        {props.onDelete && <DeleteButton onDelete={props.onDelete} />}
      </span>
      {broken && picture.damaged && (
        <p className="text-12 text-fg-muted">
          Marked as damaged: Mado won't ask about it again, unless its file changes.
        </p>
      )}
      {(props.problem ??
        (read.isError ? read.error.message : mark.isError ? mark.error.message : null)) && (
        <p role="alert" className="text-12 text-broken-fg">
          {props.problem ?? read.error?.message ?? mark.error?.message}
        </p>
      )}
    </section>
  );
}

/** Mado's RAW reader on its way, for a camera RAW waiting for it: once it's here, the RAW is read
 * there and then, and its page shows it. */
function ReaderWait({ picture }: { picture: PictureDetails }) {
  const reader = useRawReader();
  const { mutate: read } = useReadAgain();
  const asked = useRef(false);
  useEffect(() => {
    if (reader?.state === "ready" && !asked.current) {
      asked.current = true;
      read({ path: `/pictures/${picture.id}/read` });
    }
  }, [reader?.state, picture.id, read]);
  return <RawReaderNote tool={reader} className="w-full max-w-150" />;
}

/** Where an edit's model runs: erasing and cutting out the subject as this PC has them; a part
 * cut out or blurred behind is refined on the processor. */
function placeOf(edit: Edit | undefined, places: EditingPlaces | undefined): Place | null {
  if (!edit || !places) return null;
  switch (edit.kind) {
    case "erase":
      return edit.quality === "best" ? places.eraseBest : places.eraseFast;
    case "subject":
      return edit.quality === "best" ? places.cutBest : places.cutFast;
    default:
      return "processor";
  }
}

/** The picture's latest job is Mado's own Save in its original's place, asked for since the
 * edits began (`since`), under way or done: what changes its file then is the edits going in. */
function savedInPlace(job: Job | undefined, since: number | null): boolean {
  if (job?.how !== "replace" || since === null) return false;
  if (Date.parse(job.queuedAt) < since - 1000) return false; // the engine's times are to the second
  if (job.state === "queued" || job.state === "running") return true;
  return job.state === "done" && job.resultName === job.name;
}

/** The job that replaced a picture with one in another format, which the library lists apart. */
function replacedBy(job: Job | undefined): Job | null {
  if (job?.how !== "replace" || job.state !== "done" || !job.resultName) return null;
  return job.resultName !== job.name ? job : null;
}

/** The picture isn't in the library any more: gone from its folder, or the folder taken out; or
 * Mado replaced it, as asked, with one in another format. One from outside the library: moved
 * or deleted, or let go after a month unopened. */
function Gone({
  back,
  replaced,
  deleted,
  outside,
  why,
}: {
  back: string;
  replaced: Job | null;
  /** The owner deleted it: it waits in quarantine, and History puts it back. */
  deleted?: boolean;
  outside: boolean;
  /** Why, in the engine's words, for one from outside: moved or deleted, or a drive away. */
  why?: string | null;
}) {
  return (
    <section className="flex min-h-60 flex-1 flex-col items-start justify-center gap-3 rounded-6 border border-dash border-dashed bg-surface px-7 py-6">
      <h2 className="font-semibold text-16">
        {replaced
          ? "Mado replaced this picture"
          : deleted
            ? "You deleted this picture"
            : outside
              ? "This picture isn't there any more"
              : "This picture isn't in your library any more"}
      </h2>
      <p className="max-w-150 text-13 text-fg-muted">
        {deleted
          ? "It waits in quarantine for 30 days, and History puts it back, as it was."
          : replaced
            ? `Mado replaced it with ${replaced.resultName}, made ${madeWith(replaced)}, as you asked. The original waits in quarantine for 30 days, and History puts it back.`
            : outside
              ? (why ??
                "It was moved or deleted since, or Mado let it go after a month unopened. Mado didn't change it: drop it on the window or paste it to open it again.")
              : "It was moved or deleted since, or its folder was taken out of the library. Mado didn't change it."}
      </p>
      <span className="flex flex-wrap gap-2">
        {replaced?.resultPicture && (
          <Button asChild size="sm" variant="primary">
            <Link to={`/library/pictures/${replaced.resultPicture.id}`}>
              Open {replaced.resultName}
            </Link>
          </Button>
        )}
        {deleted && (
          <Button asChild size="sm" variant="primary">
            <Link to="/history">Open History</Link>
          </Button>
        )}
        <Button asChild size="sm">
          <Link to={back}>{outside ? "Back to Home" : "Back to the library"}</Link>
        </Button>
      </span>
    </section>
  );
}

/** "an edit", "2 edits and its fixes", "an edit, its fixes and restoring it"; null for none. */
function joined(words: (string | null)[]): string | null {
  const said = words.filter((word): word is string => word !== null);
  if (said.length === 0) return null;
  if (said.length === 1) return said[0] ?? null;
  return `${said.slice(0, -1).join(", ")} and ${said.at(-1)}`;
}
