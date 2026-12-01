"""Avvio senza installare il pacchetto: `python run.py` (apre la GUI) oppure `python run.py build ...`."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

HELP = """
Manca la libreria «{mod}» nel Python che stai usando:
    {exe}  (Python {ver})

Probabilmente non hai attivato l'ambiente virtuale o non hai ancora installato le dipendenze.

  1) Se hai già creato l'ambiente virtuale, attivalo e rilancia:
       Linux/macOS :  source .venv/bin/activate
       Windows     :  .venv\\Scripts\\Activate.ps1
       poi         :  python run.py

  2) Altrimenti crealo e installa le dipendenze (serve Python 3.10-3.13):
       python3 -m venv .venv
       source .venv/bin/activate        (Windows: .venv\\Scripts\\Activate.ps1)
       python -m pip install -r requirements.txt
       python run.py

Dettagli nel README.md.
"""

if __name__ == "__main__":
    try:
        from miniature_paper_creator.__main__ import main

        code = main()
    except ModuleNotFoundError as e:
        if e.name and e.name.split(".")[0] == "miniature_paper_creator":
            raise
        v = sys.version_info
        print(HELP.format(mod=e.name, exe=sys.executable, ver=f"{v.major}.{v.minor}.{v.micro}"), file=sys.stderr)
        code = 1
    raise SystemExit(code)
