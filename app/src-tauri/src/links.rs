//! Pages Mado opens in the browser. The window can't open addresses itself: it asks for the
//! downloads page by name, or for a web page by its address (an AI model's or a tool's official
//! page), which is opened only when it's an http or https address, so the window can never open
//! a file or a program this way.

use tauri::{AppHandle, Url};
use tauri_plugin_opener::OpenerExt;

/// Every released version, newest first, with what changed and its installer.
/// Built by scripts/downloads-page.mjs; see docs/releasing.md.
pub const DOWNLOADS_PAGE: &str = "https://frankgrobbelaar.github.io/mado/";

/// Opens the downloads page in the default browser.
#[tauri::command]
pub fn open_downloads_page(app: AppHandle) -> Result<(), String> {
    app.opener()
        .open_url(DOWNLOADS_PAGE, None::<&str>)
        .map_err(|error| error.to_string())
}

/// Opens a web page in the default browser: an AI model's or a tool's official page, as
/// Settings › AI and tools lists them.
#[tauri::command]
pub fn open_link(app: AppHandle, url: String) -> Result<(), String> {
    let page = web_page(&url)?;
    app.opener()
        .open_url(page, None::<&str>)
        .map_err(|error| error.to_string())
}

/// The address as the browser is given it, when it's a web page's: http or https, with a host.
/// Anything else (a file, a program, another app's link) is refused with a sentence.
fn web_page(url: &str) -> Result<String, String> {
    let refused = || format!("Mado opens only web pages in the browser, and {url} isn't one.");
    let parsed = Url::parse(url).map_err(|_| refused())?;
    let web = matches!(parsed.scheme(), "http" | "https");
    if !web || parsed.host_str().is_none_or(str::is_empty) {
        return Err(refused());
    }
    Ok(parsed.into())
}

#[cfg(test)]
mod tests {
    use super::{DOWNLOADS_PAGE, web_page};

    #[test]
    fn the_downloads_page_is_mados_own_secure_site() {
        assert!(DOWNLOADS_PAGE.starts_with("https://frankgrobbelaar.github.io/mado"));
    }

    #[test]
    fn a_web_page_is_opened_as_it_is() {
        assert_eq!(
            web_page("https://github.com/xinntao/Real-ESRGAN").as_deref(),
            Ok("https://github.com/xinntao/Real-ESRGAN")
        );
        assert_eq!(
            web_page("http://www.libraw.org/").as_deref(),
            Ok("http://www.libraw.org/")
        );
    }

    #[test]
    fn anything_but_a_web_page_is_refused() {
        for address in [
            "file:///C:/Windows/notepad.exe",
            "C:\\Windows\\notepad.exe",
            "\\\\server\\share\\run.exe",
            "javascript:void(0)",
            "ms-settings:display",
            "ftp://example.com/file",
            "https://",
            "not an address",
            "",
        ] {
            let refused = web_page(address);
            assert!(refused.is_err(), "{address} was let through");
            assert!(
                refused
                    .unwrap_err()
                    .starts_with("Mado opens only web pages")
            );
        }
    }
}
