//! Small layout helpers so each page reads as a list of components rather than
//! a wall of style calls.
//!
//! They take the muted colour as a plain value instead of a `&App`, so a page
//! can pass its own `cx` borrows into them without borrow-checker tangles.

use gpui_kit::base::{h_flex, v_flex};
use gpui_kit::{
    Div, Hsla, InteractiveElement as _, IntoElement, ParentElement as _, Stateful,
    StatefulInteractiveElement as _, Styled as _, div,
};

/// Root of a page: fills the content area, scrolls vertically, spaced children.
pub fn page(id: &'static str) -> Stateful<Div> {
    v_flex().id(id).size_full().gap_6().overflow_y_scroll()
}

/// Big page heading.
pub fn heading(text: &'static str) -> impl IntoElement {
    div().text_xl().child(text)
}

/// One titled block: muted caption above its child.
pub fn section<T: IntoElement>(
    title: &'static str,
    muted: Hsla,
    child: T,
) -> impl IntoElement + use<T> {
    v_flex().gap_2().child(caption(title, muted)).child(child)
}

/// Small muted text, used as section captions and hints.
pub fn caption(text: &'static str, muted: Hsla) -> impl IntoElement {
    div().text_sm().text_color(muted).child(text)
}

/// Horizontal row of controls with even spacing.
pub fn row() -> Div {
    h_flex().gap_3().items_center()
}
