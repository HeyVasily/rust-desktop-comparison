# Desktop-integrated results — 2026-12-08

The current series covers eight primary candidates, including GPUI component,
GPUI bare and GPUI fast, across three repetitions on each OS. All Linux and
Windows jobs passed. The macOS jobs recorded a GTK live-appearance failure in
every repetition. The other seven macOS candidates passed and have three idle
measurements each. [Workflow run 47979545560](https://github.com/HeyVasily/rust-desktop-comparison/actions/runs/47979545560) ·
[Measured source `7d36996`](https://github.com/HeyVasily/rust-desktop-comparison/commit/7d36996295a5f87697a82e6036f53eb98bfe73d9) ·
[Recorded workflow and jobs](../measurements/desktop-integrated-2026-12-08/workflow-runs.json)

The [2026-11-14 desktop series](../measurements/desktop-integrated-2026-11-14/README.md)
is retained with its original build and acceptance evidence. The
[2026-11-09 UI-only series](full-native-results.md) covers the earlier fixture
and startup protocol.

## Runner inventory

Each OS group used one hosted runner image. Rust builds used pinned dependency
locks and Rust 1.100.1. Qt versions and styles come from its application logs.
[Linux build evidence](../measurements/native-47979545560/r1/ubuntu-24.04/build/) ·
[Windows build evidence](../measurements/native-47979545560/r1/windows-2022/build/) ·
[macOS build evidence](../measurements/native-47979545560/r1/macos-15/build/)

| Runner | Image | GTK / libadwaita | Qt Widgets |
| --- | --- | --- | --- |
| Ubuntu 24.04 x64, X11/Xvfb | `20261129.29.1` | 4.14.5 / 1.5.0 | 6.8.3, xcb and Fusion, matching GTK 3 theme plugin |
| Windows Server 2022 x64 | `20261129.381.1` | 4.24.2 / 1.10.0, MSYS2 UCRT64 | 6.8.3, Windows QPA and Fusion |
| macOS 15 arm64 | `20261130.0572.1` | 4.24.2 / 1.10.0 | 6.12.0, Cocoa QPA and macOS style |

### Renderer evidence

**Observed** identifies an application report of the backend, adapter or display
plugin. **Configured** identifies the selected build or toolkit policy. Named
software adapters in the tables are observed.
Linux egui reported software OpenGL on llvmpipe. All three GPUI variants reported
software Vulkan on an adapter named llvmpipe. Windows egui and GPUI observed
Microsoft Basic Render Driver. Windows GTK observed GSK Cairo. macOS egui
reported Apple Software Renderer. Slint selects its winit software renderer on
all three OSes. The notes in the tables identify where the run has backend or
adapter evidence. macOS GPUI has configured Metal and an unknown adapter.
Tauri's compositor remains unknown on all three runners. The runtime logs and
the structured renderer records retain driver strings where available.
[Primary summary CSV](../measurements/desktop-integrated-2026-12-08/summary.csv) ·
[GPUI renderer details](gpui.md#rendering-on-hosted-runners)

## Acceptance and sampling

Desktop acceptance exercises startup appearance, live appearance transitions
and an external Unicode clipboard round trip. The probe verifies the restored
fixture and uses a 30-second settle followed by 120 one-second sampling
intervals. Each primary candidate has three light-start and three separate
dark-start invocations per OS. The light-start run supplies the idle sample.
Linux also has a separately settled and verified minimized phase.
[Methodology](methodology.md) ·
[Acceptance CSV](../measurements/desktop-integrated-2026-12-08/desktop-acceptance.csv)

### macOS GTK acceptance failure

All six GTK startup, clipboard and cleanup checks passed. In both startup
modes, macOS read back the requested light appearance and libadwaita logged
`dark=false` during the live change. The captured GTK client stayed dark through
the eight-second deadline, at mean luminance 41.956–42.000. The final return to
dark in the dark-start cases had zero luminance delta. The import retains all six
failed acceptance receipts and marks the three visible comparisons unmeasured.
[Normal acceptance record](../measurements/native-47979545560/r1/macos-15/gtk/desktop-integration.json) ·
[Dark-start acceptance record](../measurements/native-47979545560/r1/macos-15/dark/gtk/desktop-integration.json) ·
[Retained failure frame](../measurements/native-47979545560/r1/macos-15/gtk/desktop-live-2-light.png)

## Primary idle results

Memory is the median of the repetition medians in MiB. Range gives the smallest
and largest repetition medians. Spread is range width divided by the median.
`n` counts eligible repetitions. CPU gives the median and maximum measured
percentage of one logical core. A recorded zero means the counters recorded no
CPU increment during the sampled interval. Read each OS with its own memory
accounting metric and runner configuration.

### Linux visible · PSS

| Candidate | Median MiB | Range MiB | n | Spread | CPU median / max | Acceptance | Renderer |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| egui | 88.50 | 88.47–92.60 | 3 | 4.7% | 0.00833% / 0.00833% | 6/6 passed | OpenGL (observed); llvmpipe (software) |
| GTK4 + libadwaita | 203.69 | 203.32–204.23 | 3 | 0.4% | 0.00000% / 0.00000% | 6/6 passed | GskGLRenderer (observed); GdkX11Display display (observed) |
| GPUI component | 154.92 | 152.93–155.48 | 3 | 1.6% | 0.25832% / 0.25832% | 6/6 passed | Vulkan (observed); llvmpipe (software) |
| GPUI bare | 135.50 | 135.42–141.85 | 3 | 4.7% | 0.21666% / 0.27499% | 6/6 passed | Vulkan (observed); llvmpipe (software) |
| GPUI fast | 168.23 | 167.20–168.67 | 3 | 0.9% | 0.29165% / 0.29165% | 6/6 passed | Vulkan (observed); llvmpipe (software) |
| Slint | 17.35 | 17.31–17.38 | 3 | 0.4% | 0.00833% / 0.00833% | 6/6 passed | winit/software (configured) |
| Qt Widgets | 36.76 | 36.73–37.21 | 3 | 1.3% | 0.00000% / 0.00000% | 6/6 passed | Qt Widgets (configured); xcb display (observed) |
| Tauri | 340.52 | 339.51–340.70 | 3 | 0.3% | 0.02500% / 0.03333% | 6/6 passed | Unknown |

### Linux minimized · PSS

| Candidate | Median MiB | Range MiB | n | Spread | CPU median / max | Acceptance | Renderer |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| egui | 88.50 | 88.47–92.60 | 3 | 4.7% | 0.00000% / 0.00833% | 6/6 passed | OpenGL (observed); llvmpipe (software) |
| GTK4 + libadwaita | 203.69 | 203.32–204.23 | 3 | 0.4% | 0.00000% / 0.00000% | 6/6 passed | GskGLRenderer (observed); GdkX11Display display (observed) |
| GPUI component | 154.92 | 152.93–155.48 | 3 | 1.6% | 0.01667% / 0.01667% | 6/6 passed | Vulkan (observed); llvmpipe (software) |
| GPUI bare | 135.50 | 135.42–141.85 | 3 | 4.7% | 0.00833% / 0.01667% | 6/6 passed | Vulkan (observed); llvmpipe (software) |
| GPUI fast | 168.23 | 167.20–168.67 | 3 | 0.9% | 0.01667% / 0.01667% | 6/6 passed | Vulkan (observed); llvmpipe (software) |
| Slint | 17.35 | 17.31–17.38 | 3 | 0.4% | 0.00833% / 0.00833% | 6/6 passed | winit/software (configured) |
| Qt Widgets | 36.76 | 36.73–37.21 | 3 | 1.3% | 0.00000% / 0.00000% | 6/6 passed | Qt Widgets (configured); xcb display (observed) |
| Tauri | 333.40 | 332.43–333.59 | 3 | 0.3% | 0.01666% / 0.02500% | 6/6 passed | Unknown |

Tauri's median PSS was 340.52 MiB visible and 333.40 MiB minimized.
The other primary PSS medians match at the precision shown. GPUI's visible CPU
medians were 0.21666–0.29165% of one logical core across the three variants.
Minimized medians were 0.00833–0.01667%. These are observations of the fixture
in its two window states.

### Windows visible · private working set

| Candidate | Median MiB | Range MiB | n | Spread | CPU median / max | Acceptance | Renderer |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| egui | 30.92 | 30.48–32.94 | 3 | 8.0% | 0.00000% / 0.00000% | 6/6 passed | DX12 (observed); Microsoft Basic Render Driver (software) |
| GTK4 + libadwaita | 37.31 | 34.27–38.20 | 3 | 10.5% | 0.00000% / 0.00000% | 6/6 passed | GskCairoRenderer (observed); GdkWin32Display display (observed) |
| GPUI component | 22.61 | 21.00–22.85 | 3 | 8.2% | 0.00000% / 0.00000% | 6/6 passed | D3D11 (configured); Microsoft Basic Render Driver (software) |
| GPUI bare | 14.23 | 13.34–14.80 | 3 | 10.2% | 0.00000% / 0.01302% | 6/6 passed | D3D11 (configured); Microsoft Basic Render Driver (software) |
| GPUI fast | 33.75 | 33.73–34.05 | 3 | 0.9% | 0.00000% / 0.00000% | 6/6 passed | D3D11 (configured); Microsoft Basic Render Driver (software) |
| Slint | 10.07 | 10.02–10.10 | 3 | 0.8% | 0.00000% / 0.00000% | 6/6 passed | winit/software (configured) |
| Qt Widgets | 18.41 | 18.41–46.65 | 3 | 153.4% | 0.00000% / 0.00000% | 6/6 passed | Qt Widgets (configured); windows display (observed) |
| Tauri | 127.37 | 127.13–128.97 | 3 | 1.4% | 0.19526% / 0.24736% | 6/6 passed | Unknown |

All three Windows GPUI binaries embed manifests that request **SegmentHeap**
and **PerMonitorV2**. The Windows GPUI figures include that build policy.
[Captured manifests and binary records](../measurements/native-47979545560/r1/windows-2022/build/) ·
[Heap and DPI methodology](methodology.md#windows-heap-and-dpi-policy)

Qt Windows had a median of **18.41 MiB** and an observed repetition range of
**18.41–46.65 MiB**. The three repetitions shared the recorded build and image
group. The range describes the run-to-run spread in this series.
[Per-repetition data](../measurements/desktop-integrated-2026-12-08/runs.csv)

### macOS visible · physical footprint

| Candidate | Median MiB | Range MiB | n | Spread | CPU median / max | Acceptance | Renderer |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| egui | 30.74 | 29.83–32.14 | 3 | 7.5% | 0.00103% / 0.00373% | 6/6 passed | OpenGL (observed); Apple Software Renderer (software) |
| GTK4 + libadwaita | Unmeasured | — | 0 | — | — | 0/6 passed · live light failed | GskGLRenderer (observed); GdkMacosDisplay display (observed) |
| GPUI component | 28.11 | 26.17–29.85 | 3 | 13.1% | 0.00208% / 0.00239% | 6/6 passed | Metal (configured) |
| GPUI bare | 25.78 | 24.13–30.33 | 3 | 24.1% | 0.00000% / 0.00086% | 6/6 passed | Metal (configured) |
| GPUI fast | 28.55 | 26.69–33.16 | 3 | 22.7% | 0.00000% / 0.00107% | 6/6 passed | Metal (configured) |
| Slint | 16.39 | 16.35–16.42 | 3 | 0.5% | 0.00119% / 0.00209% | 6/6 passed | winit/software (configured) |
| Qt Widgets | 28.36 | 27.67–28.63 | 3 | 3.4% | 0.00149% / 0.00184% | 6/6 passed | Qt Widgets (configured); cocoa display (observed) |
| Tauri | 45.19 | 45.19–45.54 | 3 | 0.8% | 0.04442% / 0.04453% | 6/6 passed | Unknown |

## Reduced egui control and paired integration cost

The reduced profile exercises the fixture under a verified light OS theme and
has separate cleanup evidence. Its measurements use each platform's primary
metric from the corresponding table above.
[Control summary CSV](../measurements/desktop-integrated-2026-12-08/controls.csv)

| OS and phase | Median MiB | Range MiB | n | Spread | CPU median / max | Control acceptance | Renderer |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Linux visible | 87.44 | 83.72–87.58 | 3 | 4.4% | 0.00000% / 0.00833% | Light OS theme verified | OpenGL (observed); llvmpipe (software) |
| Linux minimized | 87.44 | 83.72–87.58 | 3 | 4.4% | 0.00833% / 0.01667% | Light OS theme verified | OpenGL (observed); llvmpipe (software) |
| Windows visible | 27.62 | 27.05–29.11 | 3 | 7.4% | 0.00000% / 0.00000% | Light OS theme verified | DX12 (observed); Microsoft Basic Render Driver (software) |
| macOS visible | 29.38 | 29.22–29.80 | 3 | 2.0% | 0.00108% / 0.00194% | Light OS theme verified | OpenGL (observed); Apple Software Renderer (software) |

Each paired delta is integrated egui after desktop acceptance minus reduced
egui on the same runner, repetition, build-input group and renderer. It
measures the cost of the whole exercised profile. CPU deltas are percentage
points of one logical core.
[Per-pair evidence](../measurements/desktop-integrated-2026-12-08/paired-egui-ab.json)

| OS | Phase | Pairs | Median Δ MiB | Paired range MiB | Median Δ CPU pp |
| --- | --- | ---: | ---: | ---: | ---: |
| macOS | visible | 3 | +0.937 | +0.453 to +2.922 | -0.000136 |
| Linux | visible | 3 | +1.060 | +0.889 to +8.878 | +0.000000 |
| Linux | minimized | 3 | +1.060 | +0.893 to +8.878 | -0.008333 |
| Windows | visible | 3 | +3.426 | +3.301 to +3.836 | +0.000000 |

## Evidence and reproduction

Use the [runner procedure](github-runners.md) and
[measurement contract](methodology.md) for the disposable desktop setup.
The acceptance driver changes system appearance and replaces clipboard contents
with synthetic text.
The current series retains executable hashes and sizes, acceptance outcomes,
raw samples and per-invocation captures. Executable size records cover the
binary. Deployment size, when recorded, covers the deployed directory.
[Import report](../measurements/desktop-integrated-2026-12-08/import-report.json) ·
[Series checksums](../measurements/desktop-integrated-2026-12-08/SHA256SUMS) ·
[Retained evidence checksums](../measurements/desktop-integrated-2026-12-08/EVIDENCE-SHA256SUMS) ·
[Overview captures](../screenshots/native-47979545560/)

After verifying the nine archives in
[archives.json](../measurements/desktop-integrated-2026-12-08/archives.json),
extract each into its named directory under `out/artifacts-current`.

```sh
python3 tools/import_native_run.py 47979545560 out/artifacts-current desktop-integrated-2026-12-08
python3 tools/build_desktop_site_data.py measurements/desktop-integrated-2026-12-08 --output data/desktop-results.json --check
```

<a id="linux-x11--adwaita--llvmpipe"></a>

The retained November series also records a Linux Qt rerun. The selected run
and rerun used the same Qt executable and recorded different PSS ranges.
The [November archive](../measurements/desktop-integrated-2026-11-14/README.md)
records both ranges and the selection reason.

## Applicability to Veranda

The measured workload is the in-memory fixture on hosted desktops after
appearance and clipboard exercise. It includes attributable webview helper
processes and measures application-family memory and CPU in the stated window
phase. The product follow-up covers the Veranda RPC workload, hardware iGPU
behavior, interaction latency and battery use.
[Hardware-GPU product experiment](roadmap.md#hardware-gpu-product-slice)
