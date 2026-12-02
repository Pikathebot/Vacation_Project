import os
from pathlib import Path

# A project-local Chromium install must work for the CLI, scheduled task and tests, not only Run-Demo.ps1.
_BROWSERS = Path(__file__).resolve().parent.parent / ".venv" / "browsers"
if _BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_BROWSERS))
