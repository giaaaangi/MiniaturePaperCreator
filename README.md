# Miniature Paper Creator

Trasforma delle immagini (anche con lo sfondo) in **fogli PDF di miniature 2D in piedi** per D&D:
scontorno automatico in locale, ridimensionamento sulla griglia, impaginazione su A4/Letter/A3.

## Come funziona

1. **Aggiungi** le immagini (bottone, cartella intera o trascinandole nella finestra).
2. Lo **scontorno** parte da solo (modello AI locale, nessun dato esce dal PC). Selezionando una riga
   vedi originale e risultato affiancati; ogni parametro si può ritoccare e il risultato si aggiorna.
3. Se uno scontorno non è perfetto, selezionalo e ritocca **«Scontorno di questa immagine»** (sotto l'anteprima):
   i valori che cambi valgono solo per quell'immagine (in grassetto), gli altri seguono le impostazioni generali.
   Il pulsante ↻ sulla scheda (o «Ricalcola questa immagine») rifà solo quella; «Usa impostazioni generali» annulla le modifiche.
4. Per ogni immagine scegli **copie** e **taglia** (Minuscola, Piccola/Media, Grande, Enorme, Mastodontica)
   oppure usa «A tutte» per impostarle in blocco.
5. Nella scheda **Anteprima fogli** vedi l'impaginazione reale.
6. **Esporta PDF** e stampa al **100 % / dimensione reale** (niente «adatta alla pagina»).

Ogni sagoma è: figura → linguetta bianca che entra nella base con fessura → (piega tratteggiata) → retro
speculare. Piegata a metà diventa una miniatura fronte/retro. Disattiva «Fronte + retro» per stampare solo il
fronte. La linea di taglio è **tratteggiata** scura, quella di piega tratteggiata chiara; entrambe sono opzionali.

### Valori predefiniti (mappe D&D standard)
- cella 25,4 mm (1 pollice); per i quadretti da 30 mm cambia «Cella della griglia»
- figura alta al massimo 1,5 celle, linguetta 6 mm, margine di taglio 1 mm
- foglio A4, margine 10 mm, 3 mm tra le sagome
- scontorno `isnet-general-use`, bordo contratto di 1 px

Le sagome più grandi del foglio vengono rimpicciolite automaticamente (e te lo segnala).

## Installazione

Serve **Python 3.10 – 3.13** (testato con 3.12; la 3.14 non è verificata con tutte le dipendenze).
Le librerie sono elencate in [`requirements.txt`](requirements.txt): installale come preferisci.
Poi l'app si avvia con `python run.py` (non serve installare il pacchetto).

### Con pip e un ambiente virtuale (consigliato)

**Linux / macOS**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python run.py
```

**Windows (PowerShell)**
```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python run.py
```
Se PowerShell blocca l'attivazione: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
Dal prompt dei comandi (cmd) l'attivazione è `.venv\Scripts\activate.bat`.

Le volte successive basta riattivare l'ambiente (`source .venv/bin/activate` oppure `.venv\Scripts\Activate.ps1`)
e lanciare `python run.py`.

### Senza ambiente virtuale
```bash
python -m pip install -r requirements.txt
python run.py
```
Funziona, ma installa le librerie nel Python di sistema (su alcune distribuzioni Linux pip lo rifiuta).

### Con uv, conda o altro
Qualsiasi gestore va bene, purché installi le librerie di `requirements.txt` in un Python 3.10–3.13. Esempio con uv:
```bash
uv venv --python 3.12
uv pip install -r requirements.txt
uv run python run.py
```

### Installarlo come comando (opzionale)
```bash
python -m pip install -e .
miniature-paper-creator
```

> **Primo avvio:** il modello di scontorno (~180 MB) viene scaricato una volta sola nella cartella `.rembg`
> della tua home; dopo funziona offline. I modelli più precisi (`birefnet-*`) sono più grandi e lenti.

### Piattaforme
- **Linux / Windows / macOS**: supportati (interfaccia Qt/PySide6, scontorno su CPU).
- **iOS/iPadOS**: non è possibile con questo approccio (Python + Qt + onnxruntime non girano su iOS).
  Puoi comunque generare il PDF su un computer e stamparlo da iPhone/iPad.

## Da riga di comando (automazione)

```bash
python run.py build cartella_immagini/ -o miniature.pdf --copies 2 --size 1
python run.py build goblin.png drago.png --size 3 --single-sided --page Letter
```

Opzioni utili: `--cell-mm`, `--max-height-cells`, `--tab-mm`, `--model`, `--matting`, `--dpi`.

## Consigli
- Immagini con soggetto ben distinto dallo sfondo vengono meglio; se resta un alone, aumenta «Contrai bordo».
- Se l'immagine è già scontornata (PNG trasparente) viene riconosciuta e non rielaborata; puoi anche
  togliere la spunta «Scontorna» per riga.
- «Alpha matting» migliora capelli/pellicce ma è molto più lento.
- I parametri vengono ricordati tra una sessione e l'altra.

## Test

```bash
python -m pip install pytest
PYTHONPATH=src python -m pytest
```

## Struttura

```
src/miniature_paper_creator/
  cutout.py     scontorno (rembg) e post-elaborazione della maschera
  standee.py    sagoma: figura + linguetta + retro + linee di taglio/piega
  layout.py     impaginazione (shelf packing) e rendering dell'anteprima
  pdf.py        esportazione PDF in scala reale (reportlab)
  settings.py   parametri e valori predefiniti
  gui/          interfaccia PySide6
```
