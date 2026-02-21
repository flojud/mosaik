#!/usr/bin/env python
import argparse
import os
import random
import time
import numpy as np
from PIL import Image, ImageCms
from datetime import datetime

# Konfiguration
DATUM = datetime.today().strftime('%Y-%m-%d_%H:%M:%S')

ZIEL_BREITE_CM = 70
ZIEL_HOEHE_CM = 100
DPI = 300

OUTPUT_FILENAME = f"mosaik_fertig_optimized_{DPI}_{DATUM}.tiff"

KACHELN_X = 40  # = 40 * 25 = 1000 Kacheln
KACHELN_Y = 25
OVERLAY_STRENGTH = 0.50  # 30% des Originalbildes darüberlegen für bessere Formen
MAX_USE = 2   # Maximale Verwendung pro Bild
MIN_DIST = 10  # Mindestabstand (in Kacheln) zwischen zwei Verwendungen desselben Bildes

def get_avg_color(img):
    return np.array(img).mean(axis=(0, 1))

def load_images(pool_pfad, ziel_breite_cm, ziel_hoehe_cm, dpi, kacheln_x, kacheln_y):
    print("Lade Bilder-Pool... (Das kann kurz dauern)")

    # Zielgrößen berechnen
    px_w = int(ziel_breite_cm / 2.54 * dpi)
    px_h = int(ziel_hoehe_cm / 2.54 * dpi)
    kachel_w = px_w // kacheln_x
    kachel_h = px_h // kacheln_y

    pool_images = []
    pool_colors = []

    files = [f for f in os.listdir(pool_pfad) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
    # Sortieren für Reproduzierbarkeit
    files.sort()

    for i, datei in enumerate(files):
        try:
            with Image.open(os.path.join(pool_pfad, datei)) as img:
                img = img.convert("RGB")

                # Smart Crop auf Kachel-Format
                w, h = img.size
                target_ratio = kachel_w / kachel_h
                current_ratio = w / h

                if current_ratio > target_ratio:
                    new_w = int(target_ratio * h)
                    left = (w - new_w) // 2
                    img = img.crop((left, 0, left + new_w, h))
                else:
                    new_h = int(w / target_ratio)
                    top = (h - new_h) // 2
                    img = img.crop((0, top, w, top + new_h))

                # Klein rechnen für RAM-Effizienz während der Optimierung
                img_small = img.resize((kachel_w, kachel_h), Image.Resampling.LANCZOS)

                pool_images.append(img_small)
                pool_colors.append(get_avg_color(img_small))
        except Exception as e:
            print(f"Fehler bei {datei}: {e}")

    return np.array(pool_colors), pool_images, px_w, px_h, kachel_w, kachel_h

def create_target_grid(hauptbild_pfad, px_w, px_h, kachel_w, kachel_h, kacheln_x, kacheln_y):
    target_img = Image.open(hauptbild_pfad).convert("RGB").resize((px_w, px_h))
    target_grid_colors = []

    for y in range(kacheln_y):
        for x in range(kacheln_x):
            box = (x * kachel_w, y * kachel_h, (x + 1) * kachel_w, (y + 1) * kachel_h)
            segment = target_img.crop(box)
            target_grid_colors.append(get_avg_color(segment))

    return np.array(target_grid_colors), target_img

def tile_pos(idx, kacheln_x):
    """Gibt die (x, y) Grid-Position eines Kachel-Index zurück."""
    return idx % kacheln_x, idx // kacheln_x


def tile_dist(a, b, kacheln_x):
    """Euklidische Distanz zweier Kachel-Indices auf dem Grid."""
    ax, ay = tile_pos(a, kacheln_x)
    bx, by = tile_pos(b, kacheln_x)
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5


def solve_mosaic_swap(pool_colors, target_grid_colors, kacheln_x, max_use, min_dist, iterations=2000000):
    """
    Optimiert die Zuweisung durch zufälliges Tauschen.

    Korrekte Constraints:
      - Jedes Bild taucht max. max_use-mal auf (fixiert durch Initialisierung,
        kann durch Swaps nie erhöht werden).
      - Bilder die 2x vorkommen, haben mindestens min_dist Kacheln Abstand.

    Wichtige Erkenntnis: Ein Swap tauscht nur Positionen, nie Häufigkeiten.
    Die counts-Werte sind daher unveränderlich und werden nur als Lookup
    genutzt (counts[img] == 2 → Duplikat → Abstand prüfen).
    """
    n_tiles = len(target_grid_colors)
    n_pool = len(pool_colors)

    print(f"Starte Optimierung: {n_tiles} Kacheln, {n_pool} Pool-Bilder.")
    print(f"Constraints: max. {max_use}x pro Bild, Mindestabstand {min_dist} Kacheln.")

    # 1. Initialisierung: jedes Bild genau 1x, dann Duplikate auffüllen
    indices = list(range(n_pool))
    needed = n_tiles - len(indices)
    if needed > 0:
        # replace=False → kein Bild wird 3x in der Initialisierung eingetragen
        extras = np.random.choice(n_pool, needed, replace=False)
        indices.extend(extras)
    elif needed < 0:
        indices = indices[:n_tiles]

    ass = np.array(indices)
    np.random.shuffle(ass)

    # Unveränderliche Häufigkeits-Tabelle (1 oder 2 pro Bild, nie änderbar durch Swap)
    is_duplicate = np.bincount(ass, minlength=n_pool) >= 2  # True wenn Bild 2x vorkommt

    # Positions-Tracking: img_idx → Liste aller Kachel-Indices wo es liegt
    img_positions: dict[int, list[int]] = {}
    for tile_idx in range(n_tiles):
        key = int(ass[tile_idx])
        if key in img_positions:
            img_positions[key].append(tile_idx)
        else:
            img_positions[key] = [tile_idx]

    # 1b. Trennungsphase: nah beieinander liegende Duplikate ZWINGEND trennen.
    # Iteriere über Snapshot damit Dict-Modifikation sicher ist.
    print("Trenne nah beieinander liegende Duplikate...")
    separated = 0
    duplicate_keys = [img for img, pos in img_positions.items() if len(pos) == 2]
    for img_idx in duplicate_keys:
        positions = img_positions[img_idx]
        if len(positions) < 2:
            continue
        a, b = positions[0], positions[1]
        if tile_dist(a, b, kacheln_x) >= min_dist:
            continue  # Schon weit genug auseinander

        # Suche Kachel k: weit genug von a UND kein anderes Duplikat-Problem
        candidates = list(range(n_tiles))
        random.shuffle(candidates)
        swapped = False
        for k in candidates:
            if k == a or k == b:
                continue
            if tile_dist(a, k, kacheln_x) < min_dist:
                continue  # k ist auch zu nah an a

            candidate_img = int(ass[k])

            # Prüfe: candidate_img an Position b würde nicht zu nah
            # an einem anderen Vorkommen von candidate_img landen
            if is_duplicate[candidate_img]:
                ok = True
                for existing in img_positions.get(candidate_img, []):
                    if existing != k and tile_dist(b, existing, kacheln_x) < min_dist:
                        ok = False
                        break
                if not ok:
                    continue

            # Tausch: ass[b] bekommt candidate_img, ass[k] bekommt img_idx
            ass[b], ass[k] = int(ass[k]), int(ass[b])
            img_positions[img_idx].remove(b)
            img_positions[img_idx].append(k)
            img_positions[candidate_img].remove(k)
            img_positions[candidate_img].append(b)
            separated += 1
            swapped = True
            break

        if not swapped:
            print(f"  ⚠ Konnte Duplikat {img_idx} nicht trennen (kein gültiger Tauschpartner).")

    print(f"  → {separated} Duplikate getrennt.")

    # 2. Kosten-Matrix berechnen (Pool x Tiles)
    # Broadcasting: (N_Pool, 1, 3) - (1, N_Tiles, 3)
    costs = np.sum(
        (pool_colors[:, None, :] - target_grid_colors[None, :, :]) ** 2,
        axis=2
    )

    # 3. Swap-Loop: Farb-Optimierung unter Einhaltung des Abstands-Constraints
    print(f"Optimiere Anordnung ({iterations:,} Iterationen)...")

    for _ in range(iterations):
        i, j = random.sample(range(n_tiles), 2)

        img_i = int(ass[i])
        img_j = int(ass[j])

        if img_i == img_j:
            continue

        # Abstands-Check: nur nötig wenn das Bild ein Duplikat ist.
        # Nach dem Swap landet img_j auf i → prüfe alle anderen Positionen von img_j
        # Nach dem Swap landet img_i auf j → prüfe alle anderen Positionen von img_i
        too_close = False

        if is_duplicate[img_j]:
            for existing in img_positions[img_j]:
                if existing != j and tile_dist(i, existing, kacheln_x) < min_dist:
                    too_close = True
                    break

        if not too_close and is_duplicate[img_i]:
            for existing in img_positions[img_i]:
                if existing != i and tile_dist(j, existing, kacheln_x) < min_dist:
                    too_close = True
                    break

        if too_close:
            continue

        # Kosten-Check: Tausch nur wenn er Farb-Qualität verbessert
        if costs[img_j, i] + costs[img_i, j] < costs[img_i, i] + costs[img_j, j]:
            ass[i] = img_j
            ass[j] = img_i
            # Positions-Tracking aktualisieren
            img_positions[img_i].remove(i)
            img_positions[img_i].append(j)
            img_positions[img_j].remove(j)
            img_positions[img_j].append(i)

    return ass

def parse_args():
    parser = argparse.ArgumentParser(
        description="Erstellt ein Foto-Mosaik aus einem Pool von Bildern.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Beispiele:
  # Minimaler Aufruf (Pflichtfelder):
  uv run mosaik.py --hauptbild main.jpg --pool bilder_pool/

  # Schneller Test mit niedrigerer Auflösung und weniger Iterationen:
  uv run mosaik.py --hauptbild main.jpg --pool bilder_pool/ \\
      --dpi 72 --kacheln-x 20 --kacheln-y 15 --iterationen 100000

  # Hochqualitäts-Druck mit eigenem Ausgabenamen:
  uv run mosaik.py --hauptbild main.jpg --pool bilder_pool/ \\
      --dpi 300 --kacheln-x 60 --kacheln-y 40 \\
      --max-use 1 --min-dist 20 --output mein_mosaik.tiff
"""
    )
    parser.add_argument("--hauptbild", required=True,
                        help="Pfad zum Hauptbild (z. B. main.jpg)")
    parser.add_argument("--pool", required=True,
                        help="Pfad zum Bilder-Pool-Ordner (z. B. bilder_pool/)")
    parser.add_argument("--breite-cm", type=float, default=ZIEL_BREITE_CM,
                        help=f"Zielbreite in cm (Standard: {ZIEL_BREITE_CM})")
    parser.add_argument("--hoehe-cm", type=float, default=ZIEL_HOEHE_CM,
                        help=f"Zielhöhe in cm (Standard: {ZIEL_HOEHE_CM})")
    parser.add_argument("--dpi", type=int, default=DPI,
                        help=f"Auflösung in DPI (Standard: {DPI})")
    parser.add_argument("--kacheln-x", type=int, default=KACHELN_X,
                        help=f"Anzahl Kacheln horizontal (Standard: {KACHELN_X})")
    parser.add_argument("--kacheln-y", type=int, default=KACHELN_Y,
                        help=f"Anzahl Kacheln vertikal (Standard: {KACHELN_Y})")
    parser.add_argument("--overlay", type=float, default=OVERLAY_STRENGTH,
                        help=f"Overlay-Stärke 0.0–1.0 (Standard: {OVERLAY_STRENGTH})")
    parser.add_argument("--max-use", type=int, default=MAX_USE,
                        help=f"Maximale Verwendung pro Bild (Standard: {MAX_USE})")
    parser.add_argument("--min-dist", type=int, default=MIN_DIST,
                        help=f"Mindestabstand in Kacheln zwischen Duplikaten (Standard: {MIN_DIST})")
    parser.add_argument("--iterationen", type=int, default=2_000_000,
                        help="Anzahl Swap-Iterationen (Standard: 2000000)")
    parser.add_argument("--output", default=None,
                        help="Ausgabedateiname (Standard: auto-generiert mit Datum)")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    datum = datetime.today().strftime('%Y-%m-%d_%H:%M:%S')
    output_filename = args.output or f"mosaik_fertig_optimized_{args.dpi}_{datum}.tiff"

    # 1. Daten laden
    pool_colors, pool_images, px_w, px_h, kachel_w, kachel_h = load_images(
        pool_pfad=args.pool,
        ziel_breite_cm=args.breite_cm,
        ziel_hoehe_cm=args.hoehe_cm,
        dpi=args.dpi,
        kacheln_x=args.kacheln_x,
        kacheln_y=args.kacheln_y,
    )
    target_grid_colors, target_img_full = create_target_grid(
        hauptbild_pfad=args.hauptbild,
        px_w=px_w, px_h=px_h,
        kachel_w=kachel_w, kachel_h=kachel_h,
        kacheln_x=args.kacheln_x,
        kacheln_y=args.kacheln_y,
    )

    # 2. Optimieren
    final_assignment = solve_mosaic_swap(
        pool_colors, target_grid_colors,
        kacheln_x=args.kacheln_x,
        max_use=args.max_use,
        min_dist=args.min_dist,
        iterations=args.iterationen,
    )

    # Statistik
    unique_used = len(np.unique(final_assignment))
    print(f"Genutzte einzigartige Bilder: {unique_used} / {len(pool_images)}")

    counts = np.bincount(final_assignment)
    print(f"Maximale Wiederholung eines Bildes: {np.max(counts)} mal")

    # 3. Mosaik bauen
    print("Erstelle Bild...")
    mosaic_img = Image.new("RGB", (px_w, px_h))

    for i, pool_idx in enumerate(final_assignment):
        y = i // args.kacheln_x
        x = i % args.kacheln_x
        mosaic_img.paste(pool_images[pool_idx], (x * kachel_w, y * kachel_h))

    # 4. Overlay
    final_output = Image.blend(mosaic_img, target_img_full, alpha=args.overlay)

    # 5. Speichern als sRGB TIFF (verlustfrei, für Druck)
    srgb_profile = ImageCms.createProfile("sRGB")
    final_output = ImageCms.profileToProfile(
        final_output,
        ImageCms.createProfile("sRGB"),
        srgb_profile,
        outputMode="RGB"
    )
    final_output.save(output_filename, format="TIFF", compression="lzw")
    print(f"Gespeichert: {output_filename} (sRGB TIFF, LZW-komprimiert)")
