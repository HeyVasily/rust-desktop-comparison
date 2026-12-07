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

The GPUI column describes the pinned `gpui-pre` path and the expected runner
behavior. The egui and GTK columns describe the existing desktop run.
[Observed runner images and renderers](desktop-results.md#observed-runtime-inventory)

| Runner | GPUI | egui / eframe | GTK4 + libadwaita |
| --- | --- | --- | --- |
| Ubuntu 24.04, X11/Xvfb | wgpu prefers Vulkan among otherwise equally ranked adapters. The Vulkan software path uses Mesa lavapipe. With Vulkan disabled, GPUI fell back to wgpu's OpenGL backend on Mesa llvmpipe in a local Xvfb test. CI will record the graphics API selected by each run. [Adapter ranking](https://docs.rs/crate/gpui-pre-wgpu/0.3.16/source/src/wgpu_context.rs#615) · [Mesa Vulkan release notes](https://docs.mesa3d.org/relnotes/21.1.0.html#new-features) | Glow/OpenGL on Mesa llvmpipe | GSK GL on Mesa llvmpipe |
| Windows Server 2022 | D3D11 tries enumerated DXGI adapters, including a usable software adapter when Windows exposes one. WARP is the expected software path. [D3D11 device setup](https://docs.rs/crate/gpui-pre-d3d11/0.3.16/source/src/directx_devices.rs) · [Microsoft WARP guide](https://learn.microsoft.com/en-us/windows/win32/direct3darticles/directx-warp) | wgpu/DX12 on Microsoft Basic Render Driver, reported as a CPU device | GSK Cairo software rendering |
| macOS 15, Apple M1 (Virtual) | Metal targets the device exposed to the guest. Both pinned macOS backends return `None` from `gpu_specs()`, so every GPUI variant logs `renderer=Metal adapter=unavailable`. [gpui-pre macOS backend](https://docs.rs/crate/gpui-pre-macos/0.3.16/source/src/window.rs#2315) · [gpui-fast macOS backend](https://docs.rs/crate/gpui-fast-macos/0.1.22/source/src/window.rs#2351) | Glow/OpenGL on Apple Software Renderer | GSK GL |

Driver and renderer allocations are part of each measured process. On Linux,
both software paths can report an adapter named llvmpipe. The selected graphics
API distinguishes the Vulkan and OpenGL paths. Interpret each variant's memory
cost using the recorded backend and any adapter information exposed by the app.
[Measurement method](methodology.md#provenance-and-interpretation-limits)

## Capabilities and trade-offs

| Capability | egui / eframe 0.37 | GTK4 + libadwaita | GPUI 0.3.16 + component 0.13.0 |
| --- | --- | --- | --- |
| UI and editable filter | Immediate-mode widgets and `TextEdit` | Retained widgets and `GtkEntry` | Retained entities and rendered element trees. Core provides `InputHandler` primitives. The component library supplies `Input`. |
| System appearance | Theme input from winit on Windows/macOS and an application Settings portal observer on Linux | Libadwaita `StyleManager` follows the system. The published macOS run exposed a live light-transition repaint failure. | GPUI reads window appearance and exposes live change observers. The Linux backend reads and subscribes to the Settings portal. The app syncs the component palette at startup and on change. |
| OS text clipboard | eframe clipboard integration enabled | GDK clipboard through the text widget | GPUI clipboard APIs and component copy/paste actions |
| IME | Composition events through egui-winit | GTK input contexts and Pango text layout | Marked text through the widget's input handler. Win32 IME, AppKit text input, Wayland text-input-v3 and X11 XIM. |
| Screen-reader bridge | AccessKit on Windows, macOS and Linux | Linux AT-SPI. Windows/macOS support in the newer builds is opt-in. | AccessKit adapters for Windows UI Automation, macOS accessibility and Linux AT-SPI on both display backends. Widgets supply semantic nodes. |
| Right-to-left text | Bidi support unavailable in the pinned version | Pango bidi and widget direction | Component-level RTL layout. Complete bidi editing and mirroring across platforms are not verified. |
| Linux windowing | winit X11 and Wayland | GDK X11 and Wayland | Native X11 and Wayland backends. X11 uses XIM for composition. Wayland composition depends on compositor support for text-input-v3. |
| File dialogs and tray | Separate crates for both | Built-in file dialogs. Tray via a separate crate. | Native open/save dialogs through the platform backend, using the desktop portal on Linux. Tray integration needs external code. |

[Detailed capability sources](features.md) ·
[Desktop profiles and GTK macOS evidence](desktop-integration.md) ·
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

GPUI joined the comparison after the 2026-11-09 historical UI-only series.

All three variants use the common fixture and desktop acceptance contract,
including startup and live appearance, an external Unicode clipboard round
trip and Ctrl/Cmd+F focus. [Desktop acceptance](desktop-integration.md)

| Label | Build | What the comparison can show |
| --- | --- | --- |
| `gpui` | `gpui-pre` 0.3.16 + `gpui-component` 0.13.0 | Primary desktop candidate with the component text widget and themes |
| `gpui_bare` | `gpui-pre` 0.3.16 and the matching platform crate, with a minimal application-owned input | Baseline for this fixture with GPUI primitives. The difference from `gpui` includes the controls and application code that replace the component library. |
| `gpui_fast` | `gpui-component` 0.13.0 on `gpui-fast` 0.1.22 and its matching platform crate | Uses the same component app source as `gpui` to compare the fork and its backend/dependency choices. |

## Results

[Run 47847919240](https://github.com/HeyVasily/rust-desktop-comparison/actions/runs/47847919240)
measured all GPUI variants on the same runner images and repetitions as egui
and GTK. The [matched results](desktop-results.md#matched-egui-gtk-and-gpui-run-2026-12-07)
give the per-candidate memory, CPU, executable size, and observed renderer.
Linux and Windows contribute three repetitions each. The macOS-only
[run 47869746819](https://github.com/HeyVasily/rust-desktop-comparison/actions/runs/47869746819)
contributes the primary macOS group of three, with the original two repetitions
listed separately. Both macOS groups used image `20261130.0572.1`. The original
run recorded source `8011a37` and the macOS-only run recorded `acbf4cc`. GTK
failed macOS live-theme acceptance across both groups.

The table gives the median and range of within-repetition memory differences.
The component comparison includes the fixture's choice of widgets and list
implementation. The fast comparison uses the same component application source
with the fork and its dependency stack.

| Runner metric | Paired n | GPUI − GPUI bare, MiB | GPUI fast − GPUI, MiB |
| --- | ---: | ---: | ---: |
| Linux PSS | 3 | +20.45 [+20.16 to +26.25] | +11.89 [+10.50 to +11.99] |
| Windows private working set | 3 | +7.84 [+7.15 to +8.79] | +13.16 [+13.03 to +15.73] |
| macOS physical footprint, primary run 47869746819 | 3 | +1.75 [+1.58 to +6.23] | +0.84 [−1.80 to +5.27] |
| macOS physical footprint, supplementary run 47847919240 | 2 | −0.51 [−2.89 to +1.87] | +4.60 [+3.28 to +5.92] |

GPUI fast used more idle memory in every Linux and Windows pair. In the
primary macOS group it used more in two pairs and less in one. The component
fixture used more memory than the bare fixture in every Linux, Windows and
primary macOS pair. The two supplementary macOS component differences had
opposite signs.
[Per-repetition data](../measurements/desktop-integrated-2026-12-07/runs.csv)

On Linux, visible idle CPU medians for the GPUI variants spanned about
0.26–0.30% of one logical core. Over roughly two minutes per repetition they
accrued 0.25–0.49 CPU-seconds while visible and 0.00–0.02 when minimized.
Visible egui accrued 0.01–0.02 CPU-seconds and GTK accrued 0.00. These
per-process totals lack the thread and frame traces needed to identify the
cause. [Linux results](desktop-results.md#linux-ubuntu-2404-image-20261129291)
