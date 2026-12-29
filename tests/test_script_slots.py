import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from midiwin.actions import ActionDispatcher
from midiwin.common import ControlEvent
from midiwin.mapping_inspector import mapping_details, preview_text
from midiwin.mapping_rules import preview_event
from midiwin.script_slots import resolve_slot


class SlotTests(unittest.TestCase):
    event = ControlEvent("f1", "grid_1", "press", 1)
    mapping = {"device": "f1", "control": "grid_1", "kind": "press",
               "action": "script_slot", "slot": "demo"}

    def config(self, command, enabled=True):
        return {"script_slots": {"demo": {"enabled": enabled, "command": command}},
                "mappings": [self.mapping]}

    def test_preview_and_dispatch_agree_on_unusable_slots(self):
        with patch("subprocess.Popen") as launch, patch("subprocess.run") as run, redirect_stdout(io.StringIO()):
            for cmd in (None, {}, "", "  ", [], [" "], [False], ["program", {}], "x\0y"):
                config = self.config(cmd)
                report = preview_event(config, "f1", "grid_1", "press")
                self.assertIn("Script slot needs a command", preview_text(report, config))
                self.assertIsNone(resolve_slot(config, "demo").command)
                ActionDispatcher(config).dispatch(self.mapping, self.event)
            for config in ({}, self.config("program", False), self.config("program", "false")):
                self.assertIsNone(resolve_slot(config, "demo").command)
                ActionDispatcher(config).dispatch(self.mapping, self.event)
            launch.assert_not_called()
            run.assert_not_called()

    def test_explicit_json_only_shows_private_arguments_and_preview_is_inert(self):
        for command, argv in [
            (["program with spaces", "private argument"], ["program with spaces", "private argument"]),
            ("program 'private argument'", ["powershell.exe", "-NoProfile", "-Command", "program 'private argument'"]),
        ]:
            config = self.config(command)
            out = io.StringIO()
            with patch("subprocess.Popen") as launch, redirect_stdout(out):
                self.assertNotIn("private argument", mapping_details(config, self.mapping))
                self.assertIn("private argument", mapping_details(config, self.mapping, raw=True))
                ActionDispatcher(config, dry_run=True).dispatch(self.mapping, self.event)
                launch.assert_not_called()
                ActionDispatcher(config).dispatch(self.mapping, self.event)
                self.assertEqual(launch.call_args.args[0], argv)
            self.assertNotIn("private argument", out.getvalue())
