"""Costruzione della sagoma (standee) di una miniatura a partire dall'immagine scontornata.

Struttura (dall'alto in basso):
    figura  ->  linguetta bianca (entra nella base con fessura)  ->  [piega]  ->  retro speculare

Piegando a metà sulla linea tratteggiata si ottiene una miniatura fronte/retro che sta in piedi
nella base con fessura. Con `two_sided=False` si stampa solo il fronte.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

import cv2
import numpy as np
from PIL import Image

from .settings import LayoutSettings

CUT_LINE_COLOR = (70, 70, 70, 255)
FOLD_LINE_COLOR = (130, 130, 130, 255)
# Frazione di altezza della figura (dal basso) usata per trovare il centro dei piedi.
FEET_BAND = 0.20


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


def _solid_silhouette(mask: np.ndarray, close_px: int) -> np.ndarray:
    """Sagoma piena: chiude le rientranze strette (es. tra le gambe) e riempie tutti i buchi interni."""
    m = mask.astype(np.uint8)
    r = max(0, int(close_px))
    if r > 0:
        m = cv2.copyMakeBorder(m, r, r, r, r, cv2.BORDER_CONSTANT, value=0)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, _ellipse(r))[r:-r, r:-r]
    padded = cv2.copyMakeBorder(m, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    flood = padded.copy()
    h, w = flood.shape
    cv2.floodFill(flood, np.zeros((h + 2, w + 2), np.uint8), (0, 0), 1)
    return (flood == 0)[1:-1, 1:-1] | (m > 0)  # i pixel non raggiungibili dall'esterno sono buchi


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


def _feet_center_x(cut: Image.Image) -> float:
    """Centro orizzontale dei piedi, come frazione (0-1) della larghezza del ritaglio.

    È il baricentro orizzontale della fascia più bassa della figura: pesa per area, così le scarpe contano più
    di un bastone o di una coda sottili che arrivano più in basso. Senza pixel opachi ripiega sul centro.
    """
    a = np.asarray(cut.getchannel("A")) > 8
    rows = np.flatnonzero(a.any(axis=1))
    if rows.size == 0:
        return 0.5
    top, bottom = rows[0], rows[-1]
    band = a[max(top, bottom - max(1, round((bottom - top + 1) * FEET_BAND)) + 1): bottom + 1]
    xs = np.nonzero(band)[1]
    return float((xs.mean() + 0.5) / a.shape[1])


class Dims(NamedTuple):
    """Misure della sagoma in mm, già ridotte del fattore `s` se serve per stare nel foglio."""

    tab_w: float  # larghezza della linguetta
    fig_w: float
    fig_h: float
    content_w: float  # larghezza utile (senza margini di taglio): linguetta o ingombro della figura
    total_h: float
    s: float
    reduced: bool


def standee_dimensions_mm(cut_size: tuple[int, int], size_cells: float, cfg: LayoutSettings,
                          page_wh: tuple[float, float], feet_x: float = 0.5, fit_to_base: bool = False) -> Dims:
    fp = size_cells * cfg.cell_mm  # lato della base
    tab_w = fp if cfg.tab_width_mm <= 0 else min(fp, max(1.0, cfg.tab_width_mm))
    box_h = cfg.max_height_cells * fp
    cw, ch = cut_size
    ext = max(feet_x, 1.0 - feet_x) * cw  # dal centro dei piedi al bordo più lontano (px del ritaglio)
    if fit_to_base:
        k = min(tab_w / (2 * ext), box_h / ch)  # tutta la figura dentro la larghezza della linguetta
    else:
        # scala per altezza (a pari taglia le figure sono alte uguali), ma mai più larghe della base (quadretto × taglia)
        k = min(box_h / ch, fp / cw)
    fig_w, fig_h = cw * k, ch * k
    content_w = max(tab_w, 2 * ext * k)
    sides = 2 if cfg.two_sided else 1
    total_w = content_w + 2 * cfg.cut_margin_mm
    total_h = sides * (cfg.cut_margin_mm + fig_h + cfg.tab_mm)
    uw = page_wh[0] - 2 * cfg.page_margin
    uh = page_wh[1] - 2 * cfg.page_margin
    s = min(1.0, uw / total_w, uh / total_h)
    return Dims(tab_w * s, fig_w * s, fig_h * s, content_w * s, total_h * s, s, s < 0.999)


def build_standee(cut: Image.Image, size_cells: float, cfg: LayoutSettings, dpi: int,
                  page_wh: tuple[float, float], fit_to_base: bool | None = None, close_gaps: bool = True) -> Standee:
    """`fit_to_base`: None = usa `cfg.fit_to_base`. `close_gaps`: sagoma piena (soglia in `cfg.close_gaps_mm`)."""
    cut = cut.convert("RGBA")
    if cut.width < 2 or cut.height < 2:
        cut = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    fit = cfg.fit_to_base if fit_to_base is None else fit_to_base
    feet = _feet_center_x(cut)
    d = standee_dimensions_mm(cut.size, size_cells, cfg, page_wh, feet, fit)
    px = dpi / 25.4
    m_mm, tab_mm = cfg.cut_margin_mm * d.s, cfg.tab_mm * d.s
    m = int(round(m_mm * px))

    fig_w_px = max(1, round(d.fig_w * px))
    fig_h_px = max(1, round(d.fig_h * px))
    fig = cut.resize((fig_w_px, fig_h_px), Image.LANCZOS)

    W = round((d.content_w + 2 * m_mm) * px)
    tab_px = max(1, round(tab_mm * px))
    H = m + fig_h_px + tab_px
    fig_x = round(W / 2 - feet * fig_w_px)  # i piedi stanno al centro del foglio, sopra la linguetta

    art = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    art.paste(fig, (fig_x, m), fig)

    # sagoma: figura allargata del margine di taglio + linguetta rettangolare centrata sui piedi
    fig_alpha = np.array(art.getchannel("A"))
    mask = (cv2.dilate((fig_alpha > 8).astype(np.uint8) * 255, _ellipse(m)) > 0)
    tab_w_px = min(W, max(1, round(d.tab_w * px)))
    tab_x0 = (W - tab_w_px) // 2
    mask[m + fig_h_px:, tab_x0:tab_x0 + tab_w_px] = True
    if close_gaps:
        mask = _solid_silhouette(mask, round(cfg.close_gaps_mm * d.s * px))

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
        x, x_end = tab_x0, tab_x0 + tab_w_px
        while x < x_end:
            arr[fold_y - line // 2: fold_y - line // 2 + line, x:min(x + dash, x_end)] = FOLD_LINE_COLOR
            x += dash + gap
        out = Image.fromarray(arr, "RGBA")

    return Standee(out, dpi, d.reduced)
