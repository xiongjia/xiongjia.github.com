//! Shared GPUI views for the `gpui-lab` prototype.
//!
//! Everything in this crate is platform-agnostic: the native binary
//! (`native/src/main.rs`) and the WebAssembly export (`wasm/src/lib.rs`) both
//! call [`open_main_window`] and differ only in the [`MetricsSource`] they
//! inject.

use gpui_kit::{App, AppContext as _, KeyBinding, TaskExt as _, WindowOptions};

mod app;
mod pages;
mod sources;
mod state;
mod ui;

pub use app::Root;
pub use sources::{MetricsSource, SyntheticMetrics};
pub use state::{Metrics, Page};

/// Register the application's key bindings (`cmd-i` increments the counter on
/// the Interaction page). Called by [`open_main_window`]; tests that mount
/// [`Root`] directly call it too.
pub fn bind_shortcuts(cx: &mut App) {
    cx.bind_keys([KeyBinding::new("cmd-i", pages::Increment, None)]);
}

/// Initialise GPUI Kit and open the single application window.
///
/// Callers register their own assets and initialise fonts (the wasm build
/// must do that before the first frame) before calling this.
pub fn open_main_window(cx: &mut App, source: Box<dyn MetricsSource>) {
    gpui_kit::init(cx);
    bind_shortcuts(cx);
    gpui_kit::open_window(WindowOptions::default(), cx, move |window, cx| {
        cx.new(|cx| Root::new(window, cx, source))
    })
    .detach_and_log_err(cx);
}
