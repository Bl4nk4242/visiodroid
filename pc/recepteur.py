"""Réception des images envoyées par le téléphone (voir docs/protocole.md).

Le téléphone est le serveur, le PC se connecte à lui. Chaque image arrive
sous la forme :  [taille sur 4 octets, big-endian] [image JPEG].
"""

import socket
import struct

# Une image JPEG 1080p fait en général moins de 1 Mo : au-delà de 20 Mo,
# les données sont forcément corrompues.
TAILLE_MAX_IMAGE = 20 * 1024 * 1024


class ErreurConnexion(Exception):
    """Problème de connexion avec le téléphone, avec un message lisible."""


class Recepteur:
    def __init__(self, ip, port, delai_connexion=3.0, delai=10.0):
        """
        ip, port        : adresse du téléphone (affichée dans l'app).
        delai_connexion : secondes d'attente maximum pour se connecter.
        delai           : secondes d'attente maximum entre deux images.
        """
        self.ip = ip
        self.port = port
        self.delai_connexion = delai_connexion
        self.delai = delai
        self.socket = None

    def connecter(self):
        """Se connecte au téléphone, ou lève ErreurConnexion avec une explication."""
        self.fermer()  # au cas où une ancienne connexion traînerait
        adresse = f"{self.ip}:{self.port}"
        try:
            self.socket = socket.create_connection((self.ip, self.port), timeout=self.delai_connexion)
        except socket.timeout:
            raise ErreurConnexion(
                f"Le téléphone ({adresse}) ne répond pas.\n"
                "  - Le PC et le téléphone sont-ils sur le même Wi-Fi ?\n"
                "  - L'adresse IP est-elle bien celle affichée dans l'app ?"
            )
        except ConnectionRefusedError:
            raise ErreurConnexion(
                f"Connexion refusée par {adresse}.\n"
                "  - As-tu appuyé sur « Démarrer » dans l'app Visiodroid ?\n"
                "  - Le port est-il bien le même des deux côtés ?"
            )
        except OSError as erreur:
            raise ErreurConnexion(f"Impossible de joindre {adresse} : {erreur}")

        # Les images doivent ensuite arriver régulièrement.
        self.socket.settimeout(self.delai)

    def lire_image(self):
        """Attend la prochaine image et renvoie ses octets JPEG."""
        entete = self._lire_exactement(4)
        (taille,) = struct.unpack(">I", entete)  # ">I" = entier non signé, big-endian
        if taille == 0 or taille > TAILLE_MAX_IMAGE:
            raise ErreurConnexion(f"Données invalides reçues (taille d'image annoncée : {taille} octets).")
        return self._lire_exactement(taille)

    def fermer(self):
        """
        Ferme la connexion. Peut être appelé depuis un autre thread : la
        lecture en cours est alors interrompue (ErreurConnexion).
        """
        sock, self.socket = self.socket, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)  # réveille un recv() bloqué (nécessaire sous Linux)
            except OSError:
                pass
            sock.close()

    def _lire_exactement(self, nombre):
        """Lit exactement `nombre` octets (le réseau peut les livrer en plusieurs morceaux)."""
        donnees = bytearray(nombre)
        vue = memoryview(donnees)
        recus = 0
        while recus < nombre:
            sock = self.socket
            if sock is None:
                raise ErreurConnexion("Connexion fermée.")
            try:
                n = sock.recv_into(vue[recus:])
            except socket.timeout:
                raise ErreurConnexion(
                    f"Plus d'image reçue depuis {self.delai:.0f} s.\n"
                    "  - L'app Visiodroid est-elle toujours au premier plan, écran allumé ?"
                )
            except OSError as erreur:
                raise ErreurConnexion(f"Connexion perdue : {erreur}")
            if n == 0:
                raise ErreurConnexion(
                    "Le téléphone a fermé la connexion.\n"
                    "  - L'app a-t-elle été arrêtée, ou un autre PC s'est-il connecté ?\n"
                    "  - En USB : as-tu appuyé sur « Démarrer » dans l'app ?"
                )
            recus += n
        return bytes(donnees)
