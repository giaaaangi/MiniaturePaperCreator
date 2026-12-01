"""Avvio dell'applicazione Qt, con salvataggio dei parametri tra una sessione e l'altra."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from ..settings import AppSettings, CutoutSettings, LayoutSettings, settings_from_dict
from .main_window import MainWindow

ORG = APP = "MiniaturePaperCreator"


def load_settings(store: QSettings) -> AppSettings:
    try:
        data = json.loads(store.value("settings", "{}"))
        return AppSettings(settings_from_dict(CutoutSettings, data.get("cutout", {})),
                           settings_from_dict(LayoutSettings, data.get("layout", {})))
    except Exception:  # noqa: BLE001 - file corrotto: si riparte dai default
        return AppSettings()


def run_gui(argv: list[str] | None = None) -> int:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Miniature Paper Creator")
    store = QSettings(ORG, APP)
    settings = load_settings(store)
    win = MainWindow(settings)
    win.show()
    code = app.exec()
    store.setValue("settings", json.dumps({"cutout": asdict(settings.cutout), "layout": asdict(settings.layout)}))
    return code
