import queue
import subprocess
import sys
import uuid
from unittest.mock import Mock, patch

import pytest

from midiwin import gui
from midiwin.actions import ActionDispatcher


@pytest.fixture
def view(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "APP_DIR", tmp_path)
    profile = tmp_path / "console profile.json"
    profile.write_text('{"mappings":[]}', encoding="utf-8")
    with patch.object(gui.MidiWinGui, "_build"):
        view = gui.MidiWinGui(Mock(), profile)
    view.status = Mock()
    view.session_status = Mock()
    view._append = Mock()
    view.clear_last_input = Mock()
    view.output_queue = queue.Queue()
    return view


def test_monitor_restores_the_original_profile_and_retains_it_on_failed_restore(view, tmp_path):
    original = tmp_path / "active.json"
    original.write_text('{"mappings":[]}', encoding="utf-8")
    info = {"pid": 42, "config": str(original), "mode": "active"}
    with patch.object(gui, "runtime_info", return_value=info), patch.object(gui, "stop_runtime", return_value=42) as stop:
        view.prepare_process(["--monitor"])
        stop.assert_called_once_with(tmp_path / "runtime.pid", expected_pid=42)
    with patch.object(subprocess, "Popen") as launch, patch("threading.Thread"):
        view._handle_output(view.output_queue.get_nowait())
        launch.return_value.poll.return_value = None
        assert launch.call_args.args[0] == view.python_command() + ["--monitor"]
        session = launch.call_args.kwargs["env"]["MIDIWIN_CONSOLE_SESSION"]
        assert session == view.process_session
        view.clear_last_input.assert_called_once()
        launch.side_effect = OSError("temporarily unavailable")
        with patch.object(gui.messagebox, "askyesno", return_value=False) as choice:
            view.close()
        choice.assert_called_once()
        assert (tmp_path / f"runtime.{session}.stop").is_file()
        launch.return_value.terminate.assert_not_called()
        view.root.destroy.assert_not_called()
        assert view.resume_command == view.controller_command(original)
        launch.side_effect = None
        view.close()
        assert launch.call_args.args[0] == view.controller_command(original)
        view.root.destroy.assert_called_once()
        assert view.resume_command is None


def test_failed_spawn_keeps_history_and_default_runtime_restoration(view):
    old = {"pid": 42, "config": None, "mode": "active"}
    with patch.object(gui, "runtime_info", return_value=old), patch.object(gui, "stop_runtime", return_value=42):
        view.prepare_process(["--dry-run"])
    with patch.object(subprocess, "Popen", side_effect=OSError("bad path")):
        view._handle_output(view.output_queue.get_nowait())
        assert view.resume_command == [sys.executable, "-m", "midiwin"]
        view.clear_last_input.assert_not_called()


def test_slow_background_pause_keeps_recovery_and_never_switches_to_bundled_defaults(view, tmp_path):
    profile = tmp_path / "config.json"
    profile.write_text('{"mappings":[]}', encoding="utf-8")
    current = {"pid": 42, "config": None, "mode": "active"}
    with patch.object(gui, "runtime_info", return_value=current), \
            patch.object(gui, "stop_runtime", side_effect=TimeoutError("timeout")), \
            patch.object(subprocess, "Popen") as launch:
        view.prepare_process(["--monitor"])
        view._handle_output(view.output_queue.get_nowait())
        assert view.resume_command == view.controller_command(profile)
        assert not view.stop_process()
        launch.assert_not_called()
    profile.unlink()
    with patch.object(subprocess, "Popen") as launch:
        assert not view.stop_process()
        launch.assert_not_called()
        profile.write_text('{"mappings":[]}', encoding="utf-8")
        assert view.stop_process()
        assert launch.call_args.args[0] == view.controller_command(profile)


def test_never_take_over_another_console_monitor_or_unverified_runtime(view):
    with patch.object(gui, "runtime_info", side_effect=[{"mode": "monitor"}, RuntimeError("busy")]), \
            patch.object(gui, "stop_runtime") as stop, patch.object(subprocess, "Popen") as launch:
        for _ in range(2):
            view.prepare_process(["--monitor"])
            view._handle_output(view.output_queue.get_nowait())
        stop.assert_not_called()
        launch.assert_not_called()


def test_invalid_profile_is_detected_before_background_pause(view):
    view.requested_config_path.write_text("{", encoding="utf-8")
    with patch.object(gui, "runtime_info") as status, patch.object(subprocess, "Popen") as launch:
        view.prepare_process(["--monitor"])
        view._handle_output(view.output_queue.get_nowait())
        status.assert_not_called()
        launch.assert_not_called()


def test_pending_transition_or_failed_shutdown_does_not_close_or_resume(view):
    view.start_pending = True
    view.close()
    view.start_pending = False
    view.process = Mock()
    view.process_session = uuid.uuid4().hex
    view.process.poll.return_value = None
    view.process.wait.side_effect = subprocess.TimeoutExpired("test", 2)
    view.resume_command = view.controller_command(None)
    with patch.object(subprocess, "Popen") as launch:
        view.close()
        view.root.destroy.assert_not_called()
        launch.assert_not_called()
        assert view.process and view.resume_command


def test_missing_profile_does_not_start_active_defaults(view):
    view.requested_config_path = None
    view.config_path.unlink()
    with patch.object(gui, "runtime_info") as status, patch.object(subprocess, "Popen") as launch:
        view.prepare_process([])
        view._handle_output(view.output_queue.get_nowait())
        status.assert_not_called()
        launch.assert_not_called()


def test_worker_start_failure_leaves_console_usable(view):
    with patch("threading.Thread") as thread, patch.object(subprocess, "Popen") as launch:
        thread.return_value.start.side_effect = RuntimeError("no threads")
        view.start_process(["--monitor"])
        assert not view.start_pending
        launch.assert_not_called()
        view.close()
        view.root.destroy.assert_called_once()


def test_missing_background_profile_can_be_left_stopped_explicitly(view, tmp_path):
    view.resume_command = view.controller_command(tmp_path / "missing.json")
    with patch.object(gui.messagebox, "askyesno", return_value=True), patch.object(subprocess, "Popen") as launch:
        view.close()
        launch.assert_not_called()
        view.root.destroy.assert_called_once()


def test_frozen_child_uses_cli_entry_instead_of_reopening_gui(view, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert view.python_command() == [sys.executable, "--midiwin-cli", "--config", str(view.config_path)]


def test_unavailable_selected_display_does_not_change_the_laptop_screen(monkeypatch):
    brightness = Mock()
    brightness.set_brightness.side_effect = OSError("not connected")
    monkeypatch.setitem(sys.modules, "screen_brightness_control", brightness)
    with patch("subprocess.run") as wmi:
        assert not ActionDispatcher({}).set_brightness_percent(50, {"display": 0})
        wmi.assert_not_called()
        wmi.return_value.returncode = 0
        assert ActionDispatcher({}).set_brightness_percent(50)
        wmi.assert_called_once()
