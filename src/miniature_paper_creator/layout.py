"""Impaginazione delle sagome sui fogli (shelf packing) e rendering di anteprima."""
from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image

from .settings import PAGE_SIZES_MM, LayoutSettings
from .standee import Standee, build_standee


@dataclass
class Entry:
    """Una miniatura da stampare (con più copie)."""

    cutout: Image.Image
    size_cells: float = 1.0
    copies: int = 1
    name: str = ""
    key: object = None  # identifica il ritaglio per la cache delle sagome
    fit_to_base: bool | None = None  # None = segue l'impostazione generale (LayoutSettings.fit_to_base)
    close_gaps: bool = True  # sagoma piena (già risolta per questa miniatura)


@dataclass
class Placement:
    entry: int
    x: float  # mm dall'angolo in alto a sinistra della pagina
    y: float
    w: float
    h: float


@dataclass
class Sheets:
    page_wh: tuple[float, float]
    pages: list[list[Placement]] = field(default_factory=list)
    standees: list[Standee] = field(default_factory=list)  # uno per Entry
    reduced: list[str] = field(default_factory=list)  # nomi delle miniature rimpicciolite


def page_size_mm(cfg: LayoutSettings) -> tuple[float, float]:
    return PAGE_SIZES_MM.get(cfg.page, PAGE_SIZES_MM["A4"])


@dataclass
class _Shelf:
    y: float
    h: float
    x: float


def pack(sizes: list[tuple[float, float]], page_wh: tuple[float, float], margin: float, gap: float,
         optimize: bool = True) -> list[list[tuple[int, float, float]]]:
    """Dispone rettangoli (w, h) in pagine. Restituisce, per pagina, [(indice, x, y)]."""
    left, top = margin, margin
    right, bottom = page_wh[0] - margin, page_wh[1] - margin
    order = list(range(len(sizes)))
    if optimize:
        order.sort(key=lambda i: -sizes[i][1])  # stabile: a parità di altezza resta l'ordine dato

    pages: list[list[tuple[int, float, float]]] = []
    shelves: list[list[_Shelf]] = []

    def try_place(pi: int, i: int) -> bool:
        w, h = sizes[i]
        for si, sh in enumerate(shelves[pi]):
            is_last = si == len(shelves[pi]) - 1
            fits_h = h <= sh.h + 1e-6 or (is_last and sh.y + h <= bottom + 1e-6)
            if fits_h and sh.x + w <= right + 1e-6:
                pages[pi].append((i, sh.x, sh.y))
                sh.x += w + gap
                sh.h = max(sh.h, h)
                return True
        y = top if not shelves[pi] else shelves[pi][-1].y + shelves[pi][-1].h + gap
        if y + h <= bottom + 1e-6 and left + w <= right + 1e-6:
            shelves[pi].append(_Shelf(y, h, left + w + gap))
            pages[pi].append((i, left, y))
            return True
        return False

    for i in order:
        candidates = range(len(pages)) if optimize else ([len(pages) - 1] if pages else [])
        if not any(try_place(pi, i) for pi in candidates):
            pages.append([])
            shelves.append([])
            if not try_place(len(pages) - 1, i):  # non entra nemmeno in una pagina vuota: forza
                w, h = sizes[i]
                pages[-1].append((i, left, top))
                shelves[-1].append(_Shelf(top, h, left + w + gap))
    return pages


def standee_for_entry(e: Entry, cfg: LayoutSettings, dpi: int, standee_cache: dict | None = None) -> Standee:
    """Sagoma di una miniatura, esattamente come finisce sul foglio. `standee_cache` (opzionale) evita ricalcoli."""
    fit = cfg.fit_to_base if e.fit_to_base is None else e.fit_to_base
    key = (e.key if e.key is not None else id(e.cutout), e.size_cells, cfg.key(), dpi, fit, e.close_gaps)
    st = standee_cache.get(key) if standee_cache is not None else None
    if st is None:
        st = build_standee(e.cutout, e.size_cells, cfg, dpi, page_size_mm(cfg), fit, e.close_gaps)
        if standee_cache is not None:
            standee_cache[key] = st
    return st


def build_sheets(entries: list[Entry], cfg: LayoutSettings, dpi: int | None = None,
                 standee_cache: dict | None = None) -> Sheets:
    """Costruisce le sagome e le impagina. `standee_cache` (opzionale) evita ricalcoli."""
    dpi = dpi or cfg.dpi_pdf
    page_wh = page_size_mm(cfg)
    sheets = Sheets(page_wh=page_wh)
    sizes: list[tuple[float, float]] = []
    owner: list[int] = []
    for ei, e in enumerate(entries):
        st = standee_for_entry(e, cfg, dpi, standee_cache)
        sheets.standees.append(st)
        if st.reduced:
            sheets.reduced.append(e.name)
        for _ in range(max(0, e.copies)):
            sizes.append((st.width_mm, st.height_mm))
            owner.append(ei)
    for page in pack(sizes, page_wh, cfg.page_margin, cfg.gap, cfg.optimize_space):
        sheets.pages.append([
            Placement(owner[i], x, y, sizes[i][0], sizes[i][1]) for i, x, y in page
        ])
    return sheets


def render_page(sheets: Sheets, page_index: int) -> Image.Image:
    """Disegna una pagina usando la risoluzione delle sagome (per anteprima)."""
    dpi = sheets.standees[0].dpi if sheets.standees else 100
    px = dpi / 25.4
    w, h = sheets.page_wh
    img = Image.new("RGB", (round(w * px), round(h * px)), "white")
    for p in sheets.pages[page_index]:
        st = sheets.standees[p.entry].image
        img.paste(st, (round(p.x * px), round(p.y * px)), st.getchannel("A"))
    return img
