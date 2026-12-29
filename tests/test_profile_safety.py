"""Concurrent edits and malformed documents use temporary profiles only."""
import json
from unittest.mock import Mock, patch

import pytest

from midiwin import gui
from midiwin.common import load_config, validate_config
from midiwin.gui_support import save_profile


def write_profile(path, minimum=5, display=None):
    data = {"mappings": [], "other": 4,
            "display_controls": {"brightness": {"minimum_percent": minimum, "display": display}}}
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def view(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "APP_DIR", tmp_path)
    monkeypatch.setattr(gui.messagebox, "showerror", Mock())
    write_profile(tmp_path / "config.json")
    with patch.object(gui.MidiWinGui, "_build"):
        console = gui.MidiWinGui(Mock())
    console.min_brightness = Mock()
    console.min_brightness.get.return_value = 7
    console.brightness_display = Mock()
    console.brightness_display.get.return_value = ""
    console.status, console.canvas, console._fill_mappings = Mock(), Mock(), Mock()
    return console


def test_independent_external_edit_survives_and_refreshes_display_zero(view):
    write_profile(view.config_path, display=0)
    assert view.save_settings()
    data = load_config(view.config_path)
    assert data["other"] == 4
    assert data["display_controls"]["brightness"] == {"minimum_percent": 7, "display": 0}
    view.brightness_display.set.assert_called_with("0")


def test_same_field_conflict_keeps_file_and_draft(view):
    write_profile(view.config_path, minimum=25)
    before = view.config_path.read_bytes()
    assert not view.save_settings()
    assert "minimum_percent" in gui.messagebox.showerror.call_args.args[1]
    assert view.config_path.read_bytes() == before
    view.min_brightness.set.assert_not_called()


def test_deleted_profile_is_not_recreated_from_defaults(view):
    view.config_path.unlink()
    assert not view.save_settings()
    assert not view.reload()
    assert not view.config_path.exists()
    assert view.config["other"] == 4
    view.min_brightness.set.assert_not_called()


def test_another_console_created_first_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "APP_DIR", tmp_path)
    monkeypatch.setattr(gui.messagebox, "showerror", Mock())
    with patch.object(gui.MidiWinGui, "_build"):
        view = gui.MidiWinGui(Mock())
    write_profile(view.config_path, minimum=20)
    before = view.config_path.read_bytes()
    assert not view.save_settings()
    assert "created" in gui.messagebox.showerror.call_args.args[1]
    assert view.config_path.read_bytes() == before


def test_fractional_spinbox_value_is_dirty_and_never_rounded_down(view):
    view.min_brightness = gui.WholeNumberVar(gui.tk.Tcl(), value=5)
    original = view.config_path.read_bytes()
    before = view.settings_snapshot()
    view.min_brightness.set("5.9")
    assert before != view.settings_snapshot()
    assert not view.save_settings()
    assert view.config_path.read_bytes() == original
    assert "whole number" in gui.messagebox.showerror.call_args.args[1]


def test_noop_preserves_null_display_and_file_bytes(view):
    view.min_brightness.get.return_value = 5
    before = view.config_path.read_bytes()
    assert view.save_settings()
    assert view.config_path.read_bytes() == before
    view.brightness_display.set.assert_called_with("")


@pytest.mark.parametrize("create", [False, True])
def test_staged_save_never_overwrites_a_detected_change(tmp_path, create):
    path = tmp_path / "profile.json"
    if not create:
        write_profile(path)
    original = None if create else path.read_bytes()
    with patch("os.fsync", side_effect=lambda _: write_profile(path, minimum=20)):
        with pytest.raises((ValueError, FileExistsError)):
            save_profile(path, {"mappings": []}, original=original, create=create)
    assert load_config(path)["display_controls"]["brightness"]["minimum_percent"] == 20
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("text", [
    '{"mappings": [], "mappings": []}', '{"nested":{"same":1,"same":2}}',
    '{"value":NaN}', '{"value":1e9999}', '{"value":-Infinity}',
])
def test_ambiguous_documents_are_rejected_before_save(view, text):
    view.config_path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(view.config_path)
    assert not view.save_settings()
    assert view.config_path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("partial", [
    {"display_controls": None}, {"display_controls": {"brightness": []}},
    {"display_controls": {"brightness": {"minimum_percent": 101}}},
    {"display_controls": {"brightness": {"minimum_percent": 2.5}}},
    {"display_controls": {"brightness": {"display": False}}},
    {"script_slots": {"launch": {"enabled": "false"}}},
    {"mappings": [{"device": "x1", "control": "shift", "kind": "press",
                   "action": "open_browser", "enabled": "false"}]},
    {"mappings": [{"device": "x1", "control": "shift", "kind": "push",
                   "action": "open_browser"}]},
])
def test_invalid_values_rejected_before_opening_tk(view, partial):
    data = {"mappings": [], **partial}
    assert validate_config(data)
    view.config_path.write_text(json.dumps(data), encoding="utf-8")
    with patch.object(gui.tk, "Tk") as window:
        assert gui.main(view.config_path) == 1
        window.assert_not_called()
