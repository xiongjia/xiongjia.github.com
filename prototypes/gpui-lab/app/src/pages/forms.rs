//! Page 2: a form plus the overlay layer (dialog, sheet, notification,
//! popover, tooltip) that GPUI Kit's `Root` renders above the window.

use gpui_kit::component::{
    ActiveTheme as _, WindowExt as _,
    button::Button,
    button::ButtonVariants as _,
    date_picker::{DatePicker, DatePickerState},
    dialog::{DialogAction, DialogClose, DialogFooter},
    form::{Field, Form},
    input::{Input, InputState},
    notification::NotificationType,
    popover::Popover,
};
use gpui_kit::{AppContext as _, Context, Entity, IntoElement, ParentElement as _, Render, Window};

use crate::ui::{heading, page, row, section};

pub struct FormsPage {
    name: Entity<InputState>,
    email: Entity<InputState>,
    birthday: Entity<DatePickerState>,
    status: String,
}

impl FormsPage {
    pub fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        Self {
            name: cx.new(|cx| InputState::new(window, cx).placeholder("Ada Lovelace")),
            email: cx.new(|cx| InputState::new(window, cx).placeholder("ada@example.com")),
            birthday: cx.new(|cx| DatePickerState::new(window, cx)),
            status: "not submitted".to_string(),
        }
    }

    /// Minimal validation: the form marks both fields as required, so submit
    /// only succeeds once both have a value.
    fn submit(&mut self, cx: &mut Context<Self>) {
        let name = self.name.read(cx).value();
        let email = self.email.read(cx).value();
        self.status = if name.trim().is_empty() || email.trim().is_empty() {
            "please fill in name and email".to_string()
        } else {
            format!("submitted for {name} <{email}>")
        };
        cx.notify();
    }

    fn form(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        Form::new()
            .child(
                Field::new()
                    .label("Name")
                    .required(true)
                    .child(Input::new(&self.name)),
            )
            .child(
                Field::new()
                    .label("Email")
                    .required(true)
                    .child(Input::new(&self.email)),
            )
            .child(
                Field::new()
                    .label("Birthday")
                    .child(DatePicker::new(&self.birthday)),
            )
            .child(Field::new().label("Status").child(self.status.clone()))
            .footer(
                Button::new("submit-form")
                    .primary()
                    .label("Submit")
                    .on_click(cx.listener(|this, _, _, cx| this.submit(cx))),
            )
    }

    fn overlays(&self) -> impl IntoElement {
        row()
            .child(
                Button::new("open-dialog")
                    .label("Dialog")
                    .on_click(|_, window, cx| {
                        window.open_dialog(cx, |dialog, _, _| {
                            dialog
                                .title("Export report")
                                .child("Dialog content is rendered by the window's Root layer.")
                                .footer(
                                    DialogFooter::new()
                                        .child(DialogClose::new().child(
                                            Button::new("dialog-cancel").label("Cancel").outline(),
                                        ))
                                        .child(DialogAction::new().child(
                                            Button::new("dialog-ok").label("Export").primary(),
                                        )),
                                )
                        });
                    }),
            )
            .child(
                Button::new("open-sheet")
                    .label("Sheet")
                    .on_click(|_, window, cx| {
                        window.open_sheet(cx, |sheet, _, _| {
                            sheet
                                .title("Details")
                                .child("A sheet slides in over the window content.")
                        });
                    }),
            )
            .child(
                Button::new("push-notification")
                    .label("Notification")
                    .on_click(|_, window, cx| {
                        window
                            .push_notification((NotificationType::Info, "Saved successfully."), cx);
                    }),
            )
            .child(
                Popover::new("forms-popover")
                    .trigger(Button::new("open-popover").label("Popover").outline())
                    .child("Popover content follows its trigger.")
                    .child("It dismisses on an outside click."),
            )
            .child(
                Button::new("tooltip-button")
                    .label("Hover me")
                    .tooltip("Tooltips open after a short delay."),
            )
    }
}

impl Render for FormsPage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let muted = cx.theme().muted_foreground;
        let form = self.form(cx);
        let overlays = self.overlays();
        page("forms-page")
            .child(heading("Forms & Overlays"))
            .child(section("Form", muted, form))
            .child(section("Overlays", muted, overlays))
    }
}
