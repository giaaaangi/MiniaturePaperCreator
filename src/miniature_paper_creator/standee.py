"""Costruzione della sagoma (standee) di una miniatura a partire dall'immagine scontornata.

Struttura (dall'alto in basso):
    figura  ->  linguetta bianca (entra nella base con fessura)  ->  [piega]  ->  retro speculare

Piegando a metà sulla linea tratteggiata si ottiene una miniatura fronte/retro che sta in piedi
nella base con fessura. Con `two_sided=False` si stampa solo il fronte.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .settings import LayoutSettings

CUT_LINE_COLOR = (70, 70, 70, 255)
FOLD_LINE_COLOR = (130, 130, 130, 255)


@dataclass
class Standee:
    image: Image.Image  # RGBA: bianco + figura; alpha = sagoma da ritagliare
    dpi: int
    reduced: bool = False  # True se ridotta per stare nel foglio

    @property
    def width_mm(self) -> float:
        return self.image.width * 25.4 / self.dpi

    @property
    def height_mm(self) -> float:
        return self.image.height * 25.4 / self.dpi


def _ellipse(radius_px: int) -> np.ndarray:
    r = max(0, int(radius_px))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def _dashed_outline(mask: np.ndarray, thickness: int, on_px: int, off_px: int) -> np.ndarray:
    """Contorno tratteggiato (dentro la sagoma) di una maschera booleana: trattini lunghi `on_px`, vuoti `off_px`."""
    t = max(1, thickness)
    inner = cv2.erode(mask.astype(np.uint8), _ellipse(t // 2)) if t > 1 else mask.astype(np.uint8)
    padded = cv2.copyMakeBorder(inner, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    contours, _ = cv2.findContours(padded, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    layer = np.zeros(mask.shape, np.uint8)
    period = max(2, on_px + off_px)
    for c in contours:
        pts = c[:, 0, :] - 1  # toglie il bordo aggiunto
        if len(pts) < 2:
            continue
        step = np.hypot(*np.diff(np.vstack([pts, pts[:1]]), axis=0).T)
        dist = np.concatenate([[0.0], np.cumsum(step)[:-1]])
        on = (dist % period) < on_px
        # tratti consecutivi "acceso" -> polilinee
        i, n = 0, len(pts)
        while i < n:
            if not on[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and on[j + 1]:
                j += 1
            seg = pts[i:j + 2 if j + 1 < n else j + 1].reshape(-1, 1, 2).astype(np.int32)
            cv2.polylines(layer, [seg], False, 255, thickness=t)
            i = j + 1
    return (layer > 0) & mask


def standee_dimensions_mm(cut_size: tuple[int, int], size_cells: float, cfg: LayoutSettings,
                          page_wh: tuple[float, float]) -> tuple[float, float, float, float, bool]:
    """Restituisce (footprint, altezza_figura, scala_applicata, altezza_totale, ridotta)."""
    fp = size_cells * cfg.cell_mm
    box_h = cfg.max_height_cells * fp
    cw, ch = cut_size
    k = min(fp / cw, box_h / ch)
    fig_h = ch * k
    sides = 2 if cfg.two_sided else 1
    total_w = fp + 2 * cfg.cut_margin_mm
    total_h = sides * (cfg.cut_margin_mm + fig_h + cfg.tab_mm)
    uw = page_wh[0] - 2 * cfg.page_margin
    uh = page_wh[1] - 2 * cfg.page_margin
    s = min(1.0, uw / total_w, uh / total_h)
    return fp * s, fig_h * s, s, total_h * s, s < 0.999


def build_standee(cut: Image.Image, size_cells: float, cfg: LayoutSettings, dpi: int,
                  page_wh: tuple[float, float]) -> Standee:
    cut = cut.convert("RGBA")
    if cut.width < 2 or cut.height < 2:
        cut = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    fp, fig_h, s, _, reduced = standee_dimensions_mm(cut.size, size_cells, cfg, page_wh)
    px = dpi / 25.4
    m_mm, tab_mm = cfg.cut_margin_mm * s, cfg.tab_mm * s
    m = int(round(m_mm * px))

    k = min(fp / cut.width, (fig_h) / cut.height)  # mm per pixel del ritaglio
    fig_w_px = max(1, round(cut.width * k * px))
    fig_h_px = max(1, round(cut.height * k * px))
    fig = cut.resize((fig_w_px, fig_h_px), Image.LANCZOS)

    W = round((fp + 2 * m_mm) * px)
    tab_px = max(1, round(tab_mm * px))
    H = m + fig_h_px + tab_px
    fig_x = (W - fig_w_px) // 2

    art = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    art.paste(fig, (fig_x, m), fig)

    # sagoma: figura allargata del margine di taglio + linguetta rettangolare
    fig_alpha = np.array(art.getchannel("A"))
    mask = (cv2.dilate((fig_alpha > 8).astype(np.uint8) * 255, _ellipse(m)) > 0)
    tab_x0 = max(0, round(m_mm * px))
    mask[m + fig_h_px:, tab_x0:W - tab_x0] = True

    if cfg.two_sided:
        art_arr = np.array(art)
        art_arr = np.vstack([art_arr, art_arr[::-1]])  # retro = specchio verticale (vedi piega)
        mask = np.vstack([mask, mask[::-1]])
        art = Image.fromarray(art_arr, "RGBA")
        fold_y = H
        H *= 2
    else:
        fold_y = None

    mask_img = Image.fromarray(mask.astype(np.uint8) * 255, "L")
    out = Image.new("RGBA", (W, H), (255, 255, 255, 255))  # fondo bianco, poi la figura sopra
    out.alpha_composite(art)
    out.putalpha(mask_img)

    line = max(1, round(0.25 * px))
    if cfg.cut_line:
        edge = _dashed_outline(mask, line, round(1.6 * px), round(1.0 * px))
        arr = np.array(out)
        arr[edge] = CUT_LINE_COLOR
        out = Image.fromarray(arr, "RGBA")

    if cfg.two_sided and cfg.fold_line and fold_y is not None:
        arr = np.array(out)
        dash, gap = round(2.5 * px), round(1.5 * px)
        x = tab_x0
        while x < W - tab_x0:
            arr[fold_y - line // 2: fold_y - line // 2 + line, x:min(x + dash, W - tab_x0)] = FOLD_LINE_COLOR
            x += dash + gap
        out = Image.fromarray(arr, "RGBA")

    return Standee(out, dpi, reduced)
