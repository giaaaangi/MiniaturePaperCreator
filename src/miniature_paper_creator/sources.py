"""Da dove arrivano le immagini: file, cartelle, link http(s). Senza dipendenze dalla GUI (usato anche dalla CLI)."""
from __future__ import annotations

import hashlib
import io
import re
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

from .cutout import IMAGE_EXTENSIONS, collect_images

MAX_DOWNLOAD_BYTES = 60 * 1024 * 1024
_FORMAT_EXT = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp", "TIFF": ".tif", "GIF": ".gif"}


def is_url(text: str) -> bool:
    return bool(re.match(r"^https?://\S+$", text.strip(), re.I))


def download_image(url: str, dest_dir: str | Path, timeout: float = 25.0) -> Path:
    """Scarica un'immagine da un link http(s) in `dest_dir` e restituisce il percorso del file.

    Solleva ValueError se il link non è un'immagine (o è troppo grande), OSError per errori di rete.
    """
    url = url.strip()
    if not is_url(url):
        raise ValueError(f"Non è un link http(s): {url[:80]}")
    req = urllib.request.Request(url, headers={"User-Agent": "MiniaturePaperCreator", "Accept": "image/*,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - schema controllato da is_url
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("Il file è troppo grande (oltre 60 MB)")
    try:
        with Image.open(io.BytesIO(data)) as im:
            ext = _FORMAT_EXT.get(im.format or "", "")
            im.verify()
    except Exception as e:  # noqa: BLE001
        raise ValueError("Il link non porta a un'immagine") from e
    if not ext:
        raise ValueError("Formato immagine non supportato")
    stem = re.sub(r"[^\w.-]+", "_", Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).stem)[:40] or "immagine"
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{stem}-{hashlib.sha1(url.encode()).hexdigest()[:8]}{ext}"
    out.write_bytes(data)
    return out


def resolve_inputs(items: list[str], dest_dir: str | Path) -> tuple[list[Path], list[str]]:
    """Trasforma una lista mista (file, cartelle, link, URI file://) in file immagine locali.

    Restituisce (percorsi, errori leggibili). I link vengono scaricati in `dest_dir`.
    """
    paths: list[Path] = []
    errors: list[str] = []
    for raw in items:
        item = raw.strip().strip('"').strip("'")
        if not item:
            continue
        if is_url(item):
            try:
                paths.append(download_image(item, dest_dir))
            except (ValueError, OSError) as e:
                errors.append(f"{item[:70]}: {e}")
            continue
        if item.lower().startswith("file://"):
            item = urllib.parse.unquote(urllib.parse.urlparse(item).path)
        p = Path(item).expanduser()
        found = collect_images([p])
        if found:
            paths += found
        elif p.exists():
            errors.append(f"{p.name}: nessuna immagine trovata" if p.is_dir() else f"{p.name}: formato non supportato "
                          f"(valide: {', '.join(sorted(IMAGE_EXTENSIONS))})")
        else:
            errors.append(f"{item[:70]}: non trovato")
    return paths, errors
