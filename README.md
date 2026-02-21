# 🖼️ mosaik – Foto-Mosaik-Generator

Erstellt ein hochauflösendes Foto-Mosaik aus einem Pool von Bildern. Das Hauptbild wird in ein Raster aufgeteilt und jede Kachel durch das farblich passendste Bild aus dem Pool ersetzt. Ein optionaler Overlay legt das Original darüber, um Formen und Kontrast zu erhalten.

## Features

- **Farb-Optimierung** via randomisiertem Swap-Algorithmus (minimiert quadratischen Farbabstand)
- **Duplikat-Kontrolle** – max. Verwendungsanzahl pro Bild und Mindestabstand zwischen Wiederholungen konfigurierbar
- **Smart-Crop** – Pool-Bilder werden automatisch zugeschnitten, um das Kachel-Seitenverhältnis einzuhalten
- **Druckqualität** – Ausgabe als sRGB TIFF mit LZW-Kompression (verlustfrei)
- **Alle Parameter per CLI** konfigurierbar

## Anforderungen

- Python 3.10+
- [uv](https://github.com/astral-sh/uv) (empfohlen) oder pip
- `Pillow` und `numpy`

## Installation

```bash
git clone https://github.com/<dein-user>/mosaik.git
cd mosaik
uv sync        # oder: pip install pillow numpy
```

## Verwendung

```bash
uv run mosaik.py --hauptbild main.jpg --pool bilder_pool/
```

### Alle Optionen

| Parameter | Standard | Beschreibung |
|---|---|---|
| `--hauptbild` | *(Pflicht)* | Pfad zum Hauptbild |
| `--pool` | *(Pflicht)* | Pfad zum Bilder-Pool-Ordner |
| `--breite-cm` | `70` | Zielbreite in cm |
| `--hoehe-cm` | `100` | Zielhöhe in cm |
| `--dpi` | `300` | Auflösung in DPI |
| `--kacheln-x` | `40` | Anzahl Kacheln horizontal |
| `--kacheln-y` | `25` | Anzahl Kacheln vertikal |
| `--overlay` | `0.5` | Overlay-Stärke 0.0–1.0 |
| `--max-use` | `2` | Maximale Verwendung pro Bild |
| `--min-dist` | `10` | Mindestabstand (Kacheln) zwischen Duplikaten |
| `--iterationen` | `2000000` | Anzahl Swap-Iterationen |
| `--output` | *(auto)* | Ausgabedateiname (Standard: Datum + DPI) |

### Beispiele

```bash
# Schneller Test mit niedriger Auflösung
uv run mosaik.py --hauptbild main.jpg --pool bilder_pool/ \
    --dpi 72 --kacheln-x 20 --kacheln-y 15 --iterationen 100000

# Hochqualitäts-Druck (kein Duplikat erlaubt)
uv run mosaik.py --hauptbild main.jpg --pool bilder_pool/ \
    --dpi 300 --kacheln-x 60 --kacheln-y 40 \
    --max-use 1 --min-dist 20 --output mein_mosaik.tiff
```

## Ausgabe

Die fertige Datei wird als TIFF mit sRGB-Farbprofil und LZW-Kompression gespeichert – optimal für den Druck. Der Dateiname enthält DPI und Zeitstempel (z. B. `mosaik_fertig_optimized_300_2026-02-21_15:53:44.tiff`), sofern kein `--output` angegeben wurde.

## Algorithmus

1. **Laden** – Pool-Bilder werden smart-gecroppt und auf Kachel-Größe skaliert
2. **Grid** – Hauptbild wird in `kacheln-x × kacheln-y` Kacheln zerlegt, Durchschnittsfarbe pro Kachel berechnet
3. **Initialisierung** – Jedes Pool-Bild wird (soweit nötig) randomisiert zugewiesen
4. **Trennungsphase** – Duplikate mit zu geringem Abstand werden zwingend getrennt
5. **Swap-Loop** – Zufällige Paare werden getauscht, sofern der Tausch die Farbqualität verbessert und Abstandsbedingungen einhält
6. **Rendering** – Mosaikbild wird aufgebaut, Overlay wird angewendet, TIFF wird gespeichert
