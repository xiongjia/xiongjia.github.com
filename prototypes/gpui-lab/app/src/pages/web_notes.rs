//! Page 8: a text page with the web-mode boundaries, so the browser build
//! explains what it cannot do where a reader would look for it.

use gpui_kit::base::v_flex;
use gpui_kit::{Context, IntoElement, ParentElement as _, Render, Styled as _, Window, div};

use crate::ui::{heading, page};

const NOTES: [&str; 7] = [
    "One code base, two hosts: the `app` crate compiles both into the native window and to WebAssembly. Only `native/` and `wasm/` differ.",
    "The browser build is single-threaded WebAssembly on stable Rust: no shared memory, no cross-origin isolation headers.",
    "There is one canvas and one top-level window. Dialogs, sheets and notifications render inside the window through GPUI Kit's Root.",
    "Fonts: the browser has no system font list. IBM Plex Sans is embedded because `.SystemUIFont` needs it; the UI is English-only, so no CJK subset is shipped.",
    "Icons: native embeds the default 101 icons, the browser fetches `icons/*.svg` from `<page origin>/static` on demand (the endpoint must be an absolute URL).",
    "Live metrics: native reads `sysinfo`, the browser synthesises numbers, so the same charts still animate.",
    "Not available in the browser: extra windows, native file dialogs, menus, clipboard access and OS notifications.",
];

pub struct WebNotesPage;

impl WebNotesPage {
    pub fn new(_window: &mut Window, _cx: &mut Context<Self>) -> Self {
        Self
    }
}

impl Render for WebNotesPage {
    fn render(&mut self, _: &mut Window, _cx: &mut Context<Self>) -> impl IntoElement {
        let mut body = v_flex().gap_3();
        for note in NOTES {
            body = body.child(div().text_sm().child(note));
        }
        page("web-notes-page")
            .child(heading("Web notes"))
            .child(body)
    }
}
