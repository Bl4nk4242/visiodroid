"""Cœur de Visiodroid : se connecter au téléphone et envoyer ses images aux sorties.

Utilisé à la fois par la ligne de commande (visiodroid.py) et par
l'interface graphique (interface.py).

Si la connexion est impossible ou se coupe (app arrêtée, écran éteint, câble
débranché…), le moteur réessaie tout seul toutes les 2 secondes ; pendant ce
temps, la webcam affiche « En attente du telephone ».

En Wi-Fi, l'adresse du téléphone peut être trouvée automatiquement (ip="auto") ;
et si l'adresse indiquée ne répond plus (elle a changé), le moteur cherche
le téléphone sur le réseau et continue avec sa nouvelle adresse.
"""

import sys
import threading
import time
from dataclasses import dataclass

import cv2

from decouverte import chercher_telephones
from recepteur import ErreurConnexion, Recepteur
from decodage import creer_decodeur
from sortie import CompteurImages, WebcamVirtuelle, image_attente, module_v4l2loopback_charge
from liaison_usb import relier_port, trouver_adb

PORT_PAR_DEFAUT = 4747
IP_AUTOMATIQUE = "auto"         # valeur de Reglages.ip pour chercher le téléphone tout seul
PAUSE_AVANT_NOUVEL_ESSAI = 2.0  # secondes
# Où envoyer le son du téléphone : noms des réglages (Reglages.ecouter, Reglages.micro_virtuel).
SORTIES_SON = ("micro_virtuel", "ecouter")
APERCU_MAX_PAR_SECONDE = 10     # images d'aperçu fournies à l'interface

# Tailles de webcam proposées (largeur, hauteur)
RESOLUTIONS = {
    "480p": (854, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
}

# États du moteur (affichés par l'interface)
ARRETE = "arrete"
DEMARRAGE = "demarrage"
ATTENTE = "attente"
CONNECTE = "connecte"
ERREUR = "erreur"


@dataclass
class Reglages:
    """Tous les réglages d'une session Visiodroid."""
    ip: str = ""                # adresse du téléphone ; "auto" = la trouver seul ; vide = USB via adb
    port: int = PORT_PAR_DEFAUT
    resolution: str = "720p"    # taille de la webcam virtuelle
    fps: int = 30               # images/seconde annoncées par la webcam
    miroir: bool = False        # retourner l'image gauche/droite
    portrait: bool = False      # webcam verticale (9:16), pour un téléphone tenu debout
    webcam: bool = True         # envoyer dans la webcam virtuelle
    peripherique: str = ""      # Linux : ex. /dev/video10 (vide = le premier trouvé)
    # Windows : quelle webcam virtuelle ? "visiodroid" (la caméra Visiodroid,
    # sans OBS), "obs" (celle d'OBS), ou "auto" (Visiodroid si installée, sinon OBS).
    camera_windows: str = "auto"
    # Jouer le son du téléphone (s'il en envoie) sur les haut-parleurs du PC.
    # Modifiable pendant la diffusion.
    ecouter: bool = False
    # Envoyer le son du téléphone dans le micro virtuel (Windows : VB-CABLE).
    # Modifiable pendant la diffusion.
    micro_virtuel: bool = False

    @property
    def usb(self):
        return not self.ip.strip()

    @property
    def automatique(self):
        return self.ip.strip().lower() == IP_AUTOMATIQUE

    def taille_webcam(self):
        """(largeur, hauteur) de la webcam : 1280x720 en paysage, 720x1280 en portrait."""
        largeur, hauteur = RESOLUTIONS[self.resolution]
        return (hauteur, largeur) if self.portrait else (largeur, hauteur)


class Arret(Exception):
    """Fin demandée (bouton Arrêter, touche Q, fenêtre fermée…)."""


class Moteur:
    def __init__(self, reglages, sur_message=print, sur_etat=None, sur_telephone=None):
        """
        reglages      : un objet Reglages.
        sur_message   : fonction appelée avec chaque message à montrer à l'utilisateur.
        sur_etat      : fonction appelée à chaque changement d'état (ARRETE, ATTENTE…).
        sur_telephone : fonction appelée avec (ip, port) quand le téléphone a été
                        trouvé automatiquement à une nouvelle adresse.
        Attention : ces fonctions sont appelées depuis le thread du moteur.
        """
        self.reglages = reglages
        self._sur_message = sur_message
        self._sur_etat = sur_etat or (lambda etat: None)
        self._sur_telephone = sur_telephone or (lambda ip, port: None)
        self._arret_demande = threading.Event()
        self._recepteur = None
        self._verrou = threading.Lock()
        self._image_apercu = None
        self._dernier_apercu = 0.0
        self.compteur = CompteurImages()
        self.etat = ARRETE
        self.frequence_son = 0      # fréquence du son reçu du téléphone (0 = pas de son)
        self._sorties_son = {}      # sorties son ouvertes : {"ecouter" ou "micro_virtuel": LecteurSon}

    # --- Commandes (utilisables depuis un autre thread) -------------------

    def arreter(self):
        """Demande l'arrêt ; executer() se termine dans les secondes qui suivent."""
        self._arret_demande.set()
        recepteur = self._recepteur
        if recepteur is not None:
            recepteur.fermer()  # interrompt une lecture en cours

    def prendre_image_apercu(self):
        """Renvoie la dernière image pour l'aperçu (ou None s'il n'y en a pas de nouvelle)."""
        with self._verrou:
            image, self._image_apercu = self._image_apercu, None
        return image

    # --- Boucle principale -----------------------------------------------

    def executer(self, sorties_en_plus=()):
        """
        Fait tourner Visiodroid jusqu'à l'arrêt. Bloquant.
        sorties_en_plus : autres sorties (ex. fenêtre d'aperçu OpenCV).
        Lève ErreurSortie / ErreurAdb si la webcam ou adb sont introuvables.
        """
        r = self.reglages
        self._arret_demande.clear()
        self._changer_etat(DEMARRAGE)
        sorties = []
        try:
            # La webcam et adb d'abord : s'ils sont introuvables, inutile d'aller plus loin.
            adb = trouver_adb() if r.usb else None
            largeur, hauteur = r.taille_webcam()
            if r.webcam:
                webcam = self._ouvrir_webcam(largeur, hauteur)
                sorties.append(webcam)
            sorties.extend(sorties_en_plus)
            if r.micro_virtuel and sys.platform.startswith("linux"):
                self._preparer_micro_linux()

            attente = image_attente(largeur, hauteur, "En attente du telephone...")
            # Adresse actuelle du téléphone (None = à chercher sur le Wi-Fi).
            if r.usb:
                ip, port = "127.0.0.1", r.port
                self._message("Connexion au téléphone en USB (via adb)...")
            elif r.automatique:
                ip, port = None, r.port
                self._message("Recherche du téléphone sur le Wi-Fi...")
            else:
                ip, port = r.ip.strip(), r.port
                self._message(f"Connexion au téléphone en Wi-Fi, {ip}:{port}...")
            dernier_probleme = None

            # Se connecter, diffuser, et recommencer après une coupure.
            while not self._arret_demande.is_set():
                connecte = False
                try:
                    self._changer_etat(ATTENTE)
                    self._envoyer(sorties, attente, en_attente=True)
                    if r.usb:
                        relier_port(adb, port)
                    if ip is None:
                        ip, port = self._trouver_telephone()
                    self._recepteur = Recepteur(ip, port, sur_son=self._recevoir_son)
                    if self._arret_demande.is_set():
                        break
                    self._recepteur.connecter()
                    connecte = True
                    decodeur = creer_decodeur(self._recepteur.format, self._recepteur.quarts_de_tour)
                    self.frequence_son = self._recepteur.frequence_son
                    self._changer_etat(CONNECTE)
                    origine = "" if r.usb else f" à {ip}"
                    self._message(f"Connecté{origine} ({decodeur.nom}) ! Le flux du téléphone est envoyé.")
                    self._annoncer_son()
                    dernier_probleme = None
                    self._diffuser(sorties, decodeur)
                except ErreurConnexion as erreur:
                    self._fermer_ecoute()
                    self.frequence_son = 0
                    if self._recepteur is not None:
                        self._recepteur.fermer()
                    if self._arret_demande.is_set():
                        break
                    # En Wi-Fi, l'adresse a peut-être changé : on cherche le téléphone.
                    if not r.usb and ip is not None and not connecte:
                        trouve = self._chercher_ailleurs(ip)
                        if trouve is not None:
                            ip, port = trouve
                            dernier_probleme = None
                            continue  # nouvel essai tout de suite, à la nouvelle adresse
                    self._changer_etat(ATTENTE)
                    # N'affiche un problème qu'une fois, pas toutes les 2 secondes.
                    if str(erreur) != dernier_probleme:
                        self._message(f"{erreur}\nNouvel essai automatique toutes les {PAUSE_AVANT_NOUVEL_ESSAI:.0f} s...")
                        dernier_probleme = str(erreur)
                    self._patienter(sorties, attente)
        except Arret:
            pass
        except Exception:
            self._changer_etat(ERREUR)
            raise
        finally:
            self._fermer_ecoute()
            self.frequence_son = 0
            if self._recepteur is not None:
                self._recepteur.fermer()
            for sortie in sorties:
                sortie.fermer()
            if self.etat != ERREUR:
                self._changer_etat(ARRETE)

    # --- Détails ------------------------------------------------------------

    def _ouvrir_webcam(self, largeur, hauteur):
        """Prépare la webcam virtuelle choisie (lève ErreurSortie si elle est introuvable)."""
        r = self.reglages
        if sys.platform == "win32" and r.camera_windows != "obs":
            from camera_windows import CameraVisiodroid, camera_installee
            if r.camera_windows == "visiodroid" or camera_installee():
                camera = CameraVisiodroid()
                self._message(f"Webcam virtuelle prête : « {camera.nom} » (taille et images/s "
                              "choisies par l'application de visio).")
                return camera
        if sys.platform.startswith("linux") and not module_v4l2loopback_charge():
            self._message("La webcam virtuelle n'existe pas encore : création "
                          "(une fenêtre va demander ton mot de passe)...")
        webcam = WebcamVirtuelle(largeur, hauteur, r.fps, r.peripherique or None)
        if webcam.module_charge:
            self._message("Webcam virtuelle « Visiodroid » créée.")
        self._message(f"Webcam virtuelle prête : « {webcam.nom} » ({largeur}x{hauteur}, {r.fps} img/s).")
        return webcam

    def _trouver_telephone(self):
        """Cherche le téléphone sur le Wi-Fi ; renvoie (ip, port) ou lève ErreurConnexion."""
        telephones = chercher_telephones()
        if not telephones:
            raise ErreurConnexion(
                "Aucun téléphone Visiodroid trouvé sur le Wi-Fi.\n"
                "  - As-tu appuyé sur « Démarrer » dans l'app ?\n"
                "  - Le PC et le téléphone sont-ils sur le même Wi-Fi ?\n"
                "  - Sinon, tape l'adresse IP affichée dans l'app."
            )
        choisi = telephones[0]
        if len(telephones) > 1:
            autres = ", ".join(str(t) for t in telephones[1:])
            self._message(f"Plusieurs téléphones trouvés : {choisi} est utilisé (autres : {autres}).")
        else:
            self._message(f"Téléphone trouvé : {choisi}.")
        self._sur_telephone(choisi.ip, choisi.port)
        return choisi.ip, choisi.port

    def _chercher_ailleurs(self, ancienne_ip):
        """L'adresse ne répond pas : le téléphone a-t-il une nouvelle adresse ? (ip, port) ou None."""
        telephones = [t for t in chercher_telephones() if t.ip != ancienne_ip]
        if not telephones:
            return None
        choisi = telephones[0]
        self._message(f"Le téléphone a changé d'adresse : {choisi} trouvé, connexion...")
        self._sur_telephone(choisi.ip, choisi.port)
        return choisi.ip, choisi.port

    def _diffuser(self, sorties, decodeur):
        """Reçoit les images du téléphone et les envoie aux sorties, jusqu'à une coupure."""
        while not self._arret_demande.is_set():
            image = decodeur.decoder(self._recepteur.lire_image())
            if image is None:
                continue  # image abîmée (ou pas encore d'image complète) : on passe à la suite
            if self.reglages.miroir:
                image = cv2.flip(image, 1)  # 1 = retournement gauche/droite
            self.compteur.compter()
            self._envoyer(sorties, image)
        raise Arret()

    # --- Son ----------------------------------------------------------------

    def _annoncer_son(self):
        """Dit, à la connexion, si le téléphone envoie du son et où il va."""
        r = self.reglages
        if self.frequence_son:
            destinations = []
            if r.micro_virtuel:
                destinations.append("envoyé dans le micro virtuel")
            if r.ecouter:
                destinations.append("écouté sur le PC")
            ou = " et ".join(destinations) or "coche « Micro virtuel » ou « Écouter » pour l'utiliser"
            self._message(f"Son du téléphone reçu ({self.frequence_son / 1000:g} kHz) : {ou}.")
        elif r.ecouter or r.micro_virtuel:
            self._message("Le téléphone n'envoie pas de son : coche « Envoyer le son » dans l'app "
                          "(avant d'appuyer sur Démarrer).")

    def _recevoir_son(self, donnees):
        """Un morceau de son est arrivé (thread du moteur) : on le joue là où c'est demandé."""
        for sortie in SORTIES_SON:
            if not getattr(self.reglages, sortie):
                self._fermer_sortie_son(sortie)
                continue
            lecteur = self._sorties_son.get(sortie)
            if lecteur is None:
                lecteur = self._ouvrir_sortie_son(sortie)
                if lecteur is None:
                    # Une seule tentative : la case est décochée plutôt que de réessayer sans cesse.
                    setattr(self.reglages, sortie, False)
                    continue
            lecteur.ajouter(donnees)

    def _ouvrir_sortie_son(self, sortie):
        """Ouvre une sortie son (haut-parleurs ou micro virtuel) ; None en cas de problème."""
        from son import ErreurSon, nom_micro_virtuel, ouvrir_sortie
        try:
            lecteur = ouvrir_sortie(self.frequence_son, sortie)
        except ErreurSon as erreur:
            self._message(f"Son : {erreur}")
            return None
        if sortie == "ecouter":
            self._message(f"Son joué sur « {lecteur.nom} ».")
        else:
            self._message(f"Son envoyé dans le micro virtuel : dans l'application de visio, "
                          f"choisis le micro « {nom_micro_virtuel()} ».")
        self._sorties_son[sortie] = lecteur
        return lecteur

    def _preparer_micro_linux(self):
        """
        Linux : crée le micro « Visiodroid » dès le démarrage, pour pouvoir le
        choisir dans l'application de visio avant même que le son arrive.
        """
        from son import ErreurSon, NOM_MICRO_LINUX, preparer_micro_linux
        try:
            if preparer_micro_linux():
                self._message(f"Micro virtuel « {NOM_MICRO_LINUX} » créé : choisis-le dans l'application de visio.")
        except ErreurSon as erreur:
            self._message(f"Son : impossible de créer le micro virtuel. {erreur}")
            self.reglages.micro_virtuel = False

    def _fermer_sortie_son(self, sortie):
        lecteur = self._sorties_son.pop(sortie, None)
        if lecteur is not None:
            lecteur.fermer()

    def _fermer_ecoute(self):
        """Ferme toutes les sorties son (fin de connexion)."""
        for sortie in list(self._sorties_son):
            self._fermer_sortie_son(sortie)

    def _patienter(self, sorties, attente):
        """Montre l'image d'attente avant le prochain essai (en restant réactif à l'arrêt)."""
        fin = time.monotonic() + PAUSE_AVANT_NOUVEL_ESSAI
        while time.monotonic() < fin and not self._arret_demande.is_set():
            self._envoyer(sorties, attente, en_attente=True)
            time.sleep(0.1)

    def _envoyer(self, sorties, image, en_attente=False):
        """
        Envoie une image à toutes les sorties et garde de quoi faire l'aperçu.
        en_attente : c'est l'image « En attente du telephone » ; les sorties qui
        ont leur propre image d'attente (la caméra Visiodroid et sa mire) ne la reçoivent pas.
        """
        for sortie in sorties:
            if en_attente and getattr(sortie, "mire_si_attente", False):
                continue
            if not sortie.envoyer(image):
                raise Arret()  # l'utilisateur a fermé la fenêtre d'aperçu
        maintenant = time.monotonic()
        if maintenant - self._dernier_apercu >= 1 / APERCU_MAX_PAR_SECONDE:
            self._dernier_apercu = maintenant
            with self._verrou:
                self._image_apercu = image

    def _changer_etat(self, etat):
        if etat != self.etat:
            self.etat = etat
            if etat != CONNECTE:
                self.compteur = CompteurImages()
            self._sur_etat(etat)

    def _message(self, texte):
        self._sur_message(texte)
