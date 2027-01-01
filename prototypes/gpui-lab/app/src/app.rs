//! The window root: sidebar navigation plus the active page.

use gpui_kit::base::h_flex;
use gpui_kit::component::ActiveTheme as _;
use gpui_kit::component::Selectable as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::{
    AppContext as _, Context, Entity, IntoElement, ParentElement as _, Render, Styled as _, Window,
    div, px,
};

use crate::pages::{
    ChartsPage, ControlsPage, DataDisplayPage, FormsPage, InteractionPage, LiveChartsPage,
    ThemePage, WebNotesPage,
};
use crate::sources::MetricsSource;
use crate::state::Page;

/// Window root: sidebar navigation, one retained entity per page, and the
/// active page rendered in the content area.
pub struct Root {
    page: Page,
    controls: Entity<ControlsPage>,
    forms: Entity<FormsPage>,
    data_display: Entity<DataDisplayPage>,
    charts: Entity<ChartsPage>,
    live_charts: Entity<LiveChartsPage>,
    theme: Entity<ThemePage>,
    interaction: Entity<InteractionPage>,
    web_notes: Entity<WebNotesPage>,
}

impl Root {
    /// Creates the root and all page entities up front, so switching pages
    /// keeps each page's state.
    pub fn new(
        window: &mut Window,
        cx: &mut Context<Self>,
        source: Box<dyn MetricsSource>,
    ) -> Self {
        Self {
            page: Page::Controls,
            controls: cx.new(|cx| ControlsPage::new(window, cx)),
            forms: cx.new(|cx| FormsPage::new(window, cx)),
            data_display: cx.new(|cx| DataDisplayPage::new(window, cx)),
            charts: cx.new(|cx| ChartsPage::new(window, cx)),
            live_charts: cx.new(|cx| LiveChartsPage::new(window, cx, source)),
            theme: cx.new(|cx| ThemePage::new(window, cx)),
            interaction: cx.new(|cx| InteractionPage::new(window, cx)),
            web_notes: cx.new(|cx| WebNotesPage::new(window, cx)),
        }
    }

    fn sidebar(&self, cx: &mut Context<Self>) -> impl IntoElement {
        let mut sidebar = div()
            .flex()
            .flex_col()
            .gap_1()
            .w(px(220.))
            .h_full()
            .p_3()
            .border_r_1()
            .border_color(cx.theme().border)
            .child(div().pb_2().child("GPUI Lab"));

        for page in Page::ALL {
            sidebar = sidebar.child(
                Button::new(page.id())
                    .ghost()
                    .label(page.title())
                    .selected(self.page == page)
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.page = page;
                        cx.notify();
                    })),
            );
        }
        sidebar
    }

    fn content(&self) -> impl IntoElement {
        div()
            .flex_1()
            .h_full()
            .overflow_hidden()
            .p_4()
            .child(match self.page {
                Page::Controls => self.controls.clone().into_any_element(),
                Page::Forms => self.forms.clone().into_any_element(),
                Page::DataDisplay => self.data_display.clone().into_any_element(),
                Page::Charts => self.charts.clone().into_any_element(),
                Page::LiveCharts => self.live_charts.clone().into_any_element(),
                Page::Theme => self.theme.clone().into_any_element(),
                Page::Interaction => self.interaction.clone().into_any_element(),
                Page::WebNotes => self.web_notes.clone().into_any_element(),
            })
    }
}

impl Render for Root {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        h_flex()
            .size_full()
            .bg(cx.theme().background)
            .text_color(cx.theme().foreground)
            .child(self.sidebar(cx))
            .child(self.content())
    }
}
