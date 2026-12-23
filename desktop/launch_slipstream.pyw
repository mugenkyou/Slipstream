"""What the Slipstream shortcuts run in a source checkout (the installed app's Slipstream.exe does the same).
No console window. See shell.py."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import shell  # noqa: E402

sys.exit(shell.main(sys.argv[1:]))
