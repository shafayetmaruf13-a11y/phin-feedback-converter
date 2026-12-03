import sys
from pathlib import Path

import pytest

from phin import APP_NAME
from phin.desktop import ensure_shortcut

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="desktop shortcuts are Windows only")


@windows_only
def test_creates_shortcut_and_marker_once(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    marker = tmp_path / "config" / "shortcut_created.txt"
    link = desktop / f"{APP_NAME}.lnk"

    assert ensure_shortcut(Path(sys.executable), marker, desktop) is True
    assert link.exists()
    assert marker.exists()

    # Deleted by the person afterwards: not recreated.
    link.unlink()
    assert ensure_shortcut(Path(sys.executable), marker, desktop) is False
    assert not link.exists()


@windows_only
def test_existing_shortcut_is_left_alone(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    link = desktop / f"{APP_NAME}.lnk"
    link.write_bytes(b"theirs")
    marker = tmp_path / "shortcut_created.txt"

    assert ensure_shortcut(Path(sys.executable), marker, desktop) is True
    assert link.read_bytes() == b"theirs"
    assert marker.exists()


def test_failure_does_not_write_marker(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("no powershell")
    monkeypatch.setattr("phin.desktop.subprocess.run", fail)
    monkeypatch.setattr("phin.desktop.sys.platform", "win32")
    marker = tmp_path / "shortcut_created.txt"

    assert ensure_shortcut(Path("app.exe"), marker, tmp_path) is False
    assert not marker.exists()
