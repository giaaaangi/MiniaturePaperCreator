"""Test della riga di comando (nessun download di modelli, nessuna rete esterna)."""
import contextlib
import functools
import http.server
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from miniature_paper_creator.__main__ import main, parse_size, parse_spec

SRC = Path(__file__).resolve().parent.parent / "src"


def make_png(path: Path, color=(200, 40, 40)) -> Path:
    """Figura su sfondo trasparente (così use_existing_alpha evita il modello AI)."""
    im = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((30, 20, 170, 280), fill=color + (255,))
    im.save(path)
    return path


@contextlib.contextmanager
def local_server(directory: Path):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_parse_spec():
    assert parse_spec("goblin.png") == ("goblin.png", None, None)
    assert parse_spec("goblin.png:3") == ("goblin.png", 3, None)
    assert parse_spec("drago.png@4") == ("drago.png", None, "4")
    assert parse_spec("https://x.it/a.png:2@grande") == ("https://x.it/a.png", 2, "grande")
    assert parse_spec("C:\\mostri\\goblin.png") == ("C:\\mostri\\goblin.png", None, None)
    assert parse_spec("C:\\mostri\\goblin.png:2") == ("C:\\mostri\\goblin.png", 2, None)
    assert parse_spec("C:5") == ("C:5", None, None)
    assert parse_spec("http://localhost:8080") == ("http://localhost:8080", None, None)


def test_parse_size():
    assert parse_size("2") == 2.0
    assert parse_size("0,5") == 0.5
    assert parse_size("1/2") == 0.5
    assert parse_size("Grande") == 2.0
    assert parse_size("Grande (2×2 celle)") == 2.0
    assert parse_size("mastodontica") == 4.0
    assert parse_size("m") == 1.0
    for bad in ("boh", "0", "-1"):
        with pytest.raises(ValueError):
            parse_size(bad)


def test_build_completo_con_png_e_opzioni(tmp_path, capsys):
    a = make_png(tmp_path / "a.png")
    cart = tmp_path / "cart"
    cart.mkdir()
    make_png(cart / "b.png", (40, 40, 200))
    out = tmp_path / "sub" / "out.pdf"
    png = tmp_path / "anteprime"
    code = main(["build", str(a) + ":3", str(cart) + "@grande", "-o", str(out), "--png-dir", str(png),
                 "--page", "A3", "--single-sided", "--no-cut-line", "--no-fold-line", "--no-optimize",
                 "--edge-shrink", "0", "--smooth", "0", "--gap", "5", "--dpi", "100", "--no-close-gaps"])
    assert code == 0, capsys.readouterr().err
    assert out.read_bytes().startswith(b"%PDF")
    assert (png / "foglio-1.png").exists()
    with Image.open(png / "foglio-1.png") as im:
        assert im.size[0] > im.size[1] * 0.7  # A3: 297x420 mm
    assert "4 sagome" in capsys.readouterr().out  # 3 copie di a + 1 di b


def test_ingresso_link_http(tmp_path, capsys):
    srv_dir = tmp_path / "web"
    srv_dir.mkdir()
    make_png(srv_dir / "orco.png")
    out = tmp_path / "out.pdf"
    with local_server(srv_dir) as base:
        code = main(["build", f"{base}/orco.png:2", f"{base}/non-esiste.png", "-o", str(out)])
    cap = capsys.readouterr()
    assert code == 0
    assert out.exists() and "2 sagome" in cap.out
    assert "non-esiste.png" in cap.err  # errore segnalato, si prosegue con le valide


def test_nessuna_immagine_valida(tmp_path, capsys):
    code = main(["build", str(tmp_path / "manca.png"), "-o", str(tmp_path / "o.pdf")])
    assert code == 1
    assert "nessuna immagine valida" in capsys.readouterr().err
    assert not (tmp_path / "o.pdf").exists()


def test_errori_di_uso(tmp_path, capsys):
    img = make_png(tmp_path / "a.png")
    for argv in (["build"], ["build", str(img), "--size", "boh"], ["build", str(img) + "@boh"],
                 ["build", str(img), "--page", "B5"], ["build", str(img), "--cell-mm", "0"]):
        with pytest.raises(SystemExit) as e:
            main(argv)
        assert e.value.code == 2
        assert "Traceback" not in capsys.readouterr().err


def test_list_models_e_sizes(capsys):
    assert main(["--list-models"]) == 0
    assert "isnet-general-use" in capsys.readouterr().out
    assert main(["build", "--list-sizes"]) == 0
    assert "Grande" in capsys.readouterr().out


def test_build_non_importa_pyside6():
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "from miniature_paper_creator.__main__ import main\n"
        "try: main(['build', '--help'])\n"
        "except SystemExit: pass\n"
        "main(['--list-models'])\n"
        "assert not any(m.split('.')[0].startswith('PySide') for m in sys.modules), 'PySide importato'\n"
    ) % str(SRC)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "--png-dir" in r.stdout
