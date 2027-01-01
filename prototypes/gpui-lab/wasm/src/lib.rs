//! Browser entry point: compiles the shared `gpui-lab-app` views to
//! WebAssembly and starts them on the single GPUI web canvas.
//!
//! Differences from `native/src/main.rs` are limited to this file: the wasm
//! bootstrap (`web_init` + `single_threaded_web`), the embedded font
//! (`.SystemUIFont` needs IBM Plex Sans in the browser), the icon endpoint and
//! the synthetic metrics source.

use std::borrow::Cow;
use std::cell::RefCell;

use gpui_kit::platform;
use gpui_lab_app::{SyntheticMetrics, open_main_window};
use wasm_bindgen::prelude::*;

// GPUI's web platform initialises graphics asynchronously, so the handle has
// to stay alive for as long as the page uses the application.
thread_local! {
    static APPLICATION: RefCell<Option<gpui_kit::ApplicationHandle>> = const { RefCell::new(None) };
}

/// Start the application. `origin` is the page origin (for example
/// `http://localhost:3000`); the asset endpoint must be absolute, because
/// GPUI's web asset loader builds a request URL from it directly.
#[wasm_bindgen]
pub fn run(origin: String) {
    // One canvas, one window: a second run() would replace the live handle and
    // GPUI cannot reopen a closed window on the web platform.
    if APPLICATION.with(|application| application.borrow().is_some()) {
        return;
    }
    console_error_panic_hook::set_once();
    platform::web_init();

    let handle = platform::single_threaded_web()
        .with_assets(gpui_kit::assets::Assets::new(format!("{origin}/static")))
        .run_embedded(|cx| {
            cx.text_system()
                .add_fonts(vec![Cow::Borrowed(include_bytes!(
                    "../fonts/IBMPlexSans-Regular.ttf"
                ))])
                // The bytes are embedded at compile time; a parse failure
                // here is a corrupted font file, not runtime input.
                .expect("embedded IBM Plex Sans parses");
            open_main_window(cx, Box::new(SyntheticMetrics::default()));
        });

    APPLICATION.with(|application| *application.borrow_mut() = Some(handle));
}
