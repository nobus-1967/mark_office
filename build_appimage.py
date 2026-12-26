"""Build an AppImage for Mark Office.

Requirements:
    - Python 3 with venv module
    - GTK4 runtime libraries on the host
    - appimagetool (download from https://github.com/AppImage/appimagetool/releases)

Usage:
    python3 build_appimage.py
"""

import os
import shutil
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
from mark_office.constants import APP_NAME, VERSION

PACKAGE_SRC = os.path.join(BASE_DIR, "mark_office")
ASSETS_SRC = os.path.join(BASE_DIR, "assets")
ICON_SRC = os.path.join(BASE_DIR, "assets", "images", "mark-office.png")
DESKTOP_SRC = os.path.join(BASE_DIR, "mark-office.desktop")
BUILD_DIR = os.path.join(BASE_DIR, "AppDir")
SHARE_DIR = os.path.join(BUILD_DIR, "usr", "share", "mark-office")
OUTPUT = os.path.join(BASE_DIR, "dist", f"MarkOffice-{VERSION}-x86_64.AppImage")


def run(cmd: list[str], **kwargs) -> None:
    """Run a command in the build directory, failing on any error."""
    print(f"  $ {' '.join(cmd)}")
    subprocess.run(cmd, check=True, cwd=BASE_DIR, **kwargs)


def step(msg: str) -> None:
    """Print a section heading to the build log."""
    print(f"\n==> {msg}")


def clean() -> None:
    """Remove any previous build directory and all stale AppImages."""
    step("Cleaning old builds")
    for p in (BUILD_DIR, OUTPUT):
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.isfile(p):
            os.remove(p)
    for f in os.scandir(BASE_DIR):
        if (
            f.name.startswith("MarkOffice-")
            and f.name.endswith(".AppImage")
            and f.is_file()
        ):
            os.remove(f.path)


def create_appdir() -> None:
    """Assemble AppDir layout with package, assets, wrapper, icon and desktop."""
    step("Creating AppDir structure")

    for d in [
        os.path.join(BUILD_DIR, "usr", "bin"),
        os.path.join(SHARE_DIR, "mark_office"),
        os.path.join(BUILD_DIR, "usr", "share", "icons", "hicolor", "256x256", "apps"),
    ]:
        os.makedirs(d, exist_ok=True)

    for f in os.listdir(PACKAGE_SRC):
        if f.endswith(".py") or f.endswith(".css"):
            shutil.copy2(
                os.path.join(PACKAGE_SRC, f),
                os.path.join(SHARE_DIR, "mark_office", f),
            )

    if os.path.isdir(ASSETS_SRC):
        shutil.copytree(
            ASSETS_SRC,
            os.path.join(SHARE_DIR, "assets"),
            ignore=shutil.ignore_patterns("test_page"),
            dirs_exist_ok=True,
        )

    shutil.copy2(
        os.path.join(BASE_DIR, "requirements.txt"),
        os.path.join(SHARE_DIR, "requirements.txt"),
    )

    wrapper = os.path.join(BUILD_DIR, "usr", "bin", "mark-office")
    with open(wrapper, "w") as f:
        f.write("#!/bin/bash\n")
        f.write('DIR="$(dirname "$(readlink -f "$0")")"\n')
        f.write('SHARE_DIR="$(dirname "$DIR")/share"\n')
        f.write('export PYTHONPATH="$SHARE_DIR/mark-office:$PYTHONPATH"\n')
        f.write('cd "$SHARE_DIR/mark-office"\n')
        f.write('exec python3 -m mark_office.main "$@"\n')
    os.chmod(wrapper, 0o755)

    icons_apps = os.path.join(
        BUILD_DIR, "usr", "share", "icons", "hicolor", "256x256", "apps"
    )
    shutil.copy2(ICON_SRC, os.path.join(icons_apps, "mark-office.png"))
    shutil.copy2(ICON_SRC, os.path.join(BUILD_DIR, "mark-office.png"))

    with open(DESKTOP_SRC) as f:
        desktop = f.read()
    with open(os.path.join(BUILD_DIR, "mark-office.desktop"), "w") as f:
        f.write(desktop)

    apprun = os.path.join(BUILD_DIR, "AppRun")
    if os.path.lexists(apprun):
        os.remove(apprun)
    os.symlink("usr/bin/mark-office", apprun)

    print(f"  AppDir created at {BUILD_DIR}")


def build_appimage() -> None:
    """Locate appimagetool and package the AppDir into the output AppImage."""
    step("Building AppImage")
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)

    tool = shutil.which("appimagetool")
    if not tool:
        tool = os.path.join(BASE_DIR, "appimagetool")
    if not os.path.isfile(tool):
        print("ERROR: appimagetool not found.")
        print("  Download from: https://github.com/AppImage/appimagetool/releases")
        print("  Or place it in the project directory as 'appimagetool'")
        sys.exit(1)

    env = os.environ.copy()
    env["ARCH"] = "x86_64"
    run([tool, "--no-appstream", BUILD_DIR, OUTPUT], env=env)
    size_mb = os.path.getsize(OUTPUT) / (1024 * 1024)
    print(f"\n  Built: {OUTPUT}")
    print(f"  Size:  {size_mb:.1f} MB")


def main() -> None:
    """Run the full AppImage build: clean, assemble AppDir, and package."""
    print(f"Building {APP_NAME} AppImage v{VERSION}")
    clean()
    create_appdir()
    build_appimage()


if __name__ == "__main__":
    main()
