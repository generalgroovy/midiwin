from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import font, messagebox, ttk
from typing import Any

from .common import APP_DIR, DEFAULT_CONFIG, display_values, load_config, parse_profile, validate_config
from .gui_support import execute_command, mapping_rows, save_profile
from .input_history import InputHistory
from .mapping_inspector import MappingInspector
from .runtime import request_stop, runtime_info, stop_runtime



class WholeNumberVar(tk.IntVar):
    """Tk's IntVar silently truncates fractional input in editable spinboxes."""

    def get(self) -> int:
        try:
            return int(str(tk.Variable.get(self)))
        except ValueError as error:
            raise ValueError("Enter a whole number for each numeric display setting.") from error


def checked_profile(path: Path | None) -> tuple[dict[str, Any], bool]:
    """Only a first launch without an explicit profile can use the template."""
    try:
        config = load_config(path or APP_DIR / "config.json")
        using_defaults = False
    except FileNotFoundError:
        if path is not None:
            raise
        config = load_config(DEFAULT_CONFIG)
        using_defaults = True
    errors = validate_config(config)
    if errors:
        raise ValueError("\n".join(errors))
    return config, using_defaults


def _mapping_index(config: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for mapping in config.get("mappings", []):
        if isinstance(mapping, dict) and mapping.get("enabled", True):
            result.setdefault((str(mapping.get("device")), str(mapping.get("control"))), mapping)
    return result


class ControllerCanvas(tk.Canvas):
    def __init__(self, master: tk.Misc, config: dict[str, Any], **kwargs: Any):
        super().__init__(master, background="#15171a", highlightthickness=0, **kwargs)
        self.config_data = config
        self.items: dict[str, int] = {}
        self.normal_fill: dict[int, str] = {}
        self.bind("<Configure>", lambda _event: self.redraw())
        self.caption_font = font.nametofont("TkSmallCaptionFont").copy()
        self.caption_font.configure(size=8, weight="normal")
        self.bind("<Motion>", self.hover)
        self.bind("<Leave>", lambda _event: self.show_hint(None))
        self.hint = tk.StringVar()
        self.show_hint(None)

    def pointed_control(self) -> tuple[str, str] | None:
        for tag in self.gettags("current"):
            if tag in self.items:
                device, control = tag.split(".", 1)
                return device, control
        return None

    def hover(self, _event: tk.Event) -> None:
        self.show_hint(self.pointed_control())

    def show_hint(self, key: tuple[str, str] | None) -> None:
        self.configure(cursor="hand2" if key else "")
        if key is None:
            self.hint.set("Click a control to inspect it offline. Use Ctrl+F to find a mapping by keyboard.")
            return
        mapping = self.mapping_lookup.get(key, {})
        detail = str(mapping.get("action", "No enabled mapping"))
        self.hint.set(f"{key[0]}.{key[1]}  ·  {detail}  ·  Click to inspect all layers")

    def draw_labels(self, item: int, key: str, label: str, action: str) -> None:
        # Keep captions within their column. Pad labels sit inside the pad because
        # the narrow gap between rows cannot accommodate a full line of text.
        x1, y1, x2, y2 = self.coords(item)
        is_pad = ".grid_" in key
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        width = x2 - x1 - 4 if is_pad or key.startswith(("f1.play", "f1.reverse", "f1.shift")) else 84
        text = action.replace("_", " ")
        if self.caption_font.measure(text) > width:
            text = text[:20]
            while text and self.caption_font.measure(text + "…") > width:
                text = text[:-1]
            text += "…"
        self.addtag_withtag(key, item)
        self.create_text(x, y - 7 if is_pad else y, text=label, tags=(key,),
                         fill="#f2f4f8", font="TkSmallCaptionFont")
        self.create_text(x, y + 7 if is_pad else y2 + 9, text=text, tags=(key,),
                         fill="#c5d0dc", font=self.caption_font)
        self.items[key] = item

    def _add_control(self, device: str, control: str, x1: float, y1: float,
                     x2: float, y2: float, label: str, oval: bool = False) -> None:
        mapping = self.mapping_lookup.get((device, control), {})
        action = str(mapping.get("action", "unmapped"))
        fill = "#292d33" if action != "unmapped" else "#202327"
        maker = self.create_oval if oval else self.create_rectangle
        item = maker(x1, y1, x2, y2, fill=fill, outline="#7b8794", width=1)
        self.draw_labels(item, f"{device}.{control}", label, action)
        self.normal_fill[item] = fill

    def redraw(self) -> None:
        self.mapping_lookup = _mapping_index(self.config_data)
        self.delete("all")
        self.items.clear()
        self.normal_fill.clear()
        w = max(self.winfo_width(), 900)
        h = max(self.winfo_height(), 560)
        self.configure(scrollregion=(0, 0, w, h))
        margin = 24
        gap = 28
        left_w = (w - margin * 2 - gap) * 0.55
        right_w = w - margin * 2 - gap - left_w
        self._draw_f1(margin, 18, left_w, h - 36)
        self._draw_x1(margin + left_w + gap, 18, right_w, h - 36)

    def _draw_f1(self, x: float, y: float, w: float, h: float) -> None:
        self.create_rectangle(x, y, x + w, y + h, fill="#0c0d0f",
                              outline="#8e99a5", width=2)
        self.create_text(x + w / 2, y + 18, text="TRAKTOR F1 — WINDOWS",
                         fill="#ffffff", font=("Segoe UI", 11, "bold"))
        knob_y = y + 58
        for i in range(4):
            cx = x + (i + 0.5) * w / 4
            self._add_control("f1", f"knob_{i+1}", cx - 18, knob_y - 18,
                              cx + 18, knob_y + 18, f"K{i+1}", oval=True)
        fader_top, fader_bottom = y + 115, y + 245
        for i in range(4):
            cx = x + (i + 0.5) * w / 4
            self._add_control("f1", f"fader_{i+1}", cx - 11, fader_top,
                              cx + 11, fader_bottom, f"F{i+1}")
        pad_top = y + 285
        pad_h = min(48, (h - 390) / 4)
        pad_w = (w - 50) / 4
        for row in range(4):
            for col in range(4):
                number = row * 4 + col + 1
                px = x + 16 + col * (pad_w + 6)
                py = pad_top + row * (pad_h + 8)
                self._add_control("f1", f"grid_{number}", px, py,
                                  px + pad_w, py + pad_h, str(number))
        transport_y = y + h - 64
        controls = ["play_1", "play_2", "play_3", "play_4", "reverse", "shift"]
        labels = ["PLAY", "PREV", "NEXT", "MUTE", "CLOSE", "SHIFT"]
        bw = (w - 28) / len(controls)
        for i, (control, label) in enumerate(zip(controls, labels)):
            bx = x + 8 + i * bw
            self._add_control("f1", control, bx, transport_y, bx + bw - 5,
                              transport_y + 34, label)

    def _draw_x1(self, x: float, y: float, w: float, h: float) -> None:
        self.create_rectangle(x, y, x + w, y + h, fill="#0c0d0f",
                              outline="#8e99a5", width=2)
        self.create_text(x + w / 2, y + 18, text="TRAKTOR X1 — WINDOWS",
                         fill="#ffffff", font=("Segoe UI", 11, "bold"))
        knob_controls = ["fx1_dry_wet", "fx1_knob_1", "fx1_knob_2", "fx1_knob_3",
                         "fx2_dry_wet", "fx2_knob_1", "fx2_knob_2", "fx2_knob_3"]
        for row in range(2):
            for col in range(4):
                i = row * 4 + col
                cx = x + (col + 0.5) * w / 4
                cy = y + 66 + row * 84
                self._add_control("x1", knob_controls[i], cx - 17, cy - 17,
                                  cx + 17, cy + 17, f"FX{i+1}", oval=True)
        button_controls = ["fx1_on", "fx1_button_1", "fx1_button_2", "fx1_button_3",
                           "fx2_on", "fx2_button_1", "fx2_button_2", "fx2_button_3"]
        for row in range(2):
            for col in range(4):
                i = row * 4 + col
                bx = x + 8 + col * (w - 16) / 4
                by = y + 190 + row * 48
                self._add_control("x1", button_controls[i], bx, by,
                                  bx + (w - 16) / 4 - 5, by + 28, f"B{i+1}")
        encoders = ["deck_a_browse_encoder", "deck_b_browse_encoder",
                    "deck_a_loop_encoder", "deck_b_loop_encoder"]
        for i, control in enumerate(encoders):
            cx = x + (i + 0.5) * w / 4
            cy = y + 320
            self._add_control("x1", control, cx - 20, cy - 20,
                              cx + 20, cy + 20, f"E{i+1}", oval=True)
        deck_controls = ["deck_a_play", "deck_a_cue", "deck_a_in", "deck_a_out",
                         "deck_b_play", "deck_b_cue", "deck_b_in", "deck_b_out"]
        for row in range(2):
            for col in range(4):
                i = row * 4 + col
                bx = x + 8 + col * (w - 16) / 4
                by = y + 380 + row * 58
                self._add_control("x1", deck_controls[i], bx, by,
                                  bx + (w - 16) / 4 - 5, by + 34,
                                  deck_controls[i].replace("deck_", "").upper())

    def flash(self, device: str, control: str) -> None:
        item = self.items.get(f"{device}.{control}")
        if not item:
            return
        self.itemconfigure(item, fill="#00a6ff", outline="#ffffff", width=2)
        self.after(300, lambda: self._restore(item))

    def _restore(self, item: int) -> None:
        if item in self.normal_fill:
            self.itemconfigure(item, fill=self.normal_fill[item],
                               outline="#7b8794", width=1)


class MidiWinGui:
    def __init__(self, root: tk.Tk, config_path: Path | None = None, *,
                 profile: tuple[dict[str, Any], bool] | None = None):
        self.root = root
        self.root.title("MIDIWIN Controller Console")
        self.requested_config_path = config_path.resolve() if config_path is not None else None
        self.config_path = self.requested_config_path or APP_DIR / "config.json"
        self.config, self.using_defaults = profile or checked_profile(self.requested_config_path)
        self.process: subprocess.Popen[str] | None = None
        self.resume_command: list[str] | None = None
        self.start_pending = False
        self.process_session: str | None = None
        self.output_queue: queue.Queue = queue.Queue()
        self.detection = "Devices not checked"
        self.command_serial = 0
        self.detection_serial = 0
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(80, self._drain_output)

    def _build(self) -> None:
        toolbar = ttk.Frame(self.root, padding=8)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="MIDIWIN", font=("Segoe UI", 16, "bold")).pack(side="left")
        self.status = tk.StringVar(value="Ready")
        ttk.Label(toolbar, textvariable=self.status).pack(side="right")
        self.root.minsize(860, 620)
        self.root.geometry(f"{min(1180, self.root.winfo_screenwidth() - 48)}x{min(760, self.root.winfo_screenheight() - 100)}")
        self.profile_check = "unchecked"
        self.validation_serial = 0
        setup = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        setup.pack(fill="x")
        self.readiness = tk.StringVar()
        self.readiness_label = ttk.Label(setup, textvariable=self.readiness, wraplength=820)
        self.readiness_label.pack(anchor="w")
        self.next_hint = tk.StringVar()
        ttk.Label(setup, textvariable=self.next_hint, wraplength=820).pack(anchor="w", pady=(4, 0))
        steps = ttk.Frame(setup)
        steps.pack(anchor="w", pady=(5, 0))
        self.next_button = ttk.Button(steps, command=self.take_next_step)
        self.next_button.pack(side="left", padx=(0, 6))
        self.book = ttk.Notebook(self.root)
        self.book.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tabs = {name: ttk.Frame(self.book, padding=8) for name in ("mappings", "layout", "settings", "monitor")}
        for name, label in (("mappings", "Mappings"), ("layout", "Controller layout"), ("settings", "Display settings"), ("monitor", "Monitor & runtime")):
            self.book.add(self.tabs[name], text=label)
        self.canvas = ControllerCanvas(self.tabs["layout"], self.config)
        self.build_layout(self.tabs["layout"])
        self._build_settings(self.tabs["settings"])
        self._build_mappings(self.tabs["mappings"])
        self._build_monitor(self.tabs["monitor"])
        self.track_settings()
        self._refresh_readiness()


    def build_layout(self, parent: ttk.Frame) -> None:
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        horizontal = ttk.Scrollbar(parent, orient="horizontal", command=self.canvas.xview)
        vertical = ttk.Scrollbar(parent, command=self.canvas.yview)
        horizontal.grid(row=1, column=0, sticky="ew")
        vertical.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.canvas.bind("<Button-1>", self.inspect_control)
        ttk.Label(parent, textvariable=self.canvas.hint, anchor="w").grid(
            row=2, column=0, sticky="ew", pady=(5, 0)
        )

    def inspect_control(self, _event: tk.Event) -> None:
        key = self.canvas.pointed_control()
        if key is None:
            return
        device, control = key
        mapping = self.canvas.mapping_lookup.get(key, {})
        kind = "absolute" if "knob" in control or "fader" in control or "dry_wet" in control else "press"
        if control.endswith("_encoder"):
            kind = "relative"
        self.open_inspector(target=(device, control, mapping.get("kind", kind)))

    def show_tab(self, name: str) -> None:
        if not hasattr(self, "book"):
            return
        self.book.select(self.tabs[name])
        (self.mapping_search if name == "mappings" else self.detect_button).focus_set()

    def clear_mapping_filters(self) -> None:
        self.mapping_query.set("")
        self.mapping_state.set("All")
        self.mapping_search.focus_set()

    def find_mapping(self, _event: tk.Event) -> str:
        self.show_tab("mappings")
        self.mapping_search.selection_range(0, "end")
        self.mapping_search.icursor("end")
        return "break"

    def focus_mapping_result(self, *, inspect: bool = False) -> str:
        # A filtered row keeps its original profile ID, even when it is first.
        candidates = self.tree.selection() or self.tree.get_children()
        if candidates:
            key = candidates[0]
            self.tree.selection_set(key)
            self.tree.focus(key)
            self.tree.see(key)
            self.tree.focus_set()
            if inspect:
                self.inspect_mapping()
        return "break"

    def update_mapping_action(self) -> None:
        if hasattr(self, "inspect_button"):
            self.inspect_button.configure(state="normal" if self.tree.selection() else "disabled")

    def refresh_next_action(self) -> None:
        if not hasattr(self, "next_button"):
            return
        check = getattr(self, "profile_check", "unchecked")
        if check == "checking":
            label, hint, state = "Checking profile…", "Unsaved display settings are not checked or changed.", "disabled"
        elif check != "valid":
            label, hint, state = "Check saved profile", "Mappings can be inspected without a controller.", "normal"
            if check == "failed":
                hint = "See Monitor & runtime for errors; fix the file, then check again."
        elif self.detection == "Checking devices…":
            label, hint, state = "Detecting devices…", "Results appear in Monitor & runtime.", "disabled"
        elif self.detection != "Device check complete":
            label, hint, state = "Detect devices", "Connect a controller before detecting devices.", "normal"
        else:
            label, hint, state = "Monitor input", "Review the detected devices, then monitor incoming controls.", "normal"
        self.next_button.configure(text=label, state=state)
        self.next_hint.set(hint)

    def take_next_step(self) -> None:
        if self.profile_check != "valid":
            self.run_once(["--validate-config"])
        elif self.detection != "Device check complete":
            self.run_once(["--list-devices"])
        else:
            self.start_process(["--monitor"])

    def build_input_link(self, parent: ttk.Frame) -> None:
        self.history = InputHistory()
        self.input_config = self.config
        self.last_input_text = tk.StringVar(value="No input received in this console session.")
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(0, 8))
        self.input_inspect_button = ttk.Button(
            row, text="Inspect recent inputs", state="disabled", command=self.inspect_last_input
        )
        self.input_inspect_button.pack(side="right", padx=(8, 0))
        ttk.Label(row, textvariable=self.last_input_text, wraplength=580).pack(side="left", fill="x", expand=True)

    @property
    def last_input(self) -> tuple[str, str, str] | None:
        if not self.history.events:
            return None
        latest = self.history.events[0]
        return latest.device, latest.control, latest.kind

    def clear_last_input(self) -> None:
        # Reload replaces self.config. Keep the console's original view for this session.
        self.input_config = self.config
        self.history.events.clear()
        self.last_input_text.set("Waiting for input from this console process.")
        self.input_inspect_button.configure(state="disabled")

    def receive_input(self, line: str) -> None:
        event = self.history.record(line)
        if event is None:
            return
        self.last_input_text.set("Last received: " + event.summary)
        self.input_inspect_button.configure(state="normal")
        self.canvas.flash(event.device, event.control)

    def inspect_last_input(self) -> None:
        if not self.history.events:
            return
        self.open_inspector(history=tuple(self.history.events))

    def set_session_status(self, text: str) -> None:
        if hasattr(self, "session_status"):
            self.session_status.set(text)

    def _build_settings(self, parent: ttk.Frame) -> None:
        ttk.Label(parent, text=f"Profile: {self.config_path}", wraplength=780).grid(row=9, column=0, columnspan=3, sticky="w", pady=8)
        display = display_values(self.config)
        self.brightness_display = tk.StringVar(value=display["display"])
        self.min_brightness = WholeNumberVar(value=display["minimum_percent"])
        ttk.Label(parent, text="Screen brightness", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(parent, text="Display index/name (blank = all)").grid(row=1, column=0, sticky="w")
        ttk.Entry(parent, textvariable=self.brightness_display, width=28).grid(row=1, column=1, sticky="w")
        ttk.Label(parent, text="Minimum %").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(parent, from_=0, to=100, textvariable=self.min_brightness,
                    width=8).grid(row=2, column=1, sticky="w")
        ttk.Button(parent, text="Save configuration", command=self.save_settings).grid(
            row=3, column=0, pady=14, sticky="w")
        ttk.Button(parent, text="Open config", command=self.open_config).grid(
            row=3, column=1, pady=14, sticky="w")
        ttk.Separator(parent, orient="horizontal").grid(row=4, column=0, columnspan=3,
                                                         sticky="ew", pady=12)
        ttk.Label(parent, text="Live display test", font=("Segoe UI", 12, "bold")).grid(
            row=5, column=0, columnspan=3, sticky="w")
        self.brightness_test = tk.IntVar(value=50)
        scale = ttk.Scale(parent, from_=1, to=100, variable=self.brightness_test,
                          command=lambda _v: self._schedule_brightness())
        scale.grid(row=6, column=0, columnspan=2, sticky="ew", pady=8)
        self.brightness_label = ttk.Label(parent, text="50%")
        self.brightness_label.grid(row=6, column=2, padx=8)
        ttk.Button(parent, text="Diagnose displays", command=self.diagnose_displays).grid(
            row=7, column=0, sticky="w")
        self.draft_status = tk.StringVar(value="No unsaved display changes")
        ttk.Label(parent, textvariable=self.draft_status).grid(row=8, column=0, columnspan=3, sticky="w", pady=8)
        parent.columnconfigure(1, weight=1)
        self._brightness_job: str | None = None

    def _schedule_brightness(self) -> None:
        value = int(float(self.brightness_test.get()))
        self.brightness_label.configure(text=f"{value}%")
        if self._brightness_job:
            self.root.after_cancel(self._brightness_job)
        self._brightness_job = self.root.after(180, lambda: self.run_once(["--set-brightness", str(value)]))

    def _build_mappings(self, parent: ttk.Frame) -> None:
        search = ttk.Frame(parent)
        search.pack(fill="x", pady=(0, 6))
        self.mapping_query = tk.StringVar()
        self.mapping_state = tk.StringVar(value="All")
        self.mapping_count = tk.StringVar()
        ttk.Label(search, text="Find mapping (Ctrl+F)").pack(side="left")
        self.mapping_search = ttk.Entry(search, textvariable=self.mapping_query)
        self.mapping_search.pack(side="left", fill="x", expand=True, padx=6)
        self.root.bind("<Control-f>", self.find_mapping, add="+")
        self.mapping_search.bind("<Down>", lambda _event: self.focus_mapping_result())
        self.mapping_search.bind("<Return>", lambda _event: self.focus_mapping_result(inspect=True))
        self.mapping_search.bind("<Escape>", lambda _event: self.clear_mapping_filters())
        self.clear_search_button = ttk.Button(search, text="Clear filters", command=self.clear_mapping_filters)
        self.clear_search_button.pack(side="left", padx=(0, 6))
        ttk.Combobox(search, textvariable=self.mapping_state, values=("All", "Enabled", "Disabled"), state="readonly", width=10).pack(side="left")
        ttk.Label(search, textvariable=self.mapping_count).pack(side="left", padx=6)
        self.mapping_hint = tk.StringVar()
        ttk.Label(parent, textvariable=self.mapping_hint, wraplength=800).pack(anchor="w", pady=(0, 6))
        columns = ("device", "control", "kind", "action", "layer", "state")
        table = ttk.Frame(parent)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=columns, show="headings", selectmode="browse")
        widths = (70, 200, 80, 240, 180, 80)
        for name, width in zip(columns, widths):
            self.tree.heading(name, text=name.title())
            self.tree.column(name, width=width, anchor="w")
        self.mapping_scrollbars(table)
        self.tree.bind("<Double-1>", lambda _event: self.inspect_mapping())
        self.tree.bind("<Return>", lambda _event: self.inspect_mapping())
        self._fill_mappings()
        self.mapping_query.trace_add("write", lambda *_: self._fill_mappings())
        self.mapping_state.trace_add("write", lambda *_: self._fill_mappings())
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=6)
        self.inspect_button = ttk.Button(row, text="Inspect / try event", command=self.inspect_mapping)
        self.inspect_button.pack(side="left", padx=(0, 6))
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.update_mapping_action())
        self.update_mapping_action()
        ttk.Button(row, text="Reload", command=self.reload).pack(side="left")
        ttk.Button(row, text="Show layout in console", command=lambda: self.run_once(["--show-layout"])).pack(side="left", padx=6)

    def _fill_mappings(self) -> None:
        selected = self.tree.selection()
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = mapping_rows(self.config, self.mapping_query.get(), self.mapping_state.get())
        for key, values in rows:
            self.tree.insert("", "end", iid=key, values=values)
        self.mapping_count.set(f"{len(rows)} shown")
        for key in selected:
            if self.tree.exists(key):
                self.tree.selection_add(key)
        if hasattr(self, "mapping_hint"):
            filtered = bool(self.mapping_query.get().strip()) or self.mapping_state.get() != "All"
            self.mapping_hint.set("No matches. Use Clear filters or press Esc in search to see all mappings." if not rows and filtered else
                                  "This profile has no mappings. Open the configuration to add controls." if not rows else
                                  "Search by control or action. Press Down to browse results or Enter to inspect offline.")
        self.update_mapping_action()

    def _refresh_readiness(self) -> None:
        if not hasattr(self, "readiness"):
            return
        enabled = sum(bool(m.get("enabled", True)) for m in self.config.get("mappings", []) if isinstance(m, dict))
        self.readiness.set(f"{self.config_path.name} · {enabled} enabled mappings · {self.detection}")
        self.refresh_next_action()

    def _build_monitor(self, parent: ttk.Frame) -> None:
        self.session_status = tk.StringVar(value="Console idle · background runtime not checked")
        ttk.Label(parent, textvariable=self.session_status, wraplength=800, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        inspect = ttk.LabelFrame(parent, text="Input inspection · actions off", padding=8)
        inspect.pack(fill="x", pady=(0, 8))
        ttk.Button(inspect, text="Check profile", command=lambda: self.run_once(["--validate-config"])).pack(side="left", padx=(0, 6))
        self.detect_button = ttk.Button(inspect, text="Detect devices", command=lambda: self.run_once(["--list-devices"]))
        self.detect_button.pack(side="left", padx=(0, 6))
        self.monitor_button = ttk.Button(inspect, text="Read-only monitor", command=lambda: self.start_process(["--monitor"]))
        self.monitor_button.pack(side="left", padx=(0, 6))
        ttk.Button(inspect, text="Dry-run mappings", command=lambda: self.start_process(["--dry-run"])).pack(side="left")
        active = ttk.LabelFrame(parent, text="Active control · applies desktop actions", padding=8)
        active.pack(fill="x", pady=(0, 8))
        ttk.Button(active, text="Start active runtime", command=lambda: self.start_process([])).pack(side="left", padx=(0, 6))
        self.stop_button = ttk.Button(active, text="Stop console process", command=self.stop_process)
        self.stop_button.pack(side="left")
        ttk.Label(parent, text="Monitor and dry-run pause an existing background runtime. Stop or close restores it.", wraplength=800).pack(anchor="w", pady=(0, 8))
        self.build_input_link(parent)
        log_frame = ttk.Frame(parent)
        log_frame.pack(fill="both", expand=True)
        self.log = tk.Text(log_frame, wrap="word", font=("Consolas", 9), state="disabled", height=8)
        self.log.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        scroll.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=scroll.set)

    @staticmethod
    def controller_command(profile: Path | None) -> list[str]:
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--midiwin-cli"]
        else:
            command = [sys.executable, "-m", "midiwin"]
        if profile is not None:
            command += ["--config", str(profile)]
        return command

    def python_command(self) -> list[str]:
        return self.controller_command(self.requested_config_path)

    def start_process(self, arguments: list[str]) -> None:
        self.show_tab("monitor")
        if self.start_pending or not self.stop_process(resume=False):
            return
        self.start_pending = True
        self.set_session_status("Checking the saved profile and background runtime…")
        try:
            threading.Thread(target=self.prepare_process, args=(arguments,), daemon=True).start()
        except RuntimeError as error:
            self.launch_process(arguments, self.resume_command, None, str(error))

    def prepare_process(self, arguments: list[str]) -> None:
        """Check the profile before asking the previous active session to stop."""
        resume = self.resume_command
        try:
            config, _ = checked_profile(self.requested_config_path if self.using_defaults else self.config_path)
            marker = APP_DIR / "runtime.pid"
            previous = runtime_info(marker)
            if previous:
                if previous["mode"] != "active":
                    raise RuntimeError("Another monitor or dry run is open. Stop it in its own console.")
                profile = Path(previous["config"]) if previous["config"] else None
                if profile is None and (APP_DIR / "config.json").is_file():
                    # Pin a real default file so its deletion cannot activate bundled mappings.
                    profile = APP_DIR / "config.json"
                try:
                    stopped = stop_runtime(marker, expected_pid=previous["pid"])
                except TimeoutError:
                    # The stop marker is live and a slow worker may still honor it.
                    resume = self.controller_command(profile)
                    raise
                if not stopped:
                    raise RuntimeError("The previous runtime changed. Please retry.")
                # The paused runtime may use a different profile from this console.
                resume = self.controller_command(profile)
        except (OSError, RuntimeError, ValueError) as error:
            self.output_queue.put(("prepared", arguments, resume, None, str(error)))
            return
        self.output_queue.put(("prepared", arguments, resume, config, None))

    def launch_process(self, arguments: list[str], resume: list[str] | None,
                       config: dict[str, Any] | None, error: str | None) -> None:
        self.start_pending = False
        self.resume_command = resume
        command = self.python_command() + arguments
        try:
            if error is not None or config is None:
                raise RuntimeError(error or "Could not read the profile")
            self._append("$ " + subprocess.list2cmdline(command) + "\n")
            session = uuid.uuid4().hex
            process = subprocess.Popen(command, cwd=Path(__file__).resolve().parents[1],
                                       env={**os.environ, "MIDIWIN_CONSOLE_SESSION": session},
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, errors="replace", bufsize=1,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            self.status.set("Could not start; see Monitor & runtime")
            self._append(f"Could not start: {exc}\n")
            self.set_session_status("Console process could not start" + (" · Stop restores background runtime" if resume else " · see log"))
            return
        self.process = process
        self.process_session = session
        self.clear_last_input()
        self.input_config = config
        if not arguments:
            self.resume_command = None
        mode = "Read-only input" if "--monitor" in arguments else "Dry-run mappings" if "--dry-run" in arguments else "Active mappings"
        self.set_session_status(mode + " running · " + ("mapped actions off" if arguments else "controls your desktop") + (" · background resumes on Stop" if self.resume_command else ""))
        try:
            threading.Thread(target=self._read_process, args=(process,), daemon=True).start()
        except RuntimeError as exc:
            self._append(f"Could not start log reader: {exc}\n")
            self.stop_process()
            return
        self.status.set("Running " + (" ".join(arguments) or "active runtime"))

    def run_once(self, arguments: list[str]) -> None:
        if "--set-brightness" not in arguments:
            self.show_tab("monitor")
        command = self.python_command() + arguments
        self.command_serial += 1
        token = self.command_serial
        if "--list-devices" in arguments:
            self.detection_serial = token
            self.detection = "Checking devices…"
        if "--validate-config" in arguments:
            self.validation_serial = token
            self.profile_check = "checking"
        self._refresh_readiness()
        self.status.set("Checking…")
        def worker() -> None:
            code, output = execute_command(command)
            self.output_queue.put(("command", token, arguments, code, "$ " + subprocess.list2cmdline(command) + "\n" + output))
        try:
            threading.Thread(target=worker, daemon=True).start()
        except RuntimeError as error:
            self._handle_output(("command", token, arguments, None, f"Could not start check: {error}\n"))

    def _read_process(self, process: subprocess.Popen[str]) -> None:
        try:
            if process.stdout:
                for line in process.stdout:
                    self.output_queue.put(("line", process, line))
            code = process.wait()
        except (OSError, ValueError) as error:
            self.output_queue.put(("line", process, f"Read error: {error}\n"))
            code = process.wait()  # A broken log pipe does not establish process exit.
        self.output_queue.put(("stopped", process, code))

    def _handle_output(self, item: tuple) -> None:
        if item[0] == "prepared":
            self.launch_process(*item[1:])
            return
        if item[0] == "command":
            _, token, arguments, code, text = item
            self._append(text)
            self._append(f"[exit {code if code is not None else 'unavailable'}]\n")
            if "--list-devices" in arguments and token == self.detection_serial:
                self.detection = "Device check complete" if code == 0 else "Device check failed; see Monitor & runtime"
                self._refresh_readiness()
            if "--validate-config" in arguments and token == getattr(self, "validation_serial", 0):
                self.profile_check = "valid" if code == 0 else "failed"
                self.refresh_next_action()
            if token == self.command_serial:
                self.status.set("Check completed" if code == 0 else "Check failed; see Monitor & runtime")
            return
        _, process, value = item
        if process is not self.process:
            return
        if item[0] == "stopped":
            self.process = None
            self.process_session = None
            self.set_session_status(f"Console process ended (exit {value})" + (" · Stop restores background runtime" if getattr(self, "resume_command", None) else " · see log"))
            self.status.set(f"Process stopped (exit {value})")
            self._append(f"[process stopped: exit {value}]\n")
            return
        self._append(value)
        self.receive_input(value)

    def _drain_output(self) -> None:
        try:
            for _ in range(200):
                self._handle_output(self.output_queue.get_nowait())
        except queue.Empty:
            pass
        self.root.after(80, self._drain_output)

    def _append(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text)
        if int(self.log.index("end-1c").split(".")[0]) > 2000:
            self.log.delete("1.0", "end-2000l")
        self.log.see("end")
        self.log.configure(state="disabled")

    def stop_process(self, resume: bool = True) -> bool:
        if self.start_pending:
            self.status.set("Runtime check in progress · retry shortly")
            return False
        try:
            if self.process and self.process.poll() is None:
                # The Windows venv launcher can have a different PID from its worker.
                # Ask that exact session to stop and wait for the launcher to exit.
                if self.process_session is None:
                    raise OSError("The controller session is unknown.")
                request_stop(APP_DIR / "runtime.pid", self.process_session)
                self.process.wait(timeout=4)
        except (OSError, subprocess.SubprocessError) as error:
            self._append(f"Could not stop console process: {error}\n")
            self.set_session_status("Stop failed · retry Stop before closing")
            return False
        self.process = None
        self.process_session = None
        if not resume:
            return True
        if self.resume_command:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                if runtime_info(APP_DIR / "runtime.pid") is not None:
                    raise OSError("A controller is still running. Check its status and retry.")
                if "--config" in self.resume_command:
                    checked_profile(Path(self.resume_command[-1]))
                subprocess.Popen(self.resume_command, cwd=Path(__file__).resolve().parents[1],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 stdin=subprocess.DEVNULL, creationflags=creationflags,
                                 env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                self._append(f"Could not restore runtime: {error}\n")
                self.status.set("Could not restore runtime; retry Stop")
                self.set_session_status("Background restore failed · retry Stop")
                return False
        self.set_session_status("Previous background runtime launched" if self.resume_command else "Console process stopped · background runtime status not checked")
        self.resume_command = None
        self.status.set("Stopped")
        return True

    def save_settings(self) -> bool:
        try:
            create = self.requested_config_path is None and self.using_defaults
            if create and self.config_path.exists():
                raise ValueError("Another profile was created. Reload before reapplying your edit.")
            original = None if create else self.config_path.read_bytes()
            raw = load_config(DEFAULT_CONFIG) if original is None else parse_profile(original)
            baseline, current = display_values(self.config), display_values(raw)
            draft = {"display": self.brightness_display.get(),
                     "minimum_percent": int(self.min_brightness.get())}
            changed = False
            # Preserve unrelated edits made in another editor since the last reload.
            for key, value in draft.items():
                if key == "display" and value != baseline[key]:
                    value = value.strip()
                if value == baseline[key] or value == current[key]:
                    continue
                if current[key] != baseline[key]:
                    raise ValueError(f"Brightness {key} changed on disk. Reload before reapplying your edit.")
                controls = raw.setdefault("display_controls", {}).setdefault("brightness", {})
                controls[key] = int(value) if key == "display" and value.isdecimal() else value
                changed = True
            errors = validate_config(raw)
            if errors:
                raise ValueError("\n".join(errors))
            if changed or create:
                save_profile(self.config_path, raw, original=original, create=create)
                self.using_defaults = False
            if self.reload(confirm=False):
                self.status.set("Configuration saved")
                return True
        except (OSError, ValueError, TypeError, tk.TclError) as error:
            messagebox.showerror("Could not save configuration", str(error))
        return False

    def open_config(self) -> None:
        if not self.config_path.exists():
            messagebox.showinfo("MIDIWIN", "Save configuration first to create your profile.")
            return
        try:
            os.startfile(self.config_path)
        except OSError as error:
            messagebox.showerror("Could not open configuration", str(error))

    def diagnose_displays(self) -> None:
        self.run_once(["--diagnose-display"])

    def reload(self, confirm: bool = True) -> bool:
        if confirm and not self.confirm_settings("reloading"):
            return False
        try:
            allow_defaults = self.requested_config_path is None and self.using_defaults
            candidate, using_defaults = checked_profile(None if allow_defaults else self.config_path)
            display = display_values(candidate)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            messagebox.showerror("Invalid configuration", str(error))
            return False
        self.config = candidate
        self.using_defaults = using_defaults
        self.profile_check = "unchecked"
        self.validation_serial = 0
        self.brightness_display.set(display["display"])
        self.min_brightness.set(display["minimum_percent"])
        self.canvas.config_data = self.config
        self.canvas.redraw()
        self._fill_mappings()
        self._refresh_readiness()
        self.status.set("Configuration reloaded")
        self.remember_settings()
        return True

    def mapping_scrollbars(self, table: ttk.Frame) -> None:
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

    def inspect_mapping(self) -> None:
        selected = self.tree.selection()
        if not selected:
            self.status.set("Select a mapping, then Inspect / try event")
            self.tree.focus_set()
            return
        self.open_inspector(index=int(selected[0]))

    def open_inspector(self, **selection: Any) -> None:
        previous = getattr(self, "inspector", None)
        if previous is not None and previous.winfo_exists():
            previous.destroy()
        config = self.input_config if "history" in selection else self.config
        self.inspector = MappingInspector(self.root, config, **selection)

    def settings_snapshot(self) -> tuple[str, ...]:
        values = []
        for name in ("brightness_display", "min_brightness"):
            try:
                values.append(str(getattr(self, name).get()))
            except (tk.TclError, ValueError):
                values.append("<invalid>")
        return tuple(values)

    def track_settings(self) -> None:
        self.remember_settings()
        for name in ("brightness_display", "min_brightness"):
            getattr(self, name).trace_add("write", lambda *_: self.update_draft_status())

    def remember_settings(self) -> None:
        self.settings_baseline = self.settings_snapshot()
        self.update_draft_status()

    def update_draft_status(self) -> None:
        if hasattr(self, "draft_status"):
            dirty = self.settings_snapshot() != self.settings_baseline
            self.draft_status.set("Unsaved display changes" if dirty else "No unsaved display changes")

    def confirm_settings(self, action: str) -> bool:
        if not hasattr(self, "settings_baseline") or self.settings_snapshot() == self.settings_baseline:
            return True
        choice = messagebox.askyesnocancel("Unsaved display changes", f"Save your display changes before {action}?\nYes: save. No: discard. Cancel: keep editing.", parent=self.root)
        if choice is None:
            return False
        return self.save_settings() if choice else True

    def close(self) -> None:
        if getattr(self, "start_pending", False):
            self.status.set("Runtime check in progress · retry shortly")
            return
        if not self.confirm_settings("closing"):
            return
        if self.stop_process():
            self.root.destroy()
        elif self.process is None and self.resume_command and messagebox.askyesno(
            "Background runtime could not resume",
            "Close without restoring background control? Choose No to check the log and retry Stop.",
            parent=self.root, default="no",
        ):
            self.root.destroy()


def main(config_path: Path | None = None) -> int:
    try:
        profile = checked_profile(config_path)
    except (OSError, ValueError) as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    MidiWinGui(root, config_path, profile=profile)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
