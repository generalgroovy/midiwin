"""Exercise real widgets. Screen captures are restricted to isolated CI desktops."""
import json
import os
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from midiwin import gui
from midiwin.common import load_config


def run():
    capture_images = os.environ.get("CI") == "true"
    if not capture_images and "--local" not in sys.argv:
        raise SystemExit("Pass --local for a temporary Tk window without screenshots.")
    evidence = Path("artifacts/tk-quality")
    evidence.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder) / "profile.json"
        data = load_config(Path("config.default.json"))
        data.setdefault("custom_preserved", {"label": "音", "value": 17})
        profile.write_text(json.dumps(data), encoding="utf-8")
        root = tk.Tk()
        root.withdraw()
        callback_errors = []
        root.report_callback_exception = lambda *error: callback_errors.append(str(error))
        try:
            with patch("subprocess.Popen", side_effect=AssertionError("UI launched a process")), patch("subprocess.run", side_effect=AssertionError("UI ran a command")):
                view = gui.MidiWinGui(root, profile)
                # Real widgets, synthetic completion messages: no controller/process activity.
                width, height = min(1180, root.winfo_screenwidth() - 48), min(760, root.winfo_screenheight() - 100)
                root.geometry(f"{width}x{height}+10+10")
                root.deiconify()
                root.update()
                assert view.book.select() == str(view.tabs["mappings"])
                assert view.next_button.cget("text") == "Check saved profile"
                assert str(view.inspect_button.cget("state")) == "disabled"
                def capture(name, window=root):
                    root.update()
                    if capture_images:
                        from PIL import ImageGrab
                        x, y = window.winfo_rootx(), window.winfo_rooty()
                        box = (x, y, x + window.winfo_width(), y + window.winfo_height())
                        ImageGrab.grab(bbox=box).save(evidence / name)
                capture("mappings-full.png")
                handle = view._handle_output
                with patch.object(gui.threading, "Thread"):
                    view.next_button.invoke()
                    assert view.book.select() == str(view.tabs["monitor"])
                    assert str(view.next_button.cget("state")) == "disabled"
                    handle(("command", view.validation_serial, ["--validate-config"], 0, "Valid synthetic profile\n"))
                    assert view.next_button.cget("text") == "Detect devices"
                    view.next_button.invoke()
                    token = view.detection_serial
                    handle(("command", token, ["--list-devices"], 0, "No devices found (synthetic)\n"))
                    assert view.detection == "Device check complete"  # exit zero is not a hardware claim
                    assert view.next_button.cget("text") == "Monitor input"
                    assert view.session_status.get().startswith("Console idle")
                root.geometry("860x620+10+10")
                root.update()
                for widget in (view.next_button, view.detect_button, view.monitor_button, view.stop_button, view.log):
                    assert widget.winfo_ismapped()
                    assert widget.winfo_rootx() >= root.winfo_rootx()
                    assert widget.winfo_rootx() + widget.winfo_width() <= root.winfo_rootx() + root.winfo_width()
                    assert widget.winfo_rooty() + widget.winfo_height() <= root.winfo_rooty() + root.winfo_height()
                assert view.log.winfo_height() >= 150
                capture("monitor-narrow.png")
                # Link a real-widget synthetic input to offline routing, without
                # switching tabs or claiming actions actually ran.
                assert str(view.input_inspect_button.cget("state")) == "disabled"
                current_process = object()
                view.process = current_process
                handle(("line", current_process, "device=f1 control=grid_1 kind=press value=127\n"))
                assert view.last_input == ("f1", "grid_1", "press")
                assert "f1.grid_1" in view.last_input_text.get()
                assert view.book.select() == str(view.tabs["monitor"])
                handle(("line", object(), "device=x1 control=play kind=press value=1\n"))
                assert view.last_input == ("f1", "grid_1", "press")
                root.update()
                assert view.input_inspect_button.winfo_ismapped()
                capture("last-input-narrow.png")
                view.input_inspect_button.invoke()
                observed = view.inspector
                root.update()
                assert observed.kind.get() == "press"
                assert "Hold f1.shift" in observed.result.get("1.0", "end")
                assert "unknown" in observed.heading_label.cget("text")
                observed.held.set("f1.shift")
                observed.try_button.invoke()
                assert "Eligible" in observed.result.get("1.0", "end")
                assert "grid_1" in observed.details.get("1.0", "end")
                # A completed chord is still inspectable after both buttons are up.
                for code, kind, before in [
                    ("shift", "press", []), ("grid_1", "press", ["f1.shift"]),
                    ("grid_1", "release", ["f1.shift"]), ("shift", "release", ["f1.shift"]),
                ]:
                    line = f"device=f1 control={code} kind={kind} value={int(kind=='press')}"
                    handle(("line", current_process, line + " held_before=" + json.dumps(before) + "\n"))
                assert len(observed.history) == 1
                view.input_inspect_button.invoke()
                observed = view.inspector
                root.update()
                observed.recent.current(2)
                observed.recent.event_generate("<<ComboboxSelected>>")
                root.update()
                assert observed.held.get() == "f1.shift"
                assert observed.mapping["action"] == "script_slot"
                assert "Eligible" in observed.result.get("1.0", "end")
                observed.geometry("790x640+10+10")
                root.update()
                capture("last-input-inspector.png", observed)
                observed.geometry("580x480+10+10")
                root.update()
                for widget in (observed.heading_label, observed.recent, observed.show_json, observed.details, observed.try_button, observed.advance_button, observed.result):
                    assert widget.winfo_ismapped()
                    assert widget.winfo_rootx() >= observed.winfo_rootx()
                    assert widget.winfo_rootx() + widget.winfo_width() <= observed.winfo_rootx() + observed.winfo_width()
                    assert widget.winfo_rooty() + widget.winfo_height() <= observed.winfo_rooty() + observed.winfo_height()
                assert observed.result.winfo_height() > 40
                observed.show_json.invoke()
                assert '"control": "grid_1"' in observed.details.get("1.0", "end")
                observed.show_json.invoke()
                root.update()
                capture("last-input-inspector-minimum.png", observed)
                observed.clear_held()
                observed.control.set("shift")
                observed.kind.set("press")
                observed.advance_button.invoke()
                assert observed.held.get() == "f1.shift"
                observed.control.set("grid_1")
                observed.try_button.invoke()
                assert "script_slot" in observed.result.get("1.0", "end")
                observed.destroy()
                handle(("line", current_process, "device=f1 control=unmapped_control kind=release value=0\n"))
                view.input_inspect_button.invoke()
                root.update()
                assert "has no mapping" in view.inspector.details.get("1.0", "end")
                assert "No mappings" in view.inspector.result.get("1.0", "end")
                view.inspector.destroy()
                handle(("stopped", current_process, 0))
                assert view.last_input == ("f1", "unmapped_control", "release")
                view.clear_last_input()
                assert str(view.input_inspect_button.cget("state")) == "disabled"
                view.show_tab("mappings")
                view.mapping_query.set("does-not-exist")
                view.mapping_state.set("Disabled")
                root.update()
                assert "No matches" in view.mapping_hint.get()
                capture("empty-search-narrow.png")
                view.clear_search_button.invoke()
                root.update()
                assert view.mapping_query.get() == "" and view.mapping_state.get() == "All"
                assert len(view.tree.get_children()) == len(data["mappings"])
                # Explicit tab navigation restores a useful focus target.
                root.focus_force()
                view.show_tab("mappings")
                root.update()
                assert root.focus_get() == view.mapping_search
                capture("mappings-narrow.png")
                view.show_tab("monitor")
                root.update()
                root.event_generate("<Control-f>")
                root.update()
                assert root.focus_get() == view.mapping_search
                view.mapping_query.set("grid_1")
                view.mapping_search.event_generate("<Return>")
                root.update()
                assert view.inspector.mapping["control"] == "grid_1"
                view.inspector.destroy()
                view.clear_mapping_filters()
                view.book.select(view.tabs["layout"])
                root.update()
                assert view.canvas.xview()[1] < 1 and view.canvas.yview()[1] < 1
                capture("controller-layout.png")
                # Click the centre of a pad, where labels can cover the shape.
                pad = view.canvas.items["f1.grid_1"]
                x1, y1, x2, y2 = view.canvas.coords(pad)
                x = int((x1 + x2) / 2 - view.canvas.canvasx(0))
                y = int((y1 + y2) / 2 - view.canvas.canvasy(0))
                view.canvas.event_generate("<Motion>", x=x, y=y)
                view.canvas.event_generate("<Button-1>", x=x, y=y)
                root.update()
                assert view.inspector.winfo_exists()
                assert view.inspector.mapping["control"] == "grid_1"
                assert "f1.shift" in view.inspector.result.get("1.0", "end")
                view.inspector.destroy()
                view.canvas.xview_moveto(1)
                view.canvas.yview_moveto(1)
                assert view.canvas.xview()[1] == 1 and view.canvas.yview()[1] == 1
                view.show_tab("mappings")
                # Exercise live widget callbacks and the snapshot inspector.
                view.mapping_query.set("grid_1")
                root.update()
                keys = view.tree.get_children()
                assert keys
                layered = next(key for key in keys if view.config["mappings"][int(key)].get("requires"))
                view.tree.selection_set(layered)
                view.inspect_mapping()
                inspector = view.inspector
                root.update()
                assert "Hold f1.shift" in inspector.result.get("1.0", "end")
                inspector.held.set("f1.shift")
                inspector.try_button.invoke()
                assert "Eligible" in inspector.result.get("1.0", "end")
                selected = view.config["mappings"][int(layered)]
                assert str(selected["slot"]) in inspector.details.get("1.0", "end")
                assert "Control: grid_1" in inspector.details.get("1.0", "end")
                inspector.raw.set(True)
                inspector.show_details()
                assert '"control": "grid_1"' in inspector.details.get("1.0", "end")
                inspector.raw.set(False)
                inspector.show_details()
                inspector.kind.set("not-an-event")
                inspector.try_button.invoke()
                assert "Could not preview" in inspector.result.get("1.0", "end")
                inspector.kind.set("press")
                inspector.try_button.invoke()
                inspector.geometry("790x640+10+10")
                inspector.deiconify()
                root.update()
                assert inspector.try_button.winfo_ismapped()
                assert inspector.result.winfo_height() > 60
                for widget in (inspector.details, inspector.try_button, inspector.result):
                    assert widget.winfo_y() + widget.winfo_height() <= inspector.winfo_height()
                capture("mapping-inspector.png", inspector)
                inspector.destroy()
                view.mapping_query.set("does-not-exist")
                assert view.mapping_count.get() == "0 shown"
                view.mapping_query.set("")
                assert len(view.tree.get_children()) == len(data["mappings"])
                # Cancelling reload and close retains the draft and monitor ownership.
                before = profile.read_bytes()
                view.min_brightness.set(13)
                assert view.draft_status.get() == "Unsaved display changes"
                with patch.object(gui.messagebox, "askyesnocancel", return_value=None):
                    assert not view.reload()
                    view.close()
                assert root.winfo_exists() and view.min_brightness.get() == 13
                assert profile.read_bytes() == before
                with patch.object(gui.messagebox, "askyesnocancel", return_value=True):
                    assert view.reload()
                assert load_config(profile)["display_controls"]["brightness"]["minimum_percent"] == 13
                assert load_config(profile)["custom_preserved"] == data["custom_preserved"]
                assert view.draft_status.get() == "No unsaved display changes"
                view.min_brightness.set(19)
                with patch.object(gui.messagebox, "askyesnocancel", return_value=False):
                    assert view.reload()
                assert view.min_brightness.get() == 13
                # Invalid draft Save must not overwrite or close; real Tcl variable validation.
                view.min_brightness.set("invalid")
                with patch.object(gui.messagebox, "showerror") as error, patch.object(gui.messagebox, "askyesnocancel", return_value=True):
                    view.close()
                    error.assert_called_once()
                assert root.winfo_exists()
                assert load_config(profile)["display_controls"]["brightness"]["minimum_percent"] == 13
                assert not callback_errors, callback_errors
                report = {"platform": sys.platform, "full_window": [width, height], "narrow_window": [860, 620], "tk": str(root.tk.call("info", "patchlevel")), "checks": ["clear next readiness action", "diagnostic exit zero does not claim hardware", "inspection and active control separated", "narrow full window visibility", "recover both search filters", "mapping link focus", "scrollable controller diagram", "mapping search and stable indices", "layered preview", "full script details", "invalid event recovery", "visible inspector layout", "empty search recovery", "cancel reload and close", "save and discard reload", "invalid draft preserves profile", "no subprocess operations", "no Tk callback errors"]}
                report["checks"].extend(["diagram to offline inspector", "Ctrl+F and Enter", "capture and inspect completed chord", "chain held state offline", "last-input stale-process guard", "received input to offline inspector", "unmapped input explanation", "580x480 inspector header and controls contained", "Show JSON at minimum inspector size"])
                (evidence / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
                print(json.dumps(report))
        finally:
            root.destroy()


if __name__ == "__main__":
    run()
