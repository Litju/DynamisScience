"""Which private data folder this person uses. Asked once, then remembered."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ...data_root import DataRootConfigurationError, data_root


def _settings_path() -> Path:
    override = os.environ.get("DYNAMISSCIENCE_SETTINGS_FILE", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppConfigLocation
    )
    return Path(location) / "settings.json"


def _configured_root() -> str | None:
    inherited = os.environ.get("DYNAMISSCIENCE_DATA_ROOT", "").strip()
    if inherited:
        return inherited
    path = _settings_path()
    if path.is_file():
        try:
            value = json.loads(path.read_text(encoding="utf-8")).get("data_root")
            return str(value) if value else None
        except (OSError, ValueError):
            return None
    return None


def _remember_root(root: Path) -> None:
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"data_root": str(root)}, indent=2), encoding="utf-8")


def chosen_root() -> Path | None:
    """The folder in use, or the one the person picks now."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("DynamisScience")
    app.setOrganizationName("DynamisScience")
    root = _configured_root() or QFileDialog.getExistingDirectory(
        None, "Choose the private DynamisScience data root", str(Path.home())
    )
    if not root:
        return None
    try:
        validated = data_root(root)
    except DataRootConfigurationError as error:
        QMessageBox.critical(None, "Invalid private data root", str(error))
        return None
    _remember_root(validated)
    return validated
