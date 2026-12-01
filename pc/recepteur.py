"""Réception des images envoyées par le téléphone (voir docs/protocole.md).

Le téléphone est le serveur, le PC se connecte à lui. Il commence par un
en-tête de 8 octets : « VSD2 », le format (0 = JPEG, 1 = H.264), la rotation à
appliquer (en quarts de tour) et 2 octets réservés. Ensuite, chaque image arrive sous la forme :
    [taille sur 4 octets, big-endian] [image JPEG, ou morceau de vidéo H.264]
Une ancienne app (protocole 1) n'envoie pas d'en-tête : c'est alors du JPEG.

Avec le son (protocole 3), l'en-tête commence par « VSD3 » et fait 12 octets
(les 4 derniers : la fréquence du son). Des morceaux de son (PCM 16 bits mono)
s'intercalent entre les images : le bit de poids fort de leur taille est à 1.
"""

import socket
import struct
import time

# Une image JPEG 1080p fait en général moins de 1 Mo : au-delà de 20 Mo,
# les données sont forcément corrompues.
TAILLE_MAX_IMAGE = 20 * 1024 * 1024
TAILLE_MAX_SON = 1024 * 1024          # un morceau de son fait quelques Ko (20 ms)

MAGIE = b"VSD2"                       # début de l'en-tête (protocole version 2)
MAGIE_SON = b"VSD3"                   # protocole 3 : avec le son du micro
MARQUE_SON = 0x80000000               # protocole 3 : bit de poids fort de la taille = son
FORMATS = {0: "jpeg", 1: "h264"}      # format annoncé dans l'en-tête


class ErreurConnexion(Exception):
    """Problème de connexion avec le téléphone, avec un message lisible."""


class Recepteur:
    def __init__(self, ip, port, delai_connexion=3.0, delai=10.0, sur_son=None):
        """
        ip, port        : adresse du téléphone (affichée dans l'app).
        delai_connexion : secondes d'attente maximum pour se connecter.
        delai           : secondes d'attente maximum entre deux images.
        sur_son         : fonction appelée avec chaque morceau de son reçu
                          (octets PCM 16 bits mono), depuis lire_image().
        """
        self.ip = ip
        self.port = port
        self.delai_connexion = delai_connexion
        self.delai = delai
        self.socket = None
        self.format = "jpeg"          # format des images, lu dans l'en-tête
        self.quarts_de_tour = 0       # rotation à appliquer aux images (sens horaire)
        self._taille_en_attente = None
        self.frequence_son = 0        # fréquence du son (ex. 48000), 0 = pas de son
        self.sur_son = sur_son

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

        # En-tête : quel format le téléphone va-t-il envoyer ?
        debut = self._lire_exactement(4)
        self.frequence_son = 0
        if debut in (MAGIE, MAGIE_SON):
            suite = self._lire_exactement(4)
            code = suite[0]
            self.quarts_de_tour = suite[1] % 4  # 60 img/s : images à redresser par le PC
            if debut == MAGIE_SON:
                # Protocole 3 : octet 6 = type de son (1 = PCM 16 bits mono), puis la fréquence.
                (frequence,) = struct.unpack(">I", self._lire_exactement(4))
                if suite[2] != 1 or not 8000 <= frequence <= 192000:
                    raise ErreurConnexion(
                        f"Le téléphone envoie un son inconnu ({suite[2]}, {frequence} Hz) : "
                        "mets à jour le programme PC."
                    )
                self.frequence_son = frequence
            if code not in FORMATS:
                raise ErreurConnexion(
                    f"Le téléphone envoie un format inconnu ({code}) : mets à jour le programme PC."
                )
            self.format = FORMATS[code]
        else:
            # Ancienne app, sans en-tête : ces 4 octets sont déjà la taille de la 1re image JPEG.
            self.format = "jpeg"
            self.quarts_de_tour = 0
            (self._taille_en_attente,) = struct.unpack(">I", debut)

    def lire_image(self):
        """
        Attend la prochaine image et renvoie ses octets (JPEG ou H.264). Les
        morceaux de son reçus entre-temps sont passés à sur_son.
        """
        debut_attente = time.monotonic()
        while True:
            if self._taille_en_attente is not None:
                taille, self._taille_en_attente = self._taille_en_attente, None
            else:
                entete = self._lire_exactement(4)
                (taille,) = struct.unpack(">I", entete)  # ">I" = entier non signé, big-endian
            if self.frequence_son and taille & MARQUE_SON:
                taille &= ~MARQUE_SON
                if taille == 0 or taille > TAILLE_MAX_SON or taille % 2:
                    raise ErreurConnexion(f"Données invalides reçues (taille de son annoncée : {taille} octets).")
                son = self._lire_exactement(taille)
                if self.sur_son is not None:
                    self.sur_son(son)
                # Le son arrive toujours, mais plus l'image : le téléphone a un souci.
                if time.monotonic() - debut_attente > self.delai:
                    raise ErreurConnexion(self._message_sans_image())
                continue
            if taille == 0 or taille > TAILLE_MAX_IMAGE:
                raise ErreurConnexion(f"Données invalides reçues (taille d'image annoncée : {taille} octets).")
            return self._lire_exactement(taille)

    def _message_sans_image(self):
        return (
            f"Plus d'image reçue depuis {self.delai:.0f} s.\n"
            "  - L'app Visiodroid est-elle toujours au premier plan, écran allumé ?"
        )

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
                raise ErreurConnexion(self._message_sans_image())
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
