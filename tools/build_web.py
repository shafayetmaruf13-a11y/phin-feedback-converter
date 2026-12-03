"""Assemble the browser version into a folder ready for GitHub Pages.

    python tools/build_web.py build/web          (live version)
    python tools/build_web.py build/web/dev test  (test copy, with a banner)

The folder gets the page (web/), the shared stylesheet and logo, the
conversion code (phin/, minus the desktop-only module) and the openpyxl
wheels, which are downloaded with pinned hashes. No settings, secrets or
spreadsheets are ever copied.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP_ONLY = {"desktop.py"}


TEST_BANNER = (
    '<main id="main" class="wrap">\n    <div class="notice notice-warning" role="status"><p class="notice-title">'
    '<span class="tag tag-warning">Test version</span> This is the test copy (dev branch). '
    'Use only made-up files here, never real survey exports.</p></div>'
)


def build(out, test=False):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for item in (ROOT / "web").iterdir():
        shutil.copy2(item, out / item.name)
    if test:
        page = out / "index.html"
        html = page.read_text(encoding="utf-8")
        assert '<main id="main" class="wrap">' in html
        page.write_text(html.replace('<main id="main" class="wrap">', TEST_BANNER, 1), encoding="utf-8")
    shutil.copy2(ROOT / "static" / "style.css", out / "style.css")
    shutil.copy2(ROOT / "static" / "logo.svg", out / "logo.svg")
    shutil.copy2(ROOT / "static" / "theme.js", out / "theme.js")

    package = out / "py" / "phin"
    package.mkdir(parents=True)
    modules = sorted(p.name for p in (ROOT / "phin").glob("*.py") if p.name not in DESKTOP_ONLY)
    for name in modules:
        shutil.copy2(ROOT / "phin" / name, package / name)

    wheels = out / "wheels"
    subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                    "--require-hashes", "-r", str(ROOT / "requirements-web.txt"), "-d", str(wheels)], check=True)
    manifest = {"modules": modules, "wheels": sorted(p.name for p in wheels.glob("*.whl"))}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    forbidden = [p for p in out.rglob("*") if p.suffix == ".xlsx" or p.name in ("settings.json", "users.json")]
    if forbidden:
        raise SystemExit(f"Refusing to publish: {forbidden}")
    print(f"Built {out}: {len(modules)} modules, {len(manifest['wheels'])} wheels")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build" / "web", test="test" in sys.argv[2:])
