//! Page 6: theme switching and the semantic colour tokens components read.

use gpui_kit::base::{h_flex, v_flex};
use gpui_kit::component::{
    ActiveTheme as _, Selectable as _, Sizable as _, Theme, ThemeMode, button::Button,
};
use gpui_kit::{
    App, Context, Hsla, IntoElement, ParentElement as _, Render, Styled as _, Window, div, px,
};

use crate::ui::{heading, page, row, section};

pub struct ThemePage;

impl ThemePage {
    pub fn new(_window: &mut Window, _cx: &mut Context<Self>) -> Self {
        Self
    }
}

fn swatch(label: &'static str, color: Hsla, border: Hsla) -> impl IntoElement {
    v_flex()
        .gap_1()
        .child(
            div()
                .w(px(120.))
                .h(px(48.))
                .rounded(px(6.))
                .bg(color)
                .border_1()
                .border_color(border),
        )
        .child(div().text_sm().child(label))
}

fn swatches(cx: &App) -> impl IntoElement {
    let theme = cx.theme();
    let border = theme.border;
    h_flex()
        .gap_3()
        .flex_wrap()
        .child(swatch("primary", theme.primary, border))
        .child(swatch("success", theme.success, border))
        .child(swatch("warning", theme.warning, border))
        .child(swatch("danger", theme.danger, border))
        .child(swatch("muted", theme.muted, border))
        .child(swatch("background", theme.background, border))
        .child(swatch("foreground", theme.foreground, border))
        .child(swatch("border", theme.border, border))
        .child(swatch("chart_1", theme.chart_1, border))
        .child(swatch("chart_2", theme.chart_2, border))
}

impl Render for ThemePage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let theme = cx.theme();
        let mode = theme.mode;
        let muted = theme.muted_foreground;
        let appearance = row()
            .child(
                Button::new("theme-light")
                    .label("Light")
                    .selected(mode == ThemeMode::Light)
                    .on_click(|_, _, cx| Theme::change(ThemeMode::Light, None, cx)),
            )
            .child(
                Button::new("theme-dark")
                    .label("Dark")
                    .selected(mode == ThemeMode::Dark)
                    .on_click(|_, _, cx| Theme::change(ThemeMode::Dark, None, cx)),
            )
            .child(format!("current mode: {}", mode.name()));
        let colours = swatches(cx);
        let sizes = row()
            .child(Button::new("size-xs").xsmall().label("xsmall"))
            .child(Button::new("size-sm").small().label("small"))
            .child(Button::new("size-md").label("medium"))
            .child(Button::new("size-lg").large().label("large"));

        page("theme-page")
            .child(heading("Theme & Tokens"))
            .child(section("Appearance", muted, appearance))
            .child(section("Semantic colours", muted, colours))
            .child(section("Sizes", muted, sizes))
    }
}
