//! Synthetic UI only: stock Slint, in-memory data, no backend or polling.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use slint::{ComponentHandle, Model, ModelRc, SharedString, VecModel};
use std::rc::Rc;

slint::include_modules!();
#[path = "../../comparison_log.rs"]
mod comparison_log;
#[cfg(feature = "shell-checks")]
mod shell;
#[cfg(target_os = "linux")]
include!("../../linux_display_diagnostics.rs");

fn project_name(project: i32) -> String {
    format!("project-{:03}", project + 1)
}

fn select_project(ui: &Demo, project: i32) {
    ui.set_selected_project(project);
    ui.set_project_name(project_name(project).into());
    ui.set_project_yard(format!("yard-{:02}", project / 10 + 1).into());
}

fn update_projects(ui: &Demo) {
    let yard = ui.get_selected_yard();
    let filter = ui.get_filter();
    let rows: Vec<ProjectRow> = (0..100)
        .filter(|project| {
            (yard == 0 || project / 10 + 1 == yard)
                && project_name(*project).contains(filter.as_str())
        })
        .map(|project| ProjectRow {
            id: project,
            name: project_name(project).into(),
        })
        .collect();
    ui.set_projects(ModelRc::new(VecModel::from(rows)));
    ui.set_list_title(if yard == 0 {
        "All projects".into()
    } else {
        format!("yard-{yard:02}").into()
    });
}

fn main() -> Result<(), slint::PlatformError> {
    // Fix the renderer across platforms; no patched Slint or Qt backend.
    slint::BackendSelector::new()
        .backend_name("winit".into())
        .renderer_name("software".into())
        .select()?;
    #[cfg(feature = "shell-checks")]
    let _instance = shell::single_instance();
    let ui = Demo::new()?;
    let yards: Vec<SharedString> = (1..=10)
        .map(|yard| format!("yard-{yard:02}     10 projects").into())
        .collect();
    ui.set_yards(ModelRc::new(VecModel::from(yards)));
    select_project(&ui, 0);
    update_projects(&ui);

    let log_state = {
        let log = comparison_log::enabled().then(comparison_log::StateLog::default);
        Rc::new(move |ui: &Demo| {
            if let Some(log) = &log {
                log.update(
                    ui.get_filter().as_str(),
                    ui.get_projects().row_count(),
                    ui.get_selected_yard() as usize,
                    ui.get_selected_project() as usize + 1,
                    ui.get_snapshot() as u32,
                    ui.get_editor_focused(),
                    ui.get_projects()
                        .row_data(ui.get_first_row() as usize)
                        .map(|row| row.id as usize + 1),
                );
            }
        })
    };
    let weak = ui.as_weak();
    let log = log_state.clone();
    ui.on_choose_yard(move |yard| {
        let ui = weak.unwrap();
        ui.set_selected_yard(yard);
        if yard > 0 {
            select_project(&ui, (yard - 1) * 10);
        }
        update_projects(&ui);
        log(&ui);
        println!("yard {yard}");
    });
    let weak = ui.as_weak();
    let log = log_state.clone();
    ui.on_choose_project(move |project| {
        let ui = weak.unwrap();
        select_project(&ui, project);
        log(&ui);
        println!("project {}", project + 1);
    });
    let weak = ui.as_weak();
    let log = log_state.clone();
    ui.on_filter_changed(move |filter| {
        let ui = weak.unwrap();
        ui.set_filter(filter.clone());
        update_projects(&ui);
        log(&ui);
        println!("filter {filter}");
    });
    let weak = ui.as_weak();
    let log = log_state.clone();
    ui.on_refresh(move || {
        let ui = weak.unwrap();
        ui.set_snapshot(ui.get_snapshot() + 1);
        log(&ui);
        println!("refresh {}", ui.get_snapshot());
    });
    let weak = ui.as_weak();
    let log = log_state.clone();
    ui.on_editor_focus_changed(move || log(&weak.unwrap()));
    let weak = ui.as_weak();
    let log = log_state.clone();
    ui.on_project_scroll_changed(move || log(&weak.unwrap()));
    log_state(&ui);
    #[cfg(target_os = "windows")]
    {
        // Place the entire client on the hosted desktop before the first paint.
        // Winit stores this in its creation attributes while the window is lazy.
        ui.window().set_position(slint::PhysicalPosition::new(8, 8));
        let weak = ui.as_weak();
        // One startup observation after native creation, not an idle timer.
        slint::Timer::single_shot(std::time::Duration::from_millis(100), move || {
            if let Some(ui) = weak.upgrade() {
                let window = ui.window();
                let position = window.position();
                let size = window.size();
                println!(
                    "geometry requested_outer_position=8,8 outer_position={},{} inner_physical={}x{} scale_factor={}",
                    position.x,
                    position.y,
                    size.width,
                    size.height,
                    window.scale_factor()
                );
            }
        });
    }
    #[cfg(target_os = "linux")]
    if std::env::var_os("COMPARISON_DISPLAY_DIAGNOSTICS").is_some() {
        let weak = ui.as_weak();
        slint::Timer::single_shot(std::time::Duration::from_millis(100), move || {
            if let Some(ui) = weak.upgrade() {
                let size = ui.window().size();
                report_display(
                    "slint",
                    &ui.window().window_handle(),
                    size.width,
                    size.height,
                );
            }
        });
    }
    #[cfg(feature = "shell-checks")]
    let _shell = shell::start(&ui.as_weak());
    ui.show()?;
    if comparison_log::enabled() {
        // Winit may defer the native window until the event loop resumes.
        ui.as_weak()
            .upgrade_in_event_loop(|ui| {
                let window = ui.window();
                let size = window.size();
                let scale = f64::from(window.scale_factor());
                comparison_log::window(
                    f64::from(size.width) / scale,
                    f64::from(size.height) / scale,
                    scale,
                    size.width,
                    size.height,
                );
            })
            .map_err(|error| error.to_string())?;
    }
    slint::run_event_loop()?;
    ui.hide()
}
