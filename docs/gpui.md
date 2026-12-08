# GPUI in the desktop comparison

GPUI is Zed's Apache-2.0 Rust UI framework. It retains application state in
entities and renders views as declarative element trees. GPUI lays out and draws
the elements itself, with primitives for custom layouts and virtual lists.
Platform crates provide native windows, text systems and OS services. The
comparison enables X11 and Wayland on Linux and font-kit for glyph rendering
on macOS.
[GPUI overview](https://docs.rs/crate/gpui-pre/0.3.16/source/README.md) ·
[Virtual list example](https://docs.rs/crate/gpui-pre/0.3.16/source/examples/uniform_list.rs)

## Crates and versions

| Crate | Role |
| --- | --- |
| [`gpui` 0.2.2](https://docs.rs/crate/gpui/0.2.2) | Older crates.io release from October 2025. The snapshot series carries more recent Zed changes. |
| [`gpui-pre` 0.3.16](https://docs.rs/crate/gpui-pre/0.3.16/source/Cargo.toml) | Snapshot of Zed revision `344bcda` dated 2026-12-07. The recent snapshots shipped weekly. Pin the matching platform crate because pre-1.0 API changes can affect both application and component code. [Release history](https://docs.rs/crate/gpui-pre) |
| [`gpui-fast` 0.1.22](https://docs.rs/crate/gpui-fast/0.1.22/source/Cargo.toml) | Longbridge's GPUI fork, with a matching `gpui-fast-platform` crate. It is an alternate engine for the same component library. |
| [`gpui-component` 0.13.0](https://docs.rs/crate/gpui-component/0.13.0/source/Cargo.toml) | Longbridge's styled controls and themes. The default feature uses exactly `gpui-pre` 0.3.16. The `gpui-fast` feature selects the fork with default features disabled. |

## Reference application

sheprd, formerly `herdr-gpui`, is an independent desktop client for the Herdr
daemon. Herdr is a separate project with its own terminal UI. At the reference
revision, sheprd's workspace pairs `gpui-pre` and `gpui-pre-platform` 0.3.12
with `gpui-component` 0.9.1 and applies an app-specific macOS AccessKit patch.
[Former repository address](https://github.com/penso/herdr-gpui) ·
[sheprd workspace manifest](https://github.com/sheprd-labs/sheprd/blob/3689ee169e86ac4e274c6817661029730987679c/Cargo.toml) ·
[Herdr](https://github.com/ogulcancelik/herdr)

sheprd's CI includes Windows x64 and ARM64 jobs, with the live GUI exercise
enabled on x64. Its README reports rendering through Direct3D's software
rasterizer on GPU-less hosted runners and lists IME composition, clipboard and
taskbar pinning as manual checks. This gives a precedent for running a GPUI app
on hosted Windows. Our fixture still records its own adapter and passes the
same desktop acceptance checks as the other candidates before sampling.
[sheprd CI](https://github.com/sheprd-labs/sheprd/blob/3689ee169e86ac4e274c6817661029730987679c/.github/workflows/ci.yml) ·
[sheprd README](https://github.com/sheprd-labs/sheprd/blob/3689ee169e86ac4e274c6817661029730987679c/README.md)

## Rendering on hosted runners

All three variants observed Vulkan through wgpu on Linux with Mesa's software
adapter named llvmpipe. Local Xvfb tests also observed a software OpenGL path
with Vulkan disabled. Both APIs can report the same adapter name.
[Adapter selection source](https://docs.rs/crate/gpui-pre-wgpu/0.3.16/source/src/wgpu_context.rs#615)

Windows is configured for D3D11. All three variants observed Microsoft Basic
Render Driver, the Windows software adapter.
[D3D11 device setup](https://docs.rs/crate/gpui-pre-d3d11/0.3.16/source/src/directx_devices.rs)

macOS is configured for Metal. The adapter is unknown because both pinned
backends return `None` from `gpu_specs()`.
[gpui-pre macOS backend](https://docs.rs/crate/gpui-pre-macos/0.3.16/source/src/window.rs#2315) ·
[gpui-fast macOS backend](https://docs.rs/crate/gpui-fast-macos/0.1.22/source/src/window.rs#2351)

See [renderer evidence](desktop-results.md#renderer-evidence) for the other
candidates and the scope of the hosted observations.

## Capabilities and trade-offs

| Capability | egui / eframe 0.37 | GTK4 + libadwaita | GPUI 0.3.16 + component 0.13.0 |
| --- | --- | --- | --- |
| UI and editable filter | Immediate-mode widgets and `TextEdit` | Retained widgets and `GtkEntry` | Retained entities and rendered element trees. Core provides `InputHandler` primitives. The component library supplies `Input`. |
| System appearance | Theme input from winit on Windows/macOS and an application Settings portal observer on Linux | Libadwaita `StyleManager` follows the system. In the current macOS run, the client remained dark after the system and `StyleManager` switched to light. | GPUI reads window appearance and exposes live change observers. The Linux backend reads and subscribes to the Settings portal. The app syncs the component palette at startup and on change. |
| OS text clipboard | eframe clipboard integration enabled | GDK clipboard through the text widget | GPUI clipboard APIs and component copy/paste actions |
| IME | Composition events through egui-winit | GTK input contexts and Pango text layout | Marked text through the widget's input handler. Win32 IME, AppKit text input, Wayland text-input-v3 and X11 XIM. |
| Screen-reader bridge | AccessKit on Windows, macOS and Linux | Linux AT-SPI. Windows/macOS support in the newer builds is opt-in. | AccessKit adapters for Windows UI Automation, macOS accessibility and Linux AT-SPI on both display backends. Widgets supply semantic nodes. |
| Right-to-left text | Bidi support unavailable in the pinned version | Pango bidi and widget direction | Component-level RTL layout. Complete bidi editing and mirroring across platforms are not verified. |
| Linux windowing | winit X11 and Wayland | GDK X11 and Wayland | Native X11 and Wayland backends. X11 uses XIM for composition. Wayland composition depends on compositor support for text-input-v3. |
| File dialogs and tray | Separate crates for both | Built-in file dialogs. Tray via a separate crate. | Native open/save dialogs through the platform backend, using the desktop portal on Linux. Tray integration needs external code. |

[Detailed capability sources](features.md) ·
[Desktop profiles](desktop-integration.md) ·
[GTK macOS evidence](desktop-results.md#acceptance-and-sampling) ·
[GPUI platform API](https://docs.rs/crate/gpui-pre/0.3.16/source/src/platform.rs) ·
[Linux appearance portal](https://docs.rs/crate/gpui-pre-linux/0.3.16/source/src/linux/xdg_desktop_portal.rs)

GPUI gives Rust applications control over rendering and layout, with native
platform services beneath the custom controls. That flexibility comes with
responsibility for widget behavior. Core ships a worked text-input example,
while gpui-component supplies an editable control with its own accessibility
roles, label and value handling. The pinned core already builds an AccessKit
tree from semantic elements. Custom controls must provide semantics and actions,
and the clipboard check covers text transfer. Composition and screen-reader
navigation require their own checks. Pinning the core, platform and component
versions keeps this comparison reproducible as the APIs evolve.
[Core input example](https://docs.rs/crate/gpui-pre/0.3.16/source/examples/input.rs) ·
[Component input source](https://docs.rs/crate/gpui-component/0.13.0/source/src/input/input.rs) ·
[Accessibility guide](https://docs.rs/crate/gpui-pre/0.3.16/source/src/_accessibility.rs)

### IME and accessibility backends

The pinned 0.3.16 platform crates implement composition and create AccessKit
adapters on all three desktop OSes.

| Backend | IME implementation | Accessibility bridge |
| --- | --- | --- |
| Windows | [Win32 IME composition handler](https://docs.rs/crate/gpui-pre-windows/0.3.16/source/src/events.rs#728) | [AccessKit Windows adapter](https://docs.rs/crate/gpui-pre-windows/0.3.16/source/src/window.rs#1109) |
| macOS | [AppKit text insertion and marked text](https://docs.rs/crate/gpui-pre-macos/0.3.16/source/src/window.rs#3867) | [AccessKit macOS adapter](https://docs.rs/crate/gpui-pre-macos/0.3.16/source/src/window.rs#2607) |
| Linux Wayland | [text-input-v3 commit and preedit handlers](https://docs.rs/crate/gpui-pre-linux/0.3.16/source/src/linux/wayland/client.rs#2281) | [AccessKit Unix adapter](https://docs.rs/crate/gpui-pre-linux/0.3.16/source/src/linux/wayland/window.rs#2282) |
| Linux X11 | [XIM commit and preedit handlers](https://docs.rs/crate/gpui-pre-linux/0.3.16/source/src/linux/x11/xim_handler.rs#69) | [AccessKit Unix adapter](https://docs.rs/crate/gpui-pre-linux/0.3.16/source/src/linux/x11/window.rs#2018) |

## Measurement variants

GPUI joined after the 2026-11-09 historical UI-only series. All three variants
are primary candidates in the eight-candidate main comparison.

All three variants use the common fixture and desktop acceptance contract,
including startup and live appearance, an external Unicode clipboard round
trip and Ctrl/Cmd+F focus. [Desktop acceptance](desktop-integration.md)

| Label | Build | What the comparison can show |
| --- | --- | --- |
| `gpui` | `gpui-pre` 0.3.16 + `gpui-component` 0.13.0 | Component text widget and themes on gpui-pre |
| `gpui_bare` | `gpui-pre` 0.3.16 and the matching platform crate, with a minimal application-owned input | Baseline for this fixture with GPUI primitives. The difference from `gpui` includes the controls and application code that replace the component library. |
| `gpui_fast` | `gpui-component` 0.13.0 on `gpui-fast` 0.1.22 and its matching platform crate | Uses the same component app source as `gpui` to compare the fork and its backend/dependency choices. |

The component variants use gpui-component's Input, buttons, theme and
scrollbar. Bare uses app-owned buttons and a single-line text editor with
horizontal caret scrolling, plus GPUI's core uniform list. Its editor exposes
a text-input role, label and value through GPUI's AccessKit bridge. Composition,
screen-reader navigation and editing remain separate acceptance checks.
All variants share the GPUI layout and small body text with the platform font
resolution. The component controls also apply their widget styles. Other
toolkits keep their own fonts and control sizing, so glyph size and wrapping
can differ across the fixture. The variant deltas include the complete layout,
controls, fonts and backend of each executable.
[List strategies](methodology.md#list-construction)

## Results

All three GPUI variants passed the desktop acceptance checks on Linux, Windows
and macOS, with six accepted invocations per candidate and OS. All 18 macOS
invocations reported a 960×640 logical and physical client at scale 1. The
table shows visible idle memory in MiB as median (observed range) across three
repetitions per cell. [Full results](desktop-results.md#primary-idle-results)

| Candidate | Linux PSS | Windows private working set | macOS physical footprint |
| --- | ---: | ---: | ---: |
| GPUI component | 154.92 (152.93–155.48) | 22.61 (21.00–22.85) | 28.11 (26.17–29.85) |
| GPUI bare | 135.50 (135.42–141.85) | 14.23 (13.34–14.80) | 25.78 (24.13–30.33) |
| GPUI fast | 168.23 (167.20–168.67) | 33.75 (33.73–34.05) | 28.55 (26.69–33.16) |

All three Windows executables embed SegmentHeap and PerMonitorV2. GPUI bare
had the lowest median memory of the three variants on each OS, and the macOS
ranges overlap. Linux minimized median PSS matched the visible figures to the
displayed precision. Median idle CPU fell from 0.21666–0.29165% visible to
0.00833–0.01667% minimized across the three variants.
[Windows heap and DPI policy](methodology.md#windows-heap-and-dpi-policy) ·
[Idle CPU and phase results](desktop-results.md#primary-idle-results)
