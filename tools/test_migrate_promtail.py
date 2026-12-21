from contextlib import ExitStack
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import migrate_promtail as migration


class MigrationTest(unittest.TestCase):
    container = "a" * 64
    healthy = (*migration.CURL, migration.WEB + "/-/healthy")
    reload = (*migration.CURL, "-X", "POST", migration.WEB + "/-/reload")
    up = (*migration.COMPOSE, "up", "-d", "--no-deps", "alloy")
    project = ("docker", "inspect", "-f", '{{index .Config.Labels "com.docker.compose.project"}}',
               "promtail")

    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        root = Path(contexts.enter_context(TemporaryDirectory())).resolve()
        self.config = root / "config.alloy"
        legacy = root / "promtail"
        legacy.mkdir()
        (legacy / "config.yml").touch()
        self.live = migration.CONFIG.read_text()
        self.warm = self.live.replace(migration.FORWARD, migration.DISCARD)
        self.config.write_text(self.warm)
        self.old = f'positions:\n  cursor-{self.container}: "180"\n'
        self.new = self.alloy_positions(170)
        self.reload_contents = []
        self.commands = {
            ("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"): "unix:///docker.sock",
            ("docker", "inspect", "-f", "{{.State.Running}}", "promtail"): "true",
            self.project: "legacy",
            ("git", "show", "HEAD:config/config.alloy"): self.live.rstrip("\n"),
            ("docker", "ps", "-aq", "--filter", "name=^/alloy$"): "",
            (*migration.COMPOSE, "config", "--quiet"): "",
            self.up: "",
            (*migration.COMPOSE, "ps", "-q", "alloy"): "alloy-id",
            ("docker", "inspect", "-f", "{{.Id}}", "alloy"): "alloy-id",
            ("docker", "ps", "--no-trunc", "--quiet"): self.container,
            self.healthy: "",
        }
        contexts.enter_context(patch.object(migration, "CONFIG", self.config))
        self.run = contexts.enter_context(patch.object(migration, "run", side_effect=self.run_command))
        self.cursors = contexts.enter_context(patch.object(
            migration, "positions", side_effect=lambda name, _: {"promtail": self.old, "alloy": self.new}[name]
        ))
        contexts.enter_context(patch.object(migration.time, "time", return_value=200))
        contexts.enter_context(patch.object(
            migration, "config_mount", side_effect={"promtail": legacy, "alloy": root}.__getitem__
        ))

    def run_command(self, *args):
        if args == self.reload:
            self.reload_contents.append(self.config.read_text())
            return ""
        return self.commands[args]

    def alloy_positions(self, offset):
        return f'positions:\n  ? path: cursor-{self.container}\n    labels: "{{}}"\n  : "{offset}"\n'

    def test_warmup_uses_discard_config(self):
        self.config.write_text(self.live)
        migration.migrate("warmup")
        self.assertEqual(self.config.read_text(), self.warm)
        self.assertNotIn("loki.write.default.receiver", self.warm)
        self.assertEqual(self.run.call_args.args, self.up)
        self.cursors.assert_not_called()

    def test_check_then_enable_at_tolerance_limit(self):
        migration.migrate("check")
        self.assertEqual(self.config.read_text(), self.warm)
        self.assertEqual(self.reload_contents, [])
        migration.migrate("enable")
        self.assertEqual(self.config.read_text(), self.live)
        self.assertEqual(self.reload_contents, [self.live])

    def test_enable_rejects_missing_lagging_or_malformed_cursors(self):
        for content, message in (("positions: {}", "No Docker cursors"),
                                 (self.alloy_positions(170).replace(self.container, "b" * 64), "catch up"),
                                 (self.alloy_positions(169), "catch up"),
                                 (self.alloy_positions("invalid"), "Unknown cursor format")):
            with self.subTest(message=message), self.assertRaisesRegex(SystemExit, message):
                self.new = content
                migration.migrate("enable")
        self.assertEqual(self.config.read_text(), self.warm)
        self.assertEqual(self.reload_contents, [])

    def test_failed_reload_restores_and_reloads_warmup(self):
        def fail_first_reload(*args):
            result = self.run_command(*args)
            if self.reload_contents == [self.live]:
                raise subprocess.CalledProcessError(1, args)
            return result

        self.run.side_effect = fail_first_reload
        with self.assertRaisesRegex(SystemExit, "Restored warm-up"):
            migration.migrate("enable")
        self.assertEqual(self.config.read_text(), self.warm)
        self.assertEqual(self.reload_contents, [self.live, self.warm])
        migration.migrate("enable")
        self.assertEqual(self.config.read_text(), self.live)

    def test_warmup_preserves_local_edits(self):
        changed = self.live + "// local change"
        self.config.write_text(changed)
        with self.assertRaisesRegex(SystemExit, "local configuration edits"):
            migration.migrate("warmup")
        self.assertEqual(self.config.read_text(), changed)
        self.assertNotIn(self.up, [call.args for call in self.run.call_args_list])

    def test_warmup_rejects_existing_alloy(self):
        self.commands[("docker", "ps", "-aq", "--filter", "name=^/alloy$")] = "alloy-id"
        self.config.write_text(self.live)
        with self.assertRaisesRegex(SystemExit, "already exists"):
            migration.migrate("warmup")
        self.assertEqual(self.config.read_text(), self.live)

    def test_warmup_rejects_shared_promtail_project(self):
        self.config.write_text(self.live)
        self.commands[self.project] = migration.PROJECT
        with self.assertRaisesRegex(SystemExit, "own Compose project"):
            migration.migrate("warmup")
        self.assertEqual(self.config.read_text(), self.live)
        self.assertNotIn(self.up, [call.args for call in self.run.call_args_list])
