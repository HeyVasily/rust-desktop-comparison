"""Host-free tests for evidence preservation and mixed-profile refusal.

All generated outcomes/screenshots below are synthetic test fixtures, never
published measurements. A separate regression replays the committed history.
"""
import copy
import csv
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import import_native_run as importer
from native_probe import summarize


class ImportNativeRunTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.artifacts = self.base / "artifacts"
        self.artifacts.mkdir()
        self.source = self.artifacts / "native-ubuntu-24.04-123-r1"
        self.source.mkdir()

    def json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def samples(self, primary=110):
        # Match the current probe schema with one baseline plus 120 observations.
        rows = []
        for index in range(121):
            process = dict(pid=42, created=1000.0, name="synthetic-test-process",
                           rss_bytes=int((primary + 20) * 2**20),
                           primary_bytes=int((primary + (index >= 111)) * 2**20),
                           cpu_seconds=2 + index * 1.01 * .0002)
            rows.append(dict(monotonic=2000 + index * 1.01, wall_time=3000 + index * 1.01,
                             processes=[process], family_rss_bytes=process["rss_bytes"],
                             family_primary_bytes=process["primary_bytes"]))
        return rows

    def outcome(self, framework="egui", profile="desktop-integrated", primary=110):
        outcome = dict(
            name=framework, status="comparison_passed", cleanup_status="clean", comparison_requested=True,
            environment=dict(commit="a" * 40, run_id="123", repetition="1", image_version="image-1", os="Linux-synthetic-test"),
            primary_memory_metric="Linux PSS", memory_metric="Linux RSS",
            phases={"comparison": dict(status="passed", summary=summarize(self.samples(primary)))})
        if profile is not None:
            outcome["measurement_profile"] = profile
        if profile == "diagnostic-reduced":
            outcome["control_system_theme"] = dict(
                schema_version=1, profile="control-system-theme-v1", status="passed", requested="light",
                observed=dict(theme="light"), observed_after=dict(theme="light"), cleanup=dict(status="passed"))
        if profile == "desktop-integrated":
            def appearance(theme, name):
                return dict(status="passed", expected=theme, mean_client_luma=230 if theme == "light" else 40,
                            screenshot=name, same_window_and_pid=True, attempts=1)
            startup = appearance("light", "desktop-startup.png")
            transitions = [appearance("dark", "desktop-live-1-dark.png"), appearance("light", "desktop-live-2-light.png")]
            for transition in transitions:
                transition.update(luminance_delta=190, system_setting=dict(source="synthetic-test", theme=transition["expected"]))
            focus = dict(status="passed", requested_pid=42, requested_window=123,
                         source="X11 active window", observed_window="123")
            outcome["desktop_integration"] = dict(
                schema_version=1, profile="desktop-acceptance-v1", status="passed",
                application_process=dict(pid=42, created=1000.0), application_window=dict(pid=42, id=123),
                startup_focus=dict(focus),
                system_theme_setup=dict(status="passed", requested="light", observed=dict(theme="light")),
                startup_theme=startup, live_theme=dict(status="passed", transitions=transitions),
                clipboard=dict(status="passed", expected_utf8="München — Привет ✓", copied_utf8="München — Привет ✓",
                               focus=dict(focus),
                               sentinel_utf8="unrelated-sentinel", sentinel_verified=True, probe_helpers_reaped_before_idle=True,
                               pasted_screenshot="desktop-clipboard-pasted.png", restored_fixture_screenshot="desktop-ready-for-idle.png"),
                cleanup=dict(status="passed", errors=[]))
        return outcome

    def save(self, outcome, source=None):
        directory = (source or self.source) / outcome["name"]
        self.json(directory / "outcome.json", outcome)
        for name, phase in outcome.get("phases", {}).items():
            primary = phase.get("summary", {}).get("family_primary_mib", {}).get("median")
            self.json(directory / f"{name}-samples.json", self.samples(primary if importer.finite(primary) else 110))
        if "desktop_integration" in outcome:
            desktop = outcome["desktop_integration"]
            self.json(directory / "desktop-integration.json", desktop)
            for name in ("desktop-startup.png", "desktop-live-1-dark.png", "desktop-live-2-light.png",
                         "desktop-clipboard-pasted.png", "desktop-ready-for-idle.png"):
                Image.new("RGB", (100, 100), (40, 40, 40) if "dark" in name else (230, 230, 230)).save(directory / name)
        if "control_system_theme" in outcome:
            self.json(directory / "control-system-theme.json", outcome["control_system_theme"])
        return directory

    def rows(self, source=None, repetition=1):
        return list(importer.rows_for("123", "ubuntu-24.04", repetition, source or self.source))

    def import_series(self, run_ids):
        output_root = self.base / "repository"
        with patch.object(importer, "ROOT", output_root), \
                patch.object(importer.sys, "argv", ["import_native_run.py", run_ids, str(self.artifacts), "desktop-test"]):
            status = importer.main()
        return status, output_root

    def csv_rows(self, path):
        with path.open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_complete_desktop_evidence_qualifies_for_primary_summary(self):
        self.save(self.outcome())
        row = self.rows()[0]
        self.assertEqual(row["eligibility"], "primary")
        self.assertEqual(row["desktop_evidence_status"], "complete")
        summary = importer.aggregate([row], {})[0]
        self.assertEqual(summary["primary_median_mib"], 110)
        self.assertTrue(summary["follows_dark_mode"])
        self.assertEqual(summary["scope"], "primary")

    def test_missing_historical_profile_is_not_relabelled_as_desktop(self):
        self.save(self.outcome(profile=None))
        row = self.rows()[0]
        self.assertEqual(row["measurement_profile"], "")
        self.assertEqual(row["desktop_status"], "")
        self.assertEqual(row["eligibility"], "historical")
        summary = importer.aggregate([row], {("ubuntu-24.04", "egui"): False})[0]
        self.assertEqual(summary["measurement_profile"], "")
        self.assertEqual(summary["desktop_status"], "")
        self.assertIs(summary["follows_dark_mode"], False)

    def test_foreground_evidence_accepts_real_platform_identifier_representations(self):
        for os_name, source, observed in (
                ("Linux-synthetic-test", "X11 active window", dict(observed_window="123")),
                ("Windows-synthetic-test", "Windows foreground window", dict(observed_window=123)),
                ("macOS-synthetic-test", "macOS frontmost process", dict(observed_pid="42")),
                ("macOS-synthetic-test", "macOS NSWorkspace frontmost application", dict(observed_pid="42"))):
            with self.subTest(os_name=os_name):
                outcome = self.outcome()
                outcome["environment"]["os"] = os_name
                focus = dict(status="passed", requested_pid=42, requested_window=123, source=source, **observed)
                outcome["desktop_integration"]["startup_focus"] = dict(focus)
                outcome["desktop_integration"]["clipboard"]["focus"] = dict(focus)
                self.save(outcome)
                self.assertEqual(self.rows()[0]["eligibility"], "primary")

    def test_missing_failed_or_wrong_target_focus_excludes_memory_and_acceptance(self):
        changes = (None, {}, dict(status="environment_error"), dict(requested_pid=999),
                   dict(requested_window=999), dict(observed_window="999"), dict(source="activation request"),
                   dict(observed_window=None, activation_requests=[dict(request_accepted=True)]))
        for location in ("startup", "clipboard"):
            for change in changes:
                with self.subTest(location=location, change=change):
                    outcome = self.outcome()
                    desktop = outcome["desktop_integration"]
                    container, key = (desktop, "startup_focus") if location == "startup" else (desktop["clipboard"], "focus")
                    if change is None:
                        del container[key]
                    elif not change:
                        container[key] = change
                    else:
                        container[key].update(change)
                    self.save(outcome)
                    row = self.rows()[0]
                    self.assertEqual(row["eligibility"], "excluded")
                    self.assertIn(f"{location} foreground focus evidence", row["exclusion_reason"])
                    accepted = list(importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source))[0]
                    self.assertEqual(accepted["desktop_evidence_status"], "incomplete")

    def test_focus_source_must_match_recorded_os_and_macos_requires_observed_pid(self):
        for change in (dict(source="X11 active window", observed_window=123),
                       dict(source="macOS frontmost process", observed_pid=None),
                       dict(source="macOS frontmost process", observed_pid="999"),
                       dict(source="macOS NSWorkspace frontmost application", observed_pid=None),
                       dict(source="macOS NSWorkspace frontmost application", observed_pid="999")):
            with self.subTest(change=change):
                outcome = self.outcome()
                outcome["environment"]["os"] = "macOS-synthetic-test"
                for focus in (outcome["desktop_integration"]["startup_focus"],
                              outcome["desktop_integration"]["clipboard"]["focus"]):
                    focus.update(change, activation_requests=[dict(request_accepted=True)])
                self.save(outcome)
                self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_focus_identifiers_cannot_be_booleans_fractions_or_missing(self):
        for value in (None, True, 42.0, "42.0", "", -1, 0):
            with self.subTest(value=value):
                focus = dict(status="passed", requested_pid=value, requested_window=123,
                             source="macOS frontmost process", observed_pid=value)
                self.assertFalse(importer.desktop_focus_valid(focus, dict(pid=value, id=123), "macOS-synthetic-test"))

    def test_missing_or_unknown_os_cannot_select_an_arbitrary_focus_protocol(self):
        for os_name in (None, "unknown", ""):
            with self.subTest(os_name=os_name):
                outcome = self.outcome()
                outcome["environment"]["os"] = os_name
                self.save(outcome)
                self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_new_explicit_ui_only_profile_is_not_full_desktop(self):
        self.save(self.outcome(profile="legacy-ui-only"))
        row = self.rows()[0]
        self.assertEqual(row["eligibility"], "excluded")
        self.assertEqual(importer.aggregate([row], {}), [])

    def test_top_level_pass_does_not_hide_skipped_or_failed_checks(self):
        for key in ("startup_theme", "live_theme", "clipboard", "cleanup"):
            for status in ("failed", "not_run", "environment_error"):
                with self.subTest(key=key, status=status):
                    outcome = self.outcome()
                    outcome["desktop_integration"][key]["status"] = status
                    self.save(outcome)
                    row = self.rows()[0]
                    self.assertEqual(row["desktop_status"], "passed")
                    self.assertEqual(row["eligibility"], "excluded")
                    self.assertEqual(importer.aggregate([row], {}), [])

    def test_missing_desktop_object_cannot_become_historical(self):
        outcome = self.outcome()
        del outcome["desktop_integration"]
        self.save(outcome)
        row = self.rows()[0]
        self.assertEqual(row["desktop_evidence_status"], "missing")
        self.assertEqual(row["eligibility"], "excluded")

    def test_missing_or_disagreeing_sidecar_is_excluded(self):
        outcome = self.outcome()
        directory = self.save(outcome)
        (directory / "desktop-integration.json").unlink()
        self.assertIn("sidecar", self.rows()[0]["exclusion_reason"])
        self.json(directory / "desktop-integration.json", {"status": "passed"})
        self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_missing_png_or_path_escape_is_not_evidence(self):
        outcome = self.outcome()
        directory = self.save(outcome)
        (directory / "desktop-live-1-dark.png").unlink()
        self.assertEqual(self.rows()[0]["eligibility"], "excluded")
        outcome["desktop_integration"]["startup_theme"]["screenshot"] = "../outside.png"
        self.save(outcome)
        self.assertFalse(importer.screenshot_present(directory, "../outside.png"))
        self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_live_theme_requires_actual_transitions_and_same_window(self):
        for change in (dict(same_window_and_pid=False), dict(luminance_delta=0), dict(mean_client_luma=230)):
            with self.subTest(change=change):
                outcome = self.outcome()
                outcome["desktop_integration"]["live_theme"]["transitions"][0].update(change)
                self.save(outcome)
                self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_reported_dark_luma_cannot_pass_with_a_light_screenshot(self):
        directory = self.save(self.outcome())
        Image.new("RGB", (100, 100), (230, 230, 230)).save(directory / "desktop-live-1-dark.png")
        self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_clipboard_negative_control_and_helper_cleanup_are_required(self):
        for change in (dict(copied_utf8="unrelated-sentinel"), dict(sentinel_verified=False),
                       dict(probe_helpers_reaped_before_idle=False), dict(sentinel_utf8="München — Привет ✓")):
            with self.subTest(change=change):
                outcome = self.outcome()
                outcome["desktop_integration"]["clipboard"].update(change)
                self.save(outcome)
                self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_desktop_gate_failure_without_samples_remains_a_failed_requested_row(self):
        outcome = self.outcome()
        outcome.update(status="failed", phases={}, reason="Portal unavailable")
        outcome["desktop_integration"]["status"] = "environment_error"
        self.save(outcome)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["phase"], "comparison")
        self.assertEqual(rows[0]["primary_median_mib"], "")
        self.assertEqual(rows[0]["reason"], "Portal unavailable")
        self.assertEqual(rows[0]["eligibility"], "excluded")
        self.assertEqual(importer.aggregate(rows, {}), [])

    def test_acceptance_csv_retains_live_and_cleanup_causes_without_duplicates(self):
        outcome = self.outcome("gtk")
        outcome.update(status="failed", phases={}, reason="Tracked processes survived cleanup")
        desktop = outcome["desktop_integration"]
        desktop["status"] = "failed"
        desktop["live_theme"]["status"] = "failed"
        desktop["live_theme"]["transitions"][1].update(
            status="failed", reason="Client luminance 41.956 does not match light")
        desktop["cleanup"].update(status="failed", errors=["Settings cleanup failed", "Settings cleanup failed"])
        self.save(outcome)
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        row, = self.csv_rows(root / "measurements/desktop-test/desktop-acceptance.csv")
        self.assertEqual(row["reason"],
                         "Live change to light failed. Client luminance 41.956 does not match light · "
                         "Settings cleanup failed · Tracked processes survived cleanup")
        self.assertEqual(row["live_theme_status"], "failed")

    def test_gpui_variants_import_as_distinct_primary_candidates(self):
        names = ["egui", "gtk", "gpui", "gpui_bare", "gpui_fast", "slint", "qt"]
        for name in names:
            self.save(self.outcome(name))
        rows = self.rows()
        self.assertEqual([row["framework"] for row in rows], names)
        self.assertEqual([row["framework"] for row in importer.aggregate(rows, {})], names)

    def test_diagnostic_only_is_acceptance_not_a_failed_memory_comparison(self):
        outcome = self.outcome()
        outcome.update(status="diagnostic_passed", comparison_requested=False, phases={})
        self.save(outcome, self.source / "dark")
        self.assertEqual(self.rows(), [])
        rows = list(importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["case"], "dark-startup")
        self.assertEqual(rows[0]["desktop_evidence_status"], "complete")

    def test_failed_status_and_unclean_processes_never_enter_primary_summary(self):
        for change in (dict(status="failed"), dict(cleanup_status="unknown"), dict(comparison_requested=False)):
            with self.subTest(change=change):
                outcome = self.outcome()
                outcome.update(change)
                self.save(outcome)
                self.assertEqual(importer.aggregate(self.rows(), {}), [])

    def test_short_or_non_numeric_samples_are_excluded(self):
        for change in (dict(sample_intervals=119), dict(seconds=119), dict(observed_cpu_percent_one_core="NaN"),
                       dict(family_primary_mib=dict(median="invalid", p95=1))):
            with self.subTest(change=change):
                outcome = self.outcome()
                outcome["phases"]["comparison"]["summary"].update(change)
                self.save(outcome)
                self.assertEqual(importer.aggregate(self.rows(), {}), [])

    def test_reported_summary_without_raw_samples_is_excluded(self):
        directory = self.save(self.outcome())
        (directory / "comparison-samples.json").unlink()
        row = self.rows()[0]
        self.assertEqual(row["eligibility"], "excluded")
        self.assertIn("raw measurement samples are missing", row["exclusion_reason"])

    def test_missing_interval_or_nonmonotonic_raw_samples_are_excluded(self):
        for mutate in (lambda rows: rows.pop(), lambda rows: rows[30].update(monotonic=rows[29]["monotonic"])):
            with self.subTest(mutate=mutate):
                directory = self.save(self.outcome())
                rows = self.samples()
                mutate(rows)
                self.json(directory / "comparison-samples.json", rows)
                self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_inconsistent_process_sums_or_cpu_counters_are_excluded(self):
        for mutate in (lambda rows: rows[30].update(family_primary_bytes=1),
                       lambda rows: rows[30]["processes"].append(dict(rows[30]["processes"][0])),
                       lambda rows: rows[30]["processes"][0].update(cpu_seconds=0)):
            with self.subTest(mutate=mutate):
                directory = self.save(self.outcome())
                rows = self.samples()
                mutate(rows)
                self.json(directory / "comparison-samples.json", rows)
                self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_wrong_primary_or_cpu_summary_is_excluded(self):
        for change in (dict(observed_cpu_percent_one_core=99),
                       dict(family_primary_mib=dict(median=110, p95=112, observed_maximum=112))):
            with self.subTest(change=change):
                outcome = self.outcome()
                outcome["phases"]["comparison"]["summary"].update(change)
                self.save(outcome)
                row = self.rows()[0]
                self.assertEqual(row["eligibility"], "excluded")
                self.assertIn("recomputed raw samples", row["exclusion_reason"])

    def test_unrelated_process_samples_cannot_replace_the_accepted_app(self):
        directory = self.save(self.outcome())
        rows = self.samples()
        for row in rows:
            row["processes"][0]["pid"] = 99
        self.json(directory / "comparison-samples.json", rows)
        row = self.rows()[0]
        self.assertEqual(row["eligibility"], "excluded")
        self.assertIn("accepted application process", row["exclusion_reason"])

    def test_compressed_raw_samples_can_be_reimported_and_must_agree(self):
        directory = self.save(self.outcome())
        raw = directory / "comparison-samples.json"
        packed = directory / "comparison-samples.json.gz"
        packed.write_bytes(gzip.compress(raw.read_bytes(), mtime=0))
        raw.unlink()
        self.assertEqual(self.rows()[0]["eligibility"], "primary")
        self.json(raw, self.samples(primary=200))
        self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_json_nan_is_rejected_instead_of_poisoning_statistics(self):
        outcome = self.outcome(profile=None)
        outcome["phases"]["comparison"]["summary"]["observed_cpu_percent_one_core"] = float("nan")
        self.save(outcome)
        with self.assertRaisesRegex(ValueError, "Non-finite JSON"):
            self.rows()

    def test_reduced_control_is_separate_and_pair_has_measured_deltas(self):
        self.save(self.outcome(primary=110))
        self.save(self.outcome("egui_reduced", "diagnostic-reduced", primary=100))
        rows = self.rows()
        self.assertEqual([row["framework"] for row in importer.aggregate(rows, {})], ["egui"])
        self.assertEqual([row["framework"] for row in importer.aggregate(rows, {}, controls=True)], ["egui_reduced"])
        report = importer.paired_egui(rows)
        self.assertEqual(len(report["pairs"]), 1)
        self.assertEqual(report["pairs"][0]["status"], "paired")
        self.assertEqual(report["pairs"][0]["primary_delta_mib"], 10)
        self.assertEqual(report["pairs"][0]["primary_delta_percent"], 10)
        self.assertEqual(report["summary"][0]["paired_repetitions"], 1)

    def test_import_never_computes_delta_for_renderer_mismatch(self):
        for name, profile, device in (("egui", "desktop-integrated", "hardware"),
                                      ("egui_reduced", "diagnostic-reduced", "software")):
            outcome = self.outcome(name, profile)
            outcome["phases"]["comparison"]["renderer"] = dict(backend="Vulkan", device_class=device)
            self.save(outcome)
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        pairs = importer.read_json(root / "measurements" / "desktop-test" / "paired-egui-ab.json")
        self.assertEqual(len(pairs["pairs"]), 1)
        self.assertIn("renderer records differ", pairs["pairs"][0]["reason"])
        self.assertEqual(pairs["pairs"][0]["status"], "not_paired")
        self.assertNotIn("primary_delta_mib", pairs["pairs"][0])
        self.assertEqual(pairs["summary"], [])

    def test_reduced_name_with_wrong_profile_cannot_enter_either_summary(self):
        self.save(self.outcome("egui_reduced", "legacy-ui-only", primary=100))
        rows = self.rows()
        self.assertEqual(importer.aggregate(rows, {}), [])
        self.assertEqual(importer.aggregate(rows, {}, controls=True), [])

    def test_reduced_control_requires_verified_common_light_theme_and_cleanup(self):
        for change in (dict(status="environment_error"), dict(observed_after=dict(theme="dark")),
                       dict(cleanup=dict(status="failed"))):
            with self.subTest(change=change):
                outcome = self.outcome("egui_reduced", "diagnostic-reduced")
                outcome["control_system_theme"].update(change)
                self.save(outcome)
                self.assertEqual(importer.aggregate(self.rows(), {}, controls=True), [])
        outcome = self.outcome("egui_reduced", "diagnostic-reduced")
        del outcome["control_system_theme"]
        self.save(outcome)
        self.assertEqual(importer.aggregate(self.rows(), {}, controls=True), [])

    def test_different_run_commit_build_profile_image_and_metric_are_not_aggregated(self):
        self.save(self.outcome())
        base = self.rows()[0]
        for key in ("run_id", "source_commit", "source_hash", "source_manifest_sha256", "build_inputs_sha256",
                    "measurement_profile", "desktop_profile", "image_version", "primary_metric", "rss_metric"):
            with self.subTest(field=key):
                changed = {**base, key: "different", "repetition": 2, "primary_median_mib": 210}
                summary = importer.aggregate([base, changed], {})
                self.assertEqual(len(summary), 2)
                self.assertEqual(sorted(row["primary_median_mib"] for row in summary), [110, 210])

    def test_ab_never_pairs_across_source_commit_or_image(self):
        self.save(self.outcome())
        self.save(self.outcome("egui_reduced", "diagnostic-reduced", primary=100))
        rows = self.rows()
        for key in ("source_commit", "image_version", "source_manifest_sha256", "primary_metric", "run_id", "repetition"):
            with self.subTest(field=key):
                changed = copy.deepcopy(rows)
                changed[1][key] = "different"
                report = importer.paired_egui(changed)
                self.assertEqual(report["summary"], [])
                self.assertTrue(all(pair["status"] == "not_paired" for pair in report["pairs"]))

    def test_duplicate_repetition_is_an_error_not_extra_statistical_weight(self):
        self.save(self.outcome())
        row = self.rows()[0]
        with self.assertRaisesRegex(ValueError, "Duplicate measurement"):
            importer.aggregate([row, dict(row)], {})
        with self.assertRaisesRegex(ValueError, "Multiple measurement profiles"):
            importer.paired_egui([row, {**row, "measurement_profile": "legacy-ui-only"}])

    def test_run_or_repetition_identity_mismatch_is_excluded(self):
        for key in ("run_id", "repetition"):
            outcome = self.outcome()
            outcome["environment"][key] = "999"
            self.save(outcome)
            self.assertEqual(self.rows()[0]["eligibility"], "excluded")

    def test_dark_acceptance_cannot_relabel_a_different_run_or_repetition_as_current(self):
        for key in ("run_id", "repetition"):
            with self.subTest(key=key):
                outcome = self.outcome()
                outcome["environment"][key] = "999"
                self.save(outcome, self.source / "dark")
                row = list(importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source))[0]
                self.assertEqual(row["desktop_status"], "passed")
                self.assertEqual(row["desktop_evidence_status"], "incomplete")
                self.assertIn(f"{key} differs", row["evidence_errors"])

    def test_native_process_cleanup_status_is_preserved_separately_from_desktop_cleanup(self):
        outcome = self.outcome()
        outcome["cleanup_status"] = "unknown"
        self.save(outcome)
        row = list(importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source))[0]
        self.assertEqual(row["cleanup_status"], "unknown")
        self.assertEqual(row["desktop_cleanup_status"], "passed")

    def test_outcome_commit_must_match_recorded_build_source_for_memory_and_acceptance(self):
        self.save(self.outcome())
        build = self.source / "build"
        build.mkdir()
        (build / "source-commit.txt").write_text("b" * 40 + "\n", encoding="utf-8")
        self.assertEqual(self.rows()[0]["eligibility"], "excluded")
        row = list(importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source))[0]
        self.assertEqual(row["desktop_evidence_status"], "incomplete")
        self.assertIn("source commit differs", row["evidence_errors"])

    def test_copy_preserves_desktop_build_dark_evidence_and_reproducible_samples(self):
        self.save(self.outcome())
        self.save(self.outcome(), self.source / "dark")
        self.save(self.outcome("egui_reduced", "diagnostic-reduced"))
        self.json(self.source / "selected-candidates.json", ["egui", "gtk"])
        self.json(self.source / "failed-candidates.json", ["egui"])
        self.json(self.source / "stopped-after.json", dict(name="egui", reason="unverified process cleanup"))
        build = self.source / "build"
        build.mkdir()
        for name in ("source-sha256.txt", "egui-features.txt", "egui-Cargo.lock", "libadwaita-version.txt"):
            (build / name).write_text(f"synthetic {name}\n", encoding="utf-8")
        (build / "unwanted.dll").write_bytes(b"not provenance")
        self.json(self.source / "egui" / "comparison-samples.json", [{"synthetic": True}])
        image = self.source / "egui" / "desktop-startup.png"
        (self.source / "dark" / "egui" / "diagnostic.png").write_bytes(image.read_bytes())
        for number in (1, 2):
            target = self.base / f"copy-{number}"
            importer.copy_evidence(self.source, target, 2, "ubuntu-24.04", self.base / "shots")
            self.assertTrue((target / "egui" / "desktop-integration.json").exists())
            self.assertTrue((target / "egui" / "desktop-ready-for-idle.png").exists())
            self.assertTrue((target / "dark" / "egui" / "desktop-integration.json").exists())
            self.assertTrue((target / "egui_reduced" / "outcome.json").exists())
            self.assertTrue((target / "build" / "libadwaita-version.txt").exists())
            self.assertFalse((target / "build" / "egui-features.txt").exists())
            self.assertFalse((target / "build" / "egui-Cargo.lock").exists())
            inputs = json.loads((target / "build" / "inputs-sha256.json").read_text(encoding="utf-8"))
            self.assertIn("egui-features.txt", inputs)
            self.assertEqual(hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest(),
                             importer.build_identity(self.source)["build_inputs_sha256"])
            self.assertFalse((target / "build" / "unwanted.dll").exists())
            self.assertEqual(importer.read_json(target / "stopped-after.json")["reason"], "unverified process cleanup")
            self.assertTrue((target / "selected-candidates.json").exists())
            self.assertTrue((target / "failed-candidates.json").exists())
        archives = [self.base / f"copy-{i}" / "egui" / "comparison-samples.json.gz" for i in (1, 2)]
        self.assertEqual(archives[0].read_bytes(), archives[1].read_bytes())
        self.assertEqual(json.loads(gzip.decompress(archives[0].read_bytes())), [{"synthetic": True}])

    def test_plan_covers_missing_vm_and_missing_dark_case(self):
        self.save(self.outcome())
        self.json(self.source / "run-plan.json", dict(
            schema_version=1, runners=["ubuntu-24.04", "macos-15"], repetitions=1,
            cases={"normal": dict(candidates=["egui", "gtk", "egui_reduced"], comparison=True),
                   "dark-startup": dict(candidates=["egui", "gtk"], comparison=False)}))
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        cases = self.csv_rows(series / "desktop-acceptance.csv")
        self.assertEqual(len(cases), 10)
        self.assertEqual(sum(row["status"] == "not_run" for row in cases), 9)
        self.assertTrue(all(row["status"] == "not_run" for row in cases if row["os"] == "macos-15"))
        phases = self.csv_rows(series / "runs.csv")
        self.assertEqual(len(phases), 9)
        self.assertEqual({row["phase_status"] for row in phases if row["phase"] == "minimized"}, {"not_run"})
        report = importer.read_json(series / "import-report.json")
        self.assertEqual(report["artifact_count"], 1)
        self.assertEqual(report["missing_artifacts"], [dict(run_id="123", os="macos-15", repetition=1)])

    def test_plan_only_vm_does_not_inherit_the_next_repetitions_image(self):
        self.json(self.source / "run-plan.json", dict(
            schema_version=1, runners=["ubuntu-24.04"], repetitions=3,
            cases={"normal": dict(candidates=["egui"], comparison=True)}))
        self.repetition(2, image="other-VM", frameworks=("egui",))
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        invocations = {row["repetition"]: row for row in self.csv_rows(series / "desktop-acceptance.csv")}
        self.assertEqual(invocations["1"]["status"], "not_run")
        self.assertEqual(invocations["1"]["image_version"], "")
        self.assertEqual(invocations["2"]["image_version"], "other-VM")

    def test_cli_reimport_replaces_build_manifest_and_clears_a_plan_only_vm(self):
        for attempt, manifest_status in enumerate(("captured", "absent", None)):
            self.artifacts = self.base / f"attempt-{attempt}"
            source = self.artifacts / "native-windows-2022-123-r1"
            self.json(source / "run-plan.json", dict(
                schema_version=1, runners=["windows-2022"], repetitions=1,
                cases={"normal": dict(candidates=["gpui"], comparison=True)}))
            manifest = dict(status=manifest_status)
            if manifest_status:
                if manifest_status == "captured":
                    manifest["path"] = "gpui-manifest.xml"
                self.json(source / "build/binary-sizes.json", {"gpui": {"embedded_manifest": manifest}})
            if manifest_status == "captured":
                (source / "build/gpui-manifest.xml").write_text("<assembly><heapType>SegmentHeap</heapType></assembly>",
                                                               encoding="utf-8")
                (source / "build/source-commit.txt").write_text("a" * 40, encoding="utf-8")
            status, root = self.import_series("123")
            self.assertEqual(status, 0)
            build = root / "measurements/native-123/r1/windows-2022/build"
            self.assertEqual((build / "gpui-manifest.xml").is_file(), manifest_status == "captured")
            self.assertEqual((build / "source-commit.txt").is_file(), manifest_status == "captured")
            if manifest_status:
                actual = importer.read_json(build / "binary-sizes.json")["gpui"]["embedded_manifest"]
                self.assertEqual(actual, manifest)
            else:
                self.assertFalse(build.exists())

    def test_planned_import_links_overview_instead_of_copying_a_retained_frame(self):
        self.json(self.source / "run-plan.json", dict(
            schema_version=1, runners=["ubuntu-24.04"], repetitions=1,
            cases={"normal": dict(candidates=["egui"], comparison=True)}))
        directory = self.save(self.outcome())
        Image.new("RGB", (100, 100)).save(directory / "comparison.png")
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        overview = root / "screenshots/native-123"
        self.assertIn("(ubuntu-24.04/README.md)", (overview / "README.md").read_text())
        runner = overview / "ubuntu-24.04"
        expected = "../../../measurements/native-123/r1/ubuntu-24.04/egui/comparison.png"
        self.assertIn(f"[egui.png]({expected})", (runner / "README.md").read_text())
        self.assertEqual((runner / expected).read_bytes(), (directory / "comparison.png").read_bytes())
        self.assertFalse((runner / "egui.png").exists())

    def test_planned_retry_replaces_overview_when_the_last_capture_disappears(self):
        plan = dict(schema_version=1, runners=["ubuntu-24.04"], repetitions=1,
                    cases={"normal": dict(candidates=["egui"], comparison=True)})
        self.json(self.source / "run-plan.json", plan)
        directory = self.save(self.outcome())
        Image.new("RGB", (100, 100)).save(directory / "comparison.png")
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        overview = root / "screenshots/native-123"
        index = overview / "README.md"
        runner_index = overview / "ubuntu-24.04/README.md"
        self.assertIn("(ubuntu-24.04/README.md)", index.read_text())
        self.assertTrue(runner_index.is_file())

        self.artifacts = self.base / "retry"
        self.json(self.artifacts / self.source.name / "run-plan.json", plan)
        status, _ = self.import_series("123")
        self.assertEqual(status, 0)
        self.assertFalse(runner_index.exists())
        self.assertNotIn("(ubuntu-24.04/README.md)", index.read_text())
        self.assertIn("No repetition-one captures were retained.", index.read_text())

    def test_reimport_replaces_failed_case_files_and_site_links(self):
        import build_desktop_site_data as site
        outcome = self.outcome()
        outcome.update(status="failed", reason="fixture failure")
        failed = self.save(outcome)
        Image.new("RGB", (100, 100)).save(failed / "refused.png")
        self.json(failed / "previous-phase-samples.json", [])
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        target = root / "measurements/native-123/r1/ubuntu-24.04/egui"
        self.assertTrue((target / "refused.png").is_file())
        retry_artifacts = self.base / "rerun"
        retry = retry_artifacts / self.source.name
        directory = self.save(self.outcome(), retry)
        Image.new("RGB", (100, 100)).save(directory / "comparison.png")
        self.artifacts = retry_artifacts
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        self.assertFalse((target / "refused.png").exists())
        self.assertFalse((target / "previous-phase-samples.json.gz").exists())
        data = site.build(root / "measurements/desktop-test", root=root)
        invocation, = data["platforms"][0]["candidates"][0]["experiments"][0]["invocations"]
        self.assertEqual(invocation["status"], "comparison_passed")
        self.assertEqual({shot["label"] for shot in invocation["links"]["screenshots"]},
                         {"comparison", "desktop-ready-for-idle"})

    def test_minimized_failure_retains_visible_comparison_with_clean_scope(self):
        outcome = self.outcome()
        outcome.update(status="failed", reason="Minimized state not established")
        outcome["phases"]["minimized"] = dict(status="failed", reason=outcome["reason"])
        self.save(outcome)
        phases = {row["phase"]: row for row in self.rows()}
        self.assertEqual(phases["comparison"]["eligibility"], "primary")
        self.assertEqual(phases["minimized"]["eligibility"], "excluded")
        outcome["cleanup_status"] = "unknown"
        self.save(outcome)
        self.assertTrue(all(row["eligibility"] == "excluded" for row in self.rows()))

    def test_renderer_changes_split_groups_and_binary_hashes_stay_with_each_run(self):
        for repetition, backend in enumerate(("Vulkan", "GL", "Vulkan"), 1):
            source = self.repetition(repetition, frameworks=("egui",))
            path = source / "egui" / "outcome.json"
            outcome = importer.read_json(path)
            outcome["phases"]["comparison"]["renderer"] = dict(backend=backend)
            self.json(path, outcome)
            self.json(source / "build" / "binary-sizes.json", {"egui": {"sha256": str(repetition) * 64}})
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        rows = self.csv_rows(root / "measurements" / "desktop-test" / "summary.csv")
        self.assertEqual({json.loads(row["renderer"])["backend"]: json.loads(row["executables_by_repetition"])
                          for row in rows}, {"Vulkan": {"1": "1" * 64, "3": "3" * 64}, "GL": {"2": "2" * 64}})

    def test_selected_but_unrun_candidates_count_as_failed_repetitions(self):
        control = self.outcome("egui_reduced", "diagnostic-reduced")
        control.update(status="failed", cleanup_status="unknown")
        self.save(control)
        self.save(self.outcome(), self.source / "dark")
        self.json(self.source / "selected-candidates.json", ["egui_reduced", "egui", "gtk"])
        self.json(self.source / "stopped-after.json", dict(name="egui_reduced", reason="cleanup unknown"))
        second = self.artifacts / "native-ubuntu-24.04-123-r2"
        passed = self.outcome()
        passed["environment"]["repetition"] = "2"
        self.save(passed, second)
        self.json(second / "selected-candidates.json", ["egui"])
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        summary = [row for row in self.csv_rows(series / "summary.csv") if row["framework"] == "egui"]
        self.assertEqual([(row["repetitions"], row["failed_repetitions"]) for row in summary], [("1", "1")])
        unrun = {(row["framework"], row["repetition"]): row for row in self.csv_rows(series / "runs.csv")
                 if row["status"] == "not_run"}
        self.assertEqual(sorted(unrun), [("egui", "1"), ("gtk", "1")])
        self.assertEqual(unrun["egui", "1"]["eligibility"], "excluded")
        self.assertIn("stopped after egui_reduced: cleanup unknown", unrun["egui", "1"]["reason"])
        acceptance = [row for row in self.csv_rows(series / "desktop-acceptance.csv") if row["status"] == "not_run"]
        self.assertEqual([(row["framework"], row["case"], row["startup_theme"], row["desktop_profile"]) for row in acceptance],
                         [("egui", "normal", "light", "desktop-acceptance-v1"), ("gtk", "normal", "light", "desktop-acceptance-v1")])
        self.assertEqual(acceptance[0]["desktop_evidence_status"], "not_run")

    def runner_fallback_control(self, source=None):
        # What run_native_candidates.py writes when the control's prerequisite
        # fails or its probe is killed: no environment, mode or metrics.
        directory = (source or self.source) / "egui_reduced"
        self.json(directory / "outcome.json", dict(
            name="egui_reduced", status="failed", measurement_profile="diagnostic-reduced", phases={},
            cleanup_status="unknown", reason="Probe exceeded 540s watchdog",
            control_system_theme=dict(schema_version=1, profile="control-system-theme-v1", status="failed")))
        self.json((source or self.source) / "stopped-after.json",
                  dict(name="egui_reduced", reason="Probe exceeded 540s watchdog"))

    def repetition(self, number, image="image-1", frameworks=("egui", "gtk")):
        source = self.artifacts / f"native-ubuntu-24.04-123-r{number}"
        for framework in frameworks:
            outcome = self.outcome(framework)
            outcome["environment"].update(repetition=str(number), image_version=image)
            self.save(outcome, source)
        self.json(source / "selected-candidates.json", list(frameworks))
        return source

    def test_runner_written_control_failure_still_counts_later_candidates(self):
        # Realistic stop: the control fails first and the dark step is skipped,
        # so nothing on this VM has probe identity; r2 supplies it.
        self.runner_fallback_control()
        self.json(self.source / "selected-candidates.json", ["egui_reduced", "egui", "gtk"])
        self.repetition(2)
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        summary = {row["framework"]: row for row in self.csv_rows(series / "summary.csv") if row["phase"] == "comparison"}
        self.assertEqual({fw: (row["repetitions"], row["failed_repetitions"]) for fw, row in summary.items()},
                         {"egui": ("1", "1"), "gtk": ("1", "1")})
        rows = {row["framework"]: row for row in self.csv_rows(series / "runs.csv") if row["repetition"] == "1"}
        self.assertEqual((rows["egui_reduced"]["status"], rows["egui_reduced"]["cleanup"]), ("failed", "unknown"))
        self.assertEqual(rows["gtk"]["image_version"], "image-1")
        self.assertEqual(rows["gtk"]["comparison_requested"], "True")
        self.assertEqual(json.loads((series / "import-report.json").read_text())["unattributed_failed_repetitions"], [])

    def test_image_rollout_leaves_unrun_repetition_unattributed_and_reported(self):
        self.runner_fallback_control()
        self.json(self.source / "selected-candidates.json", ["egui_reduced", "egui"])
        self.repetition(2, "image-1", ("egui",))
        self.repetition(3, "image-2", ("egui",))
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        summary = [(row["image_version"], row["repetitions"], row["failed_repetitions"])
                   for row in self.csv_rows(series / "summary.csv") if row["phase"] == "comparison"]
        self.assertEqual(sorted(summary), [("image-1", "1", "0"), ("image-2", "1", "0")])
        report = json.loads((series / "import-report.json").read_text())
        self.assertIn(dict(os="ubuntu-24.04", framework="egui", phase="comparison", repetition=1, run_id="123",
                           status="not_run"), report["unattributed_failed_repetitions"])

    def test_outcome_without_probe_environment_is_not_given_borrowed_identity(self):
        self.save(self.outcome("gtk"))
        stripped = self.outcome()
        del stripped["environment"]
        self.save(stripped)
        rows = {row["framework"]: row for row in self.rows()}
        self.assertEqual(rows["egui"]["eligibility"], "excluded")
        self.assertEqual(rows["egui"]["source_commit"], "")
        self.assertIn("run_id is missing", rows["egui"]["exclusion_reason"])

    def test_light_placeholder_mode_is_not_taken_from_the_dark_sequence(self):
        self.runner_fallback_control()
        self.json(self.source / "selected-candidates.json", ["egui_reduced", "egui"])
        diagnostic = self.outcome()
        diagnostic.update(comparison_requested=False, phases={})
        self.save(diagnostic, self.source / "dark")
        rows = {row["framework"]: row for row in self.rows()}
        self.assertEqual(sorted(rows), ["egui", "egui_reduced"])
        self.assertEqual((rows["egui"]["comparison_requested"], rows["egui"]["image_version"]), ("unknown", "image-1"))

    def test_candidate_killed_by_runner_is_failed_with_unknown_cleanup(self):
        self.save(self.outcome())
        self.json(self.source / "gtk" / "watchdog.json", dict(
            name="gtk", status="failed", cleanup_status="unknown", reason="Probe exceeded 540s watchdog"))
        self.json(self.source / "stopped-after.json", dict(name="gtk", reason="Probe exceeded 540s watchdog"))
        self.json(self.source / "selected-candidates.json", ["egui", "gtk", "slint"])
        rows = {row["framework"]: row for row in self.rows()}
        self.assertEqual((rows["gtk"]["status"], rows["gtk"]["cleanup"], rows["gtk"]["desktop_status"]),
                         ("failed", "unknown", "failed"))
        self.assertIn("watchdog", rows["gtk"]["reason"])
        self.assertEqual((rows["slint"]["status"], rows["slint"]["cleanup"]), ("not_run", "not_needed"))

    def test_vm_without_any_probe_outcome_keeps_failed_records(self):
        self.runner_fallback_control()
        (self.source / "build").mkdir()
        (self.source / "build" / "source-commit.txt").write_text("b" * 40 + "\n", encoding="utf-8")
        self.json(self.source / "selected-candidates.json", ["egui_reduced", "egui"])
        rows = {row["framework"]: row for row in self.rows()}
        self.assertEqual(sorted(rows), ["egui", "egui_reduced"])
        egui = rows["egui"]
        self.assertEqual((egui["phase"], egui["status"], egui["source_commit"], egui["run_id"], egui["image_version"]),
                         ("comparison", "not_run", "b" * 40, "123", ""))
        self.assertEqual(egui["comparison_requested"], "unknown")
        self.assertIn("measurement mode unknown", egui["exclusion_reason"])

    def test_dark_sequence_placeholder_borrows_light_identity(self):
        self.save(self.outcome())
        self.save(self.outcome("gtk"))
        dark = self.source / "dark"
        self.json(dark / "selected-candidates.json", ["egui", "gtk"])
        self.json(dark / "stopped-after.json", dict(name="egui", reason="cleanup unknown"))
        failed = self.outcome()
        failed.update(status="failed", cleanup_status="unknown")
        self.save(failed, dark)
        rows = [row for row in importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source)
                if row["case"] == "dark-startup"]
        self.assertEqual([(row["framework"], row["status"], row["startup_theme"], row["image_version"]) for row in rows],
                         [("egui", "failed", "light", "image-1"), ("gtk", "not_run", "dark", "image-1")])

    def test_unrun_candidate_stays_visible_and_unverified_on_the_site(self):
        import build_desktop_site_data as builder
        self.save(self.outcome())
        self.save(self.outcome(), self.source / "dark")
        self.json(self.source / "selected-candidates.json", ["egui", "gtk"])
        self.json(self.source / "stopped-after.json", dict(name="egui", reason="cleanup unknown"))
        status, root = self.import_series("123")
        self.assertEqual(status, 0)
        data = builder.build(root / "measurements" / "desktop-test", root=root)
        linux = next(platform for platform in data["platforms"] if platform["id"] == "linux")
        gtk = next(candidate for candidate in linux["candidates"] if candidate["framework"] == "gtk")
        self.assertEqual(len(gtk["experiments"]), 1)
        self.assertNotEqual(gtk["experiments"][0]["acceptance"]["status"], "fully_verified")

    def test_unselected_missing_candidate_is_not_invented(self):
        self.save(self.outcome())
        self.json(self.source / "selected-candidates.json", ["egui"])
        self.assertEqual([row["framework"] for row in self.rows()], ["egui"])

    def test_foreign_web_helper_count_is_exported_with_acceptance(self):
        outcome = self.outcome()
        outcome["foreign_new_web_helpers"] = [dict(pid=7, name="com.apple.WebKit.WebContent")]
        self.save(outcome)
        self.save(self.outcome("slint"))
        rows = {row["framework"]: row for row in importer.acceptance_rows("123", "ubuntu-24.04", 1, self.source)}
        self.assertEqual(rows["egui"]["foreign_new_web_helpers"], 1)
        self.assertEqual(rows["slint"]["foreign_new_web_helpers"], "")
        self.assertEqual(rows["egui"]["desktop_evidence_status"], "complete")

    def test_dark_screenshot_copy_does_not_require_a_successful_light_capture(self):
        directory = self.save(self.outcome(), self.source / "dark")
        (directory / "diagnostic.png").write_bytes((directory / "desktop-startup.png").read_bytes())
        importer.copy_evidence(self.source, self.base / "copy", 1, "ubuntu-24.04", self.base / "shots")
        self.assertTrue((self.base / "shots" / "egui-dark.png").exists())

    def test_build_identity_changes_with_locks_features_or_source_hashes_not_logs(self):
        build = self.source / "build"
        build.mkdir()
        for name in ("egui-Cargo.lock", "egui-features.txt", "source-sha256.txt"):
            with self.subTest(name=name):
                initial = importer.build_identity(self.source)
                (build / name).write_text("new input", encoding="utf-8")
                self.assertNotEqual(initial, importer.build_identity(self.source))
        initial = importer.build_identity(self.source)
        (build / "egui.log").write_text("timestamped compiler log", encoding="utf-8")
        self.assertEqual(initial, importer.build_identity(self.source))

    def test_different_actual_native_and_toolchain_versions_do_not_merge(self):
        self.save(self.outcome())
        build = self.source / "build"
        build.mkdir()
        for name in sorted(importer.VERSION_FILES):
            with self.subTest(name=name):
                path = build / name
                path.write_text("stable version 1\n", encoding="utf-8")
                before = self.rows()[0]
                path.write_text("stable version 2\n", encoding="utf-8")
                after = self.rows()[0]
                self.assertNotEqual(before["build_inputs_sha256"], after["build_inputs_sha256"])
                self.assertEqual(len(importer.aggregate([before, after], {})), 2)

    def test_duplicate_artifact_alias_and_zero_repetition_are_refused(self):
        duplicate = self.artifacts / "native-ubuntu-24.04-123"
        duplicate.mkdir()
        with self.assertRaisesRegex(ValueError, "Duplicate artifact"):
            list(importer.artifact_dirs(self.artifacts, "123"))
        duplicate.rmdir()
        (self.artifacts / "native-windows-2022-123-r0").mkdir()
        with self.assertRaisesRegex(ValueError, "Invalid artifact"):
            list(importer.artifact_dirs(self.artifacts, "123"))

    def test_all_failed_import_preserves_evidence_and_writes_empty_primary_summary(self):
        outcome = self.outcome()
        outcome.update(status="failed", phases={})
        self.save(outcome)
        output_root = self.base / "repository"
        with patch.object(importer, "ROOT", output_root), \
                patch.object(importer.sys, "argv", ["import_native_run.py", "123", str(self.artifacts), "desktop-test"]):
            self.assertEqual(importer.main(), 0)
        series = output_root / "measurements" / "desktop-test"
        with (series / "summary.csv").open(encoding="utf-8", newline="") as stream:
            self.assertEqual(list(csv.DictReader(stream)), [])
        report = importer.read_json(series / "import-report.json")
        self.assertEqual(report["status"], "no_eligible_primary_rows")
        self.assertEqual(report["requested_run_ids"], ["123"])
        self.assertEqual(report["artifact_counts_by_run"], {"123": 1})
        self.assertEqual(len(report["exclusions"]), 1)
        self.assertEqual(report["exclusions"][0]["run_id"], "123")
        self.assertTrue((output_root / "measurements" / "native-123" / "r1" / "ubuntu-24.04" / "egui" / "desktop-integration.json").exists())
        self.assertTrue((output_root / "measurements" / "native-123" / "r1" / "ubuntu-24.04" / "egui" / "desktop-startup.png").exists())
        self.assertTrue((series / "SHA256SUMS").exists())

    def test_multirun_same_source_never_pools_medians_or_paired_deltas(self):
        for run_id, primary, reduced in (("123", 110, 100), ("456", 210, 190)):
            source = self.artifacts / f"native-ubuntu-24.04-{run_id}-r1"
            for framework, profile, value in (("egui", "desktop-integrated", primary),
                                              ("egui_reduced", "diagnostic-reduced", reduced)):
                outcome = self.outcome(framework, profile, value)
                outcome["environment"]["run_id"] = run_id
                self.save(outcome, source)
        status, root = self.import_series("123,456")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        summaries = self.csv_rows(series / "summary.csv")
        self.assertEqual([(row["run_id"], row["repetitions"], row["primary_median_mib"]) for row in summaries],
                         [("123", "1", "110.0"), ("456", "1", "210.0")])
        pairs = importer.read_json(series / "paired-egui-ab.json")
        self.assertEqual([(row["run_id"], row["paired_repetitions"], row["primary_delta_median_mib"])
                          for row in pairs["summary"]], [("123", 1, 10.0), ("456", 1, 20.0)])
        self.assertEqual(len(pairs["pairs"]), 2)
        for pair in pairs["pairs"]:
            self.assertEqual(pair["desktop"]["run_id"], pair["run_id"])
            self.assertEqual(pair["reduced"]["run_id"], pair["run_id"])
        report = importer.read_json(series / "import-report.json")
        self.assertEqual(report["requested_run_ids"], ["123", "456"])
        self.assertEqual(report["artifact_counts_by_run"], {"123": 1, "456": 1})
        self.assertEqual(report["artifact_count"], 2)
        self.assertEqual(report["exclusions"], [])

    def test_multirun_missing_control_cannot_be_supplied_by_another_run(self):
        self.save(self.outcome())
        control = self.outcome("egui_reduced", "diagnostic-reduced", 100)
        control["environment"]["run_id"] = "456"
        self.save(control, self.artifacts / "native-ubuntu-24.04-456-r1")
        status, root = self.import_series("123,456")
        self.assertEqual(status, 0)
        pairs = importer.read_json(root / "measurements" / "desktop-test" / "paired-egui-ab.json")
        self.assertEqual(pairs["summary"], [])
        self.assertEqual(len(pairs["pairs"]), 2)
        self.assertTrue(all(pair["status"] == "not_paired" for pair in pairs["pairs"]))

    def test_multirun_selected_platforms_keep_exact_source_and_artifact_paths(self):
        self.save(self.outcome())
        other = self.outcome(primary=210)
        other["environment"].update(run_id="456", commit="b" * 40, os="macOS-synthetic-test")
        other.update(primary_memory_metric="macOS physical footprint", memory_metric="macOS RSS")
        for focus in (other["desktop_integration"]["startup_focus"], other["desktop_integration"]["clipboard"]["focus"]):
            focus.update(source="macOS frontmost process", observed_pid="42")
            focus.pop("observed_window")
        self.save(other, self.artifacts / "native-macos-15-456-r1")
        # Unrequested runs are not relabelled or copied into the selected series.
        self.save(self.outcome(), self.artifacts / "native-ubuntu-24.04-999-r1")
        status, root = self.import_series("123,456")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        summaries = self.csv_rows(series / "summary.csv")
        self.assertEqual({(row["os"], row["run_id"], row["source_commit"]) for row in summaries},
                         {("ubuntu-24.04", "123", "a" * 40), ("macos-15", "456", "b" * 40)})
        acceptance = self.csv_rows(series / "desktop-acceptance.csv")
        self.assertTrue(all(row["desktop_evidence_status"] == "complete" for row in acceptance))
        for runner, run_id in (("ubuntu-24.04", "123"), ("macos-15", "456")):
            self.assertTrue((root / "measurements" / f"native-{run_id}" / "r1" / runner / "egui" / "outcome.json").exists())
        self.assertFalse((root / "measurements" / "native-999").exists())

    def test_multirun_rejects_misbound_outcome_run_and_recorded_source(self):
        self.save(self.outcome())
        source = self.artifacts / "native-ubuntu-24.04-456-r1"
        self.save(self.outcome(), source)  # Wrong: this outcome still claims run 123.
        build = source / "build"
        build.mkdir()
        (build / "source-commit.txt").write_text("b" * 40 + "\n", encoding="utf-8")
        status, root = self.import_series("123,456")
        self.assertEqual(status, 0)
        series = root / "measurements" / "desktop-test"
        report = importer.read_json(series / "import-report.json")
        self.assertEqual(len(report["exclusions"]), 1)
        exclusion = report["exclusions"][0]
        self.assertEqual(exclusion["run_id"], "456")
        self.assertEqual(exclusion["source_commit"], "a" * 40)
        self.assertIn("outcome run_id differs from artifact", exclusion["exclusion_reason"])
        self.assertIn("source commit differs from recorded build source", exclusion["exclusion_reason"])
        self.assertEqual([row["run_id"] for row in self.csv_rows(series / "summary.csv")], ["123"])
        acceptance = [row for row in self.csv_rows(series / "desktop-acceptance.csv") if row["run_id"] == "456"]
        self.assertEqual(acceptance[0]["desktop_evidence_status"], "incomplete")

    def test_cli_rejects_empty_duplicate_or_nonnumeric_run_ids_before_copy(self):
        for run_ids in ("", "123,", ",123", "123,,456", "123,123", "123,abc", "123, 456", "123.0"):
            with self.subTest(run_ids=run_ids), patch.object(importer, "copy_evidence") as copy_evidence:
                status, root = self.import_series(run_ids)
                self.assertEqual(status, 2)
                copy_evidence.assert_not_called()
                self.assertFalse(root.exists())

    def test_missing_requested_run_fails_before_copying_any_available_run(self):
        self.save(self.outcome())
        for run_ids in ("123,456", "456,123"):
            with self.subTest(run_ids=run_ids), patch.object(importer, "copy_evidence") as copy_evidence:
                status, root = self.import_series(run_ids)
                self.assertEqual(status, 1)
                copy_evidence.assert_not_called()
                self.assertFalse(root.exists())

    def test_cli_rejects_destination_traversal(self):
        with patch.object(importer.sys, "argv", ["import_native_run.py", "123", str(self.artifacts), "../escape"]):
            self.assertEqual(importer.main(), 2)

    def test_committed_historical_matrix_retains_all_original_summary_values(self):
        root = Path(__file__).resolve().parent.parent
        history = root / "measurements" / "native-42538198685"
        summary_path = root / "measurements" / "native-matrix-2026-11-09" / "summary.csv"
        if not history.is_dir() or not summary_path.exists():
            self.skipTest("Historical measurement corpus is not present")
        with summary_path.open(encoding="utf-8", newline="") as stream:
            expected = list(csv.DictReader(stream))
        rows = []
        for repetition in sorted(history.iterdir()):
            if repetition.is_dir() and repetition.name.startswith("r"):
                for runner in repetition.iterdir():
                    rows.extend(importer.rows_for("42538198685", runner.name, int(repetition.name[1:]), runner))
        dark = {(row["os"], row["framework"]): row["follows_dark_mode"] for row in expected}
        actual = {(row["os"], row["framework"], row["phase"]): row for row in importer.aggregate(rows, dark)}
        self.assertEqual(len(actual), len(expected))
        for old in expected:
            new = actual[(old["os"], old["framework"], old["phase"])]
            self.assertEqual(new["measurement_profile"], "")
            for key, value in old.items():
                self.assertEqual(str(new[key]), value, (old["os"], old["framework"], old["phase"], key))


if __name__ == "__main__":
    unittest.main()
