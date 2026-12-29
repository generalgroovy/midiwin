"""Verify the bundled CLI child paths, entirely inside a disposable profile."""
import os
import subprocess
import tempfile
from pathlib import Path


def main():
    binary = Path(__file__).resolve().parents[1] / "dist/MIDIWIN/MIDIWIN.exe"
    with tempfile.TemporaryDirectory() as folder:
        def run(*args, expected=0):
            result = subprocess.run(
                [str(binary), "--midiwin-cli", *args], cwd=folder,
                env={**os.environ, "APPDATA": folder}, timeout=30,
                stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
            )
            assert result.returncode == expected, (args, result)
            return result.stdout

        assert "Configuration valid" in run("--validate-config")
        assert "unless=f1.shift" in run("--show-layout")
        assert "percent=45" in run("--dry-run", "--set-brightness", "45")
        assert "null" == run("--runtime-status", "--json", expected=1).strip()
        custom = Path(folder) / "custom profile.json"
        custom.write_text('{"mappings":[]}', encoding="utf-8")
        assert "0 mappings" in run("--config", str(custom), "--validate-config")
        custom.write_text("{", encoding="utf-8")
        assert "Configuration error" in run("--config", str(custom), "--validate-config", expected=1)
        assert not (Path(folder) / "MidiWin/config.json").exists()
        print("Packaged default, custom and invalid profiles, layout, dry run and status passed.")


if __name__ == "__main__":
    main()
