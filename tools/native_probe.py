#!/usr/bin/env python3
"""Bounded visible-window diagnostic on Windows/macOS/Linux X11; no GUI availability assumption."""
import argparse
import ctypes
import json
import math
import os
from pathlib import Path
import platform
import plistlib
import re
import statistics
import subprocess
import sys
import time

import psutil
from PIL import Image, ImageGrab, ImageStat

from desktop_probe import BlankFrameError, DesktopEnvironmentError, READY_STATE, last_log_line, leave_filter, wait_ready_state


PRIMARY_METRIC = {
    "linux": "Linux PSS",
    "darwin": "macOS physical footprint",
    "win32": "Windows private working set",
}


def primary_metric_name():
    return PRIMARY_METRIC["linux" if sys.platform.startswith("linux") else sys.platform]


_proc_pid_rusage = None


def macos_phys_footprint(pid):
    """ri_phys_footprint from proc_pid_rusage(RUSAGE_INFO_V0): Activity Monitor's Memory."""
    global _proc_pid_rusage
    if _proc_pid_rusage is None:
        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        _proc_pid_rusage = libc.proc_pid_rusage
        _proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        _proc_pid_rusage.restype = ctypes.c_int
    # rusage_info_v0: 16-byte UUID, then uint64 user_time, system_time, pkg_idle_wkups,
    # interrupt_wkups, pageins, wired_size, resident_size, phys_footprint, ...
    buffer = (ctypes.c_uint64 * 12)()
    if _proc_pid_rusage(pid, 0, ctypes.byref(buffer)) != 0:
        error = ctypes.get_errno()
        if error == 3:  # ESRCH
            raise psutil.NoSuchProcess(pid)
        raise psutil.AccessDenied(pid)
    return int(buffer[2 + 7])


def primary_bytes(process):
    """Memory attributable to one process without counting shared pages in full."""
    if sys.platform.startswith("linux"):
        return process.memory_full_info().pss
    if sys.platform == "darwin":
        return macos_phys_footprint(process.pid)
    return process.memory_full_info().uss


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def environment():
    result = dict(os=platform.platform(), architecture=platform.machine(),
                  processor=platform.processor(), logical_cpus=psutil.cpu_count(),
                  memory_bytes=psutil.virtual_memory().total, python=sys.version,
                  runner_image=os.getenv("ImageOS"), image_version=os.getenv("ImageVersion"),
                  commit=os.getenv("GITHUB_SHA"), run_id=os.getenv("GITHUB_RUN_ID"),
                  repetition=os.getenv("REPETITION"),
                  accessibility_bus=os.getenv("COMPARISON_AT_SPI", "unknown"))
    if sys.platform == "darwin":
        result["cpu_model"] = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
        with open("/System/Library/Frameworks/WebKit.framework/Resources/Info.plist", "rb") as stream:
            result["system_webkit_version"] = plistlib.load(stream).get("CFBundleVersion")
    return result


class Family:
    """Retain observed descendants after reparenting, keyed by PID and creation time."""
    def __init__(self, pid, external_scope=None):
        root = psutil.Process(pid)
        self.root = root
        self.known = {pid: root}
        self.observed = {}
        self.access_errors = set()
        self.external_scope = external_scope
        self.next_scope_refresh = 0.0
        self.owns_web_helpers = True
        self.foreign_web_helpers = {}

    def refresh(self):
        if self.external_scope and time.monotonic() >= self.next_scope_refresh:
            for process in self.external_scope.refresh():
                self.known[process.pid] = process
            self.next_scope_refresh = time.monotonic() + 1
        for process in list(self.known.values()):
            try:
                if process.is_running():
                    for child in process.children(recursive=True):
                        self.known[child.pid] = child
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                self.access_errors.add(process.pid)
        live = []
        for process in self.known.values():
            try:
                if process.is_running() and process.status() != psutil.STATUS_ZOMBIE:
                    identity = f"{process.pid}:{process.create_time()}"
                    self.observed[identity] = dict(pid=process.pid, name=process.name(),
                                                   created=process.create_time())
                    live.append(process)
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                self.access_errors.add(process.pid)
        return live

    def sample(self):
        rows = []
        for process in self.refresh():
            try:
                with process.oneshot():
                    cpu = process.cpu_times()
                    rows.append(dict(pid=process.pid, created=process.create_time(),
                                     name=process.name(), rss_bytes=process.memory_info().rss,
                                     primary_bytes=primary_bytes(process),
                                     cpu_seconds=cpu.user + cpu.system))
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                self.access_errors.add(process.pid)
        if not self.root.is_running() or self.root.status() == psutil.STATUS_ZOMBIE:
            raise RuntimeError("Application exited during sampling")
        return dict(monotonic=time.monotonic(), wall_time=time.time(), processes=rows,
                    family_rss_bytes=sum(row["rss_bytes"] for row in rows),
                    family_primary_bytes=sum(row["primary_bytes"] for row in rows))

    def cleanup(self):
        processes = self.refresh()
        for process in reversed(processes):
            try:
                process.terminate()
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                self.access_errors.add(process.pid)
        _, alive = psutil.wait_procs(processes, timeout=3)
        for process in alive:
            try:
                process.kill()
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                self.access_errors.add(process.pid)
        _, alive = psutil.wait_procs(alive, timeout=3)
        return [process.pid for process in alive]


def web_helpers():
    # WKWebView XPC services may be launched by launchd, outside the app's ancestry.
    found = {}
    for process in psutil.process_iter(["pid", "name", "create_time"]):
        name = process.info["name"] or ""
        if "webkit" in name.lower() or "msedgewebview2" in name.lower():
            found[f"{process.pid}:{process.info['create_time']}"] = process.info
    return found


def find_window(pids, title, env=None, *, timeout=5):
    if sys.platform == "win32":
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        matches = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        @callback_type
        def visit(handle, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            if pid.value not in pids or not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
                return True
            text = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(handle) + 1)
            user32.GetWindowTextW(handle, text, len(text))
            if text.value != title:
                return True
            rect, origin = wintypes.RECT(), wintypes.POINT()
            if not user32.GetClientRect(handle, ctypes.byref(rect)):
                return True
            if not user32.ClientToScreen(handle, ctypes.byref(origin)):
                return True
            if rect.right > 0 and rect.bottom > 0:
                matches.append(dict(id=int(handle), pid=pid.value, title=text.value,
                                    rectangle=[origin.x, origin.y, origin.x + rect.right,
                                               origin.y + rect.bottom], bounds_kind="client"))
            return True

        user32.EnumWindows(visit, 0)
        return matches[0] if matches else None
    if sys.platform == "darwin":
        import Quartz
        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID)
        for window in windows or []:
            if window.get("kCGWindowOwnerPID") not in pids or window.get("kCGWindowName") != title:
                continue
            bounds = window["kCGWindowBounds"]
            if bounds["Width"] > 0 and bounds["Height"] > 0 and window.get("kCGWindowLayer") == 0:
                return dict(id=window["kCGWindowNumber"], pid=window["kCGWindowOwnerPID"],
                            title=window["kCGWindowName"], bounds_kind="window_including_titlebar",
                            rectangle=[bounds["X"], bounds["Y"], bounds["X"] + bounds["Width"],
                                       bounds["Y"] + bounds["Height"]])
        return None
    if sys.platform.startswith("linux"):
        deadline = time.monotonic() + timeout

        def remaining():
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired("X11 window discovery", timeout)
            return left

        for pid in pids:
            search = subprocess.run(["xdotool", "search", "--onlyvisible", "--pid", str(pid)],
                                    capture_output=True, text=True, timeout=remaining(), env=env)
            for handle in search.stdout.split():
                actual_title = subprocess.check_output(["xdotool", "getwindowname", handle], text=True,
                                                       timeout=remaining(), env=env).strip()
                if actual_title != title:
                    continue
                info = subprocess.check_output(["xwininfo", "-id", handle], text=True, timeout=remaining(), env=env)
                if "Map State: IsViewable" not in info:
                    continue
                geometry = subprocess.check_output(["xdotool", "getwindowgeometry", "--shell", handle], text=True,
                                                   timeout=remaining(), env=env)
                values = dict(line.split("=", 1) for line in geometry.splitlines() if "=" in line)
                x, y, width, height = (int(values[key]) for key in ("X", "Y", "WIDTH", "HEIGHT"))
                if width > 0 and height > 0:
                    return dict(id=handle, pid=pid, title=actual_title,
                                rectangle=[x, y, x + width, y + height], bounds_kind="X11 client")
        return None
    raise RuntimeError("Unsupported host")


def prepare_window(window):
    """Place Windows clients inside the available desktop, above the taskbar."""
    if sys.platform != "win32":
        return
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    work = wintypes.RECT()
    if not user32.SystemParametersInfoW(48, 0, ctypes.byref(work), 0):
        raise RuntimeError("Cannot read Windows desktop work area")
    # SWP_NOSIZE | SWP_SHOWWINDOW. The source fixture supplies a 960x640 client.
    if not user32.SetWindowPos(window["id"], 0, work.left + 8, work.top + 8, 0, 0, 0x0041):
        raise RuntimeError("Cannot position owned window within desktop")
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow(window["id"])


def activate_reduced_control(window, result, state_log):
    """Match the desktop candidate's foreground state without claiming acceptance."""
    from desktop_probe import DesktopInput
    driver = DesktopInput()
    try:
        result["startup_focus"] = driver.focus(window)
        offset = state_log.stat().st_size
        driver.key("f", command_modifier=True)
        wait_ready_state(state_log, offset=offset, expected=READY_STATE.replace("editor_focused=0", "editor_focused=1"))
        result["post_reset_state"] = leave_filter(driver, state_log)
    finally:
        if hasattr(driver, "last_focus"):
            result["startup_focus"] = driver.last_focus


def capture_once(window, path, *, timeout=None):
    command_timeout = min(15, timeout) if timeout is not None else 15
    if sys.platform == "darwin":
        import Quartz
        if hasattr(Quartz, "CGPreflightScreenCaptureAccess") and not Quartz.CGPreflightScreenCaptureAccess():
            raise RuntimeError("macOS screen-recording permission unavailable; no TCC prompt attempted")
        completed = subprocess.run(["screencapture", "-x", "-o", "-l", str(window["id"]), str(path)],
                                   check=True, timeout=command_timeout, capture_output=True, text=True)
        if not path.is_file():
            detail = completed.stderr.strip()
            raise RuntimeError(f"macOS screencapture produced no PNG{': ' + detail if detail else ''}")
    elif sys.platform.startswith("linux"):
        subprocess.run(["import", "-window", str(window["id"]), str(path)],
                       check=True, timeout=command_timeout, capture_output=True)
    else:
        from ctypes import wintypes
        work = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(work), 0):
            raise RuntimeError("Cannot verify desktop capture bounds")
        left, top, right, bottom = window["rectangle"]
        if left < work.left or top < work.top or right > work.right or bottom > work.bottom:
            raise RuntimeError(f"Client rectangle {window['rectangle']} extends outside desktop work area")
        if timeout is None:
            ImageGrab.grab(bbox=tuple(window["rectangle"]), all_screens=True).save(path)
        else:
            subprocess.run([sys.executable, "-c",
                            "import sys; from PIL import ImageGrab; "
                            "ImageGrab.grab(bbox=tuple(map(int, sys.argv[2:])), all_screens=True).save(sys.argv[1])",
                            str(path), *map(str, window["rectangle"])],
                           check=True, timeout=command_timeout, capture_output=True)
    with Image.open(path) as screenshot:
        # Exclude titlebar and outer borders: text in chrome must not make a black
        # GTK client count as rendered. This remains a heuristic, requiring review.
        content = screenshot.convert("RGB").crop((20, 60, screenshot.width - 20, screenshot.height - 20))
        if min(screenshot.size) < 100 or max(ImageStat.Stat(content).stddev) < 2:
            raise BlankFrameError("Captured client is too small or near-uniform; desktop rendering not established")
        return dict(width=screenshot.width, height=screenshot.height,
                    inspection="Nonuniform capture only; inspect PNG to confirm correct UI and no occlusion")


def capture(window, path, readiness_timeout=0, *, timeout=None):
    deadline = time.monotonic() + readiness_timeout
    attempts = 0
    while True:
        attempts += 1
        try:
            evidence = capture_once(window, path, timeout=timeout)
            evidence["readiness_attempts"] = attempts
            return evidence
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def summarize(rows):
    elapsed = rows[-1]["monotonic"] - rows[0]["monotonic"]
    # Count observed CPU increments, including newly discovered processes; exiting processes
    # lose their final fractional interval. Never subtract counters from different identities.
    previous = {f"{p['pid']}:{p['created']}": p["cpu_seconds"] for p in rows[0]["processes"]}
    total = 0.0
    late = set()
    for row in rows[1:]:
        for process in row["processes"]:
            identity = f"{process['pid']}:{process['created']}"
            current = process["cpu_seconds"]
            if identity not in previous and process["created"] <= rows[0].get("wall_time", -math.inf):
                # Its CPU at the baseline is unknown. Do not charge startup work
                # from before this phase to idle; refuse a complete CPU claim.
                late.add(identity)
                previous[identity] = current
            total += max(0, current - previous.get(identity, 0))
            previous[identity] = current
    def distribution(key):
        values = sorted(row[key] / 2**20 for row in rows[1:])
        return dict(median=statistics.median(values), p95=values[math.ceil(.95 * len(values)) - 1],
                    observed_maximum=max(values))

    result = dict(seconds=elapsed, sample_intervals=len(rows) - 1,
                  observed_cpu_seconds=total, late_discovered_preexisting_processes=sorted(late),
                  observed_cpu_percent_one_core=100 * total / elapsed,
                  family_rss_mib=distribution("family_rss_bytes"))
    if all("family_primary_bytes" in row for row in rows[1:]):
        result["family_primary_mib"] = distribution("family_primary_bytes")
    return result


def check_minimized(window):
    state = subprocess.check_output(["xprop", "-id", str(window["id"]), "_NET_WM_STATE"], text=True)
    info = subprocess.check_output(["xwininfo", "-id", str(window["id"])], text=True)
    if "_NET_WM_STATE_HIDDEN" not in state or "Map State: IsUnMapped" not in info:
        raise RuntimeError("Minimized state was not established by X11 state and map checks")


def window_units(log_path, window, logical_size):
    line = last_log_line(log_path, "COMPARISON_WINDOW ")
    match = re.fullmatch(r"COMPARISON_WINDOW logical=(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?) scale=(\d+(?:\.\d+)?)(?: physical=(\d+)x(\d+))?",
                         line or "")
    if not match:
        raise RuntimeError(f"Missing or invalid COMPARISON_WINDOW logical size/backing scale: {line or 'missing'}")
    width, height, scale = map(float, match.groups()[:3])
    logical = [width, height]
    if logical != logical_size or not math.isfinite(scale) or scale <= 0:
        raise RuntimeError(f"Logical client size {logical} at scale {scale} differs from required {logical_size} with a positive scale")
    physical = [math.floor(width * scale + .5), math.floor(height * scale + .5)]
    if match[4] and list(map(int, match.groups()[3:])) != physical:
        raise RuntimeError(f"Logged physical size disagrees with logical size and scale: {line}")
    if window["bounds_kind"] != "window_including_titlebar":
        left, top, right, bottom = window["rectangle"]
        if [right - left, bottom - top] != physical:
            raise RuntimeError(f"Physical client size {[right-left, bottom-top]} disagrees with logged size {physical}")
    return dict(logical_client_size=logical, physical_client_size=physical, backing_scale=scale,
                physical_size_source="logical × backing scale" if window["bounds_kind"] == "window_including_titlebar" else "client rectangle")


def renderer_record(log_path, candidate=None):
    record = dict(backend="unknown", backend_source="unknown", adapter="unknown", device_class="unknown",
                  display_backend="unknown", display_backend_source="unknown", driver="unknown", driver_info="unknown")
    if candidate == "slint":
        record.update(backend="winit/software", backend_source="configured")
    elif candidate == "qt":
        record.update(backend="Qt Widgets", backend_source="configured")
    if not log_path.is_file():
        return record

    qt_log = last_log_line(log_path, "system_theme source=qt-platform ")
    if qt_log:
        qpa = re.search(r"\bplatform=(\S+)", qt_log)
        if qpa and qpa[1] != "unknown":
            record.update(display_backend=qpa[1], display_backend_source="observed")

    line = last_log_line(log_path, "renderer ")
    if not line:
        return record
    if "=" not in line:
        record.update(backend="OpenGL", backend_source="observed", adapter=line.removeprefix("renderer "))
    else:
        fields = {}
        for match in re.finditer(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)', line):
            key, value = match.groups()
            if value.strip('"') not in ("", "unavailable", "unknown", "wgpu"):
                fields[key] = value.strip('"')
        for key in ("adapter", "display_backend", "driver", "driver_info"):
            if key in fields:
                record[key] = fields[key]
        if "gl_version" in fields:
            record["driver_info"] = fields["gl_version"]
        if "gl_vendor" in fields and "driver" not in fields:
            record["driver"] = fields["gl_vendor"]
        if "display_backend" in fields:
            record["display_backend_source"] = "observed"
        for key in ("backend", "renderer", "gsk_type"):
            if key in fields:
                # GPUI emits renderer= for its build choice and backend= for
                # a runtime selection. Adapter telemetry does not establish a backend.
                source = "configured" if key == "renderer" else "observed"
                record.update(backend=fields[key], backend_source=source)
                break
        if fields.get("software") == "true" or fields.get("device_type") == "Cpu":
            record["device_class"] = "software"
        elif fields.get("software") == "false" or fields.get("device_type") in {"DiscreteGpu", "IntegratedGpu"}:
            record["device_class"] = "hardware"
    if re.search(r"llvmpipe|softpipe|software renderer|basic render driver", record["adapter"], re.I):
        record["device_class"] = "software"
    return record


def sample_phase(family, seconds, sample_path):
    baseline = family.sample()
    rows = [baseline]
    epoch = baseline["monotonic"]
    missed_polls = 0
    try:
        # Keep the 5 Hz ancestry polls and 1 Hz metrics on one monotonic clock.
        for tick in range(1, seconds * 5 + 1):
            scheduled = epoch + tick / 5
            time.sleep(max(0, scheduled - time.monotonic()))
            if tick % 5:
                if time.monotonic() >= epoch + (tick + 1) / 5:
                    missed_polls += 1
                else:
                    family.refresh()
            else:
                sample = family.sample()
                sample["scheduled_monotonic"] = scheduled
                sample["missed_interval"] = sample["monotonic"] >= scheduled + .2
                rows.append(sample)
                if sample["monotonic"] >= scheduled + 1:
                    raise RuntimeError(f"Missed complete sample interval {tick // 5}; comparison refused")
    finally:
        write_json(sample_path, rows)
    return rows, missed_polls


def phase(family, title, output, name, settle, seconds, minimized_window=None, client_size=None,
          logical_size=None, accepted_state=None, candidate=None):
    log_path = output / "application.log"
    if logical_size and not minimized_window:
        # Validate before settling so a wrong client does not enter sampling.
        window = find_window({p.pid for p in family.refresh()}, title)
        if not window:
            raise RuntimeError("No matching visible window before settling")
        window_units(log_path, window, logical_size)
    end = time.monotonic() + settle
    while time.monotonic() < end:
        family.refresh()
        time.sleep(.2)
    if minimized_window:
        window = minimized_window
        check_minimized(window)
        evidence = {"state": "minimized verified with _NET_WM_STATE_HIDDEN and IsUnMapped"}
    else:
        window = find_window({p.pid for p in family.refresh()}, title)
        if not window:
            raise RuntimeError("No matching visible non-minimized window after settling")
        if logical_size:
            window.update(window_units(log_path, window, logical_size))
        if client_size:
            left, top, right, bottom = window["rectangle"]
            if [right - left, bottom - top] != client_size:
                raise RuntimeError(f"Client size {[right-left, bottom-top]} differs from expected {client_size}")
        evidence = capture(window, output / f"{name}.png", readiness_timeout=45 if name == "diagnostic" else 0)
    renderer = renderer_record(log_path, candidate)
    if accepted_state:
        latest = last_log_line(log_path, "COMPARISON_STATE ")
        if latest != accepted_state["line"]:
            raise RuntimeError(f"{name} sample boundary fixture state differs from reset: {latest or 'missing'}")
    rows, missed_polls = sample_phase(family, seconds, output / f"{name}-samples.json")
    if renderer_record(log_path, candidate) != renderer:
        raise RuntimeError("Renderer selection changed during sampling")
    if minimized_window:
        check_minimized(window)
    else:
        final_window = find_window({p.pid for p in family.refresh()}, title)
        if not final_window or final_window["id"] != window["id"]:
            raise RuntimeError("Window missing or replaced during sampling")
        if final_window["rectangle"] != window["rectangle"]:
            raise RuntimeError("Window geometry changed during sampling")
        capture(final_window, output / f"{name}-end.png")
    summary = summarize(rows)
    summary.update(missed_poll_ticks=missed_polls, missed_sample_intervals=sum(row["missed_interval"] for row in rows[1:]))
    if summary["late_discovered_preexisting_processes"]:
        raise RuntimeError("Process predating CPU baseline was discovered late; complete idle CPU accounting unavailable")
    return dict(status="passed", window=window, capture=evidence, summary=summary, renderer=renderer,
                fixture_state_at_start=accepted_state)


# Only webview candidates can own WebKit/WebView2 helpers. A new helper during
# another candidate belongs to the OS or another app: record it, do not fail.
WEBVIEW_CANDIDATES = {"tauri"}


def scope_snapshot(family, before_helpers):
    # Force a current responsibility query at phase boundaries. Global WebKit
    # services with a verified different owner are not application descendants.
    family.next_scope_refresh = 0
    family.refresh()
    report = family.external_scope.report(require_webcontent=True) if family.external_scope else None
    unrelated = {f"{row['pid']}:{row['created']}" for row in report.get("unrelated_helpers", [])
                 if row["responsible_pid"] > 0 and row["responsible_pid"] != family.root.pid} if report else set()
    unassigned = {key: value for key, value in web_helpers().items()
                  if key not in before_helpers and key not in family.observed and key not in unrelated}
    if not family.owns_web_helpers:
        family.foreign_web_helpers.update(unassigned)
        return {}, report
    return unassigned, report


def audit_scope(result, family, before_helpers):
    unassigned, report = scope_snapshot(family, before_helpers)
    if family.external_scope:
        result["macos_process_scope"] = report
        if not result["macos_process_scope"]["complete"] and result["status"] != "failed":
            result.update(status="incomplete_process_scope", reason="macOS WebKit responsibility scope validation failed")
    result["unassigned_new_web_helpers"] = list(unassigned.values())
    if (unassigned or family.access_errors) and result["status"] in ("diagnostic_passed", "comparison_passed"):
        result.update(status="incomplete_process_scope", reason="Unattributed web helpers or denied process access after sampling")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--comparison", action="store_true")
    parser.add_argument("--desktop-checks", action="store_true",
                        help="DISPOSABLE DESKTOP ONLY: verify system-theme changes and external Unicode clipboard before idle sampling")
    parser.add_argument("--startup-theme", choices=("light", "dark"), default="light",
                        help="OS appearance to establish before launch when --desktop-checks is enabled")
    parser.add_argument("--client-size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"),
                        help="Require physical client dimensions on Windows/Linux; unavailable for Quartz titlebar captures")
    parser.add_argument("--logical-size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"))
    parser.add_argument("--unsupported-reason")
    args = parser.parse_args()
    if args.name == "egui_reduced" and args.desktop_checks:
        parser.error("egui_reduced is a diagnostic control, not a desktop-integrated candidate")
    args.output.mkdir(parents=True, exist_ok=True)
    result = dict(name=args.name, status="failed", build_mode="release", environment=environment(),
                  comparison_requested=args.comparison, fixture_contract=2 if args.logical_size else None,
                  measurement_profile=("desktop-integrated" if args.desktop_checks else
                                       "diagnostic-reduced" if args.name == "egui_reduced" else "legacy-ui-only"),
                  memory_metric="Windows Working Set" if sys.platform == "win32" else ("macOS RSS" if sys.platform == "darwin" else "Linux RSS"),
                  primary_memory_metric=primary_metric_name(),
                  limitations=["Summed RSS can double-count shared pages; the primary metric (PSS, physical footprint or private working set) does not count shared pages in full",
                               "Ancestry polled at 5 Hz; macOS responsibility scope at 1 Hz; short-lived children may escape",
                               "CPU may omit an exiting process's final interval; no system-service allocation",
                               "Idle UI only; minimized state measured only in an explicitly labeled Linux phase",
                               "Screenshot content and occlusion require artifact inspection"], phases={})
    requested = ["diagnostic"]
    if args.comparison:
        requested.append("comparison")
        if sys.platform.startswith("linux"):
            requested.append("minimized")
    result["phases"] = {name: dict(status="not_run") for name in requested}
    current_phase = None
    discovered = None
    state_log = args.output / "application.log"
    family = None
    app = None
    desktop = None
    result["cleanup_status"] = "not_needed"
    try:
        if args.unsupported_reason:
            result.update(status="not_run", reason=args.unsupported_reason)
            return 0
        if args.client_size and sys.platform == "darwin":
            raise RuntimeError("Quartz exposes outer bounds; client-size validation is Windows/Linux only")
        if not args.executable.is_file():
            raise RuntimeError("Release executable missing; inspect build log")
        if args.desktop_checks:
            from desktop_probe import DesktopChecks
            desktop = DesktopChecks(args.output, startup_theme=args.startup_theme)
            result["desktop_integration"] = desktop.result
            desktop.prepare()
        before_helpers = web_helpers()
        command = [str(args.executable.resolve())]
        if sys.platform == "darwin" and args.name == "tauri":
            from macos_process_scope import launch_command
            command = launch_command(args.executable.resolve(), args.output)
        app_env = dict(os.environ, COMPARISON_STATE_LOG="1")
        if sys.platform == "win32" and args.name == "gtk":
            runtime_path = Path("artifacts/build/windows-gtk-runtime.json")
            runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
            app_env["PATH"] = runtime["path_prepend"] + os.pathsep + app_env["PATH"]
            app_env.update(runtime["environment"])
            result["runtime_variant"] = runtime
        with state_log.open("w", encoding="utf-8") as log:
            app = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=app_env)
            result["cleanup_status"] = "unknown"
            external_scope = None
            if sys.platform == "darwin" and args.name == "tauri":
                from macos_process_scope import MacOSProcessScope
                external_scope = MacOSProcessScope(psutil.Process(app.pid))
            family = Family(app.pid, external_scope=external_scope)
            family.owns_web_helpers = args.name in WEBVIEW_CANDIDATES
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if app.poll() is not None:
                    raise RuntimeError(f"Application exited before window discovery: {app.returncode}")
                discovered = find_window({p.pid for p in family.refresh()}, args.title)
                if discovered:
                    prepare_window(discovered)
                    break
                time.sleep(.2)
            else:
                raise RuntimeError("No matching GUI window in 45s; GUI session/title visibility may be unavailable")
            accepted_state = None
            if desktop:
                result["desktop_integration"]["application_process"] = dict(
                    pid=family.root.pid, created=family.root.create_time())
                def desktop_window(*, timeout=5):
                    started = time.monotonic()
                    if app.poll() is not None or not family.root.is_running():
                        raise RuntimeError("Application exited/restarted during desktop acceptance checks")
                    pids = {p.pid for p in family.refresh()}
                    remaining = timeout - (time.monotonic() - started)
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired("Process scope refresh", timeout)
                    return find_window(pids, args.title, timeout=remaining)
                acceptance = desktop.run(desktop_window, capture, state_log=state_log)
                if acceptance["status"] != "passed":
                    result["status"] = acceptance["status"]
                    raise RuntimeError(f"Desktop acceptance {acceptance['status']}; inspect desktop-integration.json and screenshots; idle comparison refused")
                accepted_state = acceptance["clipboard"]["post_reset_state"]
            elif args.name == "egui_reduced":
                activate_reduced_control(discovered, result, state_log)
                accepted_state = result.get("post_reset_state")
            current_phase = "diagnostic"
            result["phases"]["diagnostic"] = phase(family, args.title, args.output, "diagnostic", 5, 10,
                                                   client_size=args.client_size, logical_size=args.logical_size,
                                                   accepted_state=accepted_state, candidate=args.name)
            unassigned, report = scope_snapshot(family, before_helpers)
            result["unassigned_new_web_helpers"] = list(unassigned.values())
            scope_complete = True
            if external_scope:
                result["macos_process_scope"] = report
                scope_complete = result["macos_process_scope"]["complete"]
            if family.access_errors or unassigned or not scope_complete:
                result.update(status="incomplete_process_scope", reason="Unattributed web helpers, invalid responsibility scope or denied process access")
            else:
                result["status"] = "diagnostic_passed"
                if args.comparison:
                    current_phase = "comparison"
                    result["phases"]["comparison"] = phase(family, args.title, args.output, "comparison", 30, 120,
                                                           client_size=args.client_size, logical_size=args.logical_size,
                                                           accepted_state=accepted_state, candidate=args.name)
                    unassigned, report = scope_snapshot(family, before_helpers)
                    result["unassigned_new_web_helpers"] = list(unassigned.values())
                    if report:
                        result["macos_process_scope"] = report
                    result["status"] = "comparison_passed" if not unassigned and not family.access_errors and (not report or report["complete"]) else "incomplete_process_scope"
                    if sys.platform.startswith("linux") and result["status"] == "comparison_passed":
                        current_phase = "minimized"
                        window = result["phases"]["comparison"]["window"]
                        subprocess.run(["xdotool", "windowminimize", str(window["id"])], check=True, timeout=5)
                        result["phases"]["minimized"] = phase(
                            family, args.title, args.output, "minimized", 30, 120, minimized_window=window,
                            accepted_state=accepted_state, candidate=args.name)
    except Exception as error:
        reason = f"{type(error).__name__}: {error}"
        result.update(status="environment_error" if isinstance(error, DesktopEnvironmentError)
                      or result["status"] == "environment_error" else "failed",
                      reason=reason)
        if current_phase and result["phases"][current_phase]["status"] == "not_run":
            result["phases"][current_phase] = dict(status="failed", reason=reason, renderer=renderer_record(state_log, args.name))
        failure_frame = args.output / "refused.png"
        result["refusal_capture"] = dict(status="unavailable", reason="No live visible owned window")
        if discovered and app and app.poll() is None:
            try:
                window = find_window({p.pid for p in family.refresh()}, args.title) if family else discovered
                if not window:
                    raise RuntimeError("No matching visible window at refusal")
                capture(window, failure_frame, timeout=5)
                result["refusal_capture"] = dict(status="captured", screenshot=failure_frame.name)
            except Exception as capture_error:
                result["refusal_capture"]["reason"] = str(capture_error)
                # A blank or partial frame can still help explain a refusal.
                if failure_frame.is_file():
                    result["refusal_capture"]["screenshot"] = failure_frame.name
    finally:
        if family:
            try:
                audit_scope(result, family, before_helpers)
            except Exception as error:
                result["scope_audit_error"] = f"{type(error).__name__}: {error}"
                if result["status"] != "failed":
                    result.update(status="incomplete_process_scope", reason="Final process scope audit failed")
            result["observed_processes"] = list(family.observed.values())
            result["foreign_new_web_helpers"] = list(family.foreign_web_helpers.values())
            try:
                result["cleanup_survivors"] = family.cleanup()
            except Exception as error:
                result["cleanup_survivors"] = "unknown"
                result["cleanup_error"] = f"{type(error).__name__}: {error}"
            result["process_access_denied_pids"] = sorted(family.access_errors)
            if family.access_errors and result["status"] in ("diagnostic_passed", "comparison_passed"):
                result.update(status="incomplete_process_scope", reason="Denied access to a tracked process")
            if result["cleanup_survivors"]:
                result.update(status="failed", reason="Tracked processes survived cleanup")
            elif (not family.access_errors and not result.get("unassigned_new_web_helpers")
                  and not result.get("scope_audit_error")
                  and result.get("macos_process_scope", {}).get("complete", True)):
                result["cleanup_status"] = "clean"
        elif app:
            # Construction of the family tracker failed after launch. Reap the root,
            # but retain unknown cleanup because its descendants were not observed.
            try:
                app.terminate()
                app.wait(timeout=3)
            except Exception:
                result["cleanup_error"] = "Root cleanup failed after family tracker initialization failure"
        if desktop and not desktop.close():
            result.update(status="failed", reason="Desktop test environment cleanup failed")
        for record in result["phases"].values():
            if record["status"] == "not_run":
                record["reason"] = result.get("reason", "An earlier measurement prerequisite failed")
                record["renderer"] = renderer_record(state_log, args.name)
        write_json(args.output / "outcome.json", result)
        print(json.dumps(dict(name=args.name, status=result["status"], reason=result.get("reason"))))
    return 0 if result["status"] in ("diagnostic_passed", "comparison_passed") else 1


if __name__ == "__main__":
    sys.exit(main())
