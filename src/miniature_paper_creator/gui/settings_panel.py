"""Pannello dei parametri: poche scelte in vista, il resto in «Impostazioni avanzate»."""
from __future__ import annotations

from dataclasses import fields

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ..settings import CUTOUT_MODELS, PAGE_SIZES_MM, AppSettings, CutoutSettings, LayoutSettings
from .icons import icon
from .widgets import CollapsibleBox


class SettingsPanel(QScrollArea):
    cutout_changed = Signal()
    layout_changed = Signal()

    def __init__(self, settings: AppSettings):
        super().__init__()
        self.s = settings
        self._refreshers: list = []
        self.setWidgetResizable(True)
        self.setMinimumWidth(320)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        col = QVBoxLayout(body)

        c, l = settings.cutout, settings.layout
        ce, le = self.cutout_changed, self.layout_changed

        # ---------------- impostazioni di base
        _, f = self._group("Miniatura", col)
        self._spin(f, "Quadretto della mappa", l, "cell_mm", 10, 60, le, decimals=1, step=0.5, suffix=" mm",
                   tip="Lato di un quadretto della tua mappa: 25,4 mm = 1 pollice (standard D&D), 30 mm per mappe più grandi.")
        self._spin(f, "Altezza della figura", l, "max_height_cells", 0.5, 4, le, decimals=2, step=0.1, suffix=" quadretti",
                   tip="Altezza delle figure, in quadretti (per una creatura Media): a pari taglia sono alte uguali. Una figura "
                       "molto larga si riduce comunque per non superare la larghezza della base (quadretto × taglia). "
                       "Con «Entra nella base» i piedi devono stare al centro e la figura dentro la linguetta.")
        self._check(f, "Fronte + retro (da piegare)", l, "two_sided", le,
                    "Stampa anche il retro speculare: si piega a metà sulla linea tratteggiata.")

        _, f = self._group("Foglio", col)
        self._combo(f, "Formato carta", l, "page", [(k, k) for k in PAGE_SIZES_MM], le)
        tw = self._spin(f, "Larghezza linguetta", l, "tab_width_mm", 0, 60, le, decimals=1, step=0.5, suffix=" mm",
                        tip="Larghezza della linguetta che entra nella base. «Come la base» = larga quanto la base "
                            "(si adatta alla taglia); un valore più piccolo non supera mai la base.")
        tw.setSpecialValueText("Come la base")
        self._spin(f, "Altezza linguetta", l, "tab_mm", 2, 20, le, decimals=1, step=0.5, suffix=" mm",
                   tip="Parte bassa che entra nella base con fessura.")

        _, f = self._group("1 · Rimozione sfondo", col)
        self._combo(f, "Qualità", c, "model", [(k, v) for k, v in CUTOUT_MODELS.items()], ce,
                    "Il modello AI che trova il soggetto. Il primo uso scarica il modello (una tantum). "
                    "Dopo un cambio premi «Scontorna».")

        _, f = self._group("2 · Ritocco del ritaglio", col)
        self._spin(f, "Pulisci bordi", c, "edge_shrink", -10, 40, ce, suffix=" px",
                   tip="0 = nessuna modifica. 1–3 stringe il contorno e toglie gli aloni dello sfondo. Valori negativi lo allargano.")
        self._check(f, "Sagoma piena (chiudi buchi e fessure)", c, "close_gaps", ce,
                    "Chiude le fessure strette (es. tra le gambe) e salta i buchi interni, così la linea di taglio è "
                    "un solo contorno facile da ritagliare. Disattivala se usi un plotter o strumenti di taglio "
                    "specializzati. Si può cambiare anche per singola miniatura.")

        # ---------------- avanzate
        adv = CollapsibleBox("Impostazioni avanzate")
        col.addWidget(adv)
        _, f = self._group("Sagoma", adv.body_layout)
        self._check(f, "Entra nella base (rimpicciolisce le figure sbilanciate)", l, "fit_to_base", le,
                    "I piedi stanno al centro della linguetta; con questa opzione la figura viene rimpicciolita finché "
                    "sta tutta nella larghezza della linguetta, così non pende da un lato. Si può cambiare anche "
                    "per singola miniatura.")
        self._spin(f, "Bordo bianco di taglio", l, "cut_margin_mm", 0, 5, le, decimals=1, step=0.5, suffix=" mm",
                   tip="Margine bianco attorno alla figura: nasconde eventuali aloni.")
        self.close_mm = self._spin(f, "Soglia fessure (sagoma piena)", l, "close_gaps_mm", 0.5, 6, le, decimals=1,
                                   step=0.5, suffix=" mm",
                                   tip="Con la sagoma piena attiva si chiudono le fessure più strette del doppio di "
                                       "questo valore. Se la sagoma piena è spenta per tutte le miniature non ha effetto.")
        self._check(f, "Linea di taglio", l, "cut_line", le)
        self._check(f, "Linea di piega", l, "fold_line", le)

        _, f = self._group("Impaginazione", adv.body_layout)
        self._spin(f, "Margine del foglio", l, "page_margin", 0, 30, le, decimals=1, step=1, suffix=" mm")
        self._spin(f, "Spazio tra le sagome", l, "gap", 0, 20, le, decimals=1, step=0.5, suffix=" mm")
        self._check(f, "Riordina per risparmiare carta", l, "optimize_space", le)
        self._spin(f, "Qualità di stampa", l, "dpi_pdf", 150, 600, le, step=50, suffix=" dpi")

        _, f = self._group("Rimozione sfondo avanzata", adv.body_layout)
        self._check(f, "Salta le immagini già trasparenti", c, "use_existing_alpha", ce,
                    "Se un PNG ha già lo sfondo trasparente non rifà lo scontorno.")
        self._spin(f, "Risoluzione di lavoro", c, "max_side", 512, 4096, ce, step=128, suffix=" px",
                   tip="Le immagini più grandi vengono ridotte prima dello scontorno: più veloce.")
        self.matting = self._check(f, "Bordi finissimi (lento)", c, "alpha_matting", ce,
                                   "Alpha matting: per capelli e pellicce. Migliora i bordi sfumati ma è molto più lento.")
        self.m_fg = self._spin(f, "   Soglia soggetto", c, "matting_fg_threshold", 0, 255, ce)
        self.m_bg = self._spin(f, "   Soglia sfondo", c, "matting_bg_threshold", 0, 255, ce)
        self.m_er = self._spin(f, "   Erosione", c, "matting_erode", 0, 50, ce)

        _, f = self._group("Ritocco avanzato", adv.body_layout)
        self._spin(f, "Ammorbidisci bordo", c, "smooth", 0, 5, ce, decimals=1, step=0.5, suffix=" px")
        self._spin(f, "Rimuovi macchie piccole", c, "min_blob_pct", 0, 20, ce, decimals=1, step=0.5, suffix=" %",
                   tip="Elimina le macchie isolate più piccole di questa percentuale del soggetto principale.")
        self._check(f, "Riempi i buchi interni", c, "fill_holes", ce,
                    "Se dentro la figura è rimasto un pezzo di sfondo che il modello ha tolto (es. lo spazio chiuso tra braccio e corpo), lo riempie con l'immagine originale. Non chiude le aperture che arrivano al bordo. Non è la linea di taglio: quella la regola «Sagoma piena».")
        self._check(f, "Togli il contorno dell'illustrazione", c, "strip_outline", ce,
                    "Per immagini con un bordo chiaro/colorato disegnato attorno al soggetto (stile adesivo).")
        self._spin(f, "   Spessore massimo", c, "strip_outline_px", 1, 60, ce, suffix=" px",
                   tip="Quanti pixel di contorno togliere al massimo.")
        self._spin(f, "   Tolleranza colore", c, "strip_outline_tol", 5, 120, ce,
                   tip="Più alta = toglie anche pixel di colore più diverso dal contorno.")

        reset = QPushButton(" Ripristina valori predefiniti")
        reset.setIcon(icon("refresh"))
        reset.clicked.connect(self.reset)
        col.addWidget(reset)
        col.addStretch(1)
        self._update_enabled()

    # ---- costruzione controlli
    def _group(self, title: str, col: QVBoxLayout):
        g = QGroupBox(title)
        f = QFormLayout(g)
        f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        f.setLabelAlignment(Qt.AlignLeft)
        col.addWidget(g)
        return g, f

    def _spin(self, form, label, obj, name, lo, hi, signal, *, decimals=0, step=1, suffix="", tip=""):
        w = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            w.setDecimals(decimals)
        w.setRange(lo, hi)
        w.setSingleStep(step)
        if suffix:
            w.setSuffix(suffix)
        w.setToolTip(tip)
        w.setFocusPolicy(Qt.StrongFocus)
        w.setValue(getattr(obj, name))

        def on(v):
            setattr(obj, name, float(v) if decimals else int(v))
            self._update_enabled()
            signal.emit()

        w.valueChanged.connect(on)
        self._refreshers.append(lambda: (w.blockSignals(True), w.setValue(getattr(obj, name)), w.blockSignals(False)))
        form.addRow(label, w)
        if tip:
            form.labelForField(w).setToolTip(tip)
        return w

    def _check(self, form, label, obj, name, signal, tip=""):
        w = QCheckBox(label)
        w.setToolTip(tip)
        w.setChecked(getattr(obj, name))

        def on(v):
            setattr(obj, name, bool(v))
            self._update_enabled()
            signal.emit()

        w.toggled.connect(on)
        self._refreshers.append(lambda: (w.blockSignals(True), w.setChecked(getattr(obj, name)), w.blockSignals(False)))
        form.addRow(w)
        return w

    def _combo(self, form, label, obj, name, options, signal, tip=""):
        w = QComboBox()
        for value, text in options:
            w.addItem(text, value)
        w.setToolTip(tip)

        def sync():
            w.setCurrentIndex(max(0, w.findData(getattr(obj, name))))

        sync()

        def on(_):
            setattr(obj, name, w.currentData())
            signal.emit()

        w.currentIndexChanged.connect(on)
        self._refreshers.append(lambda: (w.blockSignals(True), sync(), w.blockSignals(False)))
        form.addRow(label, w)
        return w

    def _update_enabled(self):
        on = self.s.cutout.alpha_matting
        for w in (self.m_fg, self.m_bg, self.m_er):
            w.setEnabled(on)
        self.close_mm.setEnabled(self.s.cutout.close_gaps)  # per-miniatura: la soglia vale per quelle con sagoma piena

    def reset(self):
        for obj, cls in ((self.s.cutout, CutoutSettings), (self.s.layout, LayoutSettings)):
            d = cls()
            for fld in fields(cls):
                setattr(obj, fld.name, getattr(d, fld.name))
        self.refresh()
        self.cutout_changed.emit()
        self.layout_changed.emit()

    def refresh(self):
        for r in self._refreshers:
            r()
        self._update_enabled()
