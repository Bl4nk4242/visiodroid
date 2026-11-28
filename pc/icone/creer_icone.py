"""Dessine l'icône de Visiodroid pour le PC : visiodroid.png et visiodroid.ico.

L'icône : un téléphone blanc avec un objectif photo et un point rouge
« en direct », sur un carré bleu aux coins arrondis. C'est le même dessin
que l'icône de l'app Android (android/app/src/main/res/drawable/ic_launcher_*.xml),
avec les mêmes coordonnées (grille de 108 x 108).

N'utilise que numpy et OpenCV, déjà nécessaires à Visiodroid.
À relancer seulement si on change le dessin :
    python creer_icone.py
"""

import os
import struct

import cv2
import numpy as np

DOSSIER_PC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAILLES_ICO = [16, 24, 32, 48, 64, 128, 256]

# Couleurs (rouge, vert, bleu)
BLEU_HAUT = (0x2F, 0x7B, 0xEA)
BLEU_BAS = (0x1A, 0x4F, 0xB8)
BLANC = (0xFF, 0xFF, 0xFF)
GRIS_HAUT_PARLEUR = (0xC5, 0xD3, 0xEA)
BLEU_NUIT = (0x12, 0x30, 0x6B)
BLEU_OBJECTIF = (0x2F, 0x7B, 0xEA)
NOIR_BLEU = (0x0B, 0x1E, 0x45)
ROUGE = (0xFF, 0x4D, 0x4D)

# Le dessin utile occupe à peu près les coordonnées 22..86 de la grille Android :
# on l'agrandit pour remplir l'icône du PC.
ZONE = (14.0, 94.0)  # de 14 à 94 sur la grille -> toute la largeur de l'icône


def _rectangle_arrondi(x, y, x0, y0, x1, y1, r):
    """Distance signée à un rectangle aux coins arrondis (négative à l'intérieur)."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    dx = np.abs(x - cx) - ((x1 - x0) / 2 - r)
    dy = np.abs(y - cy) - ((y1 - y0) / 2 - r)
    exterieur = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0))
    interieur = np.minimum(np.maximum(dx, dy), 0)
    return exterieur + interieur - r


def _cercle(x, y, cx, cy, r):
    return np.hypot(x - cx, y - cy) - r


def dessiner(taille):
    """Renvoie l'icône en taille x taille pixels (tableau BGRA)."""
    debut, fin = ZONE
    unite = (fin - debut) / taille  # unités de la grille par pixel
    # Coordonnées (dans la grille Android) du centre de chaque pixel.
    pixels = (np.arange(taille) + 0.5) * unite + debut
    x, y = np.meshgrid(pixels, pixels)

    def couverture(distance):
        """Part du pixel couverte par la forme (bords adoucis, sans escalier)."""
        return np.clip(0.5 - distance / unite, 0, 1)[..., None]

    image = np.zeros((taille, taille, 3))
    alpha = np.zeros((taille, taille, 1))

    def peindre(distance, couleur):
        nonlocal image
        c = couverture(distance)
        image = image * (1 - c) + np.array(couleur, dtype=float) * c

    # Fond : carré bleu dégradé aux coins arrondis.
    t = ((y - debut) / (fin - debut))[..., None]
    degrade = np.array(BLEU_HAUT, dtype=float) * (1 - t) + np.array(BLEU_BAS, dtype=float) * t
    fond = couverture(_rectangle_arrondi(x, y, debut, debut, fin, fin, 17))
    image = degrade * fond
    alpha = fond

    # Téléphone, haut-parleur, objectif, reflet et point « en direct ».
    peindre(_rectangle_arrondi(x, y, 38, 28, 70, 80, 7), BLANC)
    peindre(_rectangle_arrondi(x, y, 50, 32.5, 58, 34.5, 1), GRIS_HAUT_PARLEUR)
    peindre(_cercle(x, y, 54, 50, 11), BLEU_NUIT)
    peindre(_cercle(x, y, 54, 50, 7.5), BLEU_OBJECTIF)
    peindre(_cercle(x, y, 54, 50, 4.5), NOIR_BLEU)
    peindre(_cercle(x, y, 51, 47, 1.8), BLANC)
    peindre(_cercle(x, y, 64, 74, 2.2), ROUGE)

    # Couleurs « prémultipliées » -> normales, puis RVB -> BVR (ordre d'OpenCV).
    couleurs = np.where(alpha > 0, image / np.maximum(alpha, 1e-6), 0)
    bgra = np.concatenate([couleurs[..., ::-1], alpha * 255], axis=2)
    return np.clip(bgra + 0.5, 0, 255).astype(np.uint8)


def png(taille):
    ok, donnees = cv2.imencode(".png", dessiner(taille))
    assert ok
    return donnees.tobytes()


def ecrire_ico(chemin):
    """Fichier .ico (Windows) contenant toutes les tailles, chacune en PNG."""
    images = [png(t) for t in TAILLES_ICO]
    entete = struct.pack("<HHH", 0, 1, len(images))
    position = 6 + 16 * len(images)
    repertoire = b""
    for taille, donnees in zip(TAILLES_ICO, images):
        cote = 0 if taille >= 256 else taille  # 0 veut dire 256
        repertoire += struct.pack("<BBBBHHII", cote, cote, 0, 0, 1, 32, len(donnees), position)
        position += len(donnees)
    with open(chemin, "wb") as fichier:
        fichier.write(entete + repertoire + b"".join(images))


if __name__ == "__main__":
    with open(os.path.join(DOSSIER_PC, "visiodroid.png"), "wb") as f:
        f.write(png(256))
    ecrire_ico(os.path.join(DOSSIER_PC, "visiodroid.ico"))
    print("Icônes écrites dans", DOSSIER_PC)
