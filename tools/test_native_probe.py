"""Host-free regressions for native footprint accounting and blank-client refusal."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

import native_probe as probe


class NativeProbeTests(unittest.TestCase):
    def test_reduced_control_uses_same_foreground_driver_without_desktop_acceptance(self):
        for tab_reports in (True, False):
            with self.subTest(tab_reports=tab_reports), tempfile.TemporaryDirectory() as directory:
                log = Path(directory) / "application.log"
                log.write_text(probe.READY_STATE + "\n", encoding="utf-8")
                evidence = dict(status="passed", requested_pid=42, observed_pid="42")
                driver = Mock(focus=Mock(return_value=evidence), last_focus=evidence)
                result = dict(measurement_profile="diagnostic-reduced")
                window = dict(pid=42, id=123)
                clock = [0]

                def key(name, *, command_modifier=False):
                    if name == "f":
                        self.assertTrue(command_modifier)
                        state = probe.READY_STATE.replace("editor_focused=0", "editor_focused=1")
                    elif name == "Tab" and tab_reports:
                        state = probe.READY_STATE
                    else:
                        return
                    with log.open("a", encoding="utf-8") as stream:
                        stream.write(state + "\n")

                def sleep(delay):
                    clock[0] += delay

                driver.key.side_effect = key
                with patch("desktop_probe.DesktopInput", return_value=driver), \
                        patch.object(probe.time, "sleep", side_effect=sleep), \
                        patch.object(probe.time, "monotonic", side_effect=lambda: clock[0]):
                    if tab_reports:
                        probe.activate_reduced_control(window, result, log)
                        self.assertEqual(result["post_reset_state"]["line"], probe.READY_STATE)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "last state: missing"):
                            probe.activate_reduced_control(window, result, log)
                        self.assertNotIn("post_reset_state", result)
                self.assertEqual([call.args for call in driver.key.call_args_list], [("f",), ("Tab",)])
                driver.park_pointer.assert_called_once_with()
                driver.focus.assert_called_once_with(window)
                self.assertEqual(result["startup_focus"], evidence)
                self.assertNotIn("desktop_integration", result)

    def test_phase_refuses_new_scrolled_state_before_taking_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            log = output / "application.log"
            log.write_text(probe.READY_STATE + "\n", encoding="utf-8")
            from desktop_probe import wait_ready_state
            accepted_state = wait_ready_state(log, timeout=0)
            family = Mock(refresh=Mock(return_value=[]))
            window = dict(id=1, rectangle=[0, 0, 960, 640])

            def capture(*args, **kwargs):
                with log.open("a", encoding="utf-8") as stream:
                    stream.write(probe.READY_STATE.replace("first_visible=project-001", "first_visible=project-032") + "\n")

            with patch.object(probe, "find_window", return_value=window), patch.object(probe, "capture", side_effect=capture):
                with self.assertRaisesRegex(RuntimeError, "comparison sample boundary.*first_visible=project-032"):
                    probe.phase(family, "app", output, "comparison", 0, 120, accepted_state=accepted_state)
            family.sample.assert_not_called()

    def test_reduced_control_foreground_failure_is_preserved_and_propagates(self):
        from desktop_probe import DesktopEnvironmentError
        evidence = dict(status="environment_error", observed_pid="7")
        driver = Mock(focus=Mock(side_effect=DesktopEnvironmentError("wrong foreground")), last_focus=evidence)
        result = {}
        with patch("desktop_probe.DesktopInput", return_value=driver):
            with self.assertRaisesRegex(DesktopEnvironmentError, "wrong foreground"):
                probe.activate_reduced_control(dict(pid=42, id=123), result, Path("application.log"))
        self.assertEqual(result["startup_focus"], evidence)

    def test_linux_window_discovery_uses_explicit_case_display_for_every_command(self):
        case_env = dict(DISPLAY=':91')
        def output(command, **kwargs):
            self.assertIs(kwargs.get('env'), case_env)
            if command[0] == 'xwininfo':
                return 'Map State: IsViewable'
            if command[1] == 'getwindowname':
                return 'Example'
            return 'X=160\nY=40\nWIDTH=960\nHEIGHT=640\n'
        with patch.object(probe.sys, 'platform', 'linux'), \
                patch.dict(os.environ, DISPLAY=':wrong'), \
                patch.object(probe.subprocess, 'run', return_value=Mock(stdout='123')) as search, \
                patch.object(probe.subprocess, 'check_output', side_effect=output) as inspect:
            window = probe.find_window({321}, 'Example', env=case_env)
        self.assertIs(search.call_args.kwargs['env'], case_env)
        self.assertEqual(inspect.call_count, 3)
        self.assertEqual(window['rectangle'], [160, 40, 1120, 680])

    def test_verified_other_owner_is_excluded_from_global_webkit_audit(self):
        family = Mock()
        family.root.pid = 10
        family.observed = {}
        report = dict(complete=True, unrelated_helpers=[dict(pid=20, created=2.0, responsible_pid=7)])
        family.external_scope.report.return_value = report
        helpers = {'20:2.0': dict(pid=20, create_time=2.0, name='WebKit')}
        with patch.object(probe, 'web_helpers', return_value=helpers):
            unassigned, snapshot = probe.scope_snapshot(family, {})
        self.assertEqual(unassigned, {})
        self.assertEqual(snapshot, report)

    def test_unrelated_pid_reuse_does_not_hide_unattributed_helper(self):
        family = Mock()
        family.root.pid = 10
        family.observed = {}
        family.external_scope.report.return_value = dict(
            complete=True, unrelated_helpers=[dict(pid=20, created=1.0, responsible_pid=7)])
        helpers = {'20:2.0': dict(pid=20, create_time=2.0, name='WebKit')}
        with patch.object(probe, 'web_helpers', return_value=helpers):
            unassigned, _ = probe.scope_snapshot(family, {})
        self.assertEqual(unassigned, helpers)

    def test_new_web_helper_is_recorded_not_unassigned_for_non_webview_candidate(self):
        family = Mock(external_scope=None, observed={}, owns_web_helpers=False, foreign_web_helpers={})
        helpers = {'20:2.0': dict(pid=20, create_time=2.0, name='WebKit')}
        with patch.object(probe, 'web_helpers', return_value=helpers):
            unassigned, _ = probe.scope_snapshot(family, {})
        self.assertEqual(unassigned, {})
        self.assertEqual(family.foreign_web_helpers, helpers)

    def test_new_web_helper_stays_unassigned_for_webview_candidate(self):
        family = Mock(external_scope=None, observed={}, owns_web_helpers=True, foreign_web_helpers={})
        helpers = {'20:2.0': dict(pid=20, create_time=2.0, name='WebKit')}
        with patch.object(probe, 'web_helpers', return_value=helpers):
            unassigned, _ = probe.scope_snapshot(family, {})
        self.assertEqual(unassigned, helpers)
        self.assertEqual(family.foreign_web_helpers, {})

    def run_main_with_new_web_helper(self, name, *, minimization_fails=False):
        # A real child stands in for the application so Family tracking and
        # cleanup run unmodified; only window discovery and sampling are faked.
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        executable = directory / "fake-app"
        executable.write_text("#!/bin/sh\nexec sleep 60\n", encoding="utf-8")
        executable.chmod(0o755)
        helper = {'99:9.0': dict(pid=99, create_time=9.0, name='com.apple.WebKit.WebContent')}
        window = dict(id=5, pid=0, rectangle=[0, 0, 10, 10])
        argv = ["native_probe.py", "--name", name, "--title", "T", "--executable", str(executable),
                "--output", str(directory / "out")]
        if minimization_fails:
            argv.append("--comparison")
        spawned = []
        popen = probe.subprocess.Popen

        def spawn(*args, **kwargs):
            spawned.append(popen(*args, **kwargs))
            return spawned[-1]

        def reap():
            # The probe's cleanup stops the child; reaping it here avoids a
            # zombie and a ResourceWarning in the test process.
            for child in spawned:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
        self.addCleanup(reap)
        with patch.object(probe.sys, "argv", argv), patch.object(probe.sys, "platform", "linux"), \
                patch.object(probe.subprocess, "Popen", side_effect=spawn), \
                patch.object(probe, "environment", return_value={}), \
                patch.object(probe, "web_helpers", side_effect=[{}] + [helper] * 10), \
                patch.object(probe, "find_window", return_value=window), patch.object(probe, "prepare_window"), \
                patch.object(probe, "activate_reduced_control"), patch.object(probe, "capture"), \
                patch.object(probe.subprocess, "run", side_effect=RuntimeError("Cannot minimize mock window")), \
                patch.object(probe, "phase", return_value=dict(status="passed", window=window, summary={})):
            code = probe.main()
        return code, json.loads((directory / "out" / "outcome.json").read_text(encoding="utf-8"))

    @unittest.skipIf(sys.platform == "win32", "uses a POSIX shell script as the application")
    def test_foreign_web_helper_during_non_webview_run_keeps_cleanup_clean(self):
        code, outcome = self.run_main_with_new_web_helper("egui_reduced")
        self.assertEqual(code, 0)
        self.assertEqual(outcome["status"], "diagnostic_passed")
        self.assertEqual(outcome["cleanup_status"], "clean")
        self.assertEqual(outcome["unassigned_new_web_helpers"], [])
        self.assertEqual([h["pid"] for h in outcome["foreign_new_web_helpers"]], [99])
        self.assertEqual(outcome["cleanup_survivors"], [])

    @unittest.skipIf(sys.platform == "win32", "uses a POSIX shell script as the application")
    def test_new_web_helper_during_webview_run_stays_an_unknown_scope(self):
        code, outcome = self.run_main_with_new_web_helper("tauri")
        self.assertEqual(code, 1)
        self.assertEqual(outcome["status"], "incomplete_process_scope")
        self.assertEqual(outcome["cleanup_status"], "unknown")
        self.assertEqual([h["pid"] for h in outcome["unassigned_new_web_helpers"]], [99])
        self.assertEqual(outcome["foreign_new_web_helpers"], [])

    @unittest.skipIf(sys.platform == "win32", "uses a POSIX shell script as the application")
    def test_minimize_failure_keeps_visible_phase_and_nonzero_probe_exit(self):
        code, outcome = self.run_main_with_new_web_helper("egui_reduced", minimization_fails=True)
        self.assertEqual(code, 1)
        self.assertEqual(outcome["status"], "failed")
        self.assertEqual(outcome["cleanup_status"], "clean")
        self.assertEqual(outcome["phases"]["comparison"]["status"], "passed")
        self.assertEqual(outcome["phases"]["minimized"]["status"], "failed")
        self.assertIn("Cannot minimize mock window", outcome["phases"]["minimized"]["reason"])

    def test_quartz_titlebar_bounds_do_not_replace_logical_content_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "application.log"
            window = dict(rectangle=[10, 10, 970, 678], bounds_kind="window_including_titlebar")
            log.write_text("COMPARISON_WINDOW logical=960x612 scale=2\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Logical client size"):
                probe.window_units(log, window, [960, 640])
            log.write_text("COMPARISON_WINDOW logical=960x640 scale=2 physical=1920x1280\n", encoding="utf-8")
            self.assertEqual(probe.window_units(log, window, [960, 640])["physical_client_size"], [1920, 1280])
            with self.assertRaisesRegex(RuntimeError, "Physical client size"):
                probe.window_units(log, dict(window, bounds_kind="client"), [960, 640])

    def test_renderer_evidence_uses_the_selected_backend_and_logged_device_class(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "application.log"
            self.assertEqual(probe.renderer_record(log)["device_class"], "unknown")
            log.write_text('renderer source=gpui renderer=wgpu backend=Vulkan adapter="Mesa device" '
                           'driver="Mesa" driver_info="24.2" software=true\n', encoding="utf-8")
            evidence = probe.renderer_record(log)
            self.assertEqual((evidence["backend"], evidence["adapter"], evidence["device_class"], evidence["driver_info"]),
                             ("Vulkan", "Mesa device", "software", "24.2"))
            self.assertEqual(evidence["backend_source"], "observed")
            for backend in ("D3D11", "Metal"):
                log.write_text(f'renderer source=gpui renderer={backend} adapter="Some device" software=false\n',
                               encoding="utf-8")
                evidence = probe.renderer_record(log)
                self.assertEqual((evidence["backend"], evidence["backend_source"]), (backend, "configured"))
                self.assertEqual((evidence["adapter"], evidence["device_class"]), ("Some device", "hardware"))
            log.write_text("renderer source=gtk display_backend=GdkX11Display gsk_type=GskGLRenderer\n",
                           encoding="utf-8")
            evidence = probe.renderer_record(log)
            self.assertEqual((evidence["backend"], evidence["display_backend"], evidence["device_class"]),
                             ("GskGLRenderer", "GdkX11Display", "unknown"))

    def test_renderer_key_preserves_qpa_observation_and_gl_driver_version(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "application.log"
            keys = []
            for platform in ("xcb", "wayland"):
                log.write_text(f"system_theme source=qt-platform scheme=light platform={platform} qpa_theme_request=gtk3\n",
                               encoding="utf-8")
                record = probe.renderer_record(log, "qt")
                self.assertEqual((record["backend_source"], record["display_backend_source"]), ("configured", "observed"))
                self.assertEqual(record["display_backend"], platform)
                keys.append(record)
            self.assertNotEqual(*keys)
            keys = []
            for version in ("4.6 Mesa 24.2", "4.6 Mesa 24.3"):
                log.write_text(f'renderer source=egui backend=OpenGL adapter="llvmpipe" driver_info="{version}"\n',
                               encoding="utf-8")
                record = probe.renderer_record(log, "egui")
                self.assertEqual((record["backend_source"], record["driver_info"]), ("observed", version))
                keys.append(record)
            self.assertNotEqual(*keys)

    def test_sampling_uses_absolute_deadlines_and_writes_once(self):
        clock = [10.0]
        family = Mock()

        def sample():
            clock[0] += .25
            return dict(monotonic=clock[0])

        def sleep(delay):
            clock[0] += delay

        def refresh():
            clock[0] += .04

        family.sample.side_effect = sample
        family.refresh.side_effect = refresh
        with patch.object(probe.time, "sleep", side_effect=sleep), \
                patch.object(probe.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(probe, "write_json") as write:
            rows, missed_polls = probe.sample_phase(family, 2, Path("samples.json"))
        self.assertEqual([row["scheduled_monotonic"] for row in rows[1:]], [11.25, 12.25])
        self.assertEqual([row["monotonic"] for row in rows], [10.25, 11.5, 12.5])
        self.assertTrue(all(row["missed_interval"] for row in rows[1:]))
        self.assertEqual(missed_polls, 0)
        write.assert_called_once_with(Path("samples.json"), rows)

    def test_windows_csd_surface_is_not_accepted_as_requested_client(self):
        family = Mock()
        family.refresh.return_value = []
        window = dict(id=1, rectangle=[8, 8, 996, 677])
        with patch.object(probe, 'find_window', return_value=window):
            with self.assertRaisesRegex(RuntimeError, 'Client size'):
                probe.phase(family, 'GTK', Path('/unused'), 'diagnostic', 0, 1,
                            client_size=[960, 640])

    def test_geometry_change_during_sampling_is_refused(self):
        family = Mock()
        family.refresh.return_value = []
        family.sample.side_effect = [
            dict(monotonic=1, processes=[], family_rss_bytes=1),
            dict(monotonic=2, processes=[], family_rss_bytes=1),
        ]
        windows = [dict(id=1, rectangle=[16, 39, 976, 679]),
                   dict(id=1, rectangle=[16, 39, 976, 678])]
        with tempfile.TemporaryDirectory(dir='/tmp' if os.name != 'nt' else None) as directory:
            with patch.object(probe, 'find_window', side_effect=windows), \
                    patch.object(probe, 'capture', return_value={}), \
                    patch.object(probe.time, 'sleep'):
                with self.assertRaisesRegex(RuntimeError, 'geometry changed'):
                    probe.phase(family, 'app', Path(directory), 'comparison', 0, 1,
                                client_size=[960, 640])

    def test_cpu_counters_are_qualified_by_creation_time(self):
        def process(pid, created, cpu):
            return dict(pid=pid, created=created, cpu_seconds=cpu)
        rows = [
            dict(monotonic=1, processes=[process(10, 1, 9)], family_rss_bytes=1),
            dict(monotonic=2, processes=[process(10, 1, 9.1), process(11, 2, .2)], family_rss_bytes=2**20),
            dict(monotonic=3, processes=[process(10, 3, .3)], family_rss_bytes=3*2**20),
        ]
        summary = probe.summarize(rows)
        self.assertAlmostEqual(summary['observed_cpu_percent_one_core'], 30)
        self.assertEqual(summary['family_rss_mib']['median'], 2)
        self.assertEqual(summary['family_rss_mib']['p95'], 3)

    def test_primary_memory_is_summarized_beside_rss(self):
        rows = [dict(monotonic=t, processes=[], family_rss_bytes=8 * 2**20,
                     family_primary_bytes=t * 2**20) for t in (1, 2, 3, 4)]
        summary = probe.summarize(rows)
        self.assertEqual(summary['family_rss_mib']['median'], 8)
        self.assertEqual(summary['family_primary_mib']['median'], 3)
        self.assertEqual(summary['family_primary_mib']['observed_maximum'], 4)

    def test_primary_metric_is_named_per_platform(self):
        for platform, name in (('linux', 'Linux PSS'), ('darwin', 'macOS physical footprint'),
                               ('win32', 'Windows private working set')):
            with patch.object(probe.sys, 'platform', platform):
                self.assertEqual(probe.primary_metric_name(), name)

    def test_late_discovery_does_not_charge_pre_phase_cpu(self):
        rows = [dict(monotonic=1, wall_time=100, processes=[], family_rss_bytes=1),
                dict(monotonic=2, wall_time=101, family_rss_bytes=1,
                     processes=[dict(pid=10, created=90, cpu_seconds=200)]),
                dict(monotonic=3, wall_time=102, family_rss_bytes=1,
                     processes=[dict(pid=10, created=90, cpu_seconds=200.2)])]
        summary = probe.summarize(rows)
        self.assertAlmostEqual(summary['observed_cpu_percent_one_core'], 10)
        self.assertEqual(summary['late_discovered_preexisting_processes'], ['10:90'])

    def test_titlebar_does_not_validate_blank_client(self):
        with tempfile.TemporaryDirectory(dir='/tmp' if os.name != 'nt' else None) as directory:
            path = Path(directory) / 'capture.png'
            image = Image.new('RGB', (960, 668), 'black')
            ImageDraw.Draw(image).rectangle((0, 0, 959, 28), fill='white')
            def capture(*args, **kwargs):
                image.save(path)
            with patch.object(probe.sys, 'platform', 'linux'), patch.object(probe.subprocess, 'run', side_effect=capture):
                with self.assertRaisesRegex(RuntimeError, 'near-uniform'):
                    probe.capture_once(dict(id=1), path)

    def test_rendered_client_is_accepted(self):
        with tempfile.TemporaryDirectory(dir='/tmp' if os.name != 'nt' else None) as directory:
            path = Path(directory) / 'capture.png'
            image = Image.new('RGB', (960, 640), 'white')
            ImageDraw.Draw(image).rectangle((40, 80, 200, 600), fill='gray')
            def capture(*args, **kwargs):
                image.save(path)
            with patch.object(probe.sys, 'platform', 'linux'), patch.object(probe.subprocess, 'run', side_effect=capture):
                self.assertEqual(probe.capture_once(dict(id=1), path)['width'], 960)


if __name__ == '__main__':
    unittest.main()
