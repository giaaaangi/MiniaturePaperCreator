"""Esportazione PDF (dimensioni reali in mm, stampare al 100% / "dimensione reale")."""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .layout import Sheets


def write_pdf(sheets: Sheets, path: str | Path, title: str = "Miniature") -> int:
    """Scrive il PDF e restituisce il numero di pagine."""
    pw, ph = sheets.page_wh
    c = canvas.Canvas(str(path), pagesize=(pw * mm, ph * mm), pageCompression=1)
    c.setTitle(title)
    c.setCreator("MiniaturePaperCreator")
    readers: dict[int, ImageReader] = {}
    if not sheets.pages:
        c.showPage()
    for page in sheets.pages:
        for p in page:
            if p.entry not in readers:
                rgba = sheets.standees[p.entry].image
                flat = Image.new("RGB", rgba.size, "white")
                flat.paste(rgba, mask=rgba.getchannel("A"))
                readers[p.entry] = ImageReader(flat)
            c.drawImage(readers[p.entry], p.x * mm, (ph - p.y - p.h) * mm,
                        width=p.w * mm, height=p.h * mm)
        c.showPage()
    c.save()
    return max(1, len(sheets.pages))
