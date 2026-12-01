import numpy as np
from PIL import Image, ImageDraw

from miniature_paper_creator.cutout import collect_images, postprocess
from miniature_paper_creator.layout import Entry, build_sheets, pack, render_page
from miniature_paper_creator.pdf import write_pdf
from miniature_paper_creator.settings import CutoutSettings, LayoutSettings
from miniature_paper_creator.standee import build_standee


def fake_cutout(w=200, h=400) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, w - 1, h - 1), fill=(200, 40, 40, 255))
    return im


def test_postprocess_removes_specks_and_crops():
    raw = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(raw)
    d.rectangle((100, 100, 200, 250), fill=(255, 0, 0, 255))
    d.rectangle((5, 5, 8, 8), fill=(255, 0, 0, 255))  # macchia
    out = postprocess(raw, CutoutSettings(edge_shrink=0, smooth=0))
    assert out.size == (101, 151)


def test_standee_dimensions_two_sided():
    cfg = LayoutSettings()
    st = build_standee(fake_cutout(), 1.0, cfg, 150, (210, 297))
    # larghezza = cella + 2 margini; altezza = 2 * (margine + figura + linguetta)
    assert abs(st.width_mm - (25.4 + 2)) < 0.5
    fig_h = min(25.4 / 200, 25.4 * 1.5 / 400) * 400
    assert abs(st.height_mm - 2 * (1 + fig_h + 6)) < 0.8
    assert not st.reduced


def test_standee_single_sided_is_half_height():
    two = build_standee(fake_cutout(), 1.0, LayoutSettings(), 100, (210, 297))
    one = build_standee(fake_cutout(), 1.0, LayoutSettings(two_sided=False), 100, (210, 297))
    assert abs(two.height_mm - 2 * one.height_mm) < 0.6


def test_huge_standee_is_reduced_to_page():
    st = build_standee(fake_cutout(), 4.0, LayoutSettings(), 100, (210, 297))
    assert st.reduced
    assert st.width_mm <= 190.5 and st.height_mm <= 277.5


def test_pack_no_overlap_and_within_page():
    sizes = [(30.0, 60.0)] * 20 + [(60.0, 90.0)] * 3
    pages = pack(sizes, (210, 297), 10, 3)
    assert sum(len(p) for p in pages) == len(sizes)
    for page in pages:
        rects = [(x, y, x + sizes[i][0], y + sizes[i][1]) for i, x, y in page]
        for x0, y0, x1, y1 in rects:
            assert x0 >= 10 - 1e-6 and y0 >= 10 - 1e-6 and x1 <= 200 + 1e-6 and y1 <= 287 + 1e-6
        for a in range(len(rects)):
            for b in range(a + 1, len(rects)):
                ax0, ay0, ax1, ay1 = rects[a]
                bx0, by0, bx1, by1 = rects[b]
                assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0


def test_pack_keeps_order_when_not_optimized():
    sizes = [(30.0, 20.0), (30.0, 80.0), (30.0, 20.0)]
    pages = pack(sizes, (210, 297), 10, 3, optimize=False)
    assert [i for i, _, _ in pages[0]] == [0, 1, 2]


def test_end_to_end_pdf(tmp_path):
    cfg = LayoutSettings()
    entries = [Entry(fake_cutout(), 1.0, 12, "a"), Entry(fake_cutout(300, 300), 2.0, 2, "b")]
    sheets = build_sheets(entries, cfg, 100)
    assert sum(len(p) for p in sheets.pages) == 14
    assert render_page(sheets, 0).size == (round(210 * 100 / 25.4), round(297 * 100 / 25.4))
    out = tmp_path / "o.pdf"
    n = write_pdf(build_sheets(entries, cfg, 150), out)
    assert n == len(sheets.pages)
    assert out.read_bytes().startswith(b"%PDF")


def test_collect_images(tmp_path):
    (tmp_path / "b.png").write_bytes(b"")
    (tmp_path / "a.JPG").write_bytes(b"")
    (tmp_path / "x.txt").write_bytes(b"")
    assert [p.name for p in collect_images([tmp_path])] == ["a.JPG", "b.png"]


def test_cut_line_is_dashed():
    from miniature_paper_creator.standee import CUT_LINE_COLOR

    def count(cut_line):
        st = build_standee(fake_cutout(), 1.0, LayoutSettings(cut_line=cut_line, fold_line=False), 300, (210, 297))
        a = np.array(st.image)
        return int((a[:, :, :3] == CUT_LINE_COLOR[:3]).all(axis=2).sum()), a

    n_on, a = count(True)
    assert n_on > 100 and count(False)[0] == 0
    # su ogni riga di contorno ci sono anche pixel NON colorati: la linea è interrotta (tratteggiata)
    from miniature_paper_creator.standee import _dashed_outline
    mask = np.zeros((200, 300), bool)
    mask[20:180, 20:280] = True
    import cv2

    solid = int((mask & ~(cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)).sum())
    assert 0 < _dashed_outline(mask, 1, 8, 5).sum() < solid * 0.8


def test_strip_outline_removes_uniform_border_but_keeps_subject():
    raw = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(raw)
    d.ellipse((40, 40, 260, 260), fill=(245, 235, 190, 255))  # contorno crema
    d.ellipse((52, 52, 248, 248), fill=(150, 30, 30, 255))  # soggetto rosso (12 px di bordo)
    off = postprocess(raw, CutoutSettings(edge_shrink=0, smooth=0, min_blob_pct=0))
    on = postprocess(raw, CutoutSettings(edge_shrink=0, smooth=0, min_blob_pct=0,
                                         strip_outline=True, strip_outline_px=20))
    assert off.width >= 219 and on.width <= 200 and on.width >= 190
    cx = np.array(on)[on.height // 2, on.width // 2]
    assert tuple(cx[:3]) == (150, 30, 30) and cx[3] == 255
    # non toglie più del necessario anche con spessore enorme
    big = postprocess(raw, CutoutSettings(edge_shrink=0, smooth=0, min_blob_pct=0,
                                          strip_outline=True, strip_outline_px=60))
    assert big.width >= 190


def test_cut_silhouette_has_no_holes_or_narrow_gaps():
    from miniature_paper_creator.standee import _solid_silhouette

    mask = np.zeros((200, 200), bool)
    mask[20:180, 40:160] = True
    mask[100:180, 95:105] = False  # rientranza stretta (tra le gambe), aperta verso il basso
    mask[50:60, 70:80] = False  # buco interno (tra pipa e faccia)
    out = _solid_silhouette(mask, 8)
    assert out[100:176, 95:105].all() and out[50:60, 70:80].all()
    assert (out | mask).sum() == out.sum()  # non toglie mai nulla
    # una rientranza larga resta aperta
    wide = np.zeros((200, 200), bool)
    wide[20:180, 20:80] = wide[20:180, 120:180] = True
    assert not _solid_silhouette(wide, 8)[100:180, 90:110].any()


def test_standee_cut_line_has_no_inner_contours():
    img = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 199, 299), fill=(200, 40, 40, 255))
    d.rectangle((90, 100, 110, 140), fill=(0, 0, 0, 0))  # buco interno nella figura
    st = build_standee(img, 1.0, LayoutSettings(two_sided=False, fold_line=False), 150, (210, 297))
    a = np.array(st.image)
    assert a[:, :, 3][120 * a.shape[0] // 300, a.shape[1] // 2] == 255  # il buco è dentro la sagoma


def _arm_figure():
    """Figura con un braccio che sporge a sinistra e i piedi nella metà destra."""
    im = Image.new("RGBA", (300, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((140, 0, 240, 399), fill=(200, 40, 40, 255))  # corpo
    d.rectangle((0, 100, 140, 130), fill=(200, 40, 40, 255))  # braccio sporgente
    return im


def _feet_and_tab(st, cfg, cut):
    a = np.array(st.image)[:, :, 3] > 0
    tab_row = a[-2]  # ultima riga: solo linguetta
    cols = np.flatnonzero(tab_row)
    return a.shape[1], (cols[0] + cols[-1] + 1) / 2


def test_feet_center_and_tab_centered_on_sheet():
    from miniature_paper_creator.standee import _feet_center_x

    cut = _arm_figure()
    assert abs(_feet_center_x(cut) - (190 / 300)) < 0.01
    cfg = LayoutSettings(two_sided=False, fold_line=False, cut_line=False)
    wide = build_standee(cut, 1.0, cfg, 200, (210, 297))
    sym = build_standee(fake_cutout(300, 400), 1.0, cfg, 200, (210, 297))
    assert wide.width_mm > sym.width_mm + 3  # il foglio si allarga per il braccio
    W, tab_c = _feet_and_tab(wide, cfg, cut)
    assert abs(tab_c - W / 2) <= 1  # la linguetta è centrata nel foglio, i piedi sopra di lei


def test_fit_to_base_shrinks_instead_of_widening():
    cut = _arm_figure()
    cfg = LayoutSettings(two_sided=False, fold_line=False, cut_line=False)
    wide = build_standee(cut, 1.0, cfg, 200, (210, 297))
    fit = build_standee(cut, 1.0, cfg, 200, (210, 297), fit_to_base=True)
    assert abs(fit.width_mm - (25.4 + 2)) < 0.3  # largo quanto la base + margini
    assert fit.height_mm < wide.height_mm  # figura più piccola
    # None = usa l'impostazione generale
    on = LayoutSettings(two_sided=False, fold_line=False, cut_line=False, fit_to_base=True)
    assert build_standee(cut, 1.0, on, 200, (210, 297)).image.size == fit.image.size
    # figura simmetrica: identica con o senza l'opzione
    assert build_standee(fake_cutout(), 1.0, cfg, 200, (210, 297), fit_to_base=True).image.size == \
        build_standee(fake_cutout(), 1.0, cfg, 200, (210, 297)).image.size


def test_tab_width_and_height_settings():
    cut = fake_cutout()
    base = LayoutSettings(two_sided=False, fold_line=False, cut_line=False)
    std = build_standee(cut, 1.0, base, 200, (210, 297))
    auto = build_standee(cut, 1.0, LayoutSettings(two_sided=False, fold_line=False, cut_line=False, tab_width_mm=0), 200, (210, 297))
    assert auto.image.size == std.image.size
    huge = build_standee(cut, 1.0, LayoutSettings(two_sided=False, fold_line=False, cut_line=False, tab_width_mm=99), 200, (210, 297))
    assert huge.image.size == std.image.size  # limitata alla base
    narrow = build_standee(cut, 1.0, LayoutSettings(two_sided=False, fold_line=False, cut_line=False, tab_width_mm=10), 200, (210, 297))
    a = np.array(narrow.image)[:, :, 3] > 0
    assert abs(a[-2].sum() - 10 * 200 / 25.4) <= 2
    tall = build_standee(cut, 1.0, LayoutSettings(two_sided=False, fold_line=False, cut_line=False, tab_mm=10), 200, (210, 297))
    assert abs((tall.height_mm - std.height_mm) - 4) < 0.3


def test_close_gaps_opt_out():
    cut = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(cut)
    d.rectangle((0, 0, 199, 299), fill=(200, 40, 40, 255))
    d.rectangle((95, 150, 104, 299), fill=(0, 0, 0, 0))  # fessura stretta tra le "gambe"
    kw = dict(two_sided=False, fold_line=False, cut_line=False, cut_margin_mm=0.5)
    closed = np.array(build_standee(cut, 1.0, LayoutSettings(**kw), 200, (210, 297)).image)[:, :, 3]
    opened = np.array(build_standee(cut, 1.0, LayoutSettings(**kw), 200, (210, 297), close_gaps=False).image)[:, :, 3]
    h, w = closed.shape
    assert closed[h * 2 // 3: h - 60, w // 2].all()  # senza opt-out la fessura è chiusa
    assert not opened[h * 2 // 3: h - 60, w // 2].all()  # con opt-out resta aperta


def test_entry_fit_override_in_sheets():
    cfg = LayoutSettings(two_sided=False)
    cut = _arm_figure()
    a = build_sheets([Entry(cut, 1.0, 1, "a")], cfg, 100)
    b = build_sheets([Entry(cut, 1.0, 1, "a", fit_to_base=True)], cfg, 100)
    assert b.standees[0].width_mm < a.standees[0].width_mm
    cache: dict = {}
    build_sheets([Entry(cut, 1.0, 1, "a", key=1)], cfg, 100, cache)
    build_sheets([Entry(cut, 1.0, 1, "a", key=1, fit_to_base=True)], cfg, 100, cache)
    assert len(cache) == 2


def test_scale_by_height_but_width_capped_at_base():
    cfg = LayoutSettings(two_sided=False, fold_line=False, cut_line=False)
    a = build_standee(fake_cutout(100, 400), 1.0, cfg, 150, (210, 297))
    b = build_standee(fake_cutout(60, 400), 1.0, cfg, 150, (210, 297))
    assert abs(a.height_mm - b.height_mm) < 0.3  # strette: stessa altezza
    wide = build_standee(fake_cutout(400, 400), 1.0, cfg, 150, (210, 297))
    assert wide.height_mm < a.height_mm  # larga: ridotta per non superare la base
    assert wide.width_mm <= 25.4 + 2 + 0.3  # mai più larga di quadretto + margini
    big = build_standee(fake_cutout(400, 400), 2.0, cfg, 150, (210, 297))  # taglia Grande: base da 2 quadretti
    assert 50.8 < big.width_mm <= 50.8 + 2.3
