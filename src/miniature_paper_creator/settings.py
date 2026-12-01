"""Parametri dell'applicazione, con valori di default pensati per D&D (griglia da 1 pollice)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

# Categorie di taglia D&D 5e -> quante celle di griglia occupa il lato della base.
SIZE_CLASSES: dict[str, float] = {
    "Minuscola (½ cella)": 0.5,
    "Piccola / Media (1×1 celle)": 1.0,
    "Grande (2×2 celle)": 2.0,
    "Enorme (3×3 celle)": 3.0,
    "Mastodontica (4×4 celle)": 4.0,
}
DEFAULT_SIZE_LABEL = "Piccola / Media (1×1 celle)"

PAGE_SIZES_MM: dict[str, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "Letter": (215.9, 279.4),
}

# Modelli di scontorno, dal più equilibrato al più preciso/pesante.
CUTOUT_MODELS: dict[str, str] = {
    "isnet-general-use": "Equilibrato (consigliato)",
    "birefnet-general-lite": "Più preciso (più lento)",
    "birefnet-general": "Massima qualità (molto lento)",
    "u2net": "Classico",
    "u2netp": "Veloce (meno preciso)",
    "isnet-anime": "Disegni e illustrazioni",
    "silueta": "Leggero",
}


@dataclass
class CutoutSettings:
    """Parametri dello scontornatore."""

    model: str = "isnet-general-use"
    max_side: int = 1536  # le immagini più grandi vengono ridotte (velocità/memoria)
    use_existing_alpha: bool = True  # se il PNG è già trasparente, non scontornare

    # alpha matting: bordi più fini (capelli, pellicce), molto più lento
    alpha_matting: bool = False
    matting_fg_threshold: int = 240
    matting_bg_threshold: int = 10
    matting_erode: int = 10

    # post-elaborazione della maschera (istantanea)
    edge_shrink: int = 1  # px; >0 restringe il bordo (toglie aloni), <0 lo allarga
    smooth: float = 1.0  # px; sfuma/ammorbidisce il bordo
    min_blob_pct: float = 1.0  # elimina macchie più piccole di X% del soggetto principale
    fill_holes: bool = False  # riempie i buchi interni (es. spazio tra braccio e corpo)
    # sagoma piena: la linea di taglio chiude le fessure strette e salta i buchi interni (per miniatura: si
    # imposta come le altre voci del ritocco; non tocca il ritaglio, solo la sagoma sul foglio)
    close_gaps: bool = True
    # contorno disegnato nell'illustrazione (es. bordo crema/giallo "adesivo"): lo toglie a strati
    strip_outline: bool = False
    strip_outline_px: int = 12  # spessore massimo da togliere (px di lavoro)
    strip_outline_tol: int = 40  # tolleranza colore: più alta = toglie anche colori più diversi dal contorno

    def raw_key(self) -> tuple:
        """Parametri che richiedono di rieseguire il modello."""
        return (
            self.model,
            self.max_side,
            self.use_existing_alpha,
            self.alpha_matting,
            self.matting_fg_threshold if self.alpha_matting else None,
            self.matting_bg_threshold if self.alpha_matting else None,
            self.matting_erode if self.alpha_matting else None,
        )

    def post_key(self) -> tuple:
        """Parametri della rifinitura (veloce): si applicano subito al ritaglio già calcolato."""
        return (self.edge_shrink, self.smooth, self.min_blob_pct, self.fill_holes,
                self.strip_outline, self.strip_outline_px, self.strip_outline_tol)

    def key(self) -> tuple:
        return tuple(asdict(self).values())


@dataclass
class LayoutSettings:
    """Parametri di sagoma e impaginazione (tutte le misure in mm)."""

    page: str = "A4"
    page_margin: float = 10.0
    gap: float = 3.0  # spazio tra una sagoma e l'altra (per tagliare comodamente)

    cell_mm: float = 25.4  # lato di una cella della griglia (1 pollice = mappe standard)
    max_height_cells: float = 1.5  # altezza della figura, in celle (per taglia 1); la larghezza non supera mai la base
    tab_mm: float = 6.0  # altezza della linguetta che entra nella base con fessura
    tab_width_mm: float = 0.0  # larghezza della linguetta; 0 = larga quanto la base (si adatta alla taglia)
    fit_to_base: bool = False  # rimpicciolisce la figura finché sta tutta nella larghezza della linguetta (per figura: Item.fit_base)
    two_sided: bool = True  # fronte + retro speculare, da piegare a metà
    cut_margin_mm: float = 1.0  # bordo bianco attorno alla figura
    close_gaps_mm: float = 2.5  # raggio di chiusura (vale quando la sagoma piena è attiva): si chiudono le fessure più strette di ~2x questo valore
    cut_line: bool = True  # linea sottile di taglio lungo il bordo
    fold_line: bool = True  # linea tratteggiata di piega (solo fronte+retro)
    optimize_space: bool = True  # riordina le sagome per sprecare meno carta

    dpi_preview: int = 140
    dpi_pdf: int = 300

    def key(self) -> tuple:
        return tuple(asdict(self).values())


@dataclass
class AppSettings:
    cutout: CutoutSettings = field(default_factory=CutoutSettings)
    layout: LayoutSettings = field(default_factory=LayoutSettings)


def settings_from_dict(cls, data: dict):
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})
