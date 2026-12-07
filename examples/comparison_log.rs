// Shared by apps that report native geometry or log complete fixture snapshots.
#![allow(dead_code)]

use std::io::Write;

pub fn enabled() -> bool {
    std::env::var_os("COMPARISON_STATE_LOG").is_some_and(|value| value == "1")
}

fn write_line(args: std::fmt::Arguments<'_>) {
    let mut stdout = std::io::stdout().lock();
    // A desktop launch can have no stdout at all.
    let _ = writeln!(stdout, "{args}");
    let _ = stdout.flush();
}

pub fn state(filter_len: usize, matches: usize, project: usize, snapshot: u32, focused: bool) {
    write_line(format_args!(
        "COMPARISON_STATE filter_len={filter_len} matches={matches} selected=project-{project:03} snapshot={snapshot} editor_focused={}",
        u8::from(focused)
    ));
}

pub fn window(width: f64, height: f64, scale: f64, physical_width: u32, physical_height: u32) {
    write_line(format_args!(
        "COMPARISON_WINDOW logical={width}x{height} scale={scale} physical={physical_width}x{physical_height}"
    ));
}

pub fn logical_window(width: f64, height: f64, scale: f64) {
    window(
        width,
        height,
        scale,
        (width * scale).round() as u32,
        (height * scale).round() as u32,
    );
}

// Immediate-mode input and native signals can both rerun a state observer
// without changing the fixture. Compare the full filter, including its text.
type State = (String, usize, usize, usize, u32, bool);

#[derive(Default)]
pub struct StateLog(std::cell::RefCell<Option<State>>);

impl StateLog {
    pub fn update(
        &self,
        filter: &str,
        matches: usize,
        yard: usize,
        project: usize,
        snapshot: u32,
        focused: bool,
    ) {
        let mut previous = self.0.borrow_mut();
        if previous.as_ref().is_some_and(|last| {
            (last.0.as_str(), last.1, last.2, last.3, last.4, last.5)
                == (filter, matches, yard, project, snapshot, focused)
        }) {
            return;
        }
        *previous = Some((filter.to_owned(), matches, yard, project, snapshot, focused));
        state(filter.chars().count(), matches, project, snapshot, focused);
    }
}
