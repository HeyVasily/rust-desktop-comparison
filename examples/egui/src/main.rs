//! Synthetic UI comparison only: no RPC, filesystem inventory or production actions.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use eframe::egui;
#[cfg(not(target_os = "windows"))]
use eframe::glow::HasContext;

#[cfg(target_os = "linux")]
include!("../../linux_display_diagnostics.rs");
#[path = "../../comparison_log.rs"]
mod comparison_log;
#[cfg(feature = "shell-checks")]
mod shell;
#[cfg(all(target_os = "linux", feature = "desktop"))]
mod system_theme;

struct Demo {
    #[cfg(feature = "shell-checks")]
    _shell: Option<shell::Shell>,
    #[cfg(target_os = "linux")]
    reported_display: bool,
    #[cfg(all(target_os = "linux", feature = "desktop"))]
    system_theme: Option<system_theme::SystemTheme>,
    yard: usize,
    project: usize,
    filter: String,
    refreshes: u32,
    state_log: Option<comparison_log::StateLog>,
    comparison_frames: u8,
    reported_offset: f32,
    reported_row: usize,
    focus_event: bool,
    editor_focused: bool,
}

impl Default for Demo {
    fn default() -> Self {
        Self {
            #[cfg(feature = "shell-checks")]
            _shell: None,
            #[cfg(target_os = "linux")]
            reported_display: false,
            #[cfg(all(target_os = "linux", feature = "desktop"))]
            system_theme: None,
            yard: 0,
            project: 0,
            filter: String::new(),
            refreshes: 0,
            state_log: comparison_log::enabled().then(comparison_log::StateLog::default),
            comparison_frames: 0,
            reported_offset: 0.0,
            reported_row: 0,
            focus_event: false,
            editor_focused: false,
        }
    }
}

impl eframe::App for Demo {
    fn raw_input_hook(&mut self, _ctx: &egui::Context, input: &mut egui::RawInput) {
        #[cfg(all(target_os = "linux", feature = "desktop"))]
        if let Some(theme) = &self.system_theme {
            theme.apply(input);
        }
        if self.state_log.is_some() {
            self.focus_event |= input.events.iter().any(|event| {
                matches!(
                    event,
                    egui::Event::WindowFocused(_)
                        | egui::Event::PointerButton { .. }
                        | egui::Event::Key {
                            key: egui::Key::Tab
                                | egui::Key::Enter
                                | egui::Key::Escape
                                | egui::Key::ArrowUp
                                | egui::Key::ArrowDown
                                | egui::Key::ArrowLeft
                                | egui::Key::ArrowRight,
                            pressed: true,
                            ..
                        }
                        | egui::Event::AccessKitActionRequest(_)
                )
            });
        }
    }

    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let focus_filter =
            ui.input_mut(|input| input.consume_key(egui::Modifiers::COMMAND, egui::Key::F));
        #[cfg(target_os = "linux")]
        if !self.reported_display && std::env::var_os("COMPARISON_DISPLAY_DIAGNOSTICS").is_some() {
            let size = ui.max_rect().size() * ui.ctx().pixels_per_point();
            report_display("egui", _frame, size.x.round() as u32, size.y.round() as u32);
            self.reported_display = true;
        }
        let logging = self.state_log.is_some();
        let startup = logging && self.comparison_frames == 0;
        let mut fixture_changed = startup;
        let mut scroll_offset = 0.0;
        egui::Panel::top("header").exact_size(100.0).show(ui, |ui| {
            ui.add_space(12.0);
            ui.heading("Veranda / egui");
            ui.label("Synthetic comparison · 10 yards · 100 projects · no backend");
            ui.horizontal(|ui| {
                if ui.button("Refresh").clicked() {
                    fixture_changed |= logging;
                    self.refreshes += 1;
                    println!("refresh {}", self.refreshes);
                }
                ui.label(format!("Snapshot {} · local fixture", self.refreshes));
                ui.label("Filter:");
                let filter = ui.add(
                    egui::TextEdit::singleline(&mut self.filter)
                        .id(egui::Id::unique("project-filter"))
                        .desired_width(240.0),
                );
                if focus_filter {
                    filter.request_focus();
                }
                if filter.changed() {
                    fixture_changed |= logging;
                    println!("filter {:?}", self.filter);
                }
            });
        });
        egui::Panel::left("yards")
            .exact_size(200.0)
            .resizable(false)
            .show(ui, |ui| {
                ui.add_space(12.0);
                ui.heading("Yards");
                for yard in 0..10 {
                    if ui
                        .add_sized(
                            [ui.available_width(), 38.0],
                            egui::Button::selectable(
                                self.yard == yard + 1,
                                format!("yard-{:02}     10 projects", yard + 1),
                            ),
                        )
                        .clicked()
                    {
                        fixture_changed |= logging;
                        self.yard = yard + 1;
                        self.project = yard * 10;
                        println!("yard {}", self.yard);
                    }
                }
                if ui
                    .selectable_label(self.yard == 0, "All projects")
                    .clicked()
                {
                    fixture_changed |= logging;
                    self.yard = 0;
                    println!("yard 0");
                }
            });
        egui::Panel::right("details").exact_size(250.0).resizable(false).show(ui, |ui| {
            ui.add_space(12.0);
            ui.heading("Project details");
            ui.separator();
            ui.label(format!("project-{:03}", self.project + 1));
            ui.label(format!("yard-{:02}", self.project / 10 + 1));
            ui.label("NOT_CREATED");
            ui.add_space(16.0);
            ui.label("Synthetic data in memory.");
            ui.label("Select a yard or project. Edit the filter. Refresh advances the fixture snapshot.");
        });
        egui::CentralPanel::default().show(ui, |ui| {
            ui.heading(if self.yard == 0 {
                "All projects".to_owned()
            } else {
                format!("yard-{:02}", self.yard)
            });
            ui.label("Project                                      State");
            ui.separator();
            ui.spacing_mut().item_spacing.y = 0.0;
            let list = egui::ScrollArea::vertical().show(ui, |ui| {
                for project in 0..100 {
                    let name = format!("project-{:03}", project + 1);
                    if (self.yard == 0 || project / 10 + 1 == self.yard)
                        && name.contains(&self.filter)
                    {
                        if ui
                            .add_sized(
                                [ui.available_width(), 38.0],
                                egui::Button::selectable(
                                    self.project == project,
                                    format!("{name}                 NOT_CREATED"),
                                ),
                            )
                            .clicked()
                        {
                            fixture_changed |= logging;
                            self.project = project;
                            println!("project {}", self.project + 1);
                        }
                    }
                }
            });
            if logging {
                scroll_offset = list.state.unclamped_offset().y;
            }
        });
        if let Some(log) = &self.state_log {
            if std::mem::take(&mut self.focus_event) || startup || focus_filter {
                let focused = ui.input(|input| input.focused)
                    && ui.memory(|memory| memory.has_focus(egui::Id::unique("project-filter")));
                fixture_changed |= focused != self.editor_focused;
                self.editor_focused = focused;
            }
            if scroll_offset != self.reported_offset {
                self.reported_offset = scroll_offset;
                let first_index = comparison_log::row_at_offset(f64::from(scroll_offset));
                fixture_changed |= first_index != self.reported_row;
                self.reported_row = first_index;
            }
            if fixture_changed {
                let mut matches = 0;
                let mut first_visible = None;
                for project in 0..100 {
                    if (self.yard == 0 || project / 10 + 1 == self.yard)
                        && format!("project-{:03}", project + 1).contains(&self.filter)
                    {
                        if matches == self.reported_row {
                            first_visible = Some(project + 1);
                        }
                        matches += 1;
                    }
                }
                log.update(
                    &self.filter,
                    matches,
                    self.yard,
                    self.project + 1,
                    self.refreshes,
                    self.editor_focused,
                    first_visible,
                );
            }
            match self.comparison_frames {
                0 => {
                    // Eframe shows the native window after painting its first frame.
                    ui.ctx().request_repaint();
                    self.comparison_frames = 1;
                }
                1 => {
                    let ctx = ui.ctx();
                    let size = ctx.viewport_rect().size();
                    comparison_log::logical_window(
                        f64::from(size.x),
                        f64::from(size.y),
                        f64::from(ctx.pixels_per_point()),
                    );
                    self.comparison_frames = 2;
                }
                _ => {}
            }
        }
    }
}

fn main() -> eframe::Result {
    println!(
        "desktop_profile={} clipboard={} links={} system_fonts={}",
        if cfg!(feature = "desktop") {
            "desktop"
        } else {
            "diagnostic-core"
        },
        if cfg!(feature = "desktop") {
            "os"
        } else {
            "internal-only"
        },
        cfg!(feature = "desktop"),
        cfg!(feature = "desktop"),
    );
    #[cfg(feature = "shell-checks")]
    let _instance = shell::single_instance();
    #[cfg(target_os = "windows")]
    let options = {
        // Hosted Windows desktops expose OpenGL 1.1. DX12 supports their WARP
        // software adapter and uses hardware when available; report the selection.
        let mut setup = eframe::egui_wgpu::WgpuSetupCreateNew::without_display_handle();
        setup.instance_descriptor.backends = eframe::wgpu::Backends::DX12;
        // Use Windows' built-in shader compiler, avoiding an untracked DXC DLL.
        setup
            .instance_descriptor
            .backend_options
            .dx12
            .shader_compiler = eframe::wgpu::Dx12Compiler::Fxc;
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default().with_inner_size([960.0, 640.0]),
            renderer: eframe::Renderer::Wgpu,
            wgpu_options: eframe::WgpuConfiguration {
                wgpu_setup: setup.into(),
                ..Default::default()
            },
            ..Default::default()
        }
    };
    #[cfg(not(target_os = "windows"))]
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default().with_inner_size([960.0, 640.0]),
        renderer: eframe::Renderer::Glow,
        ..Default::default()
    };
    eframe::run_native(
        "Veranda egui comparison",
        options,
        Box::new(|cc| {
            #[cfg(target_os = "windows")]
            if let Some(render_state) = &cc.wgpu_render_state {
                let info = render_state.adapter.get_info();
                println!(
                    "renderer wgpu backend={:?} adapter={:?} device_type={:?} driver={:?} driver_info={:?} shader_compiler=Fxc",
                    info.backend, info.name, info.device_type, info.driver, info.driver_info
                );
            }
            #[cfg(not(target_os = "windows"))]
            if let Some(gl) = &cc.gl {
                // The creation callback owns a current OpenGL context.
                let renderer = unsafe { gl.get_parameter_string(eframe::glow::RENDERER) };
                let version = unsafe { gl.get_parameter_string(eframe::glow::VERSION) };
                println!(
                    "renderer source=egui backend=OpenGL adapter={renderer:?} gl_version={version:?}"
                );
            }
            // Follow the OS light/dark preference (egui's default ThemePreference::System);
            // when the OS reports none, use light instead of egui's dark fallback.
            cc.egui_ctx
                .options_mut(|options| options.fallback_theme = egui::Theme::Light);
            cc.egui_ctx.set_theme(egui::ThemePreference::System);
            #[cfg(all(target_os = "linux", feature = "desktop"))]
            let system_theme = match system_theme::SystemTheme::start(cc.egui_ctx.clone()) {
                Ok(theme) => Some(theme),
                Err(error) => {
                    eprintln!("system_theme portal worker unavailable: {error}");
                    None
                }
            };
            #[cfg(feature = "shell-checks")]
            return Ok(Box::new(Demo {
                _shell: shell::start(&cc.egui_ctx),
                #[cfg(all(target_os = "linux", feature = "desktop"))]
                system_theme,
                ..Demo::default()
            }));
            #[cfg(not(feature = "shell-checks"))]
            Ok(Box::new(Demo {
                #[cfg(all(target_os = "linux", feature = "desktop"))]
                system_theme,
                ..Demo::default()
            }))
        }),
    )
}
