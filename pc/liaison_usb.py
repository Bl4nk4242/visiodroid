"""Connexion par câble USB grâce à adb (Android Debug Bridge).

La commande « adb forward tcp:4747 tcp:4747 » relie le port 4747 du PC à
celui du téléphone, à travers le câble. Le programme se connecte alors à
127.0.0.1:4747 comme s'il s'agissait du téléphone.

Cette liaison disparaît quand on débranche le téléphone : on la refait donc
avant chaque tentative de connexion.
"""

import os
import shutil
import subprocess
import sys

from recepteur import ErreurConnexion


class ErreurAdb(Exception):
    """adb est introuvable : inutile de réessayer, il faut l'installer."""


def trouver_adb():
    """Renvoie le chemin de adb, ou lève ErreurAdb avec une explication."""
    trouve = shutil.which("adb")
    if trouve:
        return trouve

    # Emplacements habituels, si adb n'est pas dans le PATH
    nom = "adb.exe" if sys.platform == "win32" else "adb"
    candidats = []
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(variable):
            candidats.append(os.path.join(os.environ[variable], "platform-tools", nom))
    if sys.platform == "win32":
        candidats.append(r"C:\platform-tools\adb.exe")
        if os.environ.get("LOCALAPPDATA"):
            candidats.append(os.path.join(os.environ["LOCALAPPDATA"], "Android", "Sdk", "platform-tools", nom))
    else:
        candidats.append(os.path.expanduser("~/Android/Sdk/platform-tools/adb"))

    for chemin in candidats:
        if os.path.isfile(chemin):
            return chemin

    if sys.platform == "win32":
        conseil = ("Installe les « SDK Platform-Tools » d'Android et dézippe-les dans C:\\platform-tools\n"
                   "  (https://developer.android.com/tools/releases/platform-tools).")
    else:
        conseil = "Installe-le : sudo pacman -S android-tools  (ou sudo apt install adb)."
    raise ErreurAdb("adb est introuvable, il est nécessaire pour la connexion USB.\n  " + conseil)


def relier_port(adb, port):
    """
    Lance « adb forward » pour relier le port du PC à celui du téléphone.
    Lève ErreurConnexion (on pourra réessayer) si le téléphone n'est pas prêt.
    """
    try:
        resultat = subprocess.run(
            [adb, "forward", f"tcp:{port}", f"tcp:{port}"],
            capture_output=True, text=True, timeout=15,
        )
    except subprocess.TimeoutExpired:
        raise ErreurConnexion("adb ne répond pas (débranche et rebranche le téléphone).")

    if resultat.returncode == 0:
        return

    message = (resultat.stderr or resultat.stdout).strip()
    if "unauthorized" in message:
        raise ErreurConnexion(
            "Téléphone branché mais pas autorisé : accepte « Autoriser le débogage USB ? » sur le téléphone."
        )
    if "no devices" in message or "not found" in message:
        raise ErreurConnexion(
            "Aucun téléphone détecté en USB.\n"
            "  - Câble de données branché ? Débogage USB activé dans les options pour les développeurs ?"
        )
    raise ErreurConnexion(f"adb forward a échoué : {message}")
