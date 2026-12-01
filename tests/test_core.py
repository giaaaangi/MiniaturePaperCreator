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
