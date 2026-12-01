"""Impostazioni di scontorno della singola immagine selezionata.

Ogni valore parte da quello generale; appena lo si cambia qui diventa «personalizzato» per quell'immagine
(etichetta in grassetto) e non segue più il valore generale. «Usa impostazioni generali» azzera tutto.
Due passi: 1 · scontorno (lento, solo su richiesta) e 2 · rifinitura (veloce, l'anteprima si aggiorna subito).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..settings import CUTOUT_MODELS, CutoutSettings
from .icons import icon
from .widgets import CollapsibleBox


class ItemCutoutPanel(CollapsibleBox):
    changed = Signal(str, object)  # nome campo, nuovo valore
    reset_requested = Signal()
    recompute_requested = Signal()

    def __init__(self):
        super().__init__("Impostazioni di questa immagine", opened=True)
        self._labels: dict[str, QLabel] = {}
        self._widgets: dict[str, QWidget] = {}
        self._busy = False

        box = self.body_layout
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: gray;")
        box.addWidget(self.info)

        # ---- passo 1, lento: il modello AI toglie lo sfondo (parte solo con «Scontorna»)
        slow = QGroupBox("1 · Rimozione sfondo")
        g = QGridLayout(slow)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        model = QComboBox()
        for k, v in CUTOUT_MODELS.items():
            model.addItem(v, k)
        model.setToolTip("Se manca una parte del soggetto (o ne resta troppo) prova un modello più preciso. "
                         "Al primo uso un nuovo modello viene scaricato.")
        self._add(g, 0, 0, "model", "Qualità", model, lambda: model.currentData(), model.currentIndexChanged)
        mat = QCheckBox("Bordi finissimi (lento)")
        mat.setToolTip("Alpha matting: per capelli e pellicce. Molto più lento.")
        self._add(g, 0, 2, "alpha_matting", None, mat, mat.isChecked, mat.toggled, span=2)
        self.recompute_btn = QPushButton(" Scontorna questa immagine")
        self.recompute_btn.setIcon(icon("scissors"))
        self.recompute_btn.setToolTip("Rifà solo lo scontorno di questa immagine (come «Scontorna» nella barra, ma per una sola)")
        self.recompute_btn.clicked.connect(self.recompute_requested)
        g.addWidget(self.recompute_btn, 1, 0, 1, 4)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        box.addWidget(slow)

        # ---- passo 2, veloce: rifinitura del ritaglio, l'anteprima si aggiorna subito
        fast = QGroupBox("2 · Ritocco del ritaglio")
        g = QGridLayout(fast)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        edge = QSpinBox(minimum=-10, maximum=40, suffix=" px")
        edge.setToolTip("Stringe (positivo) o allarga (negativo) il contorno: toglie gli aloni dello sfondo.")
        self._add(g, 0, 0, "edge_shrink", "Pulisci bordi", edge, edge.value, edge.valueChanged)

        smooth = QDoubleSpinBox(minimum=0, maximum=5, singleStep=0.5, decimals=1, suffix=" px")
        self._add(g, 0, 2, "smooth", "Ammorbidisci bordo", smooth, smooth.value, smooth.valueChanged)

        blob = QDoubleSpinBox(minimum=0, maximum=20, singleStep=0.5, decimals=1, suffix=" %")
        blob.setToolTip("Elimina le macchie isolate più piccole di questa percentuale del soggetto principale. "
                        "Metti 0 se perde pezzi staccati (armi, ali…).")
        self._add(g, 1, 0, "min_blob_pct", "Rimuovi macchie piccole", blob, blob.value, blob.valueChanged)

        holes = QCheckBox("Riempi i buchi interni")
        holes.setToolTip("Se dentro la figura è rimasto un pezzo di sfondo che il modello ha tolto (es. lo spazio chiuso tra braccio e corpo), lo riempie con l'immagine originale. Non chiude le aperture che arrivano al bordo. Non è la linea di taglio: quella la regola «Sagoma piena».")
        self._add(g, 1, 2, "fill_holes", None, holes, holes.isChecked, holes.toggled, span=2)
        strip = QCheckBox("Togli il contorno dell'illustrazione")
        strip.setToolTip("Per immagini con un bordo chiaro/colorato disegnato attorno al soggetto (stile adesivo). "
                         "Lo toglie a strati fermandosi dove cambia il colore.")
        self._add(g, 2, 0, "strip_outline", None, strip, strip.isChecked, strip.toggled, span=2)
        thick = QSpinBox(minimum=1, maximum=60, suffix=" px")
        thick.setToolTip("Quanti pixel di contorno togliere al massimo (aumenta se ne resta un po').")
        self._add(g, 2, 2, "strip_outline_px", "Spessore max", thick, thick.value, thick.valueChanged)
        gaps = QCheckBox("Sagoma piena (chiudi buchi e fessure)")
        gaps.setToolTip("La linea di taglio chiude le fessure strette (es. tra le gambe) e salta i buchi interni. "
                        "Spegnila per questa miniatura se vuoi seguire ogni rientranza.")
        self._add(g, 3, 0, "close_gaps", None, gaps, gaps.isChecked, gaps.toggled, span=4)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        box.addWidget(fast)

        row = QHBoxLayout()
        self.reset_btn = QPushButton(" Usa impostazioni generali")
        self.reset_btn.setIcon(icon("x"))
        self.reset_btn.clicked.connect(self.reset_requested)
        row.addWidget(self.reset_btn)
        row.addStretch(1)
        box.addLayout(row)
        self.set_item(None, None, {})

    def _add(self, grid, r, c, field, label, widget, getter, signal, span=1):
        if label:
            lab = QLabel(label)
            grid.addWidget(lab, r, c)
            self._labels[field] = lab
            grid.addWidget(widget, r, c + 1, 1, span)
        else:
            grid.addWidget(widget, r, c, 1, 2)
            self._labels[field] = widget  # le checkbox hanno già la propria etichetta
        self._widgets[field] = widget
        signal.connect(lambda *_a, f=field, g=getter: None if self._busy else self.changed.emit(f, g()))

    def set_item(self, name: str | None, effective: CutoutSettings | None, overrides: dict):
        """Aggiorna i controlli per l'immagine selezionata (None = nessuna selezione)."""
        self._busy = True
        try:
            enabled = effective is not None
            self.body.setEnabled(enabled)
            if not enabled:
                self.info.setText("Seleziona una miniatura nell'elenco per regolare il suo scontorno.")
                return
            for f, w in self._widgets.items():
                v = getattr(effective, f)
                if isinstance(w, QComboBox):
                    w.setCurrentIndex(max(0, w.findData(v)))
                elif isinstance(w, QCheckBox):
                    w.setChecked(bool(v))
                else:
                    w.setValue(v)
                lab = self._labels[f]
                font = lab.font()
                font.setBold(f in overrides)
                lab.setFont(font)
            custom = bool(overrides)
            self.info.setText(
                f"«{name}»: impostazioni personalizzate (in grassetto). Le altre seguono quelle generali."
                if custom else f"«{name}» usa le impostazioni generali. Cambia un valore per personalizzarla.")
            self.reset_btn.setEnabled(custom)
        finally:
            self._busy = False
