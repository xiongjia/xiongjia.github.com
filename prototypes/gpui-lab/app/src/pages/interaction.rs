//! Page 7: GPUI's interaction model — an action with a key binding, focus,
//! an async task and the command palette.

use std::time::Duration;

use gpui_kit::base::v_flex;
use gpui_kit::component::{
    ActiveTheme as _, Disableable as _, IconName,
    button::Button,
    command::{Command, CommandGroup, CommandItem, CommandState},
};
use gpui_kit::{
    AppContext as _, Context, Entity, FocusHandle, InteractiveElement as _, IntoElement,
    ParentElement as _, Render, StatefulInteractiveElement as _, Styled as _, TestSupportExt as _,
    Window, actions, div, px,
};

use crate::ui::{heading, page, row, section};

// The `cmd-i` binding for this action is registered in `app::open_main_window`,
// alongside the rest of the application setup.
actions!(gpui_lab, [Increment]);

pub struct InteractionPage {
    focus: FocusHandle,
    count: usize,
    busy: bool,
    status: String,
    command: Entity<CommandState>,
}

impl InteractionPage {
    pub fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        Self {
            focus: cx.focus_handle(),
            count: 0,
            busy: false,
            status: "idle".to_string(),
            command: cx.new(|cx| CommandState::new(window, cx)),
        }
    }

    fn run_task(&mut self, cx: &mut Context<Self>) {
        if self.busy {
            return;
        }
        self.busy = true;
        self.status = "working…".to_string();
        cx.notify();
        // A foreground task can await and then update the view again.
        cx.spawn(async move |this, cx| {
            cx.background_executor()
                .timer(Duration::from_millis(800))
                .await;
            this.update(cx, |this: &mut Self, cx| {
                this.busy = false;
                this.status = format!("done — count is {}", this.count);
                cx.notify();
            })
            .ok();
        })
        .detach();
    }
}

impl Render for InteractionPage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let muted = cx.theme().muted_foreground;
        let count = self.count;
        let status = self.status.clone();
        let busy = self.busy;

        page("interaction-page")
            .child(heading("Interaction"))
            .child(section(
                "Action + key binding (click here to focus, then press cmd-i)",
                muted,
                div()
                    .id("interaction-focus-area")
                    .aria_label("Click to focus, then press cmd-i")
                    .test_support()
                    .track_focus(&self.focus)
                    .key_context("gpui-lab")
                    .on_action(cx.listener(|this, _: &Increment, _, cx| {
                        this.count += 1;
                        cx.notify();
                    }))
                    .on_click(cx.listener(|this, _, window, cx| {
                        window.focus(&this.focus, cx);
                    }))
                    .child(
                        div()
                            .id("interaction-count")
                            .aria_label(format!("count: {count}"))
                            .test_support()
                            .child(format!("count: {count}")),
                    ),
            ))
            .child(section(
                "Async task",
                muted,
                row()
                    .child(
                        Button::new("run-task")
                            .label("Run task")
                            .loading(busy)
                            .on_click(cx.listener(|this, _, _, cx| this.run_task(cx))),
                    )
                    .child(status),
            ))
            .child(section(
                "Command palette",
                muted,
                v_flex().h(px(260.)).child(
                    Command::new(&self.command)
                        .group(
                            CommandGroup::new()
                                .label("Suggestions")
                                .item(
                                    CommandItem::new()
                                        .label("Open settings")
                                        .icon(IconName::Settings),
                                )
                                .item(CommandItem::new().label("Search").icon(IconName::Search))
                                .item(CommandItem::new().label("Disabled entry").disabled(true)),
                        )
                        .placeholder("Type a command…"),
                ),
            ))
    }
}
