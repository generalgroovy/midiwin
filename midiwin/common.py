from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "MidiWin"
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.default.json"


@dataclass(frozen=True)
class ControlEvent:
    device: str
    control: str
    kind: str
    value: int
    minimum: int = 0
    maximum: int = 1

    @property
    def ratio(self) -> float:
        span = self.maximum - self.minimum
        if span <= 0:
            return 0.0
        return min(max((self.value - self.minimum) / span, 0.0), 1.0)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # The default JSON decoder silently drops earlier values for duplicate keys.
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _finite_number(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite number {text}")
    return value


def parse_profile(content: bytes) -> dict[str, Any]:
    """Decode a single profile document without losing ambiguous values."""
    try:
        value = json.loads(content.decode("utf-8-sig"), object_pairs_hook=_unique_keys,
                           parse_constant=_finite_number, parse_float=_finite_number)
    except RecursionError as error:
        raise ValueError("configuration is nested too deeply") from error
    if not isinstance(value, dict):
        raise ValueError("configuration root must be an object")
    return value


def load_config(path: Path | None = None) -> dict[str, Any]:
    target = path or APP_DIR / "config.json"
    if path is None and not target.exists():
        target = DEFAULT_CONFIG
    try:
        return parse_profile(target.read_bytes())
    except ValueError as error:
        raise ValueError(f"{target}: {error}") from error


def display_values(config: dict[str, Any]) -> dict[str, Any]:
    controls = config.get("display_controls", {})
    if not isinstance(controls, dict):
        raise ValueError("display_controls must be an object")
    brightness = controls.get("brightness", {})
    if not isinstance(brightness, dict):
        raise ValueError("display_controls.brightness must be an object")
    display = brightness.get("display")
    if display is not None and type(display) not in (str, int):
        raise ValueError("Brightness display must be a name or index.")
    minimum = brightness.get("minimum_percent", 1)
    try:
        if type(minimum) not in (str, int) or not 0 <= int(minimum) <= 100:
            raise ValueError
    except ValueError as error:
        raise ValueError("Minimum brightness must be an integer between 0 and 100%.") from error
    return {"display": "" if display is None else str(display), "minimum_percent": int(minimum)}


def validate_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for section in ("runtime", "script_slots", "visuals"):
        if not isinstance(config.get(section, {}), dict):
            errors.append(f"{section} must be an object")
    if errors:
        return errors
    for name, slot in config.get("script_slots", {}).items():
        if not isinstance(slot, dict):
            errors.append(f"script slot {name!r} must be an object")
        elif not isinstance(slot.get("enabled", False), bool):
            errors.append(f"script slot {name!r} enabled must be a boolean")
    try:
        display_values(config)
    except ValueError as error:
        errors.append(str(error))
    mappings = config.get("mappings")
    if not isinstance(mappings, list):
        return errors + ["mappings must be an array"]
    seen: set[tuple] = set()
    for index, mapping in enumerate(mappings):
        if not isinstance(mapping, dict):
            errors.append(f"mapping {index} must be an object")
            continue
        for field in ("device", "control", "kind", "action"):
            if not isinstance(mapping.get(field), str) or not mapping[field].strip():
                errors.append(f"mapping {index} missing {field}")
        if "kind" in mapping and mapping["kind"] not in ("press", "release", "relative", "absolute"):
            errors.append(f"mapping {index} unsupported kind {mapping['kind']!r}")
        if not isinstance(mapping.get("enabled", True), bool):
            errors.append(f"mapping {index} enabled must be a boolean")
        valid_modifiers = True
        for field in ('requires', 'unless'):
            values = mapping.get(field, [])
            if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
                errors.append(f"mapping {index} {field} must be an array of modifier names")
                valid_modifiers = False
        if not valid_modifiers:
            continue
        if set(mapping.get('requires', [])) & set(mapping.get('unless', [])):
            errors.append(f"mapping {index} requires and excludes the same modifier")
        key = (
            str(mapping.get("device", "")),
            str(mapping.get("control", "")),
            str(mapping.get("kind", "")),
            tuple(sorted(str(v) for v in mapping.get("requires", []))),
            tuple(sorted(set(mapping.get("unless", [])))),
        )
        if key in seen:
            errors.append(f"duplicate mapping: {key}")
        seen.add(key)
    return errors
