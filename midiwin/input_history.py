"""Parse monitor output without importing Tk, device readers or actions."""
from __future__ import annotations

import json
import re
from collections import deque
from dataclasses import dataclass

_EVENT = re.compile(
    r"device=(\w+) control=(\S+)(?: raw=\S+)? "
    r"kind=(press|release|relative|absolute) value=(-?\d+)(?=\s|$)"
)
HISTORY_LIMIT = 64


@dataclass(frozen=True)
class ObservedInput:
    device: str
    control: str
    kind: str
    value: str
    # None means an older monitor or unreadable context. () means observed empty.
    held_before: tuple[str, ...] | None

    @property
    def summary(self) -> str:
        return f"{self.device}.{self.control} · {self.kind} · value {self.value}"

    @property
    def held_text(self) -> str:
        return ", ".join(self.held_before or ())


def parse_input(line: str) -> ObservedInput | None:
    match = _EVENT.match(line)
    if not match:
        return None
    held = None
    _, marker, payload = line.partition(" held_before=")
    if marker:
        try:
            values = json.loads(payload)
            if isinstance(values, list) and all(
                isinstance(v, str) and re.fullmatch(r"\w+\.[^\s,]+", v) for v in values
            ):
                held = tuple(values)
        except (ValueError, RecursionError):
            pass  # The event remains usable with an explicit unknown-state label.
    return ObservedInput(*match.groups(), held)


class InputHistory:
    """Keep button edges visible through bursts of continuous fader updates."""

    def __init__(self) -> None:
        self.events: deque[ObservedInput] = deque(maxlen=HISTORY_LIMIT)

    def record(self, line: str) -> ObservedInput | None:
        event = parse_input(line)
        if event is None:
            return None
        if self.events and event.kind == "absolute":
            previous = self.events[0]
            if (previous.kind == "absolute" and previous.device == event.device
                    and previous.control == event.control and previous.held_before == event.held_before):
                self.events.popleft()
        self.events.appendleft(event)
        return event
