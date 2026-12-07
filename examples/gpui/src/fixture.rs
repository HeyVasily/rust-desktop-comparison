use gpui::{prelude::*, *};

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

fn window_options(title: &str, cx: &App) -> WindowOptions {
    WindowOptions {
        titlebar: Some(TitlebarOptions {
            title: Some(title.to_owned().into()),
            ..Default::default()
        }),
        window_bounds: Some(WindowBounds::Windowed(Bounds::centered(
            None,
            size(px(960.), px(640.)),
            cx,
        ))),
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
    let opening = cx.open_window(window_options(title, cx), build);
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
pub type Control = fn(ElementId, String, Palette, Option<bool>, ClickHandler) -> AnyElement;

#[derive(Default)]
pub struct Fixture {
    yard: usize,
    project: usize,
    refreshes: u32,
}

impl Fixture {
    pub fn projects(&self, filter: &str) -> Vec<usize> {
        (1..=100)
            .filter(|&project| self.yard == 0 || (project - 1) / 10 + 1 == self.yard)
            .filter(|project| format!("project-{project:03}").contains(filter))
            .collect()
    }

    pub fn row<T: 'static>(
        &self,
        project: usize,
        colors: Palette,
        state: fn(&mut T) -> &mut Self,
        control: Control,
        cx: &Context<T>,
    ) -> AnyElement {
        control(
            ("project", project).into(),
            format!("project-{project:03}           NOT_CREATED"),
            colors,
            Some(self.project + 1 == project),
            Box::new(cx.listener(move |view, _, _, cx| {
                state(view).project = project - 1;
                println!("project {project}");
                cx.notify();
            })),
        )
    }

    pub fn render<T: 'static>(
        &self,
        toolkit: &str,
        colors: Palette,
        filter: impl IntoElement,
        projects: impl IntoElement,
        state: fn(&mut T) -> &mut Self,
        control: Control,
        cx: &Context<T>,
    ) -> impl IntoElement {
        let heading = |text: String| div().font_weight(FontWeight::SEMIBOLD).child(text);
        let yard_button = |yard| {
            let label = if yard == 0 {
                "All projects".to_owned()
            } else {
                format!("yard-{yard:02}     10 projects")
            };
            control(
                ("yard", yard).into(),
                label,
                colors,
                Some(self.yard == yard),
                Box::new(cx.listener(move |view, _, _, cx| {
                    let fixture = state(view);
                    fixture.yard = yard;
                    if yard > 0 {
                        fixture.project = (yard - 1) * 10;
                    }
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
                div().flex().flex_col().p_3().gap_1().border_b_1().border_color(colors.border)
                    .child(heading(format!("Veranda / {toolkit}")).text_xl())
                    .child("Synthetic comparison · 10 yards · 100 projects · no backend")
                    .child(div().flex().items_center().gap_3()
                        .child(control("refresh".into(), "Refresh".to_owned(), colors, None,
                            Box::new(cx.listener(move |view, _, _, cx| {
                                let fixture = state(view);
                                fixture.refreshes += 1;
                                println!("refresh {}", fixture.refreshes);
                                cx.notify();
                            }))))
                        .child(format!("Snapshot {} · local fixture", self.refreshes))
                        .child("Filter:")
                        .child(div().w(px(240.)).child(filter))),
            )
            .child(
                div().flex().flex_1().min_h_0()
                    .child(div().flex().flex_col().flex_shrink_0().w(px(210.)).p_3().gap_1().border_r_1().border_color(colors.border)
                        .child(heading("Yards".to_owned()))
                        .children((1..=10).map(yard_button))
                        .child(yard_button(0)))
                    .child(div().flex().flex_col().flex_1().min_w_0().p_3().gap_1()
                        .child(heading(if self.yard == 0 { "All projects".to_owned() } else { format!("yard-{:02}", self.yard) }))
                        .child("Project                                      State")
                        .child(div().flex_1().min_h_0().child(projects)))
                    .child(div().flex().flex_col().flex_shrink_0().w(px(250.)).p_3().gap_1().border_l_1().border_color(colors.border)
                        .child(heading("Project details".to_owned()))
                        .child(format!("project-{:03}", self.project + 1))
                        .child(format!("yard-{:02}", self.project / 10 + 1))
                        .child("NOT_CREATED")
                        .child(div().mt_3().child("Synthetic data in memory."))
                        .child("Select a yard or project. Edit the filter. Refresh advances the fixture snapshot.")),
            )
    }
}
