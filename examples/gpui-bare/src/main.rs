#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[path = "../../gpui/src/fixture.rs"]
mod fixture;
mod input;

use fixture::{ClickHandler, Fixture, FixtureView, Palette};
use gpui::{
    accesskit::{Role, Toggled},
    prelude::*,
    *,
};
use input::TextInput;

struct Comparison {
    fixture: Fixture,
    filter: Entity<TextInput>,
    report_display: bool,
    scroll: Option<UniformListScrollHandle>,
}

impl Comparison {
    fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let filter = cx.new(TextInput::new);
        let focus = filter.focus_handle(cx);
        let fixture = Fixture::default();
        if fixture.logging_enabled() {
            cx.on_focus(&focus, window, |_, _, cx| cx.notify()).detach();
            cx.on_blur(&focus, window, |_, _, cx| cx.notify()).detach();
            cx.observe_window_activation(window, |_, _, cx| cx.notify())
                .detach();
            cx.observe(&filter, |view, filter, cx| {
                view.fixture
                    .filter_changed(|| filter.read(cx).value().clone());
                cx.notify();
            })
            .detach();
        } else {
            cx.observe(&filter, |_, _, cx| cx.notify()).detach();
        }
        fixture::register_filter_focus(window, focus, cx);
        cx.observe_window_appearance(window, |_, _, cx| cx.notify())
            .detach();
        let scroll = fixture.logging_enabled().then(UniformListScrollHandle::new);
        Self {
            fixture,
            filter,
            report_display: true,
            scroll,
        }
    }
}

impl FixtureView for Comparison {
    fn fixture(&self) -> &Fixture {
        &self.fixture
    }

    fn fixture_mut(&mut self) -> &mut Fixture {
        &mut self.fixture
    }
}

impl Render for Comparison {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        if self.report_display {
            fixture::report_renderer(window);
            fixture::schedule_window_log(window);
            #[cfg(target_os = "linux")]
            fixture::report_window("gpui_bare", window);
            self.report_display = false;
        }
        let dark = matches!(
            window.appearance(),
            WindowAppearance::Dark | WindowAppearance::VibrantDark
        );
        let colors = if dark {
            Palette {
                background: rgb(0x191c20).into(),
                foreground: rgb(0xf0f2f5).into(),
                border: rgb(0x4c545f).into(),
                button: rgb(0x2a3038).into(),
                accent: rgb(0x364e6c).into(),
            }
        } else {
            Palette {
                background: rgb(0xf9fafb).into(),
                foreground: rgb(0x202631).into(),
                border: rgb(0xc9d1da).into(),
                button: rgb(0xeff1f4).into(),
                accent: rgb(0xdbe8fa).into(),
            }
        };
        let projects = self.fixture.projects(self.filter.read(cx).value());
        let list = uniform_list(
            "projects",
            projects.len(),
            cx.processor(move |view, range: std::ops::Range<usize>, _, cx| {
                range
                    .map(|index| view.fixture.row(projects[index], colors, button, cx))
                    .collect()
            }),
        )
        .size_full();
        let list = if let Some(scroll) = &self.scroll {
            let list = div().size_full().child(list.track_scroll(scroll));
            let scroll = scroll.clone();
            let focus = self.filter.focus_handle(cx);
            self.fixture
                .watch_viewport(list, cx, focus, move || {
                    scroll.0.borrow().base_handle.offset().y
                })
                .into_any_element()
        } else {
            list.into_any_element()
        };

        self.fixture.render(
            "GPUI bare",
            colors,
            div()
                .h(px(32.))
                .rounded_md()
                .border_1()
                .border_color(colors.border)
                .child(self.filter.clone()),
            list,
            button,
            cx,
        )
    }
}

fn button(
    id: ElementId,
    label: String,
    status: Option<&'static str>,
    colors: Palette,
    selected: Option<bool>,
    click: ClickHandler,
) -> AnyElement {
    div()
        .id(id)
        .focusable()
        .tab_stop(true)
        .role(Role::Button)
        .aria_label(match status {
            Some(status) => format!("{label} {status}"),
            None => label.clone(),
        })
        .when_some(selected, |button, selected| {
            button.w_full().aria_toggled(if selected {
                Toggled::True
            } else {
                Toggled::False
            })
        })
        .flex()
        .items_center()
        .flex_shrink_0()
        .h(px(38.))
        .px_3()
        .rounded_md()
        .bg(if selected == Some(true) {
            colors.accent
        } else {
            colors.button
        })
        .hover(move |style| style.bg(colors.accent))
        .focus(move |style| style.border_1().border_color(colors.foreground))
        .cursor_pointer()
        .child(match status {
            Some(status) => fixture::project_columns(label, status).into_any_element(),
            None => label.into_any_element(),
        })
        .on_click(click)
        .into_any_element()
}

fn main() {
    fixture::init_renderer_diagnostics();
    gpui_platform::application().run(|cx| {
        TextInput::bind_keys(cx);
        cx.intercept_keystrokes(|event, window, cx| {
            let key = &event.keystroke;
            if key.key == "tab" && key.modifiers == Modifiers::none() {
                window.focus_next(cx);
                cx.stop_propagation();
            } else if key.key == "tab"
                && key.modifiers
                    == (Modifiers {
                        shift: true,
                        ..Default::default()
                    })
            {
                window.focus_prev(cx);
                cx.stop_propagation();
            }
        })
        .detach();
        fixture::open_window("Veranda GPUI bare comparison", cx, |window, cx| {
            cx.new(|cx| Comparison::new(window, cx))
        });
        cx.activate(true);
    });
}
