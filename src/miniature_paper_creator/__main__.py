"""Punto d'ingresso: senza argomenti apre la GUI, con `build` genera il PDF da riga di comando."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="miniature-paper-creator", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("gui", help="apre l'interfaccia grafica (default)")
    b = sub.add_parser("build", help="scontorna le immagini e genera il PDF senza GUI")
    b.add_argument("inputs", nargs="+", help="file immagine e/o cartelle")
    b.add_argument("-o", "--output", default="miniature.pdf")
    b.add_argument("--copies", type=int, default=1, help="copie per ogni immagine")
    b.add_argument("--size", type=float, default=1.0, help="celle occupate (0.5, 1, 2, 3, 4)")
    b.add_argument("--model", default=None, help="modello di scontorno (default isnet-general-use)")
    b.add_argument("--page", default="A4", choices=["A4", "A3", "Letter"])
    b.add_argument("--cell-mm", type=float, default=25.4)
    b.add_argument("--max-height-cells", type=float, default=1.5)
    b.add_argument("--tab-mm", type=float, default=6.0)
    b.add_argument("--single-sided", action="store_true", help="solo fronte, senza retro da piegare")
    b.add_argument("--matting", action="store_true", help="alpha matting (bordi fini, più lento)")
    b.add_argument("--dpi", type=int, default=300)
    return ap


def _run_build(a: argparse.Namespace) -> int:
    from .cutout import collect_images, cutout, load_image
    from .layout import Entry, build_sheets
    from .pdf import write_pdf
    from .settings import CutoutSettings, LayoutSettings

    files = collect_images(a.inputs)
    if not files:
        print("Nessuna immagine trovata.", file=sys.stderr)
        return 1
    cs = CutoutSettings(alpha_matting=a.matting)
    if a.model:
        cs.model = a.model
    ls = LayoutSettings(page=a.page, cell_mm=a.cell_mm, max_height_cells=a.max_height_cells,
                        tab_mm=a.tab_mm, two_sided=not a.single_sided, dpi_pdf=a.dpi)
    entries = []
    for i, f in enumerate(files, 1):
        print(f"[{i}/{len(files)}] scontorno {f.name}", flush=True)
        entries.append(Entry(cutout(load_image(f), cs), a.size, a.copies, f.stem))
    sheets = build_sheets(entries, ls, a.dpi)
    n = write_pdf(sheets, Path(a.output))
    print(f"Creato {a.output}: {n} pagina/e, {sum(len(p) for p in sheets.pages)} sagome.")
    for name in sheets.reduced:
        print(f"Attenzione: '{name}' rimpicciolita per stare nel foglio.", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    a = _build_parser().parse_args(argv)
    if a.cmd == "build":
        return _run_build(a)
    from .gui.app import run_gui

    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
