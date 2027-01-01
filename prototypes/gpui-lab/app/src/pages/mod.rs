//! One module per page shown in the sidebar.

mod charts;
mod charts_live;
mod controls;
mod data_display;
mod forms;
mod interaction;
mod theme;
mod web_notes;

pub use charts::ChartsPage;
pub use charts_live::LiveChartsPage;
pub use controls::ControlsPage;
pub use data_display::DataDisplayPage;
pub use forms::FormsPage;
pub use interaction::Increment;
pub use interaction::InteractionPage;
pub use theme::ThemePage;
pub use web_notes::WebNotesPage;
