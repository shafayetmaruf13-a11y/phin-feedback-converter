"""Windows desktop helpers for the packaged .exe: a first-run desktop shortcut,
and stopping clicks in the console window from freezing the app."""

import logging
import os
import subprocess
import sys

from . import APP_NAME

log = logging.getLogger(__name__)

# Uses Windows' own scripting object, so nothing extra is needed. Paths arrive
# through environment variables so quotes or spaces in them can't break the script.
_SCRIPT = (
    "$desktop = $env:PHIN_DESKTOP; "
    "if (-not $desktop) { $desktop = [Environment]::GetFolderPath('Desktop') }; "
    "$link = Join-Path $desktop ($env:PHIN_NAME + '.lnk'); "
    "if (Test-Path -LiteralPath $link) { exit 0 }; "
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link); "
    "$s.TargetPath = $env:PHIN_EXE; "
    "$s.WorkingDirectory = Split-Path -Parent $env:PHIN_EXE; "
    "$s.IconLocation = $env:PHIN_EXE + ',0'; "
    "$s.Description = $env:PHIN_NAME; "
    "$s.Save()"
)


def disable_quick_edit():
    """Turn off Quick Edit mode in this console window.

    With Quick Edit on, clicking inside the black window starts a text
    selection, and Windows pauses the program until a key is pressed, so the
    app stops answering the browser. Returns True if the mode was changed.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        ENABLE_QUICK_EDIT_MODE, ENABLE_EXTENDED_FLAGS = 0x0040, 0x0080
        return bool(kernel32.SetConsoleMode(handle, (mode.value & ~ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS))
    except (OSError, AttributeError):
        return False


def ensure_shortcut(exe, marker, desktop=None):
    """Create a desktop shortcut to exe once per install, recorded by the marker file.

    An existing shortcut with the same name is left alone, and if the person
    deletes the shortcut later it is not recreated. Returns True if this call
    did the work (even if a shortcut already existed).
    """
    if sys.platform != "win32" or marker.exists():
        return False
    env = {**os.environ, "PHIN_EXE": str(exe), "PHIN_NAME": APP_NAME, "PHIN_DESKTOP": str(desktop or "")}
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SCRIPT],
            env=env, check=True, timeout=30, capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        log.warning("Could not create the desktop shortcut")
        return False
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("Desktop shortcut created. Delete this file to create it again.\n", encoding="utf-8")
    return True
