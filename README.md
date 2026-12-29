# MIDIWIN

Use Native Instruments Traktor Kontrol F1 and X1 MK1 controls for Windows media, volume, brightness and focused-window actions. The Tk console shows mappings and input activity. [MIDILIN](https://github.com/generalgroovy/midilin) is the Linux/Sway companion.

[Project overview](https://generalgroovy.web.app/apps/midilin-midiwin/) · [Python implementation](midiwin/) · [Tests](tests/) · [Learn and rebuild](LEARNING.md)

## Try a gesture without hardware

Open **Controller layout** and click F1 Pad 1, or press **Ctrl+F**, enter `f1 grid_1` and press Enter. Try a press with the held field empty. Add `f1.shift` to **Held before event** and choose **Try event**. The default changes from opening the browser to the Codex script slot.

For a sequence, set Control to `shift` and Event to `press`. Choose **Clear held**, then **Carry held state forward**. Change Control to `grid_1` and try it. Results show eligible mappings, blocked layers and held state after this step. This rehearsal never runs a script or changes the desktop.

## Install and open

Requires Windows and Python 3.11 or newer with Tcl/Tk. From a fresh checkout:

```powershell
git clone https://github.com/generalgroovy/midiwin.git
cd midiwin
Set-ExecutionPolicy -Scope Process Bypass -Force
.\setup.ps1 -NoStartup
.\launch-gui.cmd
```

Setup creates `.venv`, installs the application and development dependencies, and adds console shortcuts. `-NoStartup` leaves any existing login launcher alone. Setup still creates or updates the desktop and Start menu shortcuts. For an isolated checkout without shortcut changes, use [the development steps](LEARNING.md). Run the same command after a normal `git pull --ff-only` to update while keeping your configuration.

Use `-ResetConfig` only when you want to replace your mappings with the shipped defaults. Setup first creates a timestamped configuration backup. Omit `-NoStartup` only when you want active control at login.

The F1 uses its HID driver. X1 raw USB access requires WinUSB; the separate `setup-x1-winusb.ps1` documents the guarded Zadig workflow. Ordinary setup and testing do not require changing drivers.

## Architecture and design

The mapping layer works with logical controls. A rule for a fader describes its device, control, event kind and modifiers. It does not need to know where a value sits in a USB report.

1. [Device readers](midiwin/hardware.py) decode F1 HID reports and X1 USB input through separate paths. Both emit the [same event type](midiwin/common.py), so callers can use a common routing interface.
2. [EventRouter](midiwin/router.py) updates held modifiers before checking enabled mappings. [Layer rules](midiwin/mapping_rules.py) explain which conditions block a mapping. The inspector can use those rules to preview a Shift or Hotcue combination.
3. [ActionDispatcher](midiwin/actions.py) translates a match into a Windows operation. For example, a window adjustment needs the foreground handle and window rectangle. That Win32 work stays out of the report decoders.

**Why separate detection from execution?** A controller can be visible to the driver while a modifier prevents its mapping from firing. The [CLI](midiwin/cli.py) puts monitoring and dry runs into read-only dispatch mode. This lets you inspect the input path before a mapping can move a window or change a display setting.

[Mapping tests](tests/test_mapping_rehearsal.py) · [Windows controller tests](tests/test_midiwin.py)

## Check and find controls

The console opens on **Mappings**, ready to explore without hardware. The setup strip shows the profile name, enabled mapping count and last device check. Use the tabs to switch tools; the strip contains only the next setup action. Its next-action button guides **Check saved profile → Detect devices → Monitor input**, with failures kept retryable. The full profile path is in **Display settings**.

Press **Ctrl+F** from any main tab to search by device, control, action, layer or state. Try `f1 grid_1` to compare the two Shift layers in the default profile. Press **Down** to browse matches or **Enter** to inspect the selected match offline (the first match if none is selected). **Esc** in search or **Clear filters** resets both the query and the Enabled/Disabled filter.

**Monitor & runtime** separates inspection (mapped actions off) from controls that apply mappings to your desktop. Its persistent process line stays separate from one-off diagnostic feedback. “Device check complete” means the command finished: review its list, then monitor actual input. It does not mean a controller was found or tested. Background state is not assumed at startup.

**Inspect / try event** opens a rule. The normal script summary shows the program or the reason the slot cannot run. **Show JSON** reveals complete definitions, including any private script arguments. A script needs an explicit `"enabled": true` and a valid command. Only use trusted profiles. A string runs through PowerShell. Use a list to keep program and arguments separate.

Windows tracks qualified `shift` and `hotcue` modifiers. Releases clear them before matching. The inspector uses a profile snapshot. Reopen it after reloading to use new mappings. It checks eligibility only. It cannot verify program availability, timing, values or physical device response.

### Inspect a completed gesture

1. Open **Monitor & runtime** and start **Read-only monitor**. Input is observed with mapped actions off.
2. Hold Shift, press a pad, then release both. Choose **Inspect recent inputs**. Pick the pad press from the newest-first list, even if a release or fader movement arrived later.
3. The inspector fills in the held state recorded by the router immediately before that event and selects the first eligible mapping. Missing context from older output is marked unknown. Try changing the held field to compare layers.

The history holds up to **64 entries** in memory. Consecutive absolute readings of the same control and layer share one entry. Opening the inspector freezes the list and uses the profile read at monitor startup. Stopping retains the history. Starting a new console process clears it. Restart monitoring after changing mappings. A separate editor can change the file between the console's check and child startup.

One-off diagnostics report their exit code, time out after 20 seconds, and put details in Monitor & runtime. The log retains the latest 2,000 lines; restarting monitoring discards late output from the old child.

## First session

1. Open **Mappings** to inspect which controls perform which actions.
2. In **Monitor & runtime**, use **Detect devices**, then **Read-only monitor** or **Dry-run mappings** to inspect input and planned actions.
3. Use **Start active runtime** when ready to apply mappings. **Stop console process** ends the console-owned process. The runtime lock prevents two controller runtimes from running concurrently.
4. In **Display settings**, select the display and minimum brightness, then **Save configuration**. The brightness slider is a live test, not a preview.

Monitoring and dry run pause a verified active background runtime. Stop or close launches it again with its original profile. A second monitor is refused. If the previous version has no cooperative stop support, close it from that installation before switching. **Start active runtime** intentionally takes over active control. Check outcomes with `--runtime-status`.

The runtime holds a Windows file lock. A stop request targets a unique session so launcher processes and reused PIDs cannot redirect the request. `--runtime-status --json` returns the mode, PID and explicit profile path when running. Exit codes are 0 for running, 1 for stopped and 2 for an uncertain or invalid state. `--stop-runtime --expected-pid N` additionally checks the active worker's PID.

## Configuration and recovery

Unsaved display changes are marked in the settings tab. Reload and close offer **Save / Discard / Cancel**; Cancel keeps both the draft and the current monitor. An invalid or failed save keeps the console open. Saving merges independent edits to display fields and preserves unrelated settings. If another editor changed the same field differently, the draft stays open and the file is left alone. Note your draft, reload, review and reapply only the intended changes. The editor rechecks the input bytes immediately before replacing the file. Duplicate JSON keys, non-finite numbers and fractional brightness limits are rejected.

The default profile is `%APPDATA%\MidiWin\config.json`. On first launch without a profile, the shipped `config.default.json` is read without creating a file. **Save configuration** creates the profile. **Open config** explains when the profile needs its first save.

Copy the profile before editing it. Restore a chosen backup to `config.json` while the runtime is stopped, then validate and restart. Invalid JSON or mappings produce an error; a failed GUI reload keeps the last working configuration visible.

**Reload** refreshes the editable display fields as well as the mappings. Save rejects brightness minimums outside 0–100% without writing the profile, and the status confirms a successful save.

Choose a custom profile through the main entry point:

```powershell
.\.venv\Scripts\python.exe -m midiwin --gui --config C:\Profiles\midiwin.json
```

The same explicit profile is used for GUI loading, saving, monitoring and display commands. Relative paths are resolved before child processes start. An explicit missing file fails instead of silently using defaults. The `midiwin-gui` shortcut opens the default profile.

## Useful commands

Run from the checkout, using the installed environment:

```powershell
.\.venv\Scripts\python.exe -m midiwin --help
.\.venv\Scripts\python.exe -m midiwin --list-devices
.\.venv\Scripts\python.exe -m midiwin --validate-config
.\.venv\Scripts\python.exe -m midiwin --show-layout
.\.venv\Scripts\python.exe -m midiwin --runtime-status
.\.venv\Scripts\python.exe -m midiwin --stop-runtime
.\.venv\Scripts\python.exe -m midiwin --dry-run --set-brightness 50
```

Device detection works even if mappings need repair. It returns success only when an F1 HID path or X1 USB device was enumerated. Driver messages alone leave detection retryable. `--monitor` and `--dry-run` inspect controller input without applying mapped desktop actions. Running without mode options starts active control. Display diagnostics use `--diagnose-display`; `--set-brightness 50` changes the display immediately unless paired with `--dry-run`.

Brightness first uses `screen-brightness-control`, including supported DDC/CI monitors. A WMI fallback is available when the display selector is blank. If a specific display cannot be addressed, MIDIWIN leaves other screens alone. Available displays and permissions determine what can be controlled.

## Default controls

| Hardware | Examples |
| --- | --- |
| F1 Knob 1 / Knob 4 | Master volume / screen brightness |
| F1 Play 1–4 | Play/pause, previous, next, mute |
| F1 Reverse | Close the focused window |
| F1 Shift + Pads 1–4 | Configurable script/application slots |
| X1 Browse / Loop encoders | Move / resize the focused window |
| X1 FX2 Dry/Wet | Window opacity |
| X1 FX1 On / FX2 On | Maximize / restore |

Inspect **Mappings** or `--show-layout` for the active profile rather than assuming your saved controls match these defaults.

## Development and checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers real temporary-file locks, simulated reports, mapping decisions, desktop adapter mocks and profile recovery. Run `python tests/tk_workflow.py --local` for real Tk widgets with synthetic inputs. These tests leave physical controller, driver and display response unverified.

Build a standalone executable with `.\build-exe.ps1` after setup, or add `-BuildExe` to setup. Keep the complete `dist\MIDIWIN` folder together. Run `python tests/frozen_workflow.py` after a build to exercise packaged CLI operations in a disposable profile. The [Windows CI workflow](.github/workflows/validate.yml) checks the executable before uploading the complete `MIDIWIN-windows` artifact.

MIT license.
