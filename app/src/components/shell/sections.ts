import {
  Clock,
  House,
  ImageIcon,
  type LucideIcon,
  Monitor,
  Settings,
  TextAlignStart,
} from "lucide-react";

export interface Section {
  path: string;
  label: string;
  icon: LucideIcon;
  /** At the rail's foot, apart from the places above it. */
  foot?: boolean;
}

/** The places in Mado, in rail order. More join as Mado is built. */
export const sections: Section[] = [
  { path: "/", label: "Home", icon: House },
  { path: "/library", label: "Library", icon: ImageIcon },
  { path: "/wallpaper", label: "Wallpaper", icon: Monitor },
  { path: "/queue", label: "Queue", icon: TextAlignStart },
  { path: "/history", label: "History", icon: Clock },
  { path: "/settings", label: "Settings", icon: Settings, foot: true },
];

/** Pages that sit in another's place: Many at once is made from the Library's pictures, as is
 * renaming by date taken, the recipes and watch folders feed the queue, as the boards light them,
 * the review of duplicates and bursts opens from Home's Needs you, and a picture from outside the
 * library from Home's Drop pictures here (or anywhere, from File Explorer). */
const BELONGS: Record<string, string> = {
  "/batch": "/library",
  "/rename": "/library",
  "/shrink": "/library",
  "/recipes": "/queue",
  "/duplicates": "/",
  "/pictures": "/",
};

/** The section a page sits in, whose place stays lit while it's open: its address's first part. */
export function sectionOf(pathname: string): string {
  const [, first = ""] = pathname.split("/");
  const section = `/${first}`;
  return BELONGS[section] ?? section;
}
