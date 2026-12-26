"""PDF printer configuration, detection and HTML-to-PDF export.

``settings.json`` stores the selected printer kind and the detected command name
(``pdf_printer`` / ``pdf_printer_command``). The module owns the command presets
for each supported printer, including portrait/landscape variants; at export time
only the configured command name is substituted into the preset.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from mark_office.helpers import _read_config, _write_config, md_to_html

SETTINGS_KEY = "pdf_printer"
COMMAND_KEY = "pdf_printer_command"
CONFIGURE_HINT = "Tools -> Configure PDF Printer..."

PDF_PRINTER_PRESETS: dict[str, dict[str, Any]] = {
    "cef-pdf-printer": {
        "title": "CEF PDF Printer",
        "candidates": ("cef-pdf-printer",),
        "install_hint": (
            "Install cef-pdf-printer from "
            "<https://github.com/nobus-1967/cef-pdf-printer> "
            "(`sudo make install` puts it in /usr/local/bin/cef-pdf-printer), "
            "then choose CEF PDF Printer again."
        ),
        # CEF PDF Printer keeps its own Mark Office header/footer; only orientation.
        "command": {
            "portrait": ["{cmd}", "{html}", "{output}", "--portrait"],
            "landscape": ["{cmd}", "{html}", "{output}", "--landscape"],
        },
    },
    "chromium": {
        "title": "Chromium",
        "candidates": ("chromium", "chromium-browser", "chromium-freeworld"),
        "install_hint": (
            "Install Chromium (for example `sudo pacman -S chromium`, "
            "`sudo apt install chromium` or `sudo dnf install chromium`), "
            "then choose Chromium again."
        ),
        "command": {
            "portrait": [
                "{cmd}",
                "--headless",
                "--no-pdf-header-footer",
                "--print-to-pdf={output}",
                "{html}",
            ],
            "landscape": [
                "{cmd}",
                "--headless",
                "--no-pdf-header-footer",
                "--print-to-pdf={output}",
                "{html}",
            ],
        },
    },
    "google-chrome": {
        "title": "Google Chrome",
        "candidates": (
            "google-chrome",
            "google-chrome-stable",
            "google-chrome-beta",
            "google-chrome-unstable",
        ),
        "install_hint": (
            "Install Google Chrome (`google-chrome-stable` / `google-chrome`) from "
            "<https://www.google.com/chrome/>, then choose Google Chrome again."
        ),
        "command": {
            "portrait": [
                "{cmd}",
                "--headless",
                "--no-pdf-header-footer",
                "--print-to-pdf={output}",
                "{html}",
            ],
            "landscape": [
                "{cmd}",
                "--headless",
                "--no-pdf-header-footer",
                "--print-to-pdf={output}",
                "{html}",
            ],
        },
    },
}

PDF_PRINTER_CHOICES: tuple[tuple[str, str], ...] = tuple(
    (key, str(value["title"])) for key, value in PDF_PRINTER_PRESETS.items()
)


def _preset(printer: str) -> dict[str, Any] | None:
    """Return the configuration preset for *printer*, or ``None`` if unknown."""
    return PDF_PRINTER_PRESETS.get(printer)


def pdf_printer_title(printer: str) -> str:
    """Return the human-readable name of a PDF printer key."""
    preset = _preset(printer)
    return str(preset["title"]) if preset else printer


def pdf_printer_install_hint(printer: str) -> str:
    """Return installation guidance for *printer*."""
    preset = _preset(printer)
    if preset:
        return str(preset["install_hint"])
    return f"Install a PDF printer and configure it via {CONFIGURE_HINT}."


def pdf_printer_candidates(printer: str) -> tuple[str, ...]:
    """Return executable names to probe for *printer*."""
    preset = _preset(printer)
    if not preset:
        return ()
    return tuple(str(name) for name in preset["candidates"])


def load_pdf_printer() -> str | None:
    """Load the configured PDF printer kind from settings.json."""
    value = _read_config().get(SETTINGS_KEY)
    if isinstance(value, str) and value in PDF_PRINTER_PRESETS:
        return value
    return None


def load_pdf_printer_command() -> str | None:
    """Load the configured PDF printer command name from settings.json."""
    value = _read_config().get(COMMAND_KEY)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def save_pdf_printer(printer: str, command: str) -> None:
    """Save the selected printer kind and detected command name."""
    if printer in PDF_PRINTER_PRESETS and command.strip():
        _write_config(**{SETTINGS_KEY: printer, COMMAND_KEY: command.strip()})


def find_pdf_printer(printer: str) -> str | None:
    """Return an installed executable for *printer*, or ``None``.

    Binary names vary across systems, so every known candidate is checked via
    :func:`shutil.which`.
    """
    for name in pdf_printer_candidates(printer):
        if shutil.which(name):
            return name
    if printer == "cef-pdf-printer":
        fallback = Path("/opt/cef-pdf-printer/cef-pdf-printer")
        if fallback.is_file() and os.access(fallback, os.X_OK):
            return str(fallback)
    return None


def detect_pdf_printers() -> dict[str, str | None]:
    """Return installed executable commands for all printers in menu order."""
    return {key: find_pdf_printer(key) for key, _title in PDF_PRINTER_CHOICES}


def first_installed_pdf_printer(
    detected: dict[str, str | None] | None = None,
) -> tuple[str, str] | None:
    """Return the first installed ``(printer, command)`` in menu order."""
    available = detect_pdf_printers() if detected is None else detected
    for key, _title in PDF_PRINTER_CHOICES:
        command = available.get(key)
        if command:
            return key, command
    return None


def _is_executable(command: str) -> bool:
    """Return whether *command* is an executable name or path."""
    if os.path.sep in command:
        path = Path(command)
        return path.is_file() and os.access(path, os.X_OK)
    return shutil.which(command) is not None


def resolve_pdf_printer(printer: str | None = None) -> tuple[str, str]:
    """Return ``(printer_key, command)`` or raise a user-facing error."""
    key = printer or load_pdf_printer()
    if key is None or key not in PDF_PRINTER_PRESETS:
        raise RuntimeError(
            "No PDF printer is configured. Install CEF PDF Printer "
            "(recommended: <https://github.com/nobus-1967/cef-pdf-printer>), "
            "Chromium, or Google Chrome, then configure it via "
            f"{CONFIGURE_HINT}."
        )

    command = load_pdf_printer_command() if printer is None else None
    if command and _is_executable(command):
        return key, command

    command = find_pdf_printer(key)
    if command is None:
        candidates = ", ".join(pdf_printer_candidates(key)) or key
        raise RuntimeError(
            f"{pdf_printer_title(key)} is not installed "
            f"({candidates} not found). "
            f"{pdf_printer_install_hint(key)} "
            f"You can also choose another printer via {CONFIGURE_HINT}."
        )
    if printer is None:
        save_pdf_printer(key, command)
    return key, command


def pdf_printer_command(
    printer: str,
    command: str,
    output: Path,
    html_path: Path,
    page_layout: str = "portrait",
) -> list[str]:
    """Build the command line from the printer preset and configured command."""
    preset = _preset(printer)
    if preset is None:
        raise RuntimeError(f"Unknown PDF printer: {printer}")
    orientation = "landscape" if page_layout == "landscape" else "portrait"
    template = preset["command"][orientation]
    values = {
        "cmd": command,
        "html": str(html_path),
        "output": str(output),
        "orientation": orientation,
    }
    return [str(part).format(**values) for part in template]


def _pdf_html_path(output: Path, source_file: Path | None) -> Path:
    """Return a free temporary HTML path for PDF printing."""
    if source_file is None:
        directory, stem = output.parent, "document"
    else:
        directory, stem = source_file.parent.resolve(), source_file.stem
    path = directory / f"{stem}.html"
    if not path.exists():
        return path
    alternate = directory / f"~~{stem}.html"
    if alternate.exists():
        raise FileExistsError(f"Temporary HTML file already exists: {alternate}")
    return alternate


def md_to_pdf(
    text: str,
    path: str,
    *,
    source_file: Path | None = None,
    page_layout: str = "portrait",
    printer: str | None = None,
) -> None:
    """Save Markdown *text* as PDF via a temporary HTML5 file and printer."""
    key, command = resolve_pdf_printer(printer)
    title = pdf_printer_title(key)
    output = Path(path).resolve()
    html_path = _pdf_html_path(output, source_file)
    try:
        html_path.write_text(
            md_to_html(text, page_layout=page_layout), encoding="utf-8"
        )
        subprocess.run(
            pdf_printer_command(key, command, output, html_path, page_layout),
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"{title} executable not found: {command}. "
            f"Configure a PDF printer via {CONFIGURE_HINT}."
        ) from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.strip() or exc.stdout.strip()
        raise RuntimeError(
            message or f"{title} failed with code {exc.returncode}"
        ) from exc
    finally:
        html_path.unlink(missing_ok=True)
