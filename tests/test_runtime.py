import json
import os
import subprocess
import sys
import uuid
from unittest.mock import Mock, patch

import pytest

from midiwin import cli
from midiwin.runtime import claim_runtime, request_stop, runtime_info, stop_runtime


@pytest.fixture
def marker(tmp_path, monkeypatch):
    path = tmp_path / "runtime.pid"
    monkeypatch.setattr(cli, "PID_FILE", path)
    return path


def invoke(*args):
    with patch.object(sys, "argv", ["midiwin", *args]):
        return cli.main()


def test_stale_pid_never_terminates_an_unrelated_python(marker):
    marker.write_text("112233")
    process = Mock()
    process.cmdline.return_value = ["python.exe", "editor.py"]
    psutil = Mock()
    psutil.Process.return_value = process
    with patch.dict(sys.modules, psutil=psutil):
        assert invoke("--stop-runtime") == 1
        process.cmdline.return_value = ["python.exe", "-m", "midiwin"]
        assert invoke("--stop-runtime") == 2
        with pytest.raises(RuntimeError, match="original installation"):
            with claim_runtime(marker, "monitor", None):
                pytest.fail("claimed a legacy runtime")
    process.terminate.assert_not_called()
    process.kill.assert_not_called()


@pytest.mark.parametrize("mode", ["active", "monitor", "dry-run"])
def test_guarded_status_and_exclusive_claim(marker, capsys, mode):
    config = marker.parent / "custom ü.json"
    with claim_runtime(marker, mode, config) as stop:
        assert invoke("--runtime-status", "--json") == 0
        assert json.loads(capsys.readouterr().out) == {
            "mode": mode, "pid": os.getpid(), "config": str(config.resolve())
        }
        with pytest.raises(RuntimeError, match="already running"):
            with claim_runtime(marker, "active", None):
                pytest.fail("accepted duplicate ownership")
        expected = os.getpid() + int(mode == "active")
        assert invoke("--stop-runtime", "--expected-pid", str(expected)) == 2
        assert not stop()
        request_stop(marker, uuid.uuid4().hex)
        assert not stop()
    assert runtime_info(marker) is None


def test_status_fails_closed_when_metadata_is_incomplete(marker, capsys):
    with claim_runtime(marker, "active", None):
        marker.write_text("{}")
        assert invoke("--runtime-status", "--json") == 2
        assert "error" in json.loads(capsys.readouterr().out)
        assert invoke("--stop-runtime") == 2


@pytest.mark.parametrize("crash", [False, True])
def test_real_process_releases_lock_after_cooperative_stop_or_crash(marker, crash):
    # This child only holds a temporary lock. It never imports hardware or loads a profile.
    code = """
import os, sys, time
from pathlib import Path
from midiwin.runtime import claim_runtime
with claim_runtime(Path(sys.argv[1]), "active", None) as stop:
    if sys.argv[2] == "True":
        os._exit(5)
    print(os.getpid(), flush=True)
    deadline = time.monotonic() + 6
    while not stop():
        if time.monotonic() > deadline:
            sys.exit(6)
        time.sleep(0.02)
"""
    with subprocess.Popen([sys.executable, "-c", code, str(marker), str(crash)],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) as child:
        if not crash:
            # On Windows a venv launcher can proxy another interpreter process.
            pid = int(child.stdout.readline().strip())
            assert runtime_info(marker)["pid"] == pid
            assert runtime_info(marker)["config"] is None
            assert stop_runtime(marker, pid) == pid
        assert child.wait(timeout=8) == (5 if crash else 0)
    assert runtime_info(marker) is None
    with claim_runtime(marker, "active", None) as stop:
        assert not stop()


def test_early_console_stop_skips_readers_and_does_not_affect_another_session(marker, monkeypatch):
    session = uuid.uuid4().hex
    request_stop(marker, session)
    monkeypatch.setenv("MIDIWIN_CONSOLE_SESSION", session)
    with patch.object(cli, "run_runtime") as run:
        assert invoke("--config", "config.default.json", "--monitor") == 0
        run.assert_not_called()
    assert "MIDIWIN_CONSOLE_SESSION" not in os.environ
    with claim_runtime(marker, "monitor", None) as stop:
        assert not stop()
