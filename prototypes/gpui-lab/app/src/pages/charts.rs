//! Page 4: static charts. All of them read the same two small datasets, which
//! shows the shape every chart family expects: a `Vec<T>` plus accessor
//! closures.

use gpui_kit::component::ActiveTheme as _;
use gpui_kit::component::chart::{AreaChart, BarChart, LineChart, PieChart, RadarChart};
use gpui_kit::{Context, IntoElement, ParentElement as _, Render, Styled as _, Window, div, px};

use crate::ui::{heading, page, section};

/// One month of traffic for two devices: the line/area/radar charts use it.
#[derive(Clone)]
struct Month {
    name: String,
    desktop: f64,
    mobile: f64,
}

/// One labelled number: the bar and pie charts use it.
#[derive(Clone)]
struct Category {
    name: String,
    value: f64,
}

fn months() -> Vec<Month> {
    [
        ("Jan", 120.0, 80.0),
        ("Feb", 150.0, 95.0),
        ("Mar", 130.0, 110.0),
        ("Apr", 180.0, 140.0),
        ("May", 210.0, 165.0),
        ("Jun", 240.0, 190.0),
    ]
    .into_iter()
    .map(|(name, desktop, mobile)| Month {
        name: name.to_string(),
        desktop,
        mobile,
    })
    .collect()
}

fn categories() -> Vec<Category> {
    [
        ("Chrome", 62.0),
        ("Safari", 24.0),
        ("Firefox", 9.0),
        ("Other", 5.0),
    ]
    .into_iter()
    .map(|(name, value)| Category {
        name: name.to_string(),
        value,
    })
    .collect()
}

/// Every chart needs an explicit height: it fills the box it is given.
fn chart_box(child: impl IntoElement) -> impl IntoElement {
    div().h(px(240.)).w_full().child(child)
}

pub struct ChartsPage;

impl ChartsPage {
    pub fn new(_window: &mut Window, _cx: &mut Context<Self>) -> Self {
        Self
    }
}

impl Render for ChartsPage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let muted = cx.theme().muted_foreground;
        let line = LineChart::new(months())
            .x(|d| d.name.clone())
            .y(|d| d.desktop)
            .name("Desktop")
            .y(|d| d.mobile)
            .name("Mobile");

        let area = AreaChart::new(months())
            .x(|d| d.name.clone())
            .y(|d| d.desktop)
            .name("Desktop")
            .y(|d| d.mobile)
            .name("Mobile");

        let bar = BarChart::new(categories())
            .band(|d| d.name.clone())
            .value(|d| d.value)
            .label(|d| format!("{:.0}", d.value));

        let pie = PieChart::new(categories())
            .value(|d| d.value as f32)
            .outer_radius(100.)
            .inner_radius(60.);

        let radar = RadarChart::new(months())
            .label(|d| d.name.clone())
            .value(|d| d.desktop)
            .value(|d| d.mobile);

        page("charts-page")
            .child(heading("Charts (static)"))
            .child(section("LineChart", muted, chart_box(line)))
            .child(section("AreaChart", muted, chart_box(area)))
            .child(section("BarChart", muted, chart_box(bar)))
            .child(section("PieChart (donut)", muted, chart_box(pie)))
            .child(section("RadarChart", muted, chart_box(radar)))
    }
}
