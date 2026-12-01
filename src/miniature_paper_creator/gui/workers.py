"""Lavori in background (scontorno, anteprima fogli, esportazione PDF)."""
from __future__ import annotations

import traceback
from dataclasses import dataclass
from typing import Callable

from PIL import Image
from PySide6.QtCore import QObject, QRunnable, Signal

from ..cutout import _downscale, compute_raw_cutout, load_image, postprocess
from ..layout import Entry, build_sheets, render_page
from ..pdf import write_pdf
from ..settings import CutoutSettings, LayoutSettings


@dataclass
class CutTask:
    item_id: int
    path: str
    raw_cache: dict  # {"key": ..., "img": raw RGBA}: confinato al thread di lavoro
    do_cut: bool
    final_key: tuple
    cfg: CutoutSettings  # impostazioni effettive di questa immagine (globali + eventuali personalizzate)


@dataclass
class PostTask:
    item_id: int
    raw_cache: dict  # scontorno grezzo già calcolato (in sola lettura)
    key: object
    cfg: CutoutSettings


class _Signals(QObject):
    item_ready = Signal(int, int, object, object, str)  # token, item_id, final_key, PIL|None, errore
    progress = Signal(int, int, int)  # token, fatti, totali
    finished = Signal(object)
    sheets_ready = Signal(int, object)
    export_done = Signal(str, int, str)  # percorso, pagine, errore
    fetched = Signal(object, object)  # percorsi dei file pronti, errori leggibili


class CutoutJob(QRunnable):
    def __init__(self, token: int, tasks: list[CutTask], cancelled: Callable[[], bool]):
        super().__init__()
        self.setAutoDelete(False)
        self.token, self.tasks, self.cancelled = token, tasks, cancelled
        self.signals = _Signals()

    def run(self):
        total = len(self.tasks)
        for n, t in enumerate(self.tasks):
            if self.cancelled():
                break
            self.signals.progress.emit(self.token, n, total)
            try:
                if t.do_cut:
                    k = t.cfg.raw_key()
                    if t.raw_cache.get("key") != k:
                        t.raw_cache.clear()
                        t.raw_cache["img"] = compute_raw_cutout(load_image(t.path), t.cfg)
                        t.raw_cache["key"] = k
                    final = postprocess(t.raw_cache["img"], t.cfg)
                else:
                    final = _downscale(load_image(t.path), t.cfg.max_side)
                self.signals.item_ready.emit(self.token, t.item_id, t.final_key, final, "")
            except Exception as e:  # noqa: BLE001 - mostrato all'utente
                traceback.print_exc()
                self.signals.item_ready.emit(self.token, t.item_id, t.final_key, None, str(e) or type(e).__name__)
        self.signals.progress.emit(self.token, total, total)
        self.signals.finished.emit(self.token)


class PostJob(QRunnable):
    """Rifinitura veloce (bordi, macchie, contorno…) dello scontorno grezzo già in memoria: anteprima in tempo reale."""

    def __init__(self, token: int, tasks: list[PostTask], cancelled: Callable[[], bool]):
        super().__init__()
        self.setAutoDelete(False)
        self.token, self.tasks, self.cancelled = token, tasks, cancelled
        self.signals = _Signals()

    def run(self):
        for t in self.tasks:
            if self.cancelled():
                break
            raw = t.raw_cache.get("img")
            if raw is None or t.raw_cache.get("key") != t.cfg.raw_key():
                continue  # serve prima lo scontorno lento
            try:
                self.signals.item_ready.emit(self.token, t.item_id, t.key, postprocess(raw, t.cfg), "")
            except Exception as e:  # noqa: BLE001 - mostrato all'utente
                traceback.print_exc()
                self.signals.item_ready.emit(self.token, t.item_id, t.key, None, str(e) or type(e).__name__)
        self.signals.finished.emit(self.token)


class SheetJob(QRunnable):
    def __init__(self, token: int, entries: list[Entry], cfg: LayoutSettings, cache: dict,
                 cancelled: Callable[[], bool], item_ids: list[int] | None = None):
        super().__init__()
        self.setAutoDelete(False)
        self.token, self.entries, self.cfg, self.cache, self.cancelled = token, entries, cfg, cache, cancelled
        self.item_ids = item_ids or []  # id dell'elemento dell'elenco per ogni Entry (per il clic sull'anteprima)
        self.signals = _Signals()

    def run(self):
        if self.cancelled():
            self.signals.finished.emit(self.token)
            return
        try:
            if len(self.cache) > 300:
                self.cache.clear()
            sheets = build_sheets(self.entries, self.cfg, self.cfg.dpi_preview, self.cache)
            pages = []
            for i in range(len(sheets.pages)):
                im: Image.Image = render_page(sheets, i)
                pages.append((im.width, im.height, im.tobytes()))
            result = {
                "pages": pages,
                "count": sum(len(p) for p in sheets.pages),
                "reduced": sheets.reduced,
                "page_wh": sheets.page_wh,
                # per pagina: (id elemento, x, y, w, h in mm): una voce per ogni copia stampata
                "placements": [[(self.item_ids[p.entry] if p.entry < len(self.item_ids) else -1, p.x, p.y, p.w, p.h)
                                for p in page] for page in sheets.pages],
            }
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            result = {"pages": [], "count": 0, "reduced": [], "error": str(e)}
        self.signals.sheets_ready.emit(self.token, result)
        self.signals.finished.emit(self.token)


class FetchJob(QRunnable):
    """Scarica i link (e raccoglie file/cartelle) fuori dal thread della finestra."""

    def __init__(self, items: list[str], dest_dir: str):
        super().__init__()
        self.setAutoDelete(False)
        self.items, self.dest_dir = items, dest_dir
        self.signals = _Signals()

    def run(self):
        from ..sources import resolve_inputs

        try:
            paths, errors = resolve_inputs(self.items, self.dest_dir)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            paths, errors = [], [str(e) or type(e).__name__]
        self.signals.fetched.emit(paths, errors)
        self.signals.finished.emit(None)


class ExportJob(QRunnable):
    def __init__(self, entries: list[Entry], cfg: LayoutSettings, path: str):
        super().__init__()
        self.setAutoDelete(False)
        self.entries, self.cfg, self.path = entries, cfg, path
        self.signals = _Signals()

    def run(self):
        try:
            sheets = build_sheets(self.entries, self.cfg, self.cfg.dpi_pdf)
            pages = write_pdf(sheets, self.path)
            self.signals.export_done.emit(self.path, pages, "")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.signals.export_done.emit(self.path, 0, str(e) or type(e).__name__)
        self.signals.finished.emit(None)
