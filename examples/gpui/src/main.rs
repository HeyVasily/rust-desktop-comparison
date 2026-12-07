mod fixture;

use fixture::{ClickHandler, Fixture, Palette};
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
        fixture::register_filter_focus(window, filter.read(cx).focus_handle(cx), cx);
        cx.observe(&filter, |_, _, cx| cx.notify()).detach();
        cx.observe_window_appearance(window, |_, window, cx| {
            Theme::sync_system_appearance(Some(window), cx);
            cx.notify();
        })
        .detach();
        Self {
            fixture: Fixture::default(),
            filter,
            scroll: VirtualListScrollHandle::new(),
            report_display: true,
        }
    }
}

impl Render for Comparison {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        if self.report_display {
            fixture::report_renderer(window);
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
        let state: fn(&mut Self) -> &mut Fixture = |view| &mut view.fixture;
        let rows = v_virtual_list(
            cx.entity(),
            "projects",
            Rc::new(vec![size(px(0.), px(38.)); projects.len()]),
            move |view, range, _, cx| {
                range
                    .map(|index| view.fixture.row(projects[index], colors, state, button, cx))
                    .collect()
            },
        )
        .track_scroll(&self.scroll)
        .gap_1()
        .size_full();
        let list = div()
            .relative()
            .size_full()
            .overflow_hidden()
            .child(rows)
            .child(Scrollbar::vertical(&self.scroll).viewport_from_layout());

        self.fixture.render(
            if fast() { "GPUI fast" } else { "GPUI" },
            colors,
            Input::new(&self.filter),
            list,
            state,
            button,
            cx,
        )
    }
}

fn button(
    id: ElementId,
    label: String,
    colors: Palette,
    selected: Option<bool>,
    click: ClickHandler,
) -> AnyElement {
    Button::new(id)
        .label(label)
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
