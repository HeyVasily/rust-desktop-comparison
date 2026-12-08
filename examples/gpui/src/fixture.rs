use gpui::{prelude::*, *};
use std::{
    cell::{Cell, RefCell},
    rc::Rc,
};

#[path = "../../comparison_log.rs"]
mod comparison_log;

pub fn schedule_window_log(window: &Window) {
    if comparison_log::enabled() {
        window.on_next_frame(|window, _| {
            let size = window.viewport_size();
            comparison_log::logical_window(
                f32::from(size.width).into(),
                f32::from(size.height).into(),
                window.scale_factor().into(),
            );
        });
    }
}

#[cfg(target_os = "linux")]
include!("../../linux_display_diagnostics.rs");

pub fn register_filter_focus(window: &Window, focus: FocusHandle, cx: &mut App) {
    let handle = window.window_handle();
    // The filter shortcut also applies when no rendered element has focus.
    cx.intercept_keystrokes(move |event, window, cx| {
        let key = &event.keystroke;
        if window.window_handle() == handle
            && key.key == "f"
            && key.modifiers == Modifiers::secondary_key(cx)
        {
            window.focus(&focus, cx);
            cx.stop_propagation();
        }
    })
    .detach();
}

const CLIENT_SIZE: Size<Pixels> = size(px(960.), px(640.));

fn window_options(title: &str, cx: &App) -> WindowOptions {
    let bounds = Bounds::centered(None, CLIENT_SIZE, cx);
    #[cfg(target_os = "macos")]
    let bounds = Bounds::new(
        point(bounds.origin.x.round(), bounds.origin.y.round()),
        bounds.size,
    );

    WindowOptions {
        titlebar: Some(TitlebarOptions {
            title: Some(title.to_owned().into()),
            ..Default::default()
        }),
        window_bounds: Some(WindowBounds::Windowed(bounds)),
        #[cfg(target_os = "macos")]
        show: false,
        ..Default::default()
    }
}

#[cfg(target_os = "linux")]
mod wgpu_backend {
    use std::sync::OnceLock;

    static BACKEND: OnceLock<String> = OnceLock::new();
    pub(super) struct SelectionLog;

    impl log::Log for SelectionLog {
        fn enabled(&self, metadata: &log::Metadata<'_>) -> bool {
            metadata.level() == log::Level::Info && metadata.target() == "gpui_wgpu::wgpu_context"
        }

        fn log(&self, record: &log::Record<'_>) {
            if self.enabled(record.metadata()) {
                // Both pinned GPUI renderers log this when they select the actual device.
                let message = record.args().to_string();
                if let Some((_, backend)) = message
                    .strip_prefix("Selected GPU adapter: ")
                    .and_then(|selection| selection.rsplit_once(" ("))
                    && let Some(backend) = backend.strip_suffix(')')
                {
                    let _ = BACKEND.set(backend.to_owned());
                }
            }
        }

        fn flush(&self) {}
    }

    pub(super) fn selected() -> &'static str {
        BACKEND.get().map_or("unavailable", String::as_str)
    }
}

pub fn init_renderer_diagnostics() {
    #[cfg(target_os = "linux")]
    {
        log::set_logger(&wgpu_backend::SelectionLog).expect("install GPUI renderer diagnostics");
        log::set_max_level(log::LevelFilter::Info);
    }
}

pub fn open_window<V: Render + 'static>(
    title: &'static str,
    cx: &mut App,
    build: impl FnOnce(&mut Window, &mut App) -> Entity<V> + 'static,
) {
    let opening = cx.open_window(window_options(title, cx), move |window, cx| {
        #[cfg(target_os = "macos")]
        {
            // GPUI sets the frame origin after initWithContentRect. Request
            // the client size once at the final origin, before showing it.
            // Both AppKit operations run in order on GPUI's main queue.
            window.resize(CLIENT_SIZE);
            window.activate_window();
        }
        build(window, cx)
    });
    cx.spawn(async move |_| {
        if let Err(error) = opening.await {
            eprintln!("Could not open {title}: {error:#}");
            std::process::exit(1);
        }
    })
    .detach();
}

pub fn report_renderer(window: &Window) {
    let renderer = if cfg!(target_os = "windows") {
        "D3D11"
    } else if cfg!(target_os = "macos") {
        "Metal"
    } else {
        "wgpu"
    };
    #[cfg(target_os = "linux")]
    let renderer = format!("{renderer} backend={}", wgpu_backend::selected());
    if let Some(gpu) = window.gpu_specs() {
        println!(
            "renderer source=gpui renderer={renderer} adapter={:?} driver={:?} driver_info={:?} software={}",
            gpu.device_name, gpu.driver_name, gpu.driver_info, gpu.is_software_emulated,
        );
    } else {
        println!("renderer source=gpui renderer={renderer} adapter=unavailable");
    }
}

#[cfg(target_os = "linux")]
pub fn report_window(name: &str, window: &Window) {
    if std::env::var_os("COMPARISON_DISPLAY_DIAGNOSTICS").is_some() {
        let size = window.viewport_size();
        let scale = window.scale_factor();
        report_display(
            name,
            window,
            (f32::from(size.width) * scale).round() as u32,
            (f32::from(size.height) * scale).round() as u32,
        );
    }
}

#[derive(Clone, Copy)]
pub struct Palette {
    pub background: Hsla,
    pub foreground: Hsla,
    pub border: Hsla,
    pub button: Hsla,
    pub accent: Hsla,
}

pub type ClickHandler = Box<dyn Fn(&ClickEvent, &mut Window, &mut App)>;
pub type Control =
    fn(ElementId, String, Option<&'static str>, Palette, Option<bool>, ClickHandler) -> AnyElement;

pub fn project_columns(name: impl Into<SharedString>, status: &'static str) -> impl IntoElement {
    div()
        .flex()
        .w_full()
        .child(div().flex_1().min_w_0().child(name.into()))
        .child(div().flex_1().min_w_0().child(status))
}

pub trait FixtureView: Sized + 'static {
    fn fixture(&self) -> &Fixture;
    fn fixture_mut(&mut self) -> &mut Fixture;
}

#[derive(Default)]
struct ViewportLog {
    state: comparison_log::StateLog,
    filter: RefCell<SharedString>,
    last_viewport: Cell<Option<(Pixels, bool)>>,
    dirty: Cell<bool>,
}

pub struct Fixture {
    yard: usize,
    project: usize,
    refreshes: u32,
    log: Option<Rc<ViewportLog>>,
}

impl Default for Fixture {
    fn default() -> Self {
        Self {
            yard: 0,
            project: 0,
            refreshes: 0,
            log: comparison_log::enabled().then(Rc::default),
        }
    }
}

impl Fixture {
    pub fn logging_enabled(&self) -> bool {
        self.log.is_some()
    }

    fn state_changed(&self) {
        if let Some(log) = &self.log {
            log.dirty.set(true);
        }
    }

    pub fn filter_changed(&self, read: impl FnOnce() -> SharedString) {
        if let Some(log) = &self.log {
            let value = read();
            let mut last_filter = log.filter.borrow_mut();
            if *last_filter != value {
                *last_filter = value;
                log.dirty.set(true);
            }
        }
    }

    pub fn watch_viewport<T: FixtureView>(
        &self,
        list: Div,
        cx: &Context<T>,
        focus: FocusHandle,
        offset: impl Fn() -> Pixels + 'static,
    ) -> Div {
        let Some(log) = self.log.clone() else {
            return list;
        };
        let view = cx.weak_entity();
        // Both list implementations clamp their offset during child prepaint.
        list.on_children_prepainted(move |_, window, cx| {
            let offset = offset();
            let focused = window.is_window_active() && focus.is_focused(window);
            let viewport = Some((offset, focused));
            if !log.dirty.replace(false) && log.last_viewport.get() == viewport {
                return;
            }
            log.last_viewport.set(viewport);
            let Some(view) = view.upgrade() else { return };
            let fixture = view.read(cx).fixture();
            let filter = log.filter.borrow();
            let projects = fixture.projects(&filter);
            let index = comparison_log::row_at_offset(-offset.to_f64());
            log.state.update(
                &filter,
                projects.len(),
                fixture.yard,
                fixture.project + 1,
                fixture.refreshes,
                focused,
                projects.get(index).copied(),
            );
        })
    }

    pub fn projects(&self, filter: &str) -> Vec<usize> {
        (1..=100)
            .filter(|&project| self.yard == 0 || (project - 1) / 10 + 1 == self.yard)
            .filter(|project| format!("project-{project:03}").contains(filter))
            .collect()
    }

    pub fn row<T: FixtureView>(
        &self,
        project: usize,
        colors: Palette,
        control: Control,
        cx: &Context<T>,
    ) -> AnyElement {
        control(
            ("project", project).into(),
            format!("project-{project:03}"),
            Some("NOT_CREATED"),
            colors,
            Some(self.project + 1 == project),
            Box::new(cx.listener(move |view, _, _, cx| {
                let fixture = view.fixture_mut();
                fixture.project = project - 1;
                fixture.state_changed();
                println!("project {project}");
                cx.notify();
            })),
        )
    }

    pub fn render<T: FixtureView>(
        &self,
        toolkit: &str,
        colors: Palette,
        filter: impl IntoElement,
        projects: impl IntoElement,
        control: Control,
        cx: &Context<T>,
    ) -> impl IntoElement {
        let heading = |text: String| div().font_weight(FontWeight::SEMIBOLD).child(text);
        let yard_button = |yard| {
            let label = if yard == 0 {
                "All projects".to_owned()
            } else {
                format!("yard-{yard:02}  10 projects")
            };
            control(
                ("yard", yard).into(),
                label,
                None,
                colors,
                Some(self.yard == yard),
                Box::new(cx.listener(move |view, _, _, cx| {
                    let fixture = view.fixture_mut();
                    fixture.yard = yard;
                    if yard > 0 {
                        fixture.project = (yard - 1) * 10;
                    }
                    fixture.state_changed();
                    println!("yard {yard}");
                    cx.notify();
                })),
            )
        };

        div()
            .size_full()
            .flex()
            .flex_col()
            .bg(colors.background)
            .text_color(colors.foreground)
            .text_sm()
            .child(
                div().flex().flex_col().px_3().py_2().border_b_1().border_color(colors.border)
                    .child(heading(format!("Veranda / {toolkit}")).text_xl())
                    .child("Synthetic comparison · 10 yards · 100 projects · no backend")
                    .child(div().flex().items_center().gap_3()
                        .child(control("refresh".into(), "Refresh".to_owned(), None, colors, None,
                            Box::new(cx.listener(move |view, _, _, cx| {
                                let fixture = view.fixture_mut();
                                fixture.refreshes += 1;
                                fixture.state_changed();
                                println!("refresh {}", fixture.refreshes);
                                cx.notify();
                            }))))
                        .child(format!("Snapshot {} · local fixture", self.refreshes))
                        .child("Filter:")
                        .child(div().w(px(240.)).child(filter))),
            )
            .child(
                div().flex().flex_1().min_h_0()
                    .child(div().flex().flex_col().flex_shrink_0().w(px(200.)).px_3().pt_2().pb_3().gap_1().border_r_1().border_color(colors.border)
                        .child(heading("Yards".to_owned()))
                        .children((1..=10).map(yard_button))
                        .child(yard_button(0)))
                    .child(div().flex().flex_col().flex_1().min_w_0().px_3().pt_2().pb_3().gap_1()
                        .child(heading(if self.yard == 0 { "All projects".to_owned() } else { format!("yard-{:02}", self.yard) }))
                        .child(div().px_3().child(project_columns("Project", "State")))
                        .child(div().flex_1().min_h_0().child(projects)))
                    .child(div().flex().flex_col().flex_shrink_0().w(px(250.)).px_3().pt_2().pb_3().gap_1().border_l_1().border_color(colors.border)
                        .child(heading("Project details".to_owned()))
                        .child(format!("project-{:03}", self.project + 1))
                        .child(format!("yard-{:02}", self.project / 10 + 1))
                        .child("NOT_CREATED")
                        .child(div().mt_3().child("Synthetic data in memory."))
                        .child("Select a yard or project. Edit the filter. Refresh advances the fixture snapshot.")),
            )
    }
}
