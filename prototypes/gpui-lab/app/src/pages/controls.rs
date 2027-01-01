//! Page 1: common controls, each wired to real state so the page shows both
//! patterns: `Entity` state for stateful controls and plain fields for the
//! controlled ones.

use gpui_kit::base::{h_flex, v_flex};
use gpui_kit::component::{
    ActiveTheme as _, Disableable as _, Icon, IconName, IndexPath,
    avatar::Avatar,
    badge::Badge,
    button::Button,
    button::ButtonVariants as _,
    checkbox::Checkbox,
    input::{Input, InputState},
    kbd::Kbd,
    progress::Progress,
    radio::RadioGroup,
    select::{Select, SelectState},
    slider::{Slider, SliderEvent, SliderState},
    spinner::Spinner,
    switch::Switch,
    tag::Tag,
};
use gpui_kit::{
    AppContext as _, Context, Entity, IntoElement, Keystroke, ParentElement as _, Render,
    Styled as _, Subscription, Window,
};

use crate::ui::{heading, page, row, section};

const LANGUAGES: [&str; 3] = ["Rust", "Go", "TypeScript"];

/// The shortcut shown by the `Kbd` demo. A literal that is known good at
/// compile time, so failure here is a programming error, not user input.
fn palette_keystroke() -> Keystroke {
    Keystroke::parse("cmd-shift-p").expect("static keystroke literal parses")
}

pub struct ControlsPage {
    name: Entity<InputState>,
    language: Entity<SelectState<Vec<&'static str>>>,
    volume: Entity<SliderState>,
    volume_value: f32,
    accepted: bool,
    notifications: bool,
    plan: Option<usize>,
    clicks: usize,
    _subscriptions: Vec<Subscription>,
}

impl ControlsPage {
    pub fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let name = cx.new(|cx| InputState::new(window, cx).placeholder("Your name"));
        let language = cx
            .new(|cx| SelectState::new(LANGUAGES.to_vec(), Some(IndexPath::default()), window, cx));
        let volume = cx.new(|_| {
            SliderState::new()
                .min(0.0)
                .max(100.0)
                .default_value(40.0)
                .step(1.0)
        });
        // A stateful component reports changes through an event; subscribe so
        // the view can mirror the value and repaint.
        let subscription = cx.subscribe(&volume, |this: &mut Self, _, event: &SliderEvent, cx| {
            if let SliderEvent::Change(value) = event {
                this.volume_value = value.start();
                cx.notify();
            }
        });

        Self {
            name,
            language,
            volume,
            volume_value: 40.0,
            accepted: false,
            notifications: true,
            plan: Some(0),
            clicks: 0,
            _subscriptions: vec![subscription],
        }
    }

    fn buttons(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let clicks = self.clicks;
        row()
            .child(
                Button::new("primary")
                    .primary()
                    .label("Primary")
                    .on_click(cx.listener(|this, _, _, cx| {
                        this.clicks += 1;
                        cx.notify();
                    })),
            )
            .child(Button::new("outline").outline().label("Outline"))
            .child(Button::new("ghost").ghost().label("Ghost"))
            .child(Button::new("danger").danger().label("Danger"))
            .child(Button::new("loading").loading(true).label("Loading"))
            .child(Button::new("disabled").disabled(true).label("Disabled"))
            .child(format!("clicks: {clicks}"))
    }

    fn inputs(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let name_preview = {
            let value = self.name.read(cx).value();
            if value.is_empty() {
                "Hello, stranger".to_string()
            } else {
                format!("Hello, {value}")
            }
        };
        let selected_language = self
            .language
            .read(cx)
            .selected_value()
            .copied()
            .unwrap_or("none");

        v_flex()
            .gap_3()
            .child(Input::new(&self.name).cleanable(true))
            .child(name_preview)
            .child(
                row()
                    .child(Select::new(&self.language))
                    .child(format!("selected: {selected_language}")),
            )
    }

    fn toggles(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        v_flex()
            .gap_3()
            .child(
                Checkbox::new("controls-accepted")
                    .label("I accept the terms")
                    .checked(self.accepted)
                    .on_change(cx.listener(|this, checked, _, cx| {
                        this.accepted = *checked;
                        cx.notify();
                    })),
            )
            .child(
                Switch::new("controls-notifications")
                    .label("Enable notifications")
                    .checked(self.notifications)
                    .on_change(cx.listener(|this, checked, _, cx| {
                        this.notifications = *checked;
                        cx.notify();
                    })),
            )
            .child(
                RadioGroup::new("controls-plan")
                    .children(["Free", "Pro", "Team"])
                    .selected_index(self.plan)
                    .on_change(cx.listener(|this, index, _, cx| {
                        this.plan = Some(*index);
                        cx.notify();
                    })),
            )
            .child(format!(
                "accepted: {} | notifications: {} | plan: {:?}",
                self.accepted, self.notifications, self.plan
            ))
    }

    fn slider_and_progress(&self) -> impl IntoElement {
        let value = self.volume_value;
        v_flex()
            .gap_3()
            .child(Slider::new(&self.volume))
            .child(Progress::new("controls-progress").value(value))
            .child(format!("volume: {value:.0}%"))
    }

    fn display_bits(&self) -> impl IntoElement {
        h_flex()
            .gap_4()
            .items_center()
            .flex_wrap()
            .child(Spinner::new())
            .child(Badge::new().count(3).child(Icon::new(IconName::Bell)))
            .child(Tag::primary().child("primary"))
            .child(Tag::success().child("success"))
            .child(Tag::warning().outline().child("warning"))
            .child(Avatar::new().name("Ada Lovelace"))
            .child(Kbd::new(palette_keystroke()))
    }
}

impl Render for ControlsPage {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let muted = cx.theme().muted_foreground;
        let buttons = self.buttons(cx);
        let inputs = self.inputs(cx);
        let toggles = self.toggles(cx);
        let slider = self.slider_and_progress();
        let display = self.display_bits();

        page("controls-page")
            .child(heading("Controls"))
            .child(section("Buttons", muted, buttons))
            .child(section("Input, Select", muted, inputs))
            .child(section("Checkbox, Switch, Radio", muted, toggles))
            .child(section("Slider, Progress", muted, slider))
            .child(section("Badge, Tag, Avatar, Kbd, Spinner", muted, display))
    }
}
