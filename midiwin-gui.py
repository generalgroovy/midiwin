"""A frozen GUI launches this same executable for diagnostics and monitoring."""
import sys

if sys.argv[1:2] == ["--midiwin-cli"]:
    del sys.argv[1]
    from midiwin.cli import main
else:
    from midiwin.gui import main

raise SystemExit(main())
