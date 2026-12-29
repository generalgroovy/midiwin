"""Read-only Tk mapping inspection; never imports or creates an action runner."""
from __future__ import annotations

import copy
import json
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any

from .input_history import ObservedInput
from .script_slots import resolve_slot
from .mapping_rules import SUPPORTS_PROFILES, preview_event


def mapping_details(config: dict[str, Any], mapping: dict[str, Any], raw: bool = False) -> str:
    def describe(value: Any) -> str:
        if raw or not isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False, indent=2)
        labels = {"kind": "Event", "requires": "Hold", "unless": "Release", "enabled": "Enabled"}
        lines = []
        for key, item in value.items():
            label = labels.get(key, key.replace("_", " ").capitalize())
            text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
            lines.append(f"{label}: {text}")
        return "\n".join(lines)
    sections = ["Selected mapping\n" + describe(mapping)]
    model = config.get("model_controls", {})
    parameters = model.get("parameters", {}) if isinstance(model, dict) else {}
    references = [("Action definition", config.get("actions", {}), mapping.get("action")),
                  ("Script slot", config.get("script_slots", {}), mapping.get("slot")),
                  ("Model parameter", parameters, mapping.get("parameter"))]
    for label, container, key in references:
        if isinstance(container, dict) and isinstance(key, str) and key in container:
            definition = container[key]
            if not raw and label == "Script slot" and isinstance(definition, dict):
                plan = resolve_slot(config, key)
                definition = {k: v for k, v in definition.items() if k != "command"}
                definition["program" if plan.program else "status"] = plan.program or plan.warning
            sections.append(label + "\n" + describe(definition))
    return "\n\n".join(sections)


def preview_text(report: dict[str, Any], config: dict[str, Any] | None = None) -> str:
    decisions = report["decisions"]
    eligible = sum(not reasons for _, _, reasons in decisions)
    heading = f"{eligible} eligible mapping(s) for {report['control']}"
    if report["profile"]:
        heading += f" · profile {report['profile']}"
    lines = [heading + " · no actions run"]
    if not decisions:
        lines.append("No mappings for this device/control. Check its spelling or select a mapping from the list.")
    for index, mapping, reasons in decisions:
        action = str(mapping.get("action", ""))
        detail = mapping.get("slot") or mapping.get("parameter")
        if detail:
            action += ":" + str(detail)
        status = "; ".join(reasons) if reasons else "Eligible"
        if config is not None and mapping.get("action") == "script_slot":
            warning = resolve_slot(config, str(mapping.get("slot", ""))).warning
            if warning:
                status += " · " + warning
        lines.append(f"#{index + 1} {action} — {status}")
    if eligible > 1:
        lines.append("\nEvery eligible mapping is routed, in profile order.")
    lines.append("Held after event: " + (", ".join(report["held_after"]) or "none"))
    return "\n".join(lines)


def preferred_mapping(report: dict[str, Any], kind: str) -> dict[str, Any] | None:
    """Prefer a match over the first listed (possibly disabled or blocked) layer."""
    decisions = report["decisions"]
    for _, mapping, reasons in decisions:
        if not reasons:
            return mapping
    for _, mapping, _ in decisions:
        if mapping.get("kind") == kind:
            return mapping
    return decisions[0][1] if decisions else None


class MappingInspector(tk.Toplevel):
    def __init__(self, parent: tk.Misc, config: dict[str, Any], index: int | None = None,
                 history: tuple[ObservedInput, ...] = (), target: tuple[str, str, str] | None = None):
        super().__init__(parent)
        self.title("Inspect mapping · offline")
        self.geometry("790x640")
        self.minsize(580, 480)
        self.config_snapshot = copy.deepcopy(config)
        self.history = history
        self.logical_control = None
        self.logical_held = None
        self.unmapped_input = False
        self.mapping = mapping = self.config_snapshot["mappings"][index] if index is not None else {}
        if target:
            mapping = {"device": target[0], "control": target[1], "kind": target[2]}
        self.raw = tk.BooleanVar(value=False)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(4, weight=1)
        heading = ttk.Frame(self, padding=10)
        heading.grid(sticky="ew")
        heading.columnconfigure(0, weight=1)
        self.heading_label = ttk.Label(heading, text="Offline rehearsal · actions off", wraplength=400)
        self.heading_label.grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.show_json = ttk.Checkbutton(heading, text="Show JSON", variable=self.raw, command=self.show_details)
        self.show_json.grid(row=0, column=1, sticky="ne")
        heading.bind("<Configure>", lambda e: self.heading_label.configure(wraplength=max(120, e.width - self.show_json.winfo_reqwidth() - 28)))
        if history:
            entries = [f"{i + 1}. {item.summary}" for i, item in enumerate(history)]
            self.recent = ttk.Combobox(heading, values=entries, state="readonly", width=28)
            self.recent.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
            self.recent.current(0)
            self.recent.bind("<<ComboboxSelected>>", self.select_input)
        self.details = ScrolledText(self, height=8, wrap="word", font="TkFixedFont")
        self.details.grid(row=1, column=0, sticky="nsew", padx=10)
        form = ttk.LabelFrame(self, text="Try an event · console profile at start" if history else "Try an event · loaded profile", padding=6)
        form.grid(row=2, column=0, sticky="ew", padx=10, pady=8)
        form.columnconfigure(1, weight=1)
        self.device = tk.StringVar(value=str(mapping.get("device", "f1")))
        self.control = tk.StringVar(value=str(mapping.get("control", "")))
        self.kind = tk.StringVar(value=str(mapping.get("kind", "press")))
        self.held = tk.StringVar(value="")
        self.profile = tk.StringVar(value=str(config.get("active_profile", "")))
        devices = sorted({str(m.get("device", "")) for m in config.get("mappings", []) if isinstance(m, dict)})
        for row, (label, variable, values) in enumerate([
            ("Device", self.device, devices), ("Control", self.control, None),
            ("Event", self.kind, ("press", "release", "relative", "absolute")),
            ("Held before event", self.held, None),
        ]):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=2)
            widget = ttk.Combobox(form, textvariable=variable, values=values) if values else ttk.Entry(form, textvariable=variable)
            widget.grid(row=row, column=1, sticky="ew", pady=2)
        next_row = 4
        if SUPPORTS_PROFILES:
            ttk.Label(form, text="Profile").grid(row=next_row, column=0, sticky="w")
            ttk.Entry(form, textvariable=self.profile).grid(row=next_row, column=1, sticky="ew")
            next_row += 1
        actions = ttk.Frame(self)
        actions.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 6))
        self.try_button = ttk.Button(actions, text="Try event", command=self.preview)
        self.try_button.pack(side="left")
        self.advance_button = ttk.Button(actions, text="Carry held state forward", command=self.advance)
        self.advance_button.pack(side="left", padx=6)
        ttk.Button(actions, text="Clear held", command=self.clear_held).pack(side="left")
        self.result = ScrolledText(self, height=7, wrap="word", font="TkDefaultFont")
        self.result.grid(row=4, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", self.try_from_field)
        if history:
            self.select_input()
            self.recent.focus_set()
        else:
            self.heading_label.configure(text="Offline · enter held controls such as f1.shift or x1.hotcue")
            self.logical_control = (self.device.get(), self.control.get())
            if target:
                self.preview(select_mapping=True)
            else:
                self.show_details()
                self.preview()

    def try_from_field(self, event: tk.Event) -> str:
        # Keep Return on buttons from triggering an unrelated second preview.
        if isinstance(event.widget, (ttk.Button, ttk.Checkbutton)):
            event.widget.invoke()
        else:
            self.preview()
        return "break"

    def select_input(self, _event: tk.Event | None = None) -> None:
        event = self.history[self.recent.current()]
        self.device.set(event.device)
        self.control.set(event.control)
        self.kind.set(event.kind)
        self.held.set(event.held_text)
        self.profile.set(str(self.config_snapshot.get("active_profile", "")))
        self.logical_control = (event.device, event.control)
        self.logical_held = event.held_text
        context = "held state captured" if event.held_before is not None else "held state unknown · edit below"
        self.heading_label.configure(text="Recent inputs · newest first · " + context)
        self.preview(select_mapping=True)

    def advance(self) -> None:
        report = self.preview()
        if report is not None:
            self.logical_held = ", ".join(report["held_after"])
            self.held.set(self.logical_held)
            self._write(self.result, "Held state carried forward. Choose the next event and press Try event.\n"
                        + ("Held: " + (self.logical_held or "none")))

    def clear_held(self) -> None:
        self.held.set("")
        self.preview()

    @staticmethod
    def _write(widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def show_details(self) -> None:
        prefix = "This control has no mapping in this profile.\n\n" if self.unmapped_input else ""
        self._write(self.details, prefix + mapping_details(self.config_snapshot, self.mapping, self.raw.get()))

    def preview(self, *, select_mapping: bool = False) -> dict[str, Any] | None:
        try:
            report = preview_event(
                self.config_snapshot, self.device.get(), self.control.get(),
                self.kind.get(), self.held.get(), self.profile.get(),
            )
            if select_mapping:
                selected = preferred_mapping(report, self.kind.get())
                self.unmapped_input = selected is None
                self.mapping = selected or {
                    "device": self.device.get(), "control": self.control.get(), "kind": self.kind.get()
                }
                self.show_details()
            self._write(self.result, preview_text(report, self.config_snapshot))
            return report
        except (ValueError, TypeError, AttributeError, KeyError) as error:
            self._write(self.result, f"Could not preview: {error}")
            return None
