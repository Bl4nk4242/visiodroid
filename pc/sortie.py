"""Sorties possibles pour les images reçues du téléphone.

- FenetreAffichage : affiche le flux dans une fenêtre (aperçu, tests).
- WebcamVirtuelle  : envoie le flux dans une webcam virtuelle, utilisable
  par Teams, Discord, Zoom, OBS, le navigateur…
    * Windows 11 : caméra virtuelle d'OBS (OBS installé, pas besoin de le lancer) ;
    * Linux      : périphérique v4l2loopback (/dev/videoN).

Chaque sortie reçoit des images déjà décodées (tableaux numpy, couleurs BGR).
"""

import sys
import time

import cv2
import numpy as np


class ErreurSortie(Exception):
    """Problème avec une sortie (webcam virtuelle introuvable…), avec un message lisible."""


# ---------------------------------------------------------------------------
# Outils communs
# ---------------------------------------------------------------------------

def decoder_jpeg(jpeg):
    """Transforme les octets JPEG en image (ou None si l'image est abîmée)."""
    return cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)


def adapter_taille(image, largeur, hauteur):
    """
    Met l'image à la taille voulue sans la déformer : elle est agrandie ou
    réduite, puis centrée sur un fond noir si ses proportions sont différentes
    (bandes noires, comme à la télé).
    """
    h, l = image.shape[:2]
    if l == largeur and h == hauteur:
        return image
    echelle = min(largeur / l, hauteur / h)
    nouvelle_l, nouvelle_h = max(1, round(l * echelle)), max(1, round(h * echelle))
    redimensionnee = cv2.resize(image, (nouvelle_l, nouvelle_h), interpolation=cv2.INTER_AREA)
    if nouvelle_l == largeur and nouvelle_h == hauteur:
        return redimensionnee
    fond = np.zeros((hauteur, largeur, 3), dtype=np.uint8)
    x, y = (largeur - nouvelle_l) // 2, (hauteur - nouvelle_h) // 2
    fond[y:y + nouvelle_h, x:x + nouvelle_l] = redimensionnee
    return fond


def image_attente(largeur, hauteur, message):
    """
    Image affichée dans la webcam tant que le téléphone n'envoie rien :
    fond gris foncé, « Visiodroid » et un message.
    (Les polices d'OpenCV n'ont pas d'accents : écrire le message sans accents.)
    """
    image = np.full((hauteur, largeur, 3), 40, dtype=np.uint8)
    echelle = largeur / 1280  # textes proportionnels à la taille de l'image
    for texte, taille, epaisseur, y in (
        ("Visiodroid", 2.0, 4, 0.45),
        (message, 1.0, 2, 0.60),
    ):
        taille *= echelle
        epaisseur = max(1, round(epaisseur * echelle))
        (l, _), _ = cv2.getTextSize(texte, cv2.FONT_HERSHEY_SIMPLEX, taille, epaisseur)
        position = ((largeur - l) // 2, int(hauteur * y))
        cv2.putText(image, texte, position, cv2.FONT_HERSHEY_SIMPLEX, taille, (220, 220, 220), epaisseur, cv2.LINE_AA)
    return image


class CompteurImages:
    """Calcule le nombre d'images par seconde, mis à jour chaque seconde."""

    def __init__(self):
        self.images_par_seconde = 0.0
        self._nombre = 0
        self._debut = time.monotonic()

    def compter(self):
        self._nombre += 1
        ecoule = time.monotonic() - self._debut
        if ecoule >= 1.0:
            self.images_par_seconde = self._nombre / ecoule
            self._nombre = 0
            self._debut = time.monotonic()
            return True  # nouvelle valeur disponible
        return False


# ---------------------------------------------------------------------------
# Fenêtre d'aperçu
# ---------------------------------------------------------------------------

class FenetreAffichage:
    """Affiche le flux du téléphone dans une fenêtre, avec la taille et les images/seconde."""

    NOM = "Visiodroid - Q ou Echap pour quitter"

    def __init__(self):
        cv2.namedWindow(self.NOM, cv2.WINDOW_NORMAL)  # fenêtre redimensionnable
        self._compteur = CompteurImages()

    def envoyer(self, image):
        """Affiche une image. Renvoie False si l'utilisateur veut quitter."""
        self._compteur.compter()
        image = image.copy()  # on écrit dessus : ne pas abîmer l'image des autres sorties
        hauteur, largeur = image.shape[:2]
        texte = f"{largeur}x{hauteur}  {self._compteur.images_par_seconde:.0f} img/s"
        # Texte noir épais puis blanc fin par-dessus : lisible sur tout fond.
        cv2.putText(image, texte, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
        cv2.putText(image, texte, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

        cv2.imshow(self.NOM, image)
        touche = cv2.waitKey(1) & 0xFF
        if touche in (ord("q"), ord("Q"), 27):  # 27 = Échap
            return False
        # La croix de la fenêtre a été cliquée ?
        if cv2.getWindowProperty(self.NOM, cv2.WND_PROP_VISIBLE) < 1:
            return False
        return True

    def fermer(self):
        # Si la fenêtre a déjà été fermée par sa croix, OpenCV lève une erreur : on l'ignore.
        try:
            cv2.destroyWindow(self.NOM)
        except cv2.error:
            pass


# ---------------------------------------------------------------------------
# Webcam virtuelle
# ---------------------------------------------------------------------------

class WebcamVirtuelle:
    """
    Envoie les images dans une webcam virtuelle de taille fixe (ex. 1280x720).
    Les images du téléphone sont adaptées à cette taille si besoin.
    """

    def __init__(self, largeur, hauteur, fps, peripherique=None):
        """
        largeur, hauteur : taille de la webcam vue par les applications.
        fps              : images/seconde annoncées aux applications.
        peripherique     : Linux seulement, ex. "/dev/video10" (sinon le premier trouvé).
        """
        try:
            import pyvirtualcam
        except ImportError:
            raise ErreurSortie(
                "La bibliothèque pyvirtualcam n'est pas installée.\n"
                "  Lance dans le dossier pc :  python -m pip install -r requirements.txt"
            )

        self.largeur = largeur
        self.hauteur = hauteur
        backend = "obs" if sys.platform == "win32" else "v4l2loopback"
        try:
            self._camera = pyvirtualcam.Camera(
                largeur, hauteur, fps,
                fmt=pyvirtualcam.PixelFormat.BGR,  # l'ordre des couleurs d'OpenCV
                backend=backend,
                device=peripherique,
            )
        except Exception as erreur:  # pyvirtualcam lève RuntimeError avec un message en anglais
            raise ErreurSortie(self._expliquer(erreur))

        self.nom = self._camera.device

    def envoyer(self, image):
        """Envoie une image dans la webcam. Renvoie toujours True (on continue)."""
        self._camera.send(adapter_taille(image, self.largeur, self.hauteur))
        return True

    def fermer(self):
        self._camera.close()

    @staticmethod
    def _expliquer(erreur):
        """Traduit l'erreur de pyvirtualcam en conseil concret."""
        detail = f"\n  (détail technique : {erreur})"
        texte = str(erreur).lower()
        if sys.platform == "win32":
            # pyvirtualcam dit « not installed » si la caméra d'OBS n'existe pas, et
            # « could not be started » si elle existe mais qu'un autre programme l'utilise.
            if "not installed" not in texte:
                return (
                    "La caméra virtuelle d'OBS est déjà utilisée par un autre programme.\n"
                    "  - Une autre fenêtre Visiodroid (ou un Visiodroid en ligne de commande) est\n"
                    "    peut-être encore ouverte : ferme-la, puis réessaie.\n"
                    "  - Si OBS est ouvert, clique « Arrêter la caméra virtuelle » (ou ferme OBS)." + detail
                )
            return (
                "Caméra virtuelle introuvable : installe OBS Studio (https://obsproject.com).\n"
                "  Pas besoin de le lancer ensuite. Si OBS est déjà installé, ouvre-le une fois,\n"
                "  clique « Démarrer la caméra virtuelle » puis « Arrêter », et ferme-le." + detail
            )
        return (
            "Caméra virtuelle introuvable : charge le module v4l2loopback :\n"
            "    sudo modprobe v4l2loopback devices=1 video_nr=10 card_label=Visiodroid exclusive_caps=1\n"
            "  puis relance avec :  --peripherique /dev/video10\n"
            "  (voir le README, notamment si le Secure Boot est activé)" + detail
        )
