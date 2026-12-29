from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .actions import ActionDispatcher
from .common import APP_DIR, load_config, validate_config
from .hardware import list_devices, run_runtime
from .router import EventRouter
from .runtime import claim_runtime, runtime_info, stop_runtime

PID_FILE = APP_DIR / "runtime.pid"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="midiwin", description="Use Traktor F1/X1 controls on Windows. Run without options to start the controller.")
    parser.add_argument("--config", type=Path, help="use this JSON configuration")
    parser.add_argument("--list-devices", action="store_true", help="list detected controllers")
    parser.add_argument("--validate-config", action="store_true", help="check mappings without running them")
    parser.add_argument("--show-layout", action="store_true", help="show enabled controls and actions")
    parser.add_argument("--monitor", action="store_true", help="watch input without applying actions")
    parser.add_argument("--dry-run", action="store_true", help="preview mapped actions without applying them")
    parser.add_argument("--gui", action="store_true", help="open the controller console")
    parser.add_argument("--set-brightness", type=int, metavar="PERCENT")
    parser.add_argument("--diagnose-display", action="store_true")
    parser.add_argument("--runtime-status", action="store_true")
    parser.add_argument("--json", action="store_true", help="report --runtime-status as JSON")
    parser.add_argument("--stop-runtime", action="store_true")
    parser.add_argument("--expected-pid", type=int, help="only stop this active runtime")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.json and not args.runtime_status:
        parser.error("--json requires --runtime-status")
    if args.expected_pid is not None and not args.stop_runtime:
        parser.error("--expected-pid requires --stop-runtime")
    if args.stop_runtime and args.runtime_status:
        parser.error("Choose --stop-runtime or --runtime-status")
    if args.gui:
        from .gui import main as gui_main
        return gui_main(config_path=args.config)
    try:
        if args.stop_runtime:
            pid = stop_runtime(PID_FILE, args.expected_pid)
            print(f"Stopped MIDIWIN runtime PID {pid}." if pid else "MIDIWIN runtime is not running.")
            return 0 if pid else 1
        if args.runtime_status:
            info = runtime_info(PID_FILE)
            if args.json:
                print(json.dumps({key: info[key] for key in ("pid", "mode", "config")} if info else None))
            else:
                print(f"MIDIWIN runtime: running PID {info['pid']} ({info['mode']})" if info
                      else "MIDIWIN runtime: stopped")
            return 0 if info else 1
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"error": str(error)}) if args.json else f"Runtime error: {error}")
        return 2

    if args.list_devices:
        devices = list_devices()
        for item in devices:
            print(item)
        # Both adapter errors and actual devices start with the model name.
        return 0 if any(item.startswith(("F1 HID path=", "X1 USB bus=")) for item in devices) else 1

    try:
        config = load_config(args.config)
    except (OSError, ValueError) as error:
        print(f"Configuration error: {error}")
        return 1
    errors = validate_config(config)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    if args.validate_config:
        print(f"Configuration valid: {len(config.get('mappings', []))} mappings")
        return 0
    if args.show_layout:
        for mapping in config.get("mappings", []):
            if mapping.get("enabled", True):
                conditions = [f"{key}=" + ",".join(mapping[key])
                              for key in ("requires", "unless") if mapping.get(key)]
                layer = " [" + " ".join(conditions) + "]" if conditions else ""
                detail = mapping.get("slot") or mapping.get("parameter") or ""
                print(
                    f"{mapping['device']:>3} {mapping['control']:<28} "
                    f"{mapping['kind']:<8} -> {mapping['action']} {detail}{layer}"
                )
        return 0

    dispatcher = ActionDispatcher(config, dry_run=args.monitor or args.dry_run)
    if args.set_brightness is not None:
        return 0 if dispatcher.set_brightness_percent(args.set_brightness) else 1
    if args.diagnose_display:
        for line in dispatcher.diagnose_displays():
            print(line)
        return 0

    mode = "monitor" if args.monitor else "dry-run" if args.dry_run else "active"
    try:
        session = os.environ.pop("MIDIWIN_CONSOLE_SESSION", None)
        with claim_runtime(PID_FILE, mode, args.config, session=session) as stop_requested:
            if stop_requested():
                return 0
            router = EventRouter(config, dry_run=args.dry_run, monitor=args.monitor)
            print(f"MIDIWIN running in {mode} mode. Config: {args.config or APP_DIR / 'config.json'}")
            print("Press Ctrl+C to stop.")
            run_runtime(router.emit, router.sync_buttons, stop_requested)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Runtime error: {error}")
        return 2
    return 0
