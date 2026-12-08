#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod fixture;

use fixture::{ClickHandler, Fixture, FixtureView, Palette};
use gpui::{prelude::*, *};
use gpui_component::{
    ActiveTheme, Root, Theme, VirtualListScrollHandle,
    button::Button,
    input::{Input, InputState},
    scroll::Scrollbar,
    v_virtual_list,
};
use std::rc::Rc;

fn fast() -> bool {
    env!("CARGO_PKG_NAME") == "veranda-gpui-fast-comparison"
}

struct Comparison {
    fixture: Fixture,
    filter: Entity<InputState>,
    scroll: VirtualListScrollHandle,
    report_display: bool,
}

impl Comparison {
    fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let filter = cx.new(|cx| InputState::new(window, cx));
        let focus = filter.read(cx).focus_handle(cx);
        let fixture = Fixture::default();
        if fixture.logging_enabled() {
            cx.on_focus(&focus, window, |_, _, cx| cx.notify()).detach();
            cx.on_blur(&focus, window, |_, _, cx| cx.notify()).detach();
            cx.observe_window_activation(window, |_, _, cx| cx.notify())
                .detach();
            cx.observe(&filter, |view, filter, cx| {
                view.fixture.filter_changed(|| filter.read(cx).value());
                cx.notify();
            })
            .detach();
        } else {
            cx.observe(&filter, |_, _, cx| cx.notify()).detach();
        }
        fixture::register_filter_focus(window, focus, cx);
        cx.observe_window_appearance(window, |_, window, cx| {
            Theme::sync_system_appearance(Some(window), cx);
            cx.notify();
        })
        .detach();
        Self {
            fixture,
            filter,
            scroll: VirtualListScrollHandle::new(),
            report_display: true,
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
            fixture::report_window(if fast() { "gpui_fast" } else { "gpui" }, window);
            self.report_display = false;
        }
        let theme = cx.theme();
        let colors = Palette {
            background: theme.background,
            foreground: theme.foreground,
            border: theme.border,
            button: theme.secondary,
            accent: theme.accent,
        };
        let projects = self.fixture.projects(&self.filter.read(cx).value());
        let rows = v_virtual_list(
            cx.entity(),
            "projects",
            Rc::new(vec![size(px(0.), px(38.)); projects.len()]),
            move |view, range, _, cx| {
                range
                    .map(|index| view.fixture.row(projects[index], colors, button, cx))
                    .collect()
            },
        )
        .track_scroll(&self.scroll)
        .size_full();
        let list = div()
            .relative()
            .size_full()
            .overflow_hidden()
            .child(rows)
            .child(Scrollbar::vertical(&self.scroll).viewport_from_layout());
        let list = if self.fixture.logging_enabled() {
            let scroll = self.scroll.clone();
            let focus = self.filter.read(cx).focus_handle(cx);
            self.fixture
                .watch_viewport(list, cx, focus, move || scroll.offset().y)
        } else {
            list
        };

        self.fixture.render(
            if fast() { "GPUI fast" } else { "GPUI" },
            colors,
            Input::new(&self.filter).aria_label("Filter projects"),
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
    let button = Button::new(id);
    let button = if let Some(status) = status {
        button
            .px_3()
            .accessibility_label(format!("{label} {status}"))
            .child(fixture::project_columns(label, status))
    } else {
        button.label(label)
    };
    button
        .h(px(38.))
        .flex_shrink_0()
        .bg(if selected == Some(true) {
            colors.accent
        } else {
            colors.button
        })
        .when_some(selected, |button, selected| {
            button.w_full().justify_start().toggled(selected)
        })
        .on_click(click)
        .into_any_element()
}

fn main() {
    fixture::init_renderer_diagnostics();
    gpui_platform::application().run(|cx| {
        gpui_component::init(cx);
        let title = if fast() {
            "Veranda GPUI fast comparison"
        } else {
            "Veranda GPUI comparison"
        };
        fixture::open_window(title, cx, |window, cx| {
            Theme::sync_system_appearance(Some(window), cx);
            let comparison = cx.new(|cx| Comparison::new(window, cx));
            cx.new(|cx| Root::new(comparison, window, cx))
        });
        cx.activate(true);
    });
}
