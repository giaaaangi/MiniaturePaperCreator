# Miniature Paper Creator

Da immagini a fogli PDF di miniature 2D in piedi per D&D: scontorno automatico in locale, ridimensionamento
sulla griglia, impaginazione pronta da stampare e ritagliare.

## Installazione

Serve Python 3.10–3.13 (testato con 3.12).

```bash
python -m pip install -r requirements.txt
python run.py
```

Se preferisci un ambiente virtuale:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

Al primo scontorno viene scaricato il modello AI (~180 MB); poi funziona offline.

## Uso

1. Aggiungi le immagini: trascinale nella finestra (file, cartelle, link o un'immagine dal browser), usa «Aggiungi
   da link» oppure premi **Ctrl+V** per incollare un link, dei file, una cartella o un'immagine copiata. Poi premi **Scontorna**: lo scontorno parte solo su richiesta
   (se cambi le impostazioni, le immagini già fatte risultano «da aggiornare» finché non lo ripremi).
2. Imposta copie e taglia di ogni miniatura. Seleziona una riga per controllare lo scontorno (a destra vedi la
   miniatura com'è sul foglio, con le linee di taglio) e, se serve, cambiare le impostazioni solo per quell'immagine.
3. Controlla l'impaginazione nella scheda «Anteprima dei fogli».
4. **Esporta PDF** e stampa al 100% (dimensione reale).

Ogni sagoma ha la figura, una linguetta per la base con fessura e, opzionalmente, il retro speculare da piegare
sulla linea tratteggiata. Le misure di default sono per mappe con quadretti da 25,4 mm.

La linguetta è centrata sui **piedi** della figura (non sul riquadro dell'immagine): se un braccio o un'arma
sporge, il foglio si allarga ma la miniatura sta dritta. Con «Entra nella base» (globale o per singola
miniatura) la figura viene invece rimpicciolita finché sta tutta nella larghezza della linguetta. Larghezza e
altezza della linguetta si regolano nel gruppo «Foglio». La sagoma di taglio è sempre piena (niente buchi né
fessure strette); chi usa strumenti di taglio specializzati la può disattivare in «Impostazioni avanzate».

## Riga di comando

Senza argomenti `python run.py` apre la GUI; `python run.py build ...` lavora da terminale senza mai caricare PySide6.

```bash
python run.py build mostri/ -o mostri.pdf --copies 2
python run.py build goblin.png:4 drago.png@mastodontica https://esempio.it/orco.png:2@grande --png-dir anteprime/
```

**Ingressi** (anche mischiati): file, cartelle e link http(s) di immagini. Copie e taglia per singola miniatura si
indicano con `INPUT[:COPIE][@TAGLIA]` (es. `goblin.png:3`, `drago.png@4`, `orco.png:2@grande`); senza suffisso valgono
`--copies` e `--size`. I percorsi Windows (`C:\mostri\goblin.png`) funzionano: le copie sono riconosciute solo se sono
un numero in fondo. I link non scaricabili o i file non validi vengono segnalati su stderr e saltati; se non resta
nulla il codice di uscita e' 1 (2 per errori d'uso).

**Taglia** (`--size`, `@TAGLIA`): numero di celle (`1`, `2`, `0.5`), etichetta di `--list-sizes` o alias breve
(`minuscola/t`, `piccola/media/s/m`, `grande/l`, `enorme/h`, `mastodontica/g`).
`--list-models` e `--list-sizes` elencano modelli e taglie.

**Opzioni** (i default sono quelli della GUI; `python run.py build --help` li mostra tutti):

- uscita: `-o PDF`, `--png-dir DIR` (salva anche `foglio-N.png`), `--dpi`
- scontorno: `--model`, `--max-side`, `--matting`, `--no-use-existing-alpha`
- ritocco: `--edge-shrink`, `--smooth`, `--min-blob-pct`, `--fill-holes`, `--strip-outline`, `--strip-outline-px`,
  `--strip-outline-tol`, `--no-close-gaps`, `--close-gaps-mm`
- sagoma e foglio: `--page {A4,A3,Letter}`, `--page-margin`, `--gap`, `--cell-mm`, `--max-height-cells`, `--tab-mm`,
  `--tab-width-mm`, `--fit-to-base`, `--single-sided`, `--cut-margin-mm`, `--no-cut-line`, `--no-fold-line`,
  `--no-optimize`

## Test

```bash
python -m pip install pytest
PYTHONPATH=src python -m pytest
```
