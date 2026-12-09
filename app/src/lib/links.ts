import { invoke } from "@tauri-apps/api/core";

/**
 * Opens the downloads page in the browser: every version, newest first, with what changed.
 * The shell holds its address (src-tauri/src/links.rs).
 */
export function openDownloadsPage() {
  return invoke<void>("open_downloads_page");
}

/**
 * Opens a web page in the browser, such as a model's official page (Settings › AI and tools).
 * The shell opens only an http or https address (src-tauri/src/links.rs) and refuses the rest.
 */
export function openLink(url: string) {
  return invoke<void>("open_link", { url });
}
