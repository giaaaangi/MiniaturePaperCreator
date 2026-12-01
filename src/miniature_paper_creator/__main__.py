"""Miniature Paper Creator: senza argomenti apre la GUI, con `build` genera il PDF da riga di comando.

La modalità `build` non importa mai PySide6 (né numpy/rembg finché non serve davvero).
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from dataclasses import fields
from fractions import Fraction
from pathlib import Path

from . import __version__

# Alias brevi per --size (oltre al numero di celle e alle etichette complete di SIZE_CLASSES).
SIZE_ALIASES: dict[str, float] = {
    "minuscola": 0.5, "tiny": 0.5, "t": 0.5,
    "piccola": 1.0, "media": 1.0, "small": 1.0, "medium": 1.0, "s": 1.0, "m": 1.0,
    "grande": 2.0, "large": 2.0, "l": 2.0,
    "enorme": 3.0, "huge": 3.0, "h": 3.0,
    "mastodontica": 4.0, "gargantuan": 4.0, "g": 4.0,
}

EPILOG = """\
ingressi (INPUT), anche mischiati:
  file immagine, cartelle (le immagini al loro interno) e link http(s) di immagini.
  Dopo ogni ingresso si possono indicare copie e taglia con la sintassi
      INPUT[:COPIE][@TAGLIA]
  esempi:  goblin.png:3   drago.png@4   https://esempio.it/orco.png:2@grande   mostri/:2
  I due punti dei percorsi Windows (C:\\mostri\\goblin.png) non danno problemi: le copie
  sono riconosciute solo se sono un numero in fondo all'ingresso.
  Senza suffisso valgono --copies e --size.

taglie (--size, @TAGLIA):
  numero di celle (0.5, 1, 2, 3, 4...), etichetta di --list-sizes (anche solo la prima parola)
  o alias breve: minuscola/t, piccola/media/s/m, grande/l, enorme/h, mastodontica/g.

esempi:
  python run.py build mostri/ -o mostri.pdf --copies 2
  python run.py build goblin.png:4 drago.png@mastodontica --png-dir anteprime/
  python run.py build https://esempio.it/orco.png --model birefnet-general-lite --matting

codici di uscita: 0 ok, 1 errore (nessuna immagine valida, scrittura fallita...), 2 uso errato.
"""


# --- opzioni generate dai campi di CutoutSettings / LayoutSettings -----------------------------------------
# (gruppo, campo del dataclass, flag, tipo o "bool", testo d'aiuto, opzioni extra argparse)
_OPTIONS: list[tuple[str, str, tuple[str, ...], object, str, dict]] = [
    # scontorno
    ("Scontorno", "model", ("--model",), str, "modello rembg (vedi --list-models)", {}),
    ("Scontorno", "max_side", ("--max-side",), int, "lato massimo in px: le immagini più grandi vengono ridotte", {}),
    ("Scontorno", "alpha_matting", ("--matting", "--alpha-matting"), "bool", "alpha matting: bordi fini, più lento", {}),
    ("Scontorno", "use_existing_alpha", ("--use-existing-alpha",), "bool",
     "se il PNG è già trasparente non lo scontorna (con --no-use-existing-alpha lo scontorna comunque)", {}),
    # ritocco
    ("Ritocco del ritaglio", "edge_shrink", ("--edge-shrink",), int,
     "px; >0 restringe il bordo (toglie aloni), <0 lo allarga", {}),
    ("Ritocco del ritaglio", "smooth", ("--smooth",), float, "px di ammorbidimento del bordo", {}),
    ("Ritocco del ritaglio", "min_blob_pct", ("--min-blob-pct",), float,
     "elimina macchie più piccole di questa %% del soggetto principale", {}),
    ("Ritocco del ritaglio", "fill_holes", ("--fill-holes",), "bool", "riempie i buchi interni", {}),
    ("Ritocco del ritaglio", "strip_outline", ("--strip-outline",), "bool",
     "toglie il contorno disegnato nell'illustrazione (bordo 'adesivo')", {}),
    ("Ritocco del ritaglio", "strip_outline_px", ("--strip-outline-px",), int, "spessore massimo da togliere (px)", {}),
    ("Ritocco del ritaglio", "strip_outline_tol", ("--strip-outline-tol",), int,
     "tolleranza colore del contorno: più alta toglie anche colori più diversi", {}),
    ("Ritocco del ritaglio", "close_gaps", ("--close-gaps",), "bool",
     "sagoma piena: chiude fessure e buchi stretti (--no-close-gaps per strumenti di taglio specializzati)", {}),
    ("Ritocco del ritaglio", "close_gaps_mm", ("--close-gaps-mm",), float, "soglia di chiusura delle fessure (mm)", {}),
    # sagoma e foglio
    ("Sagoma e foglio", "page", ("--page",), str, "formato del foglio", {}),
    ("Sagoma e foglio", "page_margin", ("--page-margin",), float, "margine del foglio (mm)", {}),
    ("Sagoma e foglio", "gap", ("--gap",), float, "spazio tra una sagoma e l'altra (mm)", {}),
    ("Sagoma e foglio", "cell_mm", ("--cell-mm",), float, "lato di una cella della griglia (mm)", {}),
    ("Sagoma e foglio", "max_height_cells", ("--max-height-cells",), float,
     "altezza della figura in celle (per taglia 1); le figure larghe si riducono per non superare la base", {}),
    ("Sagoma e foglio", "tab_mm", ("--tab-mm",), float, "altezza della linguetta (mm)", {}),
    ("Sagoma e foglio", "tab_width_mm", ("--tab-width-mm",), float, "larghezza della linguetta (mm, 0 = come la base)", {}),
    ("Sagoma e foglio", "fit_to_base", ("--fit-to-base",), "bool",
     "rimpicciolisce le figure sbilanciate perché stiano nella larghezza della linguetta", {}),
    ("Sagoma e foglio", "two_sided", ("--two-sided",), "bool", "fronte + retro da piegare (--single-sided: solo fronte)", {}),
    ("Sagoma e foglio", "cut_margin_mm", ("--cut-margin-mm",), float, "bordo bianco attorno alla figura (mm)", {}),
    ("Sagoma e foglio", "cut_line", ("--cut-line",), "bool", "linea sottile di taglio lungo il bordo", {}),
    ("Sagoma e foglio", "fold_line", ("--fold-line",), "bool", "linea tratteggiata di piega (solo fronte+retro)", {}),
    ("Sagoma e foglio", "optimize_space", ("--optimize",), "bool", "riordina le sagome per sprecare meno carta", {}),
    ("Sagoma e foglio", "dpi_pdf", ("--dpi",), int, "risoluzione del PDF", {}),
]
_CUTOUT_FIELDS = {"model", "max_side", "alpha_matting", "use_existing_alpha", "edge_shrink", "smooth", "min_blob_pct",
                  "fill_holes", "strip_outline", "strip_outline_px", "strip_outline_tol", "close_gaps"}


def _positive_int(text: str) -> int:
    try:
        v = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' non è un numero intero") from None
    if v < 1:
        raise argparse.ArgumentTypeError("deve essere almeno 1")
    return v


def parse_size(text: str) -> float:
    """Numero di celle (1, 2, 0.5, 1/2, 0,5), etichetta di SIZE_CLASSES (anche la sola prima parola) o alias breve."""
    from .settings import SIZE_CLASSES

    t = text.strip().lower()
    try:
        v = float(Fraction(t.replace(",", ".")))
    except (ValueError, ZeroDivisionError):
        v = None
    if v is None:
        for label, cells in SIZE_CLASSES.items():
            low = label.lower()
            if t == low or (len(t) >= 3 and low.split()[0].rstrip("/") == t):
                v = cells
                break
        else:
            v = SIZE_ALIASES.get(t)
    if v is None:
        raise ValueError(f"taglia non riconosciuta: '{text}' (vedi --list-sizes)")
    if v <= 0:
        raise ValueError(f"la taglia deve essere maggiore di zero: '{text}'")
    return v


def parse_spec(text: str) -> tuple[str, int | None, str | None]:
    """Divide `INPUT[:COPIE][@TAGLIA]` in (ingresso, copie|None, taglia|None)."""
    m = re.match(r"^(?P<src>.+?)(?::(?P<copies>\d+))?(?:@(?P<size>[^@:/\\]+))?$", text.strip())
    if not m:
        return text, None, None
    src, copies, size = m.group("src"), m.group("copies"), m.group("size")
    # "C:5" è un percorso (unità Windows); "http://host:8080" è una porta, non un numero di copie
    if copies and (len(src) == 1 or re.match(r"^https?://[^/]+$", src, re.I)):
        src = f"{src}:{copies}"
        copies = None
    return src, int(copies) if copies else None, size


def _add_list_flags(ap: argparse.ArgumentParser, suppress: bool = False) -> None:
    d = {"default": argparse.SUPPRESS} if suppress else {}
    ap.add_argument("--list-models", action="store_true", help="elenca i modelli di scontorno ed esce", **d)
    ap.add_argument("--list-sizes", action="store_true", help="elenca le taglie ed esce", **d)


def _build_parser() -> argparse.ArgumentParser:
    from .settings import PAGE_SIZES_MM, CutoutSettings, LayoutSettings

    ap = argparse.ArgumentParser(prog="miniature-paper-creator", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    _add_list_flags(ap)
    sub = ap.add_subparsers(dest="cmd", metavar="{gui,build}")
    sub.add_parser("gui", help="apre l'interfaccia grafica (default senza argomenti)")
    b = sub.add_parser("build", help="scontorna le immagini e genera il PDF senza GUI",
                       description="Scontorna le immagini e genera il PDF delle sagome da stampare e ritagliare. "
                                   "I valori di default sono quelli della GUI.",
                       epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    b.add_argument("inputs", nargs="*", metavar="INPUT[:COPIE][@TAGLIA]",
                   help="file immagine, cartelle e/o link http(s) (vedi sotto)")
    b.add_argument("-o", "--output", default="miniature.pdf", help="PDF di destinazione (default: %(default)s)")
    b.add_argument("--png-dir", metavar="DIR", default=None,
                   help="salva anche l'anteprima di ogni foglio come PNG in DIR (foglio-1.png, ...)")
    b.add_argument("--copies", type=_positive_int, default=1, help="copie per ogni immagine (default: 1)")
    b.add_argument("--size", default="1", metavar="TAGLIA",
                   help="taglia di default: celle o etichetta/alias (default: 1; vedi --list-sizes)")
    _add_list_flags(b, suppress=True)

    defaults = {"cutout": CutoutSettings(), "layout": LayoutSettings()}
    groups: dict[str, argparse._ArgumentGroup] = {}
    for group, name, flags, typ, hlp, extra in _OPTIONS:
        g = groups.setdefault(group, b.add_argument_group(group))
        default = getattr((defaults["cutout"] if name in _CUTOUT_FIELDS else defaults["layout"]), name)
        hlp = f"{hlp} [default: {'sì' if default else 'no'}]" if typ == "bool" else f"{hlp} [default: {default}]"
        if typ == "bool":
            g.add_argument(*flags, dest=name, action=argparse.BooleanOptionalAction, default=None, help=hlp)
        else:
            kw = dict(extra)
            if name == "page":
                kw["choices"] = list(PAGE_SIZES_MM)
            g.add_argument(*flags, dest=name, type=typ, default=None, metavar=kw.pop("metavar", None), help=hlp, **kw)
    groups["Sagoma e foglio"].add_argument("--single-sided", dest="two_sided", action="store_const", const=False,
                                           default=None, help="solo fronte, senza retro da piegare")
    return ap


def _apply_overrides(a: argparse.Namespace):
    """Parte dai default di CutoutSettings/LayoutSettings e applica solo ciò che è stato passato."""
    from .settings import CutoutSettings, LayoutSettings

    cs, ls = CutoutSettings(), LayoutSettings()
    valid = {f.name for f in fields(CutoutSettings)} | {f.name for f in fields(LayoutSettings)}
    for _, name, *_ in _OPTIONS:
        v = getattr(a, name, None)
        if v is not None and name in valid:
            setattr(cs if name in _CUTOUT_FIELDS else ls, name, v)
    return cs, ls


def _validate(cs, ls) -> str | None:
    """Messaggio d'errore se qualche valore non ha senso, altrimenti None."""
    positive = {"cell_mm": ls.cell_mm, "max_height_cells": ls.max_height_cells, "dpi": ls.dpi_pdf, "max-side": cs.max_side}
    for name, v in positive.items():
        if v <= 0:
            return f"--{name.replace('_', '-')} deve essere maggiore di zero"
    for name, v in {"page-margin": ls.page_margin, "gap": ls.gap, "tab-mm": ls.tab_mm, "tab-width-mm": ls.tab_width_mm,
                    "cut-margin-mm": ls.cut_margin_mm, "close-gaps-mm": ls.close_gaps_mm,
                    "min-blob-pct": cs.min_blob_pct, "smooth": cs.smooth}.items():
        if v < 0:
            return f"--{name} non può essere negativo"
    return None


def _print_lists(a: argparse.Namespace) -> bool:
    from .settings import CUTOUT_MODELS, SIZE_CLASSES

    if getattr(a, "list_models", False):
        print("Modelli di scontorno (--model):")
        for k, v in CUTOUT_MODELS.items():
            print(f"  {k:<24} {v}")
    if getattr(a, "list_sizes", False):
        print("Taglie (--size / @TAGLIA): celle, etichetta oppure alias")
        for label, cells in SIZE_CLASSES.items():
            alias = ", ".join(k for k, v in SIZE_ALIASES.items() if v == cells and len(k) > 1)
            print(f"  {cells:<4g} {label:<30} alias: {alias}")
    return bool(getattr(a, "list_models", False) or getattr(a, "list_sizes", False))


def _run_build(a: argparse.Namespace, ap: argparse.ArgumentParser) -> int:
    if not a.inputs:
        ap.error("indica almeno un file, cartella o link da elaborare")
    cs, ls = _apply_overrides(a)
    msg = _validate(cs, ls)
    if msg:
        ap.error(msg)
    try:
        default_size = parse_size(a.size)
    except ValueError as e:
        ap.error(f"--size: {e}")
    specs = []  # (ingresso, copie, taglia)
    for raw in a.inputs:
        src, copies, size = parse_spec(raw)
        try:
            specs.append((src, copies or a.copies, parse_size(size) if size else default_size))
        except ValueError as e:
            ap.error(f"{raw}: {e}")

    from .sources import resolve_inputs

    tmp = Path(tempfile.mkdtemp(prefix="mpc-"))
    try:
        items: list[tuple[Path, int, float]] = []
        errors: list[str] = []
        for src, copies, size in specs:
            paths, errs = resolve_inputs([src], tmp)
            errors += errs
            items += [(p, copies, size) for p in paths]
        for e in errors:
            print(f"Attenzione: {e}", file=sys.stderr)
        if not items:
            print("Errore: nessuna immagine valida da elaborare.", file=sys.stderr)
            return 1
        return _produce(items, cs, ls, Path(a.output), Path(a.png_dir) if a.png_dir else None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _produce(items, cs, ls, out: Path, png_dir: Path | None) -> int:
    from .cutout import cutout, load_image
    from .layout import Entry, build_sheets, render_page
    from .pdf import write_pdf

    entries = []
    for i, (f, copies, size) in enumerate(items, 1):
        print(f"[{i}/{len(items)}] scontorno {f.name}", flush=True)
        try:
            entries.append(Entry(cutout(load_image(f), cs), size, copies, f.stem, close_gaps=cs.close_gaps))
        except Exception as e:  # noqa: BLE001 - un'immagine rotta non deve fermare le altre
            print(f"Attenzione: {f.name} saltata: {e}", file=sys.stderr)
    if not entries:
        print("Errore: nessuna immagine elaborata con successo.", file=sys.stderr)
        return 1
    sheets = build_sheets(entries, ls, ls.dpi_pdf)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        n = write_pdf(sheets, out)
        if png_dir:
            png_dir.mkdir(parents=True, exist_ok=True)
            for pi in range(len(sheets.pages)):
                render_page(sheets, pi).save(png_dir / f"foglio-{pi + 1}.png")
    except OSError as e:
        print(f"Errore: impossibile scrivere i file: {e}", file=sys.stderr)
        return 1
    print(f"Creato {out}: {n} pagina/e, {sum(len(p) for p in sheets.pages)} sagome.")
    if png_dir:
        print(f"Anteprime PNG in {png_dir}/")
    for name in sheets.reduced:
        print(f"Attenzione: '{name}' rimpicciolita per stare nel foglio.", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = _build_parser()
    a = ap.parse_args(argv)
    if _print_lists(a):
        return 0
    if a.cmd == "build":
        try:
            return _run_build(a, ap)
        except KeyboardInterrupt:
            print("Interrotto.", file=sys.stderr)
            return 130
        except Exception as e:  # noqa: BLE001 - nessun traceback per l'utente
            print(f"Errore: {e}", file=sys.stderr)
            return 1
    from .gui.app import run_gui

    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
