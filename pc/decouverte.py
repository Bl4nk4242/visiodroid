"""Trouve tout seul les téléphones Visiodroid sur le Wi-Fi (voir docs/protocole.md).

Le PC envoie à tout le réseau local un petit message UDP « VISIODROID? » ;
chaque téléphone dont l'app est en diffusion répond
« VISIODROID 1 <port> <nom du téléphone> ». Son adresse IP est celle d'où
vient la réponse : plus besoin de la taper, même si elle change.
"""

import socket
import subprocess
import sys
import time
from dataclasses import dataclass

QUESTION = b"VISIODROID?"
PORT_DECOUVERTE = 4747  # port UDP du téléphone (même numéro que le port TCP des images)


@dataclass
class Telephone:
    ip: str
    port: int   # port TCP des images
    nom: str

    def __str__(self):
        return f"{self.nom} ({self.ip})"


def chercher_telephones(duree=1.2):
    """
    Cherche les téléphones pendant `duree` secondes.
    Renvoie la liste des Telephone trouvés (vide si aucun).
    """
    trouves = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 0))
        destinations = adresses_de_diffusion()
        fin = time.monotonic() + duree
        prochain_envoi = 0.0
        while True:
            maintenant = time.monotonic()
            if maintenant >= fin:
                break
            # La question part 3 fois : un message UDP peut se perdre en Wi-Fi.
            if maintenant >= prochain_envoi:
                for adresse in destinations:
                    try:
                        sock.sendto(QUESTION, (adresse, PORT_DECOUVERTE))
                    except OSError:
                        pass  # réseau inaccessible par cette interface : on ignore
                prochain_envoi = maintenant + duree / 3
            sock.settimeout(max(0.01, min(fin, prochain_envoi) - maintenant))
            try:
                donnees, (ip, _) = sock.recvfrom(256)
            except (socket.timeout, ConnectionResetError):
                continue  # (Windows signale parfois un message refusé : sans importance)
            except OSError:
                break
            telephone = _lire_reponse(donnees, ip)
            if telephone is not None:
                trouves[ip] = telephone
    return list(trouves.values())


def _lire_reponse(donnees, ip):
    """Analyse « VISIODROID 1 4747 Mon téléphone » ; None si ce n'est pas une réponse valide."""
    morceaux = donnees.decode("utf-8", "replace").strip().split(" ", 3)
    if len(morceaux) < 3 or morceaux[0] != "VISIODROID":
        return None
    try:
        port = int(morceaux[2])
    except ValueError:
        return None
    nom = morceaux[3] if len(morceaux) > 3 else "Téléphone"
    return Telephone(ip, port, nom)


def adresses_de_diffusion():
    """
    Adresses « à tout le réseau » de chaque réseau local du PC
    (ex. 192.168.1.255), plus l'adresse générale 255.255.255.255.
    """
    adresses = {"255.255.255.255"}
    if sys.platform.startswith("linux"):
        adresses.update(_diffusion_linux())
    for ip in _ip_locales():
        morceaux = ip.split(".")
        if len(morceaux) == 4 and not ip.startswith("127."):
            # Réseau domestique le plus courant (/24) : 192.168.1.42 -> 192.168.1.255
            adresses.add(".".join(morceaux[:3] + ["255"]))
    return sorted(adresses)


def _ip_locales():
    """Adresses IPv4 de ce PC (sans bibliothèque supplémentaire)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    # Adresse utilisée pour sortir sur le réseau (aucun message n'est envoyé).
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            ips.add(sock.getsockname()[0])
    except OSError:
        pass
    return ips


def _diffusion_linux():
    """Linux : adresses de diffusion exactes, lues avec la commande « ip »."""
    try:
        sortie = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True,
                                text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    adresses = set()
    for ligne in sortie.splitlines():
        mots = ligne.split()
        if "brd" in mots:
            adresses.add(mots[mots.index("brd") + 1])
    return adresses


if __name__ == "__main__":
    # Test rapide : python decouverte.py
    print("Recherche des téléphones Visiodroid (l'app doit être en diffusion)...")
    resultat = chercher_telephones()
    for t in resultat:
        print(f"  trouvé : {t}, port {t.port}")
    if not resultat:
        print("  aucun téléphone trouvé.")
