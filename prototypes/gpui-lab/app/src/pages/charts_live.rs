//! Page 5: a live line chart. A background timer takes one sample per second
//! from the injected `MetricsSource` and keeps the last 60 samples.
//!
//! Native samples `sysinfo`; the browser build synthesises numbers. The view
//! code is the same in both.

use std::time::Duration;

use gpui_kit::component::ActiveTheme as _;
use gpui_kit::component::button::Button;
use gpui_kit::component::chart::LineChart;
use gpui_kit::{Context, IntoElement, ParentElement as _, Render, Styled as _, Window, div, px};

use crate::sources::MetricsSource;
use crate::ui::{heading, page, row, section};

/// How many samples the sliding window keeps (60 seconds at one per second).
const WINDOW: usize = 60;

#[derive(Clone)]
struct Sample {
    label: String,
    cpu: f64,
    memory: f64,
}

pub struct LiveChartsPage {
    source: Box<dyn MetricsSource>,
    samples: Vec<Sample>,
    running: bool,
    ticks: usize,
}

impl LiveChartsPage {
    pub fn new(
        _window: &mut Window,
        cx: &mut Context<Self>,
        source: Box<dyn MetricsSource>,
    ) -> Self {
        // One long-lived task: wake every second and update the view while the
        // chart is running. It ends when the page entity goes away.
        cx.spawn(async move |this, cx| {
            loop {
                cx.background_executor().timer(Duration::from_secs(1)).await;
                let alive = this.update(cx, |this: &mut Self, cx| {
                    if this.running {
                        this.tick();
                        cx.notify();
                    }
                });
                if alive.is_err() {
                    break;
                }
            }
        })
        .detach();

        let mut page = Self {
            source,
            samples: Vec::new(),
            running: true,
            ticks: 0,
        };
        page.tick();
        page
    }

    fn tick(&mut self) {
        let metrics = self.source.sample();
        self.ticks += 1;
        self.samples.push(Sample {
            label: format!("{}s", self.ticks),
            cpu: metrics.cpu_percent as f64,
            memory: metrics.memory_percent as f64,
        });
        if self.samples.len() > WINDOW {
            self.samples.remove(0);
        }
    }
}

impl Render for LiveChartsPage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let muted = cx.theme().muted_foreground;
        let latest = self.samples.last().cloned();
        page("live-charts-page")
            .child(heading("Charts (live)"))
            .child(section(
                "Controls",
                muted,
                row()
                    .child(
                        Button::new("toggle-live")
                            .label(if self.running { "Pause" } else { "Resume" })
                            .on_click(cx.listener(|this, _, _, cx| {
                                this.running = !this.running;
                                cx.notify();
                            })),
                    )
                    .child(format!(
                        "{} samples in a {WINDOW}s window",
                        self.samples.len()
                    )),
            ))
            .child(section(
                "CPU / Memory (1s tick)",
                muted,
                div().h(px(280.)).child(
                    LineChart::new(self.samples.clone())
                        .x(|d| d.label.clone())
                        .y(|d| d.cpu)
                        .name("CPU %")
                        .y(|d| d.memory)
                        .name("Memory %"),
                ),
            ))
            .child(section(
                "Latest sample",
                muted,
                match latest {
                    Some(sample) => format!(
                        "{} — CPU {:.1}% | Memory {:.1}%",
                        sample.label, sample.cpu, sample.memory
                    ),
                    None => "no samples yet".to_string(),
                },
            ))
    }
}
