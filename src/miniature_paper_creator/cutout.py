"""Scontorno locale del soggetto (rembg/onnxruntime) + post-elaborazione della maschera."""
from __future__ import annotations

import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from .settings import CutoutSettings

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}

_sessions: dict[str, object] = {}
_session_lock = threading.Lock()


def load_image(path: str | Path) -> Image.Image:
    """Apre un'immagine in RGBA applicando l'orientamento EXIF."""
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        return im.convert("RGBA")


def _downscale(im: Image.Image, max_side: int) -> Image.Image:
    w, h = im.size
    longest = max(w, h)
    if max_side and longest > max_side:
        s = max_side / longest
        im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    return im


def _get_session(model: str):
    with _session_lock:
        if model not in _sessions:
            from rembg import new_session  # import lento: solo quando serve

            _sessions[model] = new_session(model)
        return _sessions[model]


def has_meaningful_alpha(im: Image.Image, min_transparent: float = 0.02) -> bool:
    """True se l'immagine ha già una trasparenza reale (almeno il 2% dei pixel)."""
    if im.mode != "RGBA":
        return False
    a = np.asarray(im.getchannel("A"))
    return float((a < 250).mean()) >= min_transparent


def compute_raw_cutout(im: Image.Image, cfg: CutoutSettings, force_model: bool = False) -> Image.Image:
    """Passo costoso: applica il modello. Restituisce RGBA con alpha grezzo."""
    im = _downscale(im.convert("RGBA"), cfg.max_side)
    if cfg.use_existing_alpha and not force_model and has_meaningful_alpha(im):
        return im
    from rembg import remove

    rgb = im.convert("RGB")
    mask = remove(
        rgb,
        session=_get_session(cfg.model),
        only_mask=True,
        alpha_matting=cfg.alpha_matting,
        alpha_matting_foreground_threshold=cfg.matting_fg_threshold,
        alpha_matting_background_threshold=cfg.matting_bg_threshold,
        alpha_matting_erode_size=cfg.matting_erode,
    )
    out = rgb.convert("RGBA")
    out.putalpha(mask.convert("L"))
    return out


def _fill_holes(alpha: np.ndarray) -> np.ndarray:
    binary = (alpha > 127).astype(np.uint8)
    padded = cv2.copyMakeBorder(binary, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    flood = padded.copy()
    h, w = flood.shape
    cv2.floodFill(flood, np.zeros((h + 2, w + 2), np.uint8), (0, 0), 1)
    holes = (flood == 0)[1:-1, 1:-1]  # pixel non raggiungibili dall'esterno
    out = alpha.copy()
    out[holes] = 255
    return out


def _strip_outline(arr: np.ndarray, alpha: np.ndarray, max_px: int, tol: float) -> np.ndarray:
    """Toglie, strato per strato, il bordo uniforme dell'illustrazione.

    Il colore del contorno è la mediana dei pixel sul bordo della maschera; ad ogni passo si tolgono i pixel
    di bordo simili a quel colore. Si ferma appena il bordo cambia colore (il soggetto vero), quindi non
    «mangia» le parti sottili come farebbe un'erosione.
    """
    mask = alpha > 127
    lab = cv2.cvtColor(np.ascontiguousarray(arr[:, :, :3]), cv2.COLOR_RGB2LAB).astype(np.float32)
    kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    boundary = mask & ~(cv2.erode(mask.astype(np.uint8), kernel) > 0)
    if boundary.sum() < 20:
        return alpha
    ref = np.median(lab[boundary], axis=0)
    close = np.linalg.norm(lab - ref, axis=2) < tol
    removed = np.zeros_like(mask)
    for _ in range(max(0, int(max_px))):
        boundary = mask & ~(cv2.erode(mask.astype(np.uint8), kernel) > 0)
        drop = boundary & close
        if not drop.any():
            break
        mask &= ~drop
        removed |= drop
    out = alpha.copy()
    out[removed] = 0
    return out


def postprocess(raw: Image.Image, cfg: CutoutSettings) -> Image.Image:
    """Passo veloce: affina la maschera e ritaglia al soggetto. Può restituire un'immagine vuota."""
    arr = np.array(raw.convert("RGBA"))
    alpha = arr[:, :, 3]

    # elimina le macchie piccole
    if cfg.min_blob_pct > 0:
        binary = (alpha > 127).astype(np.uint8)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
        if n > 2:
            areas = stats[1:, cv2.CC_STAT_AREA]
            keep = np.zeros(n, bool)
            keep[1:] = areas >= areas.max() * cfg.min_blob_pct / 100.0
            alpha = np.where(keep[labels], alpha, 0).astype(np.uint8)

    if cfg.fill_holes:
        alpha = _fill_holes(alpha)

    if cfg.strip_outline and cfg.strip_outline_px > 0:
        alpha = _strip_outline(arr, alpha, cfg.strip_outline_px, cfg.strip_outline_tol)

    if cfg.edge_shrink != 0:
        r = abs(int(cfg.edge_shrink))
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        alpha = cv2.erode(alpha, k) if cfg.edge_shrink > 0 else cv2.dilate(alpha, k)

    if cfg.smooth > 0:
        alpha = cv2.GaussianBlur(alpha, (0, 0), cfg.smooth)

    arr[:, :, 3] = alpha
    out = Image.fromarray(arr, "RGBA")
    bbox = out.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if bbox is None:
        return out
    return out.crop(bbox)


def cutout(im: Image.Image, cfg: CutoutSettings) -> Image.Image:
    return postprocess(compute_raw_cutout(im, cfg), cfg)


def collect_images(paths: list[str | Path]) -> list[Path]:
    """Espande cartelle in file immagine (non ricorsivo), ordinando per nome."""
    found: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            found += sorted(
                (f for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTENSIONS),
                key=lambda f: f.name.lower(),
            )
        elif p.suffix.lower() in IMAGE_EXTENSIONS and p.exists():
            found.append(p)
    return found
