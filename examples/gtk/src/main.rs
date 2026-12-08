//! Matched synthetic GTK4 desktop example written with gtk4-rs.
//! The default profile includes libadwaita's system-appearance integration.
//! No backend, filesystem inventory or production actions are simulated.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::cell::Cell;
use std::rc::Rc;

use gtk::prelude::*;
use gtk::{
    Application, ApplicationWindow, Box as GtkBox, Button, Entry, Label, ListBox, ListBoxRow,
    Orientation, ScrolledWindow, ToggleButton, glib,
};

const APP_ID: &str = "org.subyard.Comparison";

#[path = "../../comparison_log.rs"]
mod comparison_log;
#[cfg(feature = "shell-checks")]
mod shell;

fn project_of(row: &ListBoxRow) -> usize {
    usize::try_from(row.index()).expect("rows are appended in project order")
}

fn project_matches(project: usize, yard: usize, filter: &str) -> bool {
    (yard == 0 || project / 10 + 1 == yard)
        && format!("project-{:03}", project + 1).contains(filter)
}

fn project_columns(project: &str, state: &str) -> GtkBox {
    let columns = GtkBox::new(Orientation::Horizontal, 0);
    columns.set_homogeneous(true);
    columns.set_margin_start(12);
    columns.set_margin_end(12);
    for text in [project, state] {
        let label = Label::new(Some(text));
        label.set_xalign(0.0);
        columns.append(&label);
    }
    columns
}

fn heading(text: &str) -> Label {
    let label = Label::new(Some(text));
    label.add_css_class("heading");
    label.set_xalign(0.0);
    label
}

fn details_text(project: usize) -> String {
    format!(
        "Project details\n\nproject-{:03}\nyard-{:02}\nNOT_CREATED\n\nSynthetic data in memory.\n\nSelect a yard or project. Edit the filter. Refresh advances the fixture snapshot.",
        project + 1,
        project / 10 + 1
    )
}

fn build_ui(app: &Application) {
    #[cfg(feature = "shell-checks")]
    if shell::forwarded_activation(app) {
        return;
    }
    let selected_yard = Rc::new(Cell::new(0usize));
    let selected_project = Rc::new(Cell::new(0usize));
    let refreshes = Rc::new(Cell::new(0u32));

    let window = ApplicationWindow::builder()
        .application(app)
        .title("Veranda GTK comparison")
        .default_width(960)
        .default_height(640)
        .build();

    // The native renderer exists after realization. Report the selected backend
    // once on first map; do not select a renderer or add idle/background work.
    let renderer_reported = Cell::new(false);
    window.connect_map(move |window| {
        if renderer_reported.replace(true) {
            return;
        }
        let renderer = window.renderer();
        println!(
            "renderer source=gtk display_backend={} gsk_type={}",
            gtk::prelude::WidgetExt::display(window).type_().name(),
            renderer
                .as_ref()
                .map(|renderer| renderer.type_().name())
                .unwrap_or("unavailable")
        );
    });

    let root = GtkBox::new(Orientation::Vertical, 12);
    root.set_margin_start(12);
    root.set_margin_end(12);
    root.set_margin_top(12);
    root.set_margin_bottom(12);
    window.set_child(Some(&root));
    let title = heading("Veranda / GTK4");
    title.set_markup("<span size='x-large' weight='bold'>Veranda / GTK4</span>");
    root.append(&title);
    let subtitle = Label::new(Some(
        "Synthetic comparison · 10 yards · 100 projects · no backend",
    ));
    subtitle.set_xalign(0.0);
    root.append(&subtitle);

    let toolbar = GtkBox::new(Orientation::Horizontal, 12);
    let refresh_button = Button::with_label("Refresh");
    let snapshot = Label::new(Some("Snapshot 0 · local fixture"));
    let filter = Entry::new();
    filter.set_size_request(240, -1);
    let editor_focus = gtk::EventControllerFocus::new();
    filter.add_controller(editor_focus.clone());
    let projects = ListBox::new();
    let scroll = ScrolledWindow::new();
    let adjustment = scroll.vadjustment();
    let log_state = {
        let selected_yard = selected_yard.clone();
        let selected_project = selected_project.clone();
        let refreshes = refreshes.clone();
        let filter = filter.downgrade();
        let editor_focus = editor_focus.downgrade();
        let adjustment = adjustment.downgrade();
        let projects = projects.downgrade();
        let log = comparison_log::enabled().then(comparison_log::StateLog::default);
        Rc::new(move || {
            if let (Some(log), Some(filter), Some(focus), Some(adjustment), Some(projects)) = (
                &log,
                filter.upgrade(),
                editor_focus.upgrade(),
                adjustment.upgrade(),
                projects.upgrade(),
            ) {
                let text = filter.text();
                let yard = selected_yard.get();
                let matches: Vec<_> = (0..100)
                    .filter(|&p| project_matches(p, yard, &text))
                    .collect();
                // Use the allocated pitch when available. The filter can change
                // the row set before GTK lays it out and clamps the adjustment.
                let scroll_top = adjustment.value();
                let row_height = f64::from(
                    projects
                        .row_at_y(scroll_top.floor() as i32)
                        .map_or(38, |row| row.height().max(38)),
                );
                let offset = scroll_top
                    .min((matches.len() as f64 * row_height - adjustment.page_size()).max(0.0));
                let first_index = (offset / row_height).floor() as usize;
                log.update(
                    text.as_str(),
                    matches.len(),
                    yard,
                    selected_project.get() + 1,
                    refreshes.get(),
                    focus.contains_focus(),
                    matches.get(first_index).map(|p| p + 1),
                );
            }
        })
    };
    if comparison_log::enabled() {
        let log = log_state.clone();
        editor_focus.connect_contains_focus_notify(move |_| log());
        let log = log_state.clone();
        adjustment.connect_value_changed(move |_| log());
        let log = log_state.clone();
        adjustment.connect_changed(move |_| log());
        root.add_tick_callback(|root, _| {
            // The root fills the client apart from its own margins.
            let width = root.width() + root.margin_start() + root.margin_end();
            let height = root.height() + root.margin_top() + root.margin_bottom();
            if root.width() == 0 || root.height() == 0 {
                return glib::ControlFlow::Continue;
            }
            comparison_log::logical_window(
                f64::from(width),
                f64::from(height),
                f64::from(root.scale_factor()),
            );
            glib::ControlFlow::Break
        });
    }
    toolbar.append(&refresh_button);
    toolbar.append(&snapshot);
    toolbar.append(&Label::new(Some("Filter:")));
    toolbar.append(&filter);
    root.append(&toolbar);

    // A normal desktop accelerator, also used by the external clipboard probe.
    let focus_filter = gtk::gio::SimpleAction::new("focus-filter", None);
    let weak_filter = filter.downgrade();
    focus_filter.connect_activate(move |_, _| {
        if let Some(entry) = weak_filter.upgrade() {
            entry.grab_focus();
            entry.select_region(0, -1);
        }
    });
    window.add_action(&focus_filter);
    // GTK4 no longer maps <Primary> to Command on macOS: it always means
    // Control. Use the platform's normal find shortcut explicitly.
    let find_shortcut = if cfg!(target_os = "macos") {
        "<Meta>f"
    } else {
        "<Control>f"
    };
    app.set_accels_for_action("win.focus-filter", &[find_shortcut]);

    {
        let refreshes = refreshes.clone();
        let log = log_state.clone();
        refresh_button.connect_clicked(move |_| {
            refreshes.set(refreshes.get() + 1);
            snapshot.set_text(&format!("Snapshot {} · local fixture", refreshes.get()));
            log();
            println!("refresh {}", refreshes.get());
        });
    }

    let body = GtkBox::new(Orientation::Horizontal, 12);
    body.set_vexpand(true);
    root.append(&body);

    let yards = GtkBox::new(Orientation::Vertical, 4);
    yards.set_size_request(200, -1);
    yards.append(&heading("Yards"));
    body.append(&yards);

    {
        let selected_yard = selected_yard.clone();
        let filter = filter.downgrade();
        projects.set_filter_func(move |row| {
            filter.upgrade().is_some_and(|filter| {
                project_matches(project_of(row), selected_yard.get(), &filter.text())
            })
        });
    }
    for project in 0..100 {
        let row = ListBoxRow::new();
        row.set_size_request(-1, 38);
        row.set_child(Some(&project_columns(
            &format!("project-{:03}", project + 1),
            "NOT_CREATED",
        )));
        projects.append(&row);
    }

    let project_pane = GtkBox::new(Orientation::Vertical, 4);
    let list_title = heading("All projects");
    project_pane.append(&list_title);
    project_pane.append(&project_columns("Project", "State"));
    scroll.set_hexpand(true);
    scroll.set_vexpand(true);
    scroll.set_child(Some(&projects));
    project_pane.append(&scroll);
    body.append(&project_pane);

    let details = Label::new(Some(&details_text(0)));
    details.set_xalign(0.0);
    details.set_yalign(0.0);
    details.set_wrap(true);
    details.set_width_chars(1);
    details.set_size_request(250, -1);
    body.append(&details);

    let select_project = {
        let selected_project = selected_project.clone();
        move |project| {
            selected_project.set(project);
            details.set_text(&details_text(project));
        }
    };
    projects.select_row(projects.row_at_index(0).as_ref());
    {
        let select_project = select_project.clone();
        let log = log_state.clone();
        projects.connect_row_selected(move |_, row| {
            if let Some(row) = row {
                let project = project_of(row);
                select_project(project);
                log();
                println!("project {}", project + 1);
            }
        });
    }
    let choose_yard = {
        let projects = projects.clone();
        let log = log_state.clone();
        move |yard: usize| {
            selected_yard.set(yard);
            list_title.set_text(&if yard == 0 {
                "All projects".to_owned()
            } else {
                format!("yard-{yard:02}")
            });
            projects.invalidate_filter();
            if yard > 0 {
                let first = (yard - 1) * 10;
                select_project(first);
                projects.select_row(projects.row_at_index(first as i32).as_ref());
            }
            log();
            println!("yard {yard}");
        }
    };
    let all_projects = ToggleButton::with_label("All projects");
    all_projects.set_active(true);
    for yard in 1..=10 {
        let button = ToggleButton::with_label(&format!("yard-{yard:02}     10 projects"));
        button.set_group(Some(&all_projects));
        button.set_size_request(-1, 38);
        let choose_yard = choose_yard.clone();
        button.connect_clicked(move |button| {
            button.set_active(true);
            choose_yard(yard);
        });
        yards.append(&button);
    }
    all_projects.connect_clicked(move |button| {
        button.set_active(true);
        choose_yard(0);
    });
    yards.append(&all_projects);

    {
        let log = log_state.clone();
        filter.connect_changed(move |entry| {
            projects.invalidate_filter();
            log();
            println!("filter {}", entry.text());
        });
    }

    log_state();
    GtkWindowExt::set_focus(&window, Some(&refresh_button));
    window.present();
    #[cfg(feature = "shell-checks")]
    {
        // Keep the tray and hotkey alive as long as the window.
        let shell = shell::start(&window);
        window.connect_destroy(move |_| {
            let _ = &shell;
        });
    }
}

fn main() -> glib::ExitCode {
    let app = Application::builder().application_id(APP_ID).build();
    #[cfg(feature = "desktop")]
    app.connect_startup(|_| {
        let started = std::time::Instant::now();
        adw::init().expect("initialize libadwaita desktop integration");
        let style = adw::StyleManager::default();
        // Follow the desktop preference, including changes while the app runs.
        // No GTK_THEME override, forced dark palette or polling timer is used.
        style.set_color_scheme(adw::ColorScheme::Default);
        println!("desktop_profile gtk4+libadwaita system_theme=true clipboard=gtk");
        println!(
            "theme source=libadwaita dark={} elapsed_ms={}",
            style.is_dark(),
            started.elapsed().as_millis()
        );
        style.connect_dark_notify(move |style| {
            println!(
                "theme source=libadwaita dark={} elapsed_ms={}",
                style.is_dark(),
                started.elapsed().as_millis()
            );
        });
    });
    app.connect_activate(build_ui);
    app.run()
}
