import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from midiwin.common import ControlEvent
from midiwin.input_history import HISTORY_LIMIT, InputHistory, parse_input
from midiwin.mapping_inspector import preferred_mapping
from midiwin.mapping_rules import preview_event
from midiwin.router import EventRouter


class RecentInputTests(unittest.TestCase):
    def test_monitor_round_trip_selects_eligible_layer_after_release(self):
        default = {"device": "f1", "control": "grid_1", "kind": "press", "action": "default"}
        config = {"mappings": [
            dict(default, enabled=False), dict(default, unless=["f1.shift"]),
            dict(default, action="shifted", requires=["f1.shift"]),
        ]}
        stream = io.StringIO()
        with patch(EventRouter.__module__ + ".ActionDispatcher") as sink, redirect_stdout(stream):
            router = EventRouter(config, monitor=True)
            for control, kind in [("shift", "press"), ("grid_1", "press"),
                                  ("grid_1", "release"), ("shift", "release")]:
                router.emit(ControlEvent("f1", control, kind, int(kind == "press")))
        sink.return_value.dispatch.assert_not_called()
        history = InputHistory()
        for line in stream.getvalue().splitlines():
            history.record(line)
        self.assertEqual(len(history.events), 4)
        self.assertEqual(history.events[3].held_before, ())
        press = history.events[2]
        self.assertEqual(press.held_before, ("f1.shift",))
        result = preview_event(config, press.device, press.control, press.kind, press.held_text)
        self.assertEqual(preferred_mapping(result, press.kind)["action"], "shifted")
        self.assertIsNone(preferred_mapping({"decisions": []}, "press"))

    def test_history_is_bounded_and_coalesces_only_same_absolute_stream(self):
        history = InputHistory()
        history.record("device=f1 control=grid_1 kind=press value=1")
        for value in range(1000):
            history.record(f"device=f1 control=knob_2 kind=absolute value={value} held_before=[]")
        self.assertEqual(len(history.events), 2)
        self.assertEqual(history.events[0].value, "999")
        history.record('device=f1 control=knob_2 kind=absolute value=0 held_before=["x1.hotcue"]')
        self.assertEqual(len(history.events), 3)
        snapshot = tuple(history.events)
        for _ in range(100):
            history.record("device=x1 control=browse kind=relative value=-1")
        self.assertEqual(len(history.events), HISTORY_LIMIT)
        self.assertEqual(snapshot[-1].kind, "press")

    def test_old_output_and_invalid_context_do_not_pretend_no_buttons_were_held(self):
        line = "device=x1 control=deck_a_play raw=BTN_0 kind=press value=1 min=0 max=1 source=usb"
        for suffix in ("", " held_before={", " held_before=null", ' held_before=["bad"]'):
            self.assertIsNone(parse_input(line + suffix).held_before)
        self.assertIsNone(parse_input("action=script " + line))
        self.assertIsNone(parse_input(line.replace("value=1", "value=1wrong")))
        self.assertEqual(parse_input(line + " held_before=[]").held_before, ())

    def test_chained_rehearsal_respects_platform_release_rules(self):
        config = {"mappings": [{"device": "x1", "control": "hotcue", "kind": "release",
                                "action": "last", "requires": ["x1.hotcue"]}]}
        held = ""
        for kind in ("press", "press", "relative", "absolute"):
            report = preview_event(config, "x1", "hotcue", kind, held)
            self.assertEqual(report["held_after"], ("x1.hotcue",))
            held = ", ".join(report["held_after"])
        release = preview_event(config, "x1", "hotcue", "release", held)
        self.assertEqual(release["held_after"], ())
        self.assertEqual(release["decisions"][0][2], ["Hold x1.hotcue"])
