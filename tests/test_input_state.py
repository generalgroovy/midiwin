"""Exercise the real readers with finite packets and fake HID/USB transports."""
import io
import json
import sys
import threading
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

from midiwin import hardware
from midiwin.common import ControlEvent
from midiwin.router import EventRouter


def layers(device, control, modifier):
    mapping = {"device": device, "control": control, "kind": "press"}
    return [
        dict(mapping, action="normal", unless=[modifier]),
        dict(mapping, action="layer", requires=[modifier]),
    ]


def fake_reader(*reports):
    device = Mock()
    stop = threading.Event()
    packets = iter(reports)

    def read(*args, **kwargs):
        packet = next(packets)
        if packet is reports[-1]:
            stop.set()
        return packet

    device.read.side_effect = read
    return device, stop


class InputStateTests(unittest.TestCase):
    def setUp(self):
        self.config = {"mappings": layers("f1", "grid_1", "f1.shift") +
                                   layers("x1", "deck_a_play", "x1.hotcue")}
        self.router = EventRouter(self.config, monitor=False)
        self.router.dispatcher = Mock()

    def actions(self):
        return [call.args[0]["action"] for call in self.router.dispatcher.dispatch.call_args_list]

    def test_f1_initial_shift_same_report_chord_and_disconnect(self):
        def report(buttons):
            return b"\x01" + buttons.to_bytes(4, "little") + bytes(17)

        shift, pad = hardware.F1_BUTTON_MASKS["shift"], hardware.F1_BUTTON_MASKS["grid_1"]
        device, stop = fake_reader(report(shift), report(shift | pad), report(0), report(shift | pad))
        hid = Mock()
        hid.enumerate.return_value = [{"path": b"test"}]
        hid.device.return_value = device
        with patch.dict(sys.modules, hid=hid):
            hardware.run_f1(self.router.emit, stop, self.router.sync_buttons)
        device.close.assert_called_once()
        self.router.emit(ControlEvent("f1", "grid_1", "press", 1))
        self.assertEqual(self.actions(), ["layer", "layer", "normal"])

    def test_x1_same_report_hotcue_and_disconnect(self):
        chord = bytearray(24)
        chord[1], chord[5] = 1, 128  # Deck A Play and Hotcue
        device, stop = fake_reader(bytes(24), chord)
        device.iSerialNumber = 0
        usb = SimpleNamespace(util=Mock())
        with patch.dict(sys.modules, {"usb": usb, "usb.util": usb.util}), patch.object(hardware, "_find_x1", return_value=device):
            hardware.run_x1(self.router.emit, stop, self.router.sync_buttons)
        usb.util.dispose_resources.assert_called_once_with(device)
        self.router.emit(ControlEvent("x1", "deck_a_play", "press", 1))
        self.assertEqual(self.actions(), ["layer", "normal"])

    def test_monitor_reports_state_before_each_change_without_dispatching(self):
        router = EventRouter(self.config, monitor=True)
        router.dispatcher = Mock()
        with redirect_stdout(io.StringIO()) as output:
            router.emit(ControlEvent("x1", "hotcue", "press", 1))
            router.emit(ControlEvent("f1", "shift", "press", 1))
            router.emit(ControlEvent("f1", "shift", "release", 0))
            router.emit(ControlEvent("x1", "deck_a_play", "press", 1))
        held = [json.loads(line.split(" held_before=")[1]) for line in output.getvalue().splitlines()]
        self.assertEqual(held, [[], ["x1.hotcue"], ["f1.shift", "x1.hotcue"], ["x1.hotcue"]])
        router.dispatcher.dispatch.assert_not_called()

    def test_all_candidates_share_one_snapshot_even_if_dispatch_changes_the_layer(self):
        self.router.dispatcher.dispatch.side_effect = lambda *_: self.router.emit(
            ControlEvent("f1", "shift", "press", 1)
        )
        self.router.emit(ControlEvent("f1", "grid_1", "press", 1))
        self.assertEqual(self.actions(), ["normal"])
