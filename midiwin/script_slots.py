"""Interpret a slot without importing a shell, a desktop library or a device."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ScriptPlan:
    command: str | tuple[str, ...] | None = None
    warning: str = ""

    @property
    def program(self) -> str:
        if isinstance(self.command, str):
            return "powershell.exe"
        return self.command[0] if self.command else ""


def resolve_slot(config: dict[str, Any], slot: str) -> ScriptPlan:
    slots = config.get("script_slots", {})
    if not slot:
        return ScriptPlan(warning="Mapping has no script slot name")
    if not isinstance(slots, dict):
        return ScriptPlan(warning="Invalid script_slots section")
    if slot not in slots:
        return ScriptPlan(warning="Script slot is missing")
    spec = slots[slot]
    if not isinstance(spec, dict):
        return ScriptPlan(warning="Invalid script slot definition")
    if spec.get("enabled") is not True:
        return ScriptPlan(warning="Script slot is disabled")
    command = spec.get("command")
    if isinstance(command, str) and command.strip() and "\0" not in command:
        return ScriptPlan(command)
    if (isinstance(command, list) and command and isinstance(command[0], str)
            and command[0].strip() and all(isinstance(v, (str, int, float)) and "\0" not in str(v) for v in command)):
        return ScriptPlan(tuple(str(v) for v in command))
    return ScriptPlan(warning="Script slot needs a command or a list starting with a program name")
