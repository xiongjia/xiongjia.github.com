//! Page 3: data display — a virtualized data table (10k rows, sortable), a
//! delegate-driven list, tabs and an accordion.

use gpui_kit::component::{
    ActiveTheme as _, IndexPath,
    accordion::Accordion,
    label::Label,
    list::{List, ListDelegate, ListItem, ListState},
    tab::{Tab, TabBar},
    table::{Column, ColumnSort, DataTable, TableDelegate, TableState},
};
use gpui_kit::{
    App, AppContext as _, Context, Entity, IntoElement, ParentElement as _, Render, Styled as _,
    Window, div,
};

use crate::ui::{caption, heading, page, section};

const ROW_COUNT: usize = 10_000;

struct Person {
    id: usize,
    name: String,
    age: u32,
    email: String,
}

struct PeopleTable {
    rows: Vec<Person>,
    columns: Vec<Column>,
}

impl PeopleTable {
    fn new() -> Self {
        let rows = (1..=ROW_COUNT)
            .map(|id| Person {
                id,
                name: format!("Person {id}"),
                age: 20 + (id as u32 * 7) % 50,
                email: format!("person{id}@example.com"),
            })
            .collect();
        let columns = vec![
            Column::new("id", "ID").width(70.),
            Column::new("name", "Name").width(180.).sortable(),
            Column::new("age", "Age").width(80.).sortable(),
            Column::new("email", "Email").width(240.),
        ];
        Self { rows, columns }
    }
}

impl TableDelegate for PeopleTable {
    fn columns_count(&self, _: &App) -> usize {
        self.columns.len()
    }

    fn rows_count(&self, _: &App) -> usize {
        self.rows.len()
    }

    fn column(&self, col_ix: usize, _: &App) -> Column {
        self.columns[col_ix].clone()
    }

    fn perform_sort(
        &mut self,
        col_ix: usize,
        sort: ColumnSort,
        _: &mut Window,
        _: &mut Context<TableState<Self>>,
    ) {
        let key = self.columns[col_ix].key.clone();
        match (key.as_ref(), sort) {
            ("name", ColumnSort::Ascending) => self.rows.sort_by(|a, b| a.name.cmp(&b.name)),
            ("name", ColumnSort::Descending) => self.rows.sort_by(|a, b| b.name.cmp(&a.name)),
            ("age", ColumnSort::Ascending) => self.rows.sort_by_key(|r| r.age),
            ("age", ColumnSort::Descending) => self.rows.sort_by_key(|r| std::cmp::Reverse(r.age)),
            _ => self.rows.sort_by_key(|r| r.id),
        }
    }

    fn render_td(
        &mut self,
        row_ix: usize,
        col_ix: usize,
        _: &mut Window,
        _: &mut Context<TableState<Self>>,
    ) -> impl IntoElement {
        let row = &self.rows[row_ix];
        let key = self.columns[col_ix].key.clone();
        match key.as_ref() {
            "id" => row.id.to_string(),
            "name" => row.name.clone(),
            "age" => row.age.to_string(),
            "email" => row.email.clone(),
            _ => String::new(),
        }
    }
}

struct NamesList {
    names: Vec<String>,
    selected: Option<usize>,
}

impl ListDelegate for NamesList {
    type Item = ListItem;

    fn items_count(&self, _: usize, _: &App) -> usize {
        self.names.len()
    }

    fn render_item(
        &mut self,
        ix: IndexPath,
        _: &mut Window,
        _: &mut Context<ListState<Self>>,
    ) -> Option<Self::Item> {
        self.names.get(ix.row).map(|name| {
            ListItem::new(ix.row)
                .child(Label::new(name.clone()))
                .selected(self.selected == Some(ix.row))
        })
    }

    fn set_selected_index(
        &mut self,
        ix: Option<IndexPath>,
        _: &mut Window,
        cx: &mut Context<ListState<Self>>,
    ) {
        self.selected = ix.map(|ix| ix.row);
        cx.notify();
    }
}

pub struct DataDisplayPage {
    table: Entity<TableState<PeopleTable>>,
    names: Entity<ListState<NamesList>>,
    tab: usize,
}

impl DataDisplayPage {
    pub fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let table = cx.new(|cx| TableState::new(PeopleTable::new(), window, cx));
        let names = cx.new(|cx| {
            ListState::new(
                NamesList {
                    names: (1..=20).map(|n| format!("Item {n}")).collect(),
                    selected: None,
                },
                window,
                cx,
            )
        });
        Self {
            table,
            names,
            tab: 0,
        }
    }

    fn tabs(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let muted = cx.theme().muted_foreground;
        div()
            .flex()
            .flex_col()
            .gap_2()
            .child(
                TabBar::new("data-display-tabs")
                    .selected_index(self.tab)
                    .on_click(cx.listener(|this, index, _, cx| {
                        this.tab = *index;
                        cx.notify();
                    }))
                    .child(Tab::new().label("Account"))
                    .child(Tab::new().label("Profile"))
                    .child(Tab::new().label("Documents")),
            )
            .child(caption(
                match self.tab {
                    0 => "Account tab content",
                    1 => "Profile tab content",
                    _ => "Documents tab content",
                },
                muted,
            ))
    }
}

impl Render for DataDisplayPage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let muted = cx.theme().muted_foreground;
        let tabs = self.tabs(cx);
        page("data-display-page")
            .child(heading("Data Display"))
            .child(section(
                "DataTable (10,000 rows, virtual scrolling, sortable Name / Age)",
                muted,
                div()
                    .h(gpui_kit::px(280.))
                    .child(DataTable::new(&self.table)),
            ))
            .child(section(
                "List (delegate driven)",
                muted,
                div().h(gpui_kit::px(200.)).child(List::new(&self.names)),
            ))
            .child(section("Tabs", muted, tabs))
            .child(section(
                "Accordion",
                muted,
                Accordion::new("data-display-accordion")
                    .item(|item| item.title("Section 1").child("Content for section 1"))
                    .item(|item| item.title("Section 2").child("Content for section 2"))
                    .item(|item| item.title("Section 3").child("Content for section 3")),
            ))
    }
}
