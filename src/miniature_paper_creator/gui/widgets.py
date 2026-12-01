"""Widget di supporto: confronto originale/scontorno e anteprima dei fogli."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .icons import icon


def pil_to_qimage(im: Image.Image) -> QImage:
    im = im.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    return QImage(data, im.width, im.height, 4 * im.width, QImage.Format_RGBA8888).copy()


def _fit(w: int, h: int, box: QRectF) -> QRectF:
    if w <= 0 or h <= 0:
        return QRectF()
    s = min(box.width() / w, box.height() / h)
    rw, rh = w * s, h * s
    return QRectF(box.x() + (box.width() - rw) / 2, box.y() + (box.height() - rh) / 2, rw, rh)


class CompareView(QWidget):
    """Originale a sinistra, a destra la miniatura com'è sul foglio (sfondo bianco, linee di taglio e piega)."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 240)
        self._orig: QPixmap | None = None
        self._cut: QImage | None = None
        self._message = "Qui vedrai l'originale e lo scontorno\ndella miniatura selezionata"

    def show_item(self, orig: QPixmap | None, cut: QImage | None, message: str = ""):
        self._orig, self._cut, self._message = orig, cut, message
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        p.fillRect(self.rect(), pal.window())
        half = self.width() / 2
        title_h = 24
        if self._orig is None:
            p.setPen(pal.placeholderText().color())
            p.drawText(QRectF(self.rect()), Qt.AlignCenter | Qt.TextWordWrap, self._message)
            return
        for i, title in enumerate(("Originale", "Scontornata")):
            col = QRectF(i * half + 10, 10, half - 20, self.height() - 20)
            p.setPen(pal.text().color())
            p.drawText(QRectF(col.x(), col.y(), col.width(), title_h), Qt.AlignCenter, title)
            box = QRectF(col.x(), col.y() + title_h, col.width(), col.height() - title_h)
            src = self._orig if i == 0 else self._cut
            if src is None:
                p.setPen(pal.placeholderText().color())
                p.drawText(box, Qt.AlignCenter | Qt.TextWordWrap, self._message)
                continue
            pad = 14 if i == 1 else 0  # un po' di carta attorno alla sagoma: il tratteggio non tocca il bordo
            r = _fit(src.width(), src.height(), box.adjusted(pad, pad, -pad, -pad))
            paper = r.adjusted(-pad, -pad, pad, pad)
            if i == 1:
                p.fillRect(paper, Qt.white)  # la carta: le parti trasparenti della sagoma restano bianche
            if isinstance(src, QPixmap):
                p.drawPixmap(r, src, QRectF(src.rect()))
            else:
                p.drawImage(r, src)
            p.setPen(pal.mid().color())
            p.drawRect(paper)


class PagePreview(QWidget):
    """Mostra le pagine del foglio, con navigazione."""

    page_changed = Signal(int)
    item_clicked = Signal(int)  # id dell'elemento dell'elenco la cui miniatura è stata cliccata

    def __init__(self):
        super().__init__()
        self._pages: list[QImage] = []
        self._index = 0
        self._info = ""
        self._placements: list = []
        self._page_wh: tuple[float, float] | None = None
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.prev = QToolButton()
        self.prev.setIcon(icon("chevron-left"))
        self.prev.setToolTip("Foglio precedente")
        self.next = QToolButton()
        self.next.setIcon(icon("chevron-right"))
        self.next.setToolTip("Foglio successivo")
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.prev)
        bar.addWidget(self.label, 1)
        bar.addWidget(self.next)
        lay.addLayout(bar)
        self.canvas = _PageCanvas(self._item_at)
        self.canvas.clicked.connect(self.item_clicked)
        lay.addWidget(self.canvas, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.info)
        self.prev.clicked.connect(lambda: self.go(self._index - 1))
        self.next.clicked.connect(lambda: self.go(self._index + 1))
        self._refresh()

    def set_pages(self, pages: list[QImage], info: str = "", placements=None, page_wh=None):
        self._pages = pages
        self._placements = placements or []
        self._page_wh = page_wh
        self._index = min(self._index, max(0, len(pages) - 1))
        self._info = info
        self._refresh()

    def go(self, i: int):
        if self._pages:
            self._index = max(0, min(len(self._pages) - 1, i))
            self._refresh()

    def _refresh(self):
        n = len(self._pages)
        self.label.setText(f"Foglio {self._index + 1} / {n}" if n else "Nessun foglio")
        self.prev.setEnabled(self._index > 0)
        self.next.setEnabled(self._index < n - 1)
        self.canvas.set_image(self._pages[self._index] if n else None)
        self.info.setText(self._info)


    def _item_at(self, fx: float, fy: float) -> int | None:
        """Elemento sotto il punto (frazioni 0-1 della pagina) della pagina mostrata."""
        if not self._page_wh or self._index >= len(self._placements):
            return None
        x, y = fx * self._page_wh[0], fy * self._page_wh[1]
        for iid, px, py, pw, ph in self._placements[self._index]:
            if px <= x <= px + pw and py <= y <= py + ph and iid >= 0:
                return iid
        return None


class _PageCanvas(QWidget):
    clicked = Signal(int)

    def __init__(self, hit_test):
        super().__init__()
        self._img: QImage | None = None
        self._hit = hit_test
        self.setMinimumSize(260, 300)
        self.setMouseTracking(True)

    def _rect(self) -> QRectF:
        if self._img is None:
            return QRectF()
        return _fit(self._img.width(), self._img.height(), QRectF(self.rect()).adjusted(8, 8, -8, -8))

    def _item_under(self, pos) -> int | None:
        r = self._rect()
        if self._img is None or not r.contains(pos.x(), pos.y()):
            return None
        return self._hit((pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height())

    def mouseMoveEvent(self, e):
        over = self._item_under(e.position()) is not None
        self.setCursor(Qt.PointingHandCursor if over else Qt.ArrowCursor)
        self.setToolTip("Clic: controlla lo scontorno di questa miniatura" if over else "")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            iid = self._item_under(e.position())
            if iid is not None:
                self.clicked.emit(iid)

    def set_image(self, img: QImage | None):
        self._img = img
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(90, 90, 95))
        if self._img is None:
            p.setPen(QColor(220, 220, 220))
            p.drawText(self.rect(), Qt.AlignCenter, "L'anteprima del foglio apparirà qui")
            return
        r = self._rect()
        p.fillRect(r.adjusted(3, 3, 3, 3), QColor(0, 0, 0, 70))  # ombra
        p.drawImage(r, self._img)


class CollapsibleBox(QWidget):
    """Sezione richiudibile (usata per le impostazioni avanzate)."""

    def __init__(self, title: str, opened: bool = False):
        super().__init__()
        self.btn = QToolButton()
        self.btn.setText(" " + title)
        self.btn.setCheckable(True)
        self.btn.setChecked(opened)
        self.btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn.setStyleSheet("QToolButton { border: none; font-weight: bold; padding: 6px 2px; }")
        self.btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.body = QWidget()
        self.body.setVisible(opened)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.btn)
        lay.addWidget(self.body)
        self.btn.toggled.connect(self._toggle)
        self._toggle(opened)

    def _toggle(self, on: bool):
        self.btn.setIcon(icon("chevron-down" if on else "chevron-right"))
        self.body.setVisible(on)
