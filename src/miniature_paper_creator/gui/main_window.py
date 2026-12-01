"""Finestra principale: elenco miniature a schede, controllo scontorno, anteprima fogli, impostazioni."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QFontMetrics, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QTabWidget,
                               QToolBar, QToolButton, QVBoxLayout, QWidget)

from ..cutout import collect_images
from ..layout import Entry
from ..settings import DEFAULT_SIZE_LABEL, SIZE_CLASSES, AppSettings
from .icons import icon, pixmap
from .item_panel import ItemCutoutPanel
from .settings_panel import SettingsPanel
from .widgets import CompareView, PagePreview, pil_to_qimage
from .workers import CutoutJob, CutTask, ExportJob, SheetJob

_ids = itertools.count(1)
CARD_HEIGHT = 92


@dataclass
class Item:
    path: Path
    copies: int = 1
    size_label: str = DEFAULT_SIZE_LABEL
    do_cut: bool = True
    id: int = field(default_factory=lambda: next(_ids))
    final: Image.Image | None = None
    final_key: tuple | None = None
    version: int = 0
    error: str = ""
    raw_cache: dict = field(default_factory=dict)
    overrides: dict = field(default_factory=dict)  # impostazioni di scontorno solo per questa immagine


def _load_scaled(path: Path, max_side: int) -> QPixmap:
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    sz = r.size()
    if sz.isValid() and max(sz.width(), sz.height()) > max_side:
        sz.scale(max_side, max_side, Qt.KeepAspectRatio)
        r.setScaledSize(sz)
    return QPixmap.fromImage(r.read())


class ItemCard(QFrame):
    """Una riga dell'elenco: anteprima, nome, quante copie, che taglia, stato."""

    def __init__(self, item: Item, window: "MainWindow"):
        super().__init__()
        self.item = item
        self.win = window
        self.setToolTip(str(item.path))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)

        self.thumb = QLabel()
        self.thumb.setFixedSize(72, 72)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("background: rgba(128,128,128,40); border-radius: 6px;")
        self.set_thumb(_load_scaled(item.path, 144))
        lay.addWidget(self.thumb)

        mid = QVBoxLayout()
        mid.setSpacing(4)
        self.name = QLabel()
        self.name.setStyleSheet("font-weight: bold;")
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._full_name = item.path.name
        self.name.setText(self._full_name)
        mid.addWidget(self.name)

        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(QLabel("Copie:"))
        self.minus = QToolButton()
        self.minus.setIcon(icon("minus"))
        self.minus.setToolTip("Una copia in meno")
        self.value = QSpinBox(minimum=0, maximum=99, value=item.copies)
        self.value.setButtonSymbols(QSpinBox.NoButtons)
        self.value.setAlignment(Qt.AlignCenter)
        self.value.setFixedWidth(40)
        self.value.setToolTip("Quante miniature uguali stampare (0 = non stampare)")
        self.plus = QToolButton()
        self.plus.setIcon(icon("plus"))
        self.plus.setToolTip("Una copia in più")
        for b in (self.minus, self.plus):
            b.setAutoRaise(False)
        self.minus.clicked.connect(lambda: self.value.setValue(self.value.value() - 1))
        self.plus.clicked.connect(lambda: self.value.setValue(self.value.value() + 1))
        row.addWidget(self.minus)
        row.addWidget(self.value)
        row.addWidget(self.plus)
        row.addStretch(1)
        mid.addLayout(row)

        self.size = QComboBox()
        for label in SIZE_CLASSES:
            self.size.addItem(label)
        self.size.setCurrentText(item.size_label)
        self.size.setToolTip("Taglia della creatura: decide quanti quadretti occupa la miniatura sulla mappa")
        mid.addWidget(self.size)
        lay.addLayout(mid, 1)

        right = QVBoxLayout()
        top = QHBoxLayout()
        top.setSpacing(0)
        self.recalc = QToolButton()
        self.recalc.setIcon(icon("refresh"))
        self.recalc.setToolTip("Ricalcola lo scontorno di questa immagine")
        self.recalc.setAutoRaise(True)
        self.remove = QToolButton()
        self.remove.setIcon(icon("x"))
        self.remove.setToolTip("Togli dall'elenco")
        self.remove.setAutoRaise(True)
        top.addWidget(self.recalc)
        top.addWidget(self.remove)
        right.addLayout(top)
        right.addStretch(1)
        bottom = QHBoxLayout()
        bottom.setSpacing(2)
        self.custom = QLabel()
        self.custom.setFixedSize(20, 20)
        self.custom.setPixmap(pixmap("sliders", 16, "#3b82c4"))
        self.custom.setToolTip("Scontorno con impostazioni personalizzate per questa immagine")
        self.custom.setVisible(False)
        self.status = QLabel()
        self.status.setFixedSize(22, 22)
        bottom.addWidget(self.custom)
        bottom.addWidget(self.status)
        right.addLayout(bottom)
        lay.addLayout(right)

        self.value.valueChanged.connect(self._copies)
        self.size.currentTextChanged.connect(self._size)
        self.remove.clicked.connect(lambda: window.remove_item(item))
        self.recalc.clicked.connect(lambda: window.recompute_item(item))
        self.set_state("pending")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        width = max(40, self.name.width())
        self.name.setText(QFontMetrics(self.name.font()).elidedText(self._full_name, Qt.ElideMiddle, width))

    def set_thumb(self, pm: QPixmap):
        self.thumb.setPixmap(pm.scaled(self.thumb.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def set_custom(self, on: bool):
        self.custom.setVisible(on)

    def set_state(self, state: str, tip: str = ""):
        if state == "ready":
            self.status.setPixmap(pixmap("check", 18, "#2e9e5b"))
            self.status.setToolTip("Scontorno pronto")
        elif state == "error":
            self.status.setPixmap(pixmap("alert", 18, "#d9534f"))
            self.status.setToolTip(f"Errore: {tip}")
        else:
            self.status.setPixmap(pixmap("refresh", 18, "#999999"))
            self.status.setToolTip("Scontorno in corso…")

    def _copies(self, v: int):
        self.setEnabled(True)
        self.name.setStyleSheet("font-weight: bold;" + ("color: gray;" if v == 0 else ""))
        self.win.set_item(self.item, "copies", v)

    def _size(self, v: str):
        self.win.set_item(self.item, "size_label", v)


class MainWindow(QMainWindow):
    def __init__(self, settings: AppSettings):
        super().__init__()
        self.setWindowTitle("Miniature Paper Creator")
        self.resize(1400, 860)
        self.setAcceptDrops(True)
        self.s = settings
        self.items: list[Item] = []
        self.cards: dict[int, ItemCard] = {}
        self._jobs: set = set()
        self._cut_token = 0
        self._sheet_token = 0
        self._standee_cache: dict = {}

        self.cut_pool = QThreadPool()
        self.cut_pool.setMaxThreadCount(1)
        self.sheet_pool = QThreadPool()
        self.sheet_pool.setMaxThreadCount(1)

        self._build_ui()

        self.cut_timer = QTimer(singleShot=True, interval=900)
        self.cut_timer.timeout.connect(self.start_cutouts)
        self.sheet_timer = QTimer(singleShot=True, interval=250)
        self.sheet_timer.timeout.connect(self.refresh_sheets)

        self.panel.cutout_changed.connect(self._on_cutout_settings)
        self.panel.layout_changed.connect(self.sheet_timer.start)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        tb = QToolBar("Principale")
        tb.setMovable(False)
        tb.setIconSize(QSize(26, 26))
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.addToolBar(tb)

        def act(text, ic, slot, tip=""):
            a = QAction(icon(ic), text, self)
            a.setToolTip(tip or text)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("Aggiungi\nimmagini", "image", self.add_files_dialog, "Scegli una o più immagini")
        act("Aggiungi\ncartella", "folder", self.add_folder_dialog, "Aggiungi tutte le immagini di una cartella")
        act("Svuota\nelenco", "trash", self.clear_all, "Togli tutte le miniature dall'elenco")
        act("Ricalcola\nscontorni", "refresh", self.recompute_all, "Rifai lo scontorno di tutte le immagini")
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.settings_action = QAction(icon("sliders"), "Impostazioni", self)
        self.settings_action.setCheckable(True)
        self.settings_action.setChecked(True)
        self.settings_action.setToolTip("Mostra o nascondi il pannello delle impostazioni")
        tb.addAction(self.settings_action)
        tb.addSeparator()
        self.export_btn = QPushButton(" Esporta PDF")
        self.export_btn.setIcon(icon("download", "#ffffff"))
        self.export_btn.setIconSize(QSize(20, 20))
        self.export_btn.setToolTip("Crea il PDF da stampare (stampa al 100%)")
        self.export_btn.setStyleSheet(
            "QPushButton { background: #2e7d5b; color: white; font-weight: bold; padding: 9px 18px; border-radius: 6px; }"
            "QPushButton:hover { background: #38906b; } QPushButton:disabled { background: #888; }")
        self.export_btn.clicked.connect(self.export_pdf)
        tb.addWidget(self.export_btn)

        # ---- sinistra: elenco (o schermata vuota)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 0, 6)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_empty_state())
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setSpacing(2)
        self.list.itemSelectionChanged.connect(self._on_selection)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._card_menu)
        self.stack.addWidget(self.list)
        ll.addWidget(self.stack, 1)
        ll.addWidget(self._build_bulk_box())

        # ---- centro
        self.compare = CompareView()
        self.item_panel = ItemCutoutPanel()
        self.item_panel.changed.connect(self._on_item_param)
        self.item_panel.reset_requested.connect(self._reset_item_overrides)
        self.item_panel.recompute_requested.connect(
            lambda: self._selected_item() and self.recompute_item(self._selected_item()))
        cut_tab = QWidget()
        ct = QVBoxLayout(cut_tab)
        ct.setContentsMargins(0, 0, 0, 0)
        ct.addWidget(self.compare, 1)
        ct.addWidget(self.item_panel)
        self.sheet = PagePreview()
        self.tabs = QTabWidget()
        self.tabs.addTab(cut_tab, icon("scissors"), "1 · Controlla lo scontorno")
        self.tabs.addTab(self.sheet, icon("file"), "2 · Anteprima dei fogli")
        self.tabs.setIconSize(QSize(18, 18))

        self.panel = SettingsPanel(self.s)

        self.split = QSplitter()
        self.split.setChildrenCollapsible(False)  # i pannelli non "spariscono" trascinando
        left.setMinimumWidth(340)
        self.tabs.setMinimumWidth(380)
        self.split.addWidget(left)
        self.split.addWidget(self.tabs)
        self.split.addWidget(self.panel)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 5)
        self.split.setStretchFactor(2, 2)
        self.split.setSizes([400, 640, 340])
        self.setCentralWidget(self.split)
        self.settings_action.toggled.connect(self.panel.setVisible)

        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().showMessage("Il PDF va stampato al 100% (dimensione reale).")

    def _build_empty_state(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignCenter)
        ic = QLabel()
        ic.setPixmap(pixmap("upload", 72, "#8a8a8a"))
        ic.setAlignment(Qt.AlignCenter)
        title = QLabel("Trascina qui le immagini\no intere cartelle")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        sub = QLabel("Anche con lo sfondo: lo toglie in automatico.\nPNG, JPG, WEBP…")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet("color: gray;")
        b1 = QPushButton(" Scegli immagini…")
        b1.setIcon(icon("image"))
        b1.clicked.connect(self.add_files_dialog)
        b2 = QPushButton(" Scegli una cartella…")
        b2.setIcon(icon("folder"))
        b2.clicked.connect(self.add_folder_dialog)
        for wd in (ic, title, sub):
            lay.addWidget(wd)
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setAlignment(Qt.AlignCenter)
        row.addWidget(b1)
        row.addWidget(b2)
        lay.addLayout(row)
        w.setStyleSheet("")
        return w

    def _build_bulk_box(self) -> QGroupBox:
        box = QGroupBox("Imposta tutte le miniature insieme")
        lay = QVBoxLayout(box)
        hint = QLabel("Scegli quante copie e che taglia, poi premi «Applica a tutte».")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        lay.addWidget(hint)
        row = QHBoxLayout()
        row.addWidget(QLabel("Copie di ognuna:"))
        self.bulk_copies = QSpinBox(minimum=0, maximum=99, value=1)
        row.addWidget(self.bulk_copies)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Taglia:"))
        self.bulk_size = QComboBox()
        for label in SIZE_CLASSES:
            self.bulk_size.addItem(label)
        self.bulk_size.setCurrentText(DEFAULT_SIZE_LABEL)
        row.addWidget(self.bulk_size, 1)
        lay.addLayout(row)
        apply = QPushButton(" Applica a tutte")
        apply.setIcon(icon("check"))
        apply.clicked.connect(self.apply_bulk)
        lay.addWidget(apply)
        self.bulk_box = box
        box.setVisible(False)
        return box

    # ------------------------------------------------------------ gestione elenco
    def add_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Scegli le immagini", "",
                                                "Immagini (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.gif)")
        self.add_paths(files)

    def add_folder_dialog(self):
        d = QFileDialog.getExistingDirectory(self, "Scegli una cartella di immagini")
        if d:
            self.add_paths([d])

    def add_paths(self, paths):
        known = {it.path for it in self.items}
        new = [p for p in collect_images(paths) if p not in known]
        for p in new:
            it = Item(p)
            self.items.append(it)
            self._add_card(it)
        if new:
            self._update_empty_state()
            self.start_cutouts()
            if not self.list.selectedItems():
                self.list.setCurrentRow(0)

    def _add_card(self, it: Item):
        card = ItemCard(it, self)
        self.cards[it.id] = card
        li = QListWidgetItem()
        li.setSizeHint(QSize(100, CARD_HEIGHT))
        li.setData(Qt.UserRole, it.id)
        self.list.addItem(li)
        self.list.setItemWidget(li, card)

    def _update_empty_state(self):
        self.stack.setCurrentIndex(1 if self.items else 0)
        self.bulk_box.setVisible(bool(self.items))

    def _row_of(self, it: Item) -> int:
        return self.items.index(it)

    def set_item(self, it: Item, attr: str, value):
        setattr(it, attr, value)
        self.sheet_timer.start()

    def _card_menu(self, pos):
        li = self.list.itemAt(pos)
        if li is None:
            return
        it = next(i for i in self.items if i.id == li.data(Qt.UserRole))
        m = QMenu(self)
        a = m.addAction("Non scontornare questa immagine (è già pronta)")
        a.setCheckable(True)
        a.setChecked(not it.do_cut)
        m.addAction(icon("x"), "Togli dall'elenco", lambda: self.remove_item(it))
        chosen = m.exec(self.list.viewport().mapToGlobal(pos))
        if chosen is a:
            it.do_cut = not a.isChecked()
            it.final_key = None
            self.start_cutouts()

    def remove_item(self, it: Item):
        row = self._row_of(it)
        self.list.takeItem(row)
        self.cards.pop(it.id, None)
        del self.items[row]
        self._update_empty_state()
        self.update_compare()
        self.sheet_timer.start()

    def clear_all(self):
        self._cut_token += 1
        self.items.clear()
        self.cards.clear()
        self.list.clear()
        self._update_empty_state()
        self.update_compare()
        self.sheet_timer.start()

    def apply_bulk(self):
        for it in self.items:
            card = self.cards[it.id]
            card.value.setValue(self.bulk_copies.value())
            card.size.setCurrentText(self.bulk_size.currentText())

    # -------------------------------------------------------------- scontorno
    def effective_cfg(self, it: Item):
        """Impostazioni globali + quelle personalizzate di questa immagine."""
        return replace(self.s.cutout, **it.overrides) if it.overrides else self.s.cutout

    def _final_key(self, it: Item) -> tuple:
        return (self.effective_cfg(it).key(), it.do_cut)

    def _on_cutout_settings(self):
        self.cut_timer.start()  # attende che l'utente finisca di muovere i valori
        self._refresh_item_panel()

    def _on_selection(self):
        self.update_compare()
        self._refresh_item_panel()

    def _refresh_item_panel(self):
        it = self._selected_item()
        if it is None:
            self.item_panel.set_item(None, None, {})
        else:
            self.item_panel.set_item(it.path.name, self.effective_cfg(it), it.overrides)

    def _on_item_param(self, name: str, value):
        it = self._selected_item()
        if it is None:
            return
        it.overrides[name] = value
        self.cards[it.id].set_custom(True)
        self._refresh_item_panel()
        self.cards[it.id].set_state("pending")
        self.cut_timer.start()  # ricalcola solo le immagini con impostazioni cambiate

    def _reset_item_overrides(self):
        it = self._selected_item()
        if it is None or not it.overrides:
            return
        it.overrides.clear()
        self.cards[it.id].set_custom(False)
        self._refresh_item_panel()
        self.cut_timer.start()

    def recompute_item(self, it: Item):
        it.final_key = None
        it.raw_cache.clear()
        self.start_cutouts()

    def recompute_all(self):
        for it in self.items:
            it.final_key = None
            it.raw_cache.clear()
        self.start_cutouts()

    def start_cutouts(self):
        self.cut_timer.stop()
        self._cut_token += 1
        token = self._cut_token
        stale = [it for it in self.items if it.final_key != self._final_key(it)]
        tasks = [CutTask(it.id, str(it.path), it.raw_cache, it.do_cut, self._final_key(it), self.effective_cfg(it))
                 for it in stale]
        for it in stale:
            self.cards[it.id].set_state("pending")
        if not tasks:
            self.sheet_timer.start()
            return
        job = CutoutJob(token, tasks, lambda: token != self._cut_token)
        job.signals.item_ready.connect(self._on_item_ready)
        job.signals.progress.connect(self._on_progress)
        job.signals.finished.connect(lambda _t, j=job: self._jobs.discard(j))
        self._jobs.add(job)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(tasks))
        self.progress.setValue(0)
        self.statusBar().showMessage("Scontorno in corso… (la prima volta scarica il modello AI)")
        self.cut_pool.start(job)

    def _on_progress(self, token: int, done: int, total: int):
        if token != self._cut_token:
            return
        self.progress.setValue(done)
        if done >= total:
            self.progress.setVisible(False)
            self.statusBar().showMessage("Scontorno completato.", 5000)

    def _on_item_ready(self, token: int, item_id: int, final_key, final, error: str):
        if token != self._cut_token:
            return
        it = next((i for i in self.items if i.id == item_id), None)
        if it is None:
            return
        it.error = error
        it.final, it.final_key = final, final_key  # in caso di errore niente ritentativi automatici
        card = self.cards[it.id]
        if final is not None:
            it.version += 1
            card.set_thumb(QPixmap.fromImage(pil_to_qimage(final)))
            card.set_state("ready")
        else:
            card.set_state("error", error)
        self.sheet_timer.start()
        if self._selected_item() is it:
            self.update_compare()

    # ------------------------------------------------------------ anteprima
    def _selected_item(self) -> Item | None:
        sel = self.list.selectedItems()
        if not sel:
            return None
        iid = sel[0].data(Qt.UserRole)
        return next((i for i in self.items if i.id == iid), None)

    def update_compare(self):
        it = self._selected_item()
        if it is None:
            self.compare.show_item(None, None, "Seleziona una miniatura nell'elenco\nper controllare lo scontorno")
            return
        orig = _load_scaled(it.path, 1600)
        if it.error:
            self.compare.show_item(orig, None, f"Errore: {it.error}")
        elif it.final is None:
            self.compare.show_item(orig, None, "Elaborazione in corso…")
        else:
            self.compare.show_item(orig, pil_to_qimage(it.final), "")

    def entries(self) -> list[Entry]:
        return [Entry(it.final, SIZE_CLASSES[it.size_label], it.copies, it.path.stem, key=(it.id, it.version))
                for it in self.items if it.final is not None and it.copies > 0]

    def refresh_sheets(self):
        self._sheet_token += 1
        token = self._sheet_token
        job = SheetJob(token, self.entries(), self.s.layout, self._standee_cache, lambda: token != self._sheet_token)
        job.signals.sheets_ready.connect(self._on_sheets_ready)
        job.signals.finished.connect(lambda _t, j=job: self._jobs.discard(j))
        self._jobs.add(job)
        self.sheet_pool.start(job)

    def _on_sheets_ready(self, token: int, result: dict):
        if token != self._sheet_token:
            return
        pages = [QImage(data, w, h, 3 * w, QImage.Format_RGB888).copy() for w, h, data in result["pages"]]
        pending = sum(1 for it in self.items if it.final is None and not it.error)
        info = f"{result['count']} miniature su {len(pages)} foglio/i · {self.s.layout.page}"
        if pending:
            info += f" · {pending} ancora in elaborazione"
        if result.get("error"):
            info = f"Errore: {result['error']}"
        if result["reduced"]:
            info += "\nRimpicciolite per stare nel foglio: " + ", ".join(sorted(set(result["reduced"])))
        self.sheet.set_pages(pages, info)

    # ---------------------------------------------------------------- export
    def export_pdf(self):
        if not self.items:
            QMessageBox.information(self, "Nessuna immagine", "Aggiungi prima qualche immagine.")
            return
        if any(it.final is None and not it.error for it in self.items):
            QMessageBox.information(self, "Attendi", "Lo scontorno è ancora in corso: riprova tra poco.")
            return
        entries = self.entries()
        if not entries:
            QMessageBox.warning(self, "Niente da stampare", "Nessuna miniatura pronta (controlla copie ed errori).")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Salva PDF", str(Path.home() / "miniature.pdf"), "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        job = ExportJob(entries, self.s.layout, path)
        job.signals.export_done.connect(self._on_export_done)
        job.signals.finished.connect(lambda _t, j=job: self._jobs.discard(j))
        self._jobs.add(job)
        self.export_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.statusBar().showMessage("Creo il PDF…")
        QThreadPool.globalInstance().start(job)

    def _on_export_done(self, path: str, pages: int, error: str):
        self.export_btn.setEnabled(True)
        self.progress.setVisible(False)
        if error:
            QMessageBox.critical(self, "Errore", f"Impossibile creare il PDF:\n{error}")
            self.statusBar().showMessage("Esportazione fallita.", 5000)
            return
        self.statusBar().showMessage(f"PDF salvato: {path} ({pages} pagina/e)", 10000)
        box = QMessageBox(self)
        box.setWindowTitle("PDF creato")
        box.setText(f"Creato {Path(path).name}: {pages} pagina/e.\nStampa al 100% (dimensione reale), senza «adatta alla pagina».")
        open_btn = box.addButton("Apri PDF", QMessageBox.AcceptRole)
        box.addButton("Chiudi", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ---------------------------------------------------------- drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def closeEvent(self, e):
        self._cut_token += 1
        self._sheet_token += 1
        self.cut_pool.waitForDone(3000)
        super().closeEvent(e)
