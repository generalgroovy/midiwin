from __future__ import annotations

import json
import threading
from typing import Any, Iterable

from .actions import ActionDispatcher
from .common import ControlEvent
from .mapping_rules import layer_reasons, update_modifiers


class EventRouter:
    def __init__(self, config: dict[str, Any], dry_run: bool = False, monitor: bool = False):
        self.config = config
        self.dispatcher = ActionDispatcher(config, dry_run=monitor or dry_run)
        self.monitor = monitor
        self.log_input = monitor or dry_run
        self.modifiers: set[str] = set()
        self._lock = threading.Lock()
        self.mappings: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for mapping in config.get("mappings", []):
            if mapping.get("enabled", True):
                key = (mapping["device"], mapping["control"], mapping["kind"])
                self.mappings.setdefault(key, []).append(mapping)

    def sync_buttons(self, device: str, pressed: Iterable[str]) -> None:
        """Seed the first report or forget a disconnected reader without firing actions."""
        with self._lock:
            self.modifiers = {key for key in self.modifiers if not key.startswith(device + ".")}
            for control in pressed:
                update_modifiers(self.modifiers, device, control, "press")

    def emit(self, event: ControlEvent) -> None:
        # Both readers share layer state. Snapshot once per event, then release the
        # lock before running any potentially slow desktop command.
        with self._lock:
            if self.log_input:
                before = json.dumps(sorted(self.modifiers), separators=(",", ":"))
                print(
                    f"device={event.device} control={event.control} kind={event.kind} "
                    f"value={event.value} min={event.minimum} max={event.maximum} held_before={before}",
                    flush=True,
                )
            update_modifiers(self.modifiers, event.device, event.control, event.kind)
            if self.monitor:
                return
            held = self.modifiers.copy()

        key = (event.device, event.control, event.kind)
        for mapping in self.mappings.get(key, ()):
            if not layer_reasons(mapping, held):
                self.dispatcher.dispatch(mapping, event)
