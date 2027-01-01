//! The one platform capability the live-chart page needs.

use crate::state::Metrics;

/// Source of live CPU / memory samples.
///
/// The native entry point implements this with `sysinfo`; the wasm entry point
/// synthesises values, because there is no OS to read in a browser.
///
/// `sample` is called on the UI thread only, so the trait is not `Send`.
pub trait MetricsSource {
    /// Take one sample. Called once per tick while live charts are running.
    fn sample(&mut self) -> Metrics;
}

/// Deterministic synthetic samples, shared by the wasm entry point and the
/// unit tests.
#[derive(Default)]
pub struct SyntheticMetrics {
    tick: u32,
}

impl MetricsSource for SyntheticMetrics {
    fn sample(&mut self) -> Metrics {
        self.tick = self.tick.wrapping_add(1);
        let phase = self.tick as f32 * 0.15;
        Metrics {
            cpu_percent: 35.0 + 20.0 * phase.sin(),
            memory_percent: 55.0 + 10.0 * (phase * 0.5).cos(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn synthetic_samples_stay_in_range() {
        let mut source = SyntheticMetrics::default();
        for _ in 0..100 {
            let sample = source.sample();
            assert!((0.0..=100.0).contains(&sample.cpu_percent));
            assert!((0.0..=100.0).contains(&sample.memory_percent));
        }
    }
}
