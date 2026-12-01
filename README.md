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

1. Trascina le immagini (o cartelle) nella finestra: lo scontorno parte da solo.
2. Imposta copie e taglia di ogni miniatura. Seleziona una riga per controllare lo scontorno e, se serve,
   cambiare le impostazioni solo per quell'immagine.
3. Controlla l'impaginazione nella scheda «Anteprima dei fogli».
4. **Esporta PDF** e stampa al 100% (dimensione reale).

Ogni sagoma ha la figura, una linguetta per la base con fessura e, opzionalmente, il retro speculare da piegare
sulla linea tratteggiata. Le misure di default sono per mappe con quadretti da 25,4 mm.

## Riga di comando

```bash
python run.py build cartella_immagini/ -o miniature.pdf --copies 2 --size 1
```

Opzioni: `--cell-mm`, `--max-height-cells`, `--tab-mm`, `--page {A4,A3,Letter}`, `--model`, `--matting`,
`--single-sided`, `--dpi`.

## Test

```bash
python -m pip install pytest
PYTHONPATH=src python -m pytest
```
