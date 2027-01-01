//! Plain data: no GPUI types, so it can be unit tested without a window.

/// One live-chart sample.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Metrics {
    /// CPU load in percent, 0..=100.
    pub cpu_percent: f32,
    /// Used memory in percent, 0..=100.
    pub memory_percent: f32,
}

/// The pages reachable from the sidebar, in display order.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Page {
    Controls,
    Forms,
    DataDisplay,
    Charts,
    LiveCharts,
    Theme,
    Interaction,
    WebNotes,
}

impl Page {
    /// Every page in sidebar order.
    pub const ALL: [Page; 8] = [
        Page::Controls,
        Page::Forms,
        Page::DataDisplay,
        Page::Charts,
        Page::LiveCharts,
        Page::Theme,
        Page::Interaction,
        Page::WebNotes,
    ];

    /// Stable element id of the sidebar button for this page (the page
    /// content root uses `<slug>-page`, so the two never collide).
    pub fn id(self) -> &'static str {
        match self {
            Page::Controls => "nav-controls",
            Page::Forms => "nav-forms",
            Page::DataDisplay => "nav-data-display",
            Page::Charts => "nav-charts",
            Page::LiveCharts => "nav-live-charts",
            Page::Theme => "nav-theme",
            Page::Interaction => "nav-interaction",
            Page::WebNotes => "nav-web-notes",
        }
    }

    /// Display title shown in the sidebar.
    pub fn title(self) -> &'static str {
        match self {
            Page::Controls => "Controls",
            Page::Forms => "Forms & Overlays",
            Page::DataDisplay => "Data Display",
            Page::Charts => "Charts (static)",
            Page::LiveCharts => "Charts (live)",
            Page::Theme => "Theme & Tokens",
            Page::Interaction => "Interaction",
            Page::WebNotes => "Web notes",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_page_has_a_title_and_a_unique_id() {
        let mut ids = std::collections::HashSet::new();
        for page in Page::ALL {
            assert!(!page.title().is_empty());
            assert!(ids.insert(page.id()), "duplicate id for {page:?}");
        }
    }
}
