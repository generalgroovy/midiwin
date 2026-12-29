# Rebuild MIDIWIN

MIDIWIN turns a Traktor Kontrol F1 or X1 MK1 into a Windows shortcut surface. Start with one question. When the same pad can open a browser or run a script, which rule will be eligible when you press it?

## A first experiment

From the repository root on Windows, use Python 3.11+ with Tk. These commands create an isolated development environment without changing shortcuts, startup or USB drivers.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -e ".[dev,build]"
& $py -m midiwin --config config.default.json --validate-config
& $py -m midiwin --config config.default.json --show-layout
& $py -m midiwin --gui --config config.default.json
```

Use **Ctrl+F**, enter `f1 grid_1` and press Enter. Try a press with the held field empty. Add `f1.shift` and try it again. The base rule now asks you to release Shift. The eligible action changes from `open_browser` to `script_slot:codex`. The inspector does no execution. Use a copy of the JSON for editing. Display test sliders and active mode have real side effects.

## Read the source in this order

| File | Question to answer |
| --- | --- |
| [config.default.json](config.default.json), [common.py](midiwin/common.py) | Which fields identify an event? Why clamp an absolute reading to a 0–1 ratio? How does first launch differ from an explicit missing profile? |
| [mapping_rules.py](midiwin/mapping_rules.py), [script_slots.py](midiwin/script_slots.py) | How can a rule be eligible while its slot is disabled? Which state changes on release? |
| [router.py](midiwin/router.py), [actions.py](midiwin/actions.py) | Which rules run, in what order, and where does the first Windows call happen? |
| [hardware.py](midiwin/hardware.py) | How do HID reports and raw USB packets become button edges, signed encoder deltas and absolute values? |
| [runtime.py](midiwin/runtime.py), [cli.py](midiwin/cli.py) | Who owns the readers? Which commands return before ownership is needed? |
| [gui.py](midiwin/gui.py), [gui_support.py](midiwin/gui_support.py) | Which work belongs on the Tk thread? How does saving detect a conflicting change? |
| [input_history.py](midiwin/input_history.py), [mapping_inspector.py](midiwin/mapping_inspector.py) | Why freeze a history snapshot and keep unknown held state distinct from an empty set? |
| [tests](tests/), [CI](.github/workflows/validate.yml) | Which guarantees can be tested with synthetic reports? Which still require a device? |

## Execution and state

```text
python -m midiwin → __main__.py → cli.main → mode selection
  diagnostics → print result and exit
  GUI → Tk event loop → background checks → child CLI → queue → Tk
  controller → claim_runtime → F1 and X1 threads → EventRouter.emit
      monitor → log the event and track modifiers
      dry run → log the event and describe eligible actions
      active  → ActionDispatcher → system APIs or an opted-in script
```

The [frozen launcher](midiwin-gui.py) opens Tk by default. In a packaged process `sys.executable` points back to MIDIWIN. Child commands use `--midiwin-cli` to enter the CLI in that binary. See [PyInstaller's subprocess and windowed-mode guidance](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html).

1. `hidapi` reads the F1. `pyusb` and `libusb-package` read the X1. A first report seeds button state silently. Changed bits produce edges, with Shift and Hotcue handled before other bits. For a four-bit encoder the shortest signed delta is `((new - old + 8) % 16) - 8`. A turn from 15 to 0 gives +1.
2. The router indexes enabled rules by `(device, control, kind)`. A lock protects modifier changes and snapshot creation across both readers. Only qualified Shift and Hotcue names are tracked. A release removes its modifier **before** matching. Dispatch uses the snapshot outside the lock. A detached reader clears its own state.
3. A rule needs every `requires` item and none of its `unless` items. All matches run in profile order. Windows operations use `ctypes`, `pycaw`/COM and `screen-brightness-control`. WMI fallback is limited to an unspecified display. Command arrays preserve argument boundaries. A string is PowerShell source, so only use trusted profiles.
4. The owner holds a Windows [byte-range lock](https://docs.python.org/3/library/msvcrt.html#msvcrt.locking). A session token pairs stop requests with their intended owner. The OS releases the lock on exit. `psutil` checks for a legacy installation. A PID alone never authorizes terminating a process. A console that paused an active worker remembers the previous profile.
5. The reader queues child output. Tk drains batches, ignores replaced children and keeps up to 64 recent events. Consecutive absolute readings of one control and held state collapse to the newest value. A captured Shift press, pad press and two releases can be inspected later without replaying anything. Counts, values and eligibility do not establish that a desktop operation succeeded.

## Profile editing

A saved profile lives in `%APPDATA%\MidiWin` unless specified explicitly. Compare each draft field with its loaded baseline and current disk value. Preserve unedited fields, accept identical edits, and stop on divergent edits to the same field. Write a temporary file in the same directory, flush it, recheck the original bytes and replace. A conflicting first creation is refused. This optimistic check cannot lock out an unrelated editor during the final filesystem operation.

Python's [default JSON decoder](https://docs.python.org/3/library/json.html#repeated-names-within-an-object) accepts repeated names and keeps only the last value. The profile loader rejects these files before editing so an accidental duplicate cannot silently erase an earlier definition.

## Debug, change and verify

```powershell
& $py -m pytest -v
& $py -m pytest tests/test_recent_inputs.py -x --pdb
& $py tests/tk_workflow.py --local
.\build-exe.ps1
& $py tests/frozen_workflow.py
```

The local Tk test opens temporary windows. All input is synthetic. The packaged test uses disposable app data. For an adapter failure, check `--list-devices`, then inspect the read-only monitor. For a routing failure, break at `EventRouter.emit` in a synthetic test and compare the snapshot with `preview_event`. Running the CLI without a mode starts active control.

For comparison, follow the incoming trigger, rules and outgoing action in the [Bome MIDI Translator manual](https://download.bome.com/manuals/miditranslator_manual.pdf#page=24). MIDIWIN lets you inspect the first two stages after a gesture without executing the third. Keep blocking work off the [Tk event loop](https://docs.python.org/3/library/tkinter.html#threading-model) when adding another diagnostic.

## Build it up in five passes

| Pass | Implement | Acceptance check |
| --- | --- | --- |
| 1 | Load a profile and create a small immutable event | An invalid root fails and 2048 out of 4096 gives 0.5. |
| 2 | Filter rules, then add a fake dispatcher | Shift changes Pad 1's action. A released Shift cannot satisfy its own requirement. |
| 3 | Decode recorded byte arrays and add disconnect cleanup | A simultaneous Shift and pad report selects only the shifted rule. Reconnection causes no phantom presses. See [input state tests](tests/test_input_state.py). |
| 4 | Add the Tk table, event history and editor | A 1,000-value fader burst leaves an earlier button visible. An external edit to the same field preserves both file and draft. |
| 5 | Add the Windows adapters and process handoff | A second owner is refused. A crashed owner can be replaced. The packaged profile check prints its result and exits. |

**Extension exercise.** Add a disabled script slot and bind a spare pad in a temporary JSON copy. Check that the inspector explains the disabled slot, dry run creates no process and mock execution receives a path containing spaces as one argument. Use [the script tests](tests/test_script_slots.py) as a template. For a new built-in action, extend `ActionDispatcher.dispatch`, provide a dry-run path and add a mocked adapter test.

Physical compatibility, USB reconnect timing and display response need a separate device session. The inspector predicts eligibility using its profile snapshot and leaves timing, actual command availability and system responses to the runtime.
