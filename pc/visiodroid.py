"""Visiodroid - programme PC en ligne de commande (Windows 11 et Linux).

Se connecte à l'app Visiodroid du téléphone et envoie son flux vidéo dans
une webcam virtuelle (utilisable par Teams, Discord, Zoom, OBS…).
Pour une fenêtre avec des boutons, lance plutôt interface.py.

Si la connexion est impossible ou se coupe, le programme réessaie tout seul
toutes les 2 secondes ; pendant ce temps, la webcam affiche « En attente du
telephone ».

Exemples :
    python visiodroid.py --ip auto                         (Wi-Fi, téléphone trouvé tout seul)
    python visiodroid.py --ip 192.168.1.42                 (Wi-Fi)
    python visiodroid.py                                   (USB : adb est lancé automatiquement)
    python visiodroid.py --ip 192.168.1.42 --apercu        (+ fenêtre d'aperçu)
    python visiodroid.py --ip 192.168.1.42 --sans-webcam   (fenêtre seulement, pour tester)
"""

import argparse
import sys

try:
    from moteur import PORT_PAR_DEFAUT, RESOLUTIONS, Moteur, Reglages
    from sortie import ErreurSortie, FenetreAffichage
except ImportError:
    print(
        "Erreur : la bibliothèque OpenCV n'est pas installée.\n"
        "Lance cette commande dans le dossier pc :\n"
        "    python -m pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)

from liaison_usb import ErreurAdb
from version import VERSION


def lire_arguments():
    analyseur = argparse.ArgumentParser(
        description="Utilise la caméra de ton téléphone Android (app Visiodroid) comme webcam sur ce PC.",
        epilog="Exemples : python visiodroid.py --ip auto   (Wi-Fi)   |   python visiodroid.py   (USB)",
    )
    analyseur.add_argument("--version", action="version", version=f"Visiodroid {VERSION}")
    analyseur.add_argument(
        "--ip",
        default="",
        help="adresse IP du téléphone, affichée dans l'app (Wi-Fi), ou « auto » pour le trouver tout seul "
             "sur le Wi-Fi. Sans --ip : connexion USB automatique via adb.",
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
        "--portrait",
        action="store_true",
        help="webcam verticale (ex. 720x1280), à utiliser avec « Portrait » dans l'app",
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
        default="",
        help="Linux : périphérique v4l2loopback à utiliser, ex. /dev/video10 (par défaut : le premier trouvé)",
    )
    analyseur.add_argument(
        "--camera",
        choices=("auto", "visiodroid", "obs"),
        default="auto",
        help="Windows : caméra Visiodroid (sans OBS) ou caméra d'OBS ; "
             "auto = Visiodroid si elle est installée (par défaut)",
    )
    analyseur.add_argument(
        "--ecouter",
        action="store_true",
        help="joue le son du téléphone sur les haut-parleurs du PC "
             "(avec « Envoyer le son » coché dans l'app)",
    )
    analyseur.add_argument(
        "--micro-virtuel",
        action="store_true",
        help="envoie le son du téléphone dans un micro virtuel, à choisir dans l'application de "
             "visio : « CABLE Output » sous Windows (VB-CABLE, à installer), « Visiodroid » sous "
             "Linux (créé tout seul)",
    )
    return analyseur.parse_args()


def main():
    arguments = lire_arguments()
    reglages = Reglages(
        ip=arguments.ip,
        port=arguments.port,
        resolution=arguments.resolution,
        fps=arguments.fps,
        miroir=arguments.miroir,
        portrait=arguments.portrait,
        webcam=not arguments.sans_webcam,
        peripherique=arguments.peripherique,
        camera_windows=arguments.camera,
        ecouter=arguments.ecouter,
        micro_virtuel=arguments.micro_virtuel,
    )
    moteur = Moteur(reglages, sur_message=lambda texte: print(texte, flush=True))

    sorties_en_plus = []
    if arguments.apercu or arguments.sans_webcam:
        sorties_en_plus.append(FenetreAffichage())
        print("Appuie sur Q dans la fenêtre (ou Ctrl+C ici) pour quitter.")
    else:
        print("Appuie sur Ctrl+C pour quitter.")

    try:
        moteur.executer(sorties_en_plus)
    except (ErreurSortie, ErreurAdb) as erreur:
        print(f"Erreur : {erreur}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        moteur.arreter()  # Ctrl+C : on quitte proprement

    print("Au revoir.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
