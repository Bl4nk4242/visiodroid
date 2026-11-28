"""Sorties possibles pour les images reçues du téléphone.

- FenetreAffichage : affiche le flux dans une fenêtre (aperçu, tests).
- WebcamVirtuelle  : envoie le flux dans une webcam virtuelle, utilisable
  par Teams, Discord, Zoom, OBS, le navigateur…
    * Windows 11 : caméra virtuelle d'OBS (OBS installé, pas besoin de le lancer) ;
    * Linux      : périphérique v4l2loopback (/dev/videoN).

Chaque sortie reçoit des images déjà décodées (tableaux numpy, couleurs BGR).
"""

import os
import shutil
import subprocess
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
# Linux : création automatique de la webcam (module v4l2loopback)
# ---------------------------------------------------------------------------

# Réglages du module : une webcam /dev/video10 nommée « Visiodroid », visible
# par Chrome, Firefox, Discord, Zoom (exclusive_caps=1). Ce sont les mêmes que
# ceux installés par le paquet CachyOS (packaging/arch/v4l2loopback-visiodroid.conf).
OPTIONS_V4L2LOOPBACK = ["devices=1", "video_nr=10", "card_label=Visiodroid", "exclusive_caps=1"]


def module_v4l2loopback_charge():
    """Vrai si le module qui crée les webcams virtuelles est déjà chargé dans Linux."""
    return os.path.isdir("/sys/module/v4l2loopback")


def charger_module_v4l2loopback():
    """
    Charge le module v4l2loopback, ce qui crée la webcam /dev/video10.
    Il faut les droits administrateur : pkexec affiche la fenêtre système qui
    demande le mot de passe. Lève ErreurSortie avec une explication si ça échoue.
    """
    commande_manuelle = "sudo modprobe v4l2loopback " + " ".join(OPTIONS_V4L2LOOPBACK)
    pkexec = shutil.which("pkexec")
    if pkexec is None:
        raise ErreurSortie(
            "La webcam virtuelle n'existe pas et pkexec est introuvable pour la créer.\n"
            f"  Crée-la à la main :  {commande_manuelle}"
        )
    modprobe = shutil.which("modprobe") or "/usr/bin/modprobe"
    try:
        resultat = subprocess.run([pkexec, modprobe, "v4l2loopback", *OPTIONS_V4L2LOOPBACK],
                                  capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise ErreurSortie("Le mot de passe n'a pas été saisi à temps : la webcam virtuelle n'a pas été créée.")

    if resultat.returncode in (126, 127):  # fenêtre de mot de passe fermée ou refusée
        raise ErreurSortie(
            "Création de la webcam virtuelle annulée (mot de passe non donné).\n"
            f"  Tu peux aussi la créer à la main :  {commande_manuelle}"
        )
    if resultat.returncode != 0:
        detail = (resultat.stderr or resultat.stdout).strip()
        if "not found" in detail:
            conseil = ("Le module n'est pas installé : sudo pacman -S v4l2loopback-dkms linux-cachyos-headers\n"
                       "  (ou, sous Ubuntu/Debian : sudo apt install v4l2loopback-dkms), puis redémarre.")
        elif "Key was rejected" in detail or "Operation not permitted" in detail:
            conseil = "Le Secure Boot refuse le module : voir la section « Cas du Secure Boot » du README."
        else:
            conseil = f"Essaie à la main :  {commande_manuelle}"
        raise ErreurSortie(f"Impossible de créer la webcam virtuelle.\n  {conseil}\n  (détail technique : {detail})")

    # Linux met un court instant à faire apparaître /dev/video10.
    fin = time.monotonic() + 5
    while not os.path.exists("/dev/video10") and time.monotonic() < fin:
        time.sleep(0.1)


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

        # Linux : si la webcam virtuelle n'existe pas encore, on la crée.
        self.module_charge = False
        if sys.platform.startswith("linux") and not module_v4l2loopback_charge():
            charger_module_v4l2loopback()
            self.module_charge = True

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
