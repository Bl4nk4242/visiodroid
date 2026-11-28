"""Visiodroid - programme PC (Windows 11 et Linux).

Se connecte à l'app Visiodroid du téléphone et envoie son flux vidéo dans
une webcam virtuelle (utilisable par Teams, Discord, Zoom, OBS…).

Si la connexion est impossible ou se coupe (app arrêtée, écran éteint,
câble débranché…), le programme réessaie tout seul toutes les 2 secondes ;
pendant ce temps, la webcam affiche « En attente du telephone ».

Exemples :
    python visiodroid.py --ip 192.168.1.42                 (Wi-Fi)
    python visiodroid.py                                   (USB : adb est lancé automatiquement)
    python visiodroid.py --ip 192.168.1.42 --apercu        (+ fenêtre d'aperçu)
    python visiodroid.py --ip 192.168.1.42 --sans-webcam   (fenêtre seulement, pour tester)
"""

import argparse
import sys
import time

try:
    import cv2
    from sortie import ErreurSortie, FenetreAffichage, WebcamVirtuelle, decoder_jpeg, image_attente
except ImportError:
    print(
        "Erreur : la bibliothèque OpenCV n'est pas installée.\n"
        "Lance cette commande dans le dossier pc :\n"
        "    python -m pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)

from recepteur import ErreurConnexion, Recepteur
from usb import ErreurAdb, relier_port, trouver_adb

PORT_PAR_DEFAUT = 4747
PAUSE_AVANT_NOUVEL_ESSAI = 2.0  # secondes

# Tailles de webcam proposées (largeur, hauteur)
RESOLUTIONS = {
    "480p": (854, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
}


class Quitter(Exception):
    """L'utilisateur a demandé à quitter (touche Q ou fenêtre fermée)."""


def lire_arguments():
    analyseur = argparse.ArgumentParser(
        description="Utilise la caméra de ton téléphone Android (app Visiodroid) comme webcam sur ce PC.",
        epilog="Exemples : python visiodroid.py --ip 192.168.1.42   (Wi-Fi)   |   python visiodroid.py   (USB)",
    )
    analyseur.add_argument(
        "--ip",
        default=None,
        help="adresse IP du téléphone, affichée dans l'app (Wi-Fi). Sans --ip : connexion USB automatique via adb.",
    )
    analyseur.add_argument(
        "--port",
        type=int,
        default=PORT_PAR_DEFAUT,
        help=f"port du téléphone (par défaut {PORT_PAR_DEFAUT})",
    )
    analyseur.add_argument(
        "--resolution",
        choices=RESOLUTIONS.keys(),
        default="720p",
        help="taille de la webcam virtuelle (par défaut 720p). Choisis la même que dans l'app.",
    )
    analyseur.add_argument(
        "--fps",
        type=int,
        default=30,
        help="images/seconde annoncées par la webcam virtuelle (par défaut 30). Choisis la même valeur que dans l'app.",
    )
    analyseur.add_argument(
        "--miroir",
        action="store_true",
        help="retourne l'image gauche/droite (effet miroir)",
    )
    analyseur.add_argument(
        "--apercu",
        action="store_true",
        help="affiche aussi le flux dans une fenêtre",
    )
    analyseur.add_argument(
        "--sans-webcam",
        action="store_true",
        help="n'utilise pas la webcam virtuelle : fenêtre d'aperçu seulement (pour tester)",
    )
    analyseur.add_argument(
        "--peripherique",
        default=None,
        help="Linux : périphérique v4l2loopback à utiliser, ex. /dev/video10 (par défaut : le premier trouvé)",
    )
    return analyseur.parse_args()


def ouvrir_sorties(arguments):
    """Crée les sorties demandées : webcam virtuelle et/ou fenêtre."""
    sorties = []
    if not arguments.sans_webcam:
        largeur, hauteur = RESOLUTIONS[arguments.resolution]
        webcam = WebcamVirtuelle(largeur, hauteur, arguments.fps, arguments.peripherique)
        sorties.append(webcam)
        print(f"Webcam virtuelle prête : « {webcam.nom} » ({largeur}x{hauteur}, {arguments.fps} img/s).")
        print("  Choisis-la comme caméra dans Teams, Discord, Zoom, le navigateur…")
    if arguments.apercu or arguments.sans_webcam:
        sorties.append(FenetreAffichage())
    return sorties


def envoyer(sorties, image):
    """Envoie une image à toutes les sorties ; lève Quitter si l'utilisateur ferme l'aperçu."""
    for sortie in sorties:
        if not sortie.envoyer(image):
            raise Quitter()


def patienter(sorties, attente, secondes):
    """Montre l'image d'attente pendant `secondes` (la fenêtre reste réactive)."""
    fin = time.monotonic() + secondes
    while time.monotonic() < fin:
        envoyer(sorties, attente)
        time.sleep(0.1)


def diffuser(recepteur, sorties, miroir):
    """Reçoit les images du téléphone et les envoie aux sorties, jusqu'à une coupure."""
    while True:
        image = decoder_jpeg(recepteur.lire_image())
        if image is None:
            continue  # image abîmée : on passe à la suivante
        if miroir:
            image = cv2.flip(image, 1)  # 1 = retournement gauche/droite
        envoyer(sorties, image)


def main():
    arguments = lire_arguments()
    usb = arguments.ip is None
    ip = "127.0.0.1" if usb else arguments.ip
    recepteur = Recepteur(ip, arguments.port)
    sorties = []

    try:
        # La webcam et adb d'abord : s'ils sont introuvables, inutile d'aller plus loin.
        adb = trouver_adb() if usb else None
        sorties = ouvrir_sorties(arguments)
        largeur, hauteur = RESOLUTIONS[arguments.resolution]
        attente = image_attente(largeur, hauteur, "En attente du telephone...")

        mode = "USB (via adb)" if usb else f"Wi-Fi, {ip}:{arguments.port}"
        print(f"Connexion au téléphone en {mode}. Ctrl+C pour quitter.")
        dernier_probleme = None

        # Boucle principale : se connecter, diffuser, et recommencer après une coupure.
        while True:
            try:
                envoyer(sorties, attente)  # la webcam montre « en attente » pendant la connexion
                if usb:
                    relier_port(adb, arguments.port)
                recepteur.connecter()
                print("Connecté ! Le flux du téléphone est envoyé.")
                dernier_probleme = None
                diffuser(recepteur, sorties, arguments.miroir)
            except ErreurConnexion as erreur:
                recepteur.fermer()
                # N'affiche un problème qu'une fois, pas toutes les 2 secondes.
                probleme = str(erreur)
                if probleme != dernier_probleme:
                    print(f"\n{probleme}\nNouvel essai automatique toutes les {PAUSE_AVANT_NOUVEL_ESSAI:.0f} s...")
                    dernier_probleme = probleme
                patienter(sorties, attente, PAUSE_AVANT_NOUVEL_ESSAI)

    except (ErreurSortie, ErreurAdb) as erreur:
        print(f"Erreur : {erreur}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, Quitter):
        pass  # on quitte proprement
    finally:
        recepteur.fermer()
        for sortie in sorties:
            sortie.fermer()

    print("Au revoir.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
