# Add GPUI to the desktop comparison

## Goal

Add GPUI (Zed's UI framework) as a full desktop candidate, measured with the same
fixture, acceptance gate and runners as egui and GTK, so the three can be compared
directly. Keep Slint, Qt and Tauri in the comparison.

## Scope

- Reference application: sheprd (formerly `herdr-gpui`), which uses crates.io
  `gpui-pre` + `gpui-component`. The crates.io `gpui` 0.2.2 is stale.
- Variants:
  - `gpui`: `gpui-pre` 0.3.16 + `gpui-component` 0.13.0 (the stack real apps use);
    primary candidate.
  - `gpui_bare`: `gpui-pre` 0.3.16 only, own minimal text input (framework floor).
  - `gpui_fast`: `gpui-component` on longbridge's `gpui-fast` fork, if it builds
    from the same source with a feature switch.
- Same fixture, title pattern, 960×640 client, system theme at startup and live,
  OS clipboard, Ctrl/Cmd+F focus; display/renderer diagnostics.
- Workflow, runner, importer and site accept the new candidates.
- Feature matrix: GPUI column with sources; a GPUI analysis page (limits, pros,
  cons, renderer parity with egui and GTK on GPU-less runners).
- CI run with egui, GTK and the GPUI variants on all three OSes, 3 repetitions.

## Steps

1. Native comparison on the branch: egui, GTK and the three GPUI variants on
   Linux, Windows and macOS, 3 repetitions.
2. Import the run; add results to docs/gpui.md, desktop results and the site.

## Acceptance

- Local: `cargo build --release --locked` for each variant on Linux, probe and
  site tests, `render_features.py --check`.
- CI: every GPUI variant passes desktop acceptance and the 120-interval
  comparison on Linux, Windows and macOS, or the failure is recorded with cause.
