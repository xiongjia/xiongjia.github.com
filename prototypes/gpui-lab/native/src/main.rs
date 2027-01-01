//! Native entry point: a desktop window running the shared `gpui-lab-app` views.

use gpui_kit::assets::Assets;
use gpui_lab_app::Metrics;
use gpui_lab_app::{MetricsSource, open_main_window};
use sysinfo::System;

/// Live CPU / memory numbers read from the operating system.
struct SysinfoMetrics {
    system: System,
}

impl SysinfoMetrics {
    fn new() -> Self {
        // A binary entry point has nothing to propagate to: without sysinfo the
        // live chart has no data source, so failing fast is the honest option.
        let mut system = System::new().expect("init sysinfo");
        // Prime the CPU counters so the second refresh (first sample) already
        // reports a real percentage instead of 0.
        system.refresh_cpu_usage();
        system.refresh_memory();
        Self { system }
    }
}

impl MetricsSource for SysinfoMetrics {
    fn sample(&mut self) -> Metrics {
        self.system.refresh_cpu_usage();
        self.system.refresh_memory();
        let total = self.system.total_memory();
        Metrics {
            cpu_percent: self.system.global_cpu_usage(),
            memory_percent: if total == 0 {
                0.0
            } else {
                (self.system.used_memory() as f32 / total as f32) * 100.0
            },
        }
    }
}

fn main() {
    gpui_kit::application().with_assets(Assets).run(|cx| {
        open_main_window(cx, Box::new(SysinfoMetrics::new()));
    });
}
