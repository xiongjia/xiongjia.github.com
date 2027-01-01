//! Headless UI integration tests: render the real `Root` view in a test
//! window, click the sidebar and controls, and assert on observed state.

use gpui_kit::component::Theme;
use gpui_kit::test::TestWindowExt as _;
use gpui_kit::{
    AppContext as _, TestAppContext, base::Root as BaseRoot, component::ThemeMode, px, size,
};
use gpui_lab_app::{Root, SyntheticMetrics, bind_shortcuts};

fn open_root(cx: &mut TestAppContext) -> gpui_kit::WindowHandle<BaseRoot> {
    cx.update(gpui_kit::init);
    cx.update(bind_shortcuts);
    cx.open_window(size(px(900.), px(700.)), |window, cx| {
        let root = cx.new(|cx| Root::new(window, cx, Box::new(SyntheticMetrics::default())));
        BaseRoot::new(root, window, cx)
    })
}

#[gpui_kit::test]
fn root_shows_the_controls_page(cx: &mut TestAppContext) {
    let window = open_root(cx);
    cx.update_window(window.into(), |_, window, _| {
        assert!(window.try_find("controls-accepted").is_some());
    })
    .expect("update window");
}

#[gpui_kit::test]
fn clicking_a_checkbox_updates_the_view(cx: &mut TestAppContext) {
    let window = open_root(cx);
    cx.update_window(window.into(), |_, window, cx| {
        window.click("controls-accepted", cx);
        assert_eq!(window.find("controls-accepted").checked(), Some(true));
    })
    .expect("update window");
}

#[gpui_kit::test]
fn action_key_binding_increments_the_counter(cx: &mut TestAppContext) {
    let window = open_root(cx);
    cx.update_window(window.into(), |_, window, cx| {
        window.click("nav-interaction", cx);
        window.click("interaction-focus-area", cx);
        assert_eq!(
            window.find("interaction-focus-area").focused(),
            Some(true),
            "focus area should take focus on click"
        );
        window.press("cmd-i", cx);
        assert_eq!(window.find("interaction-count").label(), Some("count: 1"));
    })
    .expect("update window");
}

#[gpui_kit::test]
fn sidebar_navigates_and_theme_switches(cx: &mut TestAppContext) {
    let window = open_root(cx);
    cx.update_window(window.into(), |_, window, cx| {
        window.click("nav-theme", cx);
        window.click("theme-dark", cx);
    })
    .expect("update window");
    cx.update(|cx| {
        assert_eq!(Theme::global(cx).mode, ThemeMode::Dark);
    });
}
