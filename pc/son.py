"""Son du micro du téléphone : lecture sur une sortie audio du PC.

Le téléphone envoie son micro en PCM 16 bits mono (protocole 3, voir
docs/protocole.md), par morceaux de 20 ms. Ce module les joue sur une sortie
audio du PC : les haut-parleurs (pour écouter), et/ou un micro virtuel.

Micro virtuel sous Windows : VB-CABLE (https://vb-audio.com/Cable/, à
installer soi-même). Il ajoute une sortie audio « CABLE Input » : tout ce
qu'on y joue ressort par le micro « CABLE Output », que l'on choisit dans
l'application de visio.

Sous Linux (PipeWire ou PulseAudio), Visiodroid crée lui-même un micro
« Visiodroid » (voir preparer_micro_linux) et joue le son avec « pacat ».

Le réseau livre le son par à-coups : on garde une petite réserve (environ
60 ms) avant de jouer. Si la réserve grossit trop (le Wi-Fi a bloqué puis
tout livré d'un coup), on jette le son en trop : mieux vaut perdre un
instant de son que garder du retard sur l'image.
"""

import shutil
import subprocess
import sys
import threading
import time

RESERVE_DEPART = 0.06   # secondes de son à attendre avant de jouer
RESERVE_MAX = 0.20      # au-delà, on jette le son le plus ancien
OCTETS_PAR_ECHANTILLON = 2  # 16 bits, mono


URL_VB_CABLE = "https://vb-audio.com/Cable/"
SORTIE_VB_CABLE = "CABLE Input"     # là où Visiodroid joue le son
MICRO_VB_CABLE = "CABLE Output"     # le micro à choisir dans l'application de visio


class ErreurSon(Exception):
    """Problème de sortie audio, avec un message lisible."""


def _sounddevice():
    """La bibliothèque sounddevice (PortAudio), ou ErreurSon si elle manque."""
    try:
        import sounddevice
    except (ImportError, OSError) as erreur:
        raise ErreurSon(
            f"La bibliothèque « sounddevice » est introuvable ({erreur}).\n"
            "  Dans le dossier pc : python -m pip install -r requirements.txt"
        )
    return sounddevice


def trouver_vb_cable(rafraichir=False):
    """
    Numéro de la sortie audio « CABLE Input » de VB-CABLE, ou None s'il n'est
    pas installé. De préférence par WASAPI (moins de retard), sinon par un
    autre pilote Windows.
    rafraichir : relit la liste des appareils (après une installation). À ne
    pas faire pendant qu'un son est joué.
    """
    try:
        sd = _sounddevice()
        if rafraichir:
            sd._terminate()
            sd._initialize()
        pilotes = [p["name"] for p in sd.query_hostapis()]
        trouves = [(i, pilotes[a["hostapi"]]) for i, a in enumerate(sd.query_devices())
                   if a["max_output_channels"] > 0 and a["name"].startswith(SORTIE_VB_CABLE)]
    except Exception:
        return None
    if not trouves:
        return None
    for i, pilote in trouves:
        if "WASAPI" in pilote:
            return i
    return trouves[0][0]


class LecteurSon:
    """Joue le son reçu du téléphone sur une sortie audio du PC."""

    def __init__(self, frequence, appareil=None):
        """
        frequence : fréquence du son envoyé par le téléphone (ex. 48000).
        appareil  : sortie audio (nom ou numéro sounddevice) ; None = celle par défaut.
        Lève ErreurSon si la sortie ne peut pas être ouverte.
        """
        sounddevice = _sounddevice()
        self._reserve = _Reserve(frequence)
        # WASAPI n'accepte que le format réglé dans Windows (souvent 48 kHz
        # stéréo) : on lui demande de convertir lui-même.
        reglages = None
        try:
            if appareil is not None:
                pilote = sounddevice.query_hostapis(sounddevice.query_devices(appareil)["hostapi"])["name"]
                if "WASAPI" in pilote:
                    reglages = sounddevice.WasapiSettings(auto_convert=True)
        except Exception:
            pass
        try:
            self._flux = sounddevice.RawOutputStream(
                samplerate=frequence, channels=1, dtype="int16", device=appareil,
                latency="low", callback=self._remplir, extra_settings=reglages,
            )
            self._flux.start()
        except Exception as erreur:
            raise ErreurSon(f"Impossible d'ouvrir la sortie audio : {erreur}")
        try:
            self.nom = sounddevice.query_devices(self._flux.device)["name"]
        except Exception:
            self.nom = "sortie audio"

    def ajouter(self, donnees):
        """Ajoute un morceau de son reçu (appelé depuis le thread du moteur)."""
        self._reserve.ajouter(donnees)

    def fermer(self):
        try:
            self._flux.stop()
            self._flux.close()
        except Exception:
            pass

    def _remplir(self, sortie, _images, _temps, _etat):
        """Appelé par la carte son quand elle a besoin de son (thread audio)."""
        sortie[:] = self._reserve.prendre(len(sortie))


class _Reserve:
    """
    Petite réserve de son entre le réseau (qui livre par à-coups) et la sortie
    audio (qui consomme à rythme régulier).
    """

    def __init__(self, frequence):
        octets_par_seconde = frequence * OCTETS_PAR_ECHANTILLON
        self._depart = int(RESERVE_DEPART * octets_par_seconde) & ~1
        self._max = int(RESERVE_MAX * octets_par_seconde) & ~1
        self._octets = bytearray()
        self._pret = False
        self._verrou = threading.Lock()

    def ajouter(self, donnees):
        with self._verrou:
            self._octets += donnees
            if len(self._octets) > self._max:
                # Trop de retard accumulé : on jette le son le plus ancien.
                del self._octets[:len(self._octets) - self._depart]

    def prendre(self, voulu):
        """Renvoie exactement `voulu` octets de son (complétés par du silence)."""
        with self._verrou:
            if not self._pret and len(self._octets) >= self._depart:
                self._pret = True
            if not self._pret:
                return bytes(voulu)  # silence en attendant la réserve
            n = min(voulu, len(self._octets))
            morceau = bytes(self._octets[:n])
            del self._octets[:n]
            if n < voulu:
                # Réserve vide (le son n'arrive plus assez vite) : silence, puis on
                # attend de nouveau une petite réserve avant de reprendre.
                self._pret = False
                morceau += bytes(voulu - n)
            return morceau


# --- Linux : PipeWire / PulseAudio --------------------------------------------
#
# Le micro virtuel est fait de deux modules du serveur de son :
#   - une sortie « fantôme » (null-sink) où Visiodroid joue le son ;
#   - un micro « Visiodroid » (remap-source) qui redonne ce son aux applications.
# Ils restent en place jusqu'à la fermeture de la session (ou un redémarrage
# du son) : les applications gardent leur micro entre deux connexions.
# Le son est joué avec « pacat » (fourni avec pactl), à rythme régulier.

SORTIE_LINUX = "visiodroid_sortie"
MICRO_LINUX = "visiodroid_micro"
NOM_MICRO_LINUX = "Visiodroid"
DUREE_MORCEAU = 0.02  # secondes de son écrites à pacat à chaque fois


def _commande(*arguments):
    """Lance une commande du serveur de son ; renvoie sa sortie, ou lève ErreurSon."""
    if shutil.which(arguments[0]) is None:
        raise ErreurSon(
            f"La commande « {arguments[0]} » est introuvable.\n"
            "  Installe-la : sudo pacman -S libpulse (CachyOS/Arch) ou sudo apt install pulseaudio-utils."
        )
    try:
        resultat = subprocess.run(arguments, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as erreur:
        raise ErreurSon(f"« {' '.join(arguments)} » a échoué : {erreur}")
    if resultat.returncode != 0:
        raise ErreurSon(f"« {' '.join(arguments)} » a échoué : {resultat.stderr.strip() or resultat.returncode}")
    return resultat.stdout


def preparer_micro_linux():
    """
    Crée le micro virtuel « Visiodroid » s'il n'existe pas encore. Renvoie True
    s'il vient d'être créé. Lève ErreurSon en cas de problème.
    """
    sorties = _commande("pactl", "list", "short", "sinks")
    micros = _commande("pactl", "list", "short", "sources")
    cree = False
    if SORTIE_LINUX not in sorties.split():
        _commande("pactl", "load-module", "module-null-sink", f"sink_name={SORTIE_LINUX}",
                  "sink_properties=device.description=Visiodroid-interne")
        cree = True
    if MICRO_LINUX not in micros.split():
        _commande("pactl", "load-module", "module-remap-source", f"master={SORTIE_LINUX}.monitor",
                  f"source_name={MICRO_LINUX}", f"source_properties=device.description={NOM_MICRO_LINUX}")
        cree = True
    return cree


class LecteurPulse:
    """Joue le son du téléphone avec pacat (Linux) : sur une sortie précise, ou celle par défaut."""

    def __init__(self, frequence, sortie=None):
        """
        sortie : nom de la sortie PipeWire/PulseAudio (ex. visiodroid_sortie), None = celle par défaut.
        Lève ErreurSon si pacat ne peut pas être lancé.
        """
        if shutil.which("pacat") is None:
            raise ErreurSon(
                "La commande « pacat » est introuvable.\n"
                "  Installe-la : sudo pacman -S libpulse (CachyOS/Arch) ou sudo apt install pulseaudio-utils."
            )
        commande = ["pacat", "--playback", "--raw", "--format=s16le", f"--rate={frequence}",
                    "--channels=1", "--latency-msec=40", "--client-name=Visiodroid"]
        if sortie:
            commande.append(f"--device={sortie}")
        try:
            self._processus = subprocess.Popen(commande, stdin=subprocess.PIPE,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as erreur:
            raise ErreurSon(f"Impossible de lancer pacat : {erreur}")
        self.nom = NOM_MICRO_LINUX if sortie == SORTIE_LINUX else "sortie audio par défaut"
        self._reserve = _Reserve(frequence)
        self._taille_morceau = int(frequence * DUREE_MORCEAU) * OCTETS_PAR_ECHANTILLON
        self._actif = True
        self._fil = threading.Thread(target=self._boucle, daemon=True)
        self._fil.start()

    def ajouter(self, donnees):
        self._reserve.ajouter(donnees)

    def fermer(self):
        self._actif = False
        try:
            self._processus.stdin.close()
        except OSError:
            pass
        try:
            self._processus.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._processus.kill()

    def _boucle(self):
        """Écrit 20 ms de son toutes les 20 ms (le serveur de son garde ~40 ms d'avance)."""
        prochain = time.monotonic()
        while self._actif:
            try:
                self._processus.stdin.write(self._reserve.prendre(self._taille_morceau))
                self._processus.stdin.flush()
            except (OSError, ValueError):
                return  # pacat s'est arrêté
            prochain += DUREE_MORCEAU
            attente = prochain - time.monotonic()
            if attente > 0:
                time.sleep(attente)
            elif attente < -0.5:
                prochain = time.monotonic()  # gros retard (PC très occupé) : on repart de maintenant


def ouvrir_sortie(frequence, destination):
    """
    Ouvre la sortie son voulue pour ce système :
      destination = "ecouter"       : haut-parleurs ou casque (sortie par défaut) ;
                    "micro_virtuel" : micro virtuel (VB-CABLE sous Windows, « Visiodroid » sous Linux).
    Renvoie un lecteur (méthodes ajouter, fermer et attribut nom), ou lève ErreurSon.
    """
    if sys.platform == "win32":
        if destination == "ecouter":
            return LecteurSon(frequence)
        appareil = trouver_vb_cable()
        if appareil is None:
            raise ErreurSon(
                "VB-CABLE n'est pas installé : impossible d'envoyer le son dans le micro virtuel.\n"
                "  Installe-le (bouton « Télécharger VB-CABLE » ou https://vb-audio.com/Cable/), "
                "redémarre l'ordinateur, puis relance Visiodroid.")
        return LecteurSon(frequence, appareil)
    if destination == "ecouter":
        return LecteurPulse(frequence)
    preparer_micro_linux()
    return LecteurPulse(frequence, SORTIE_LINUX)


def nom_micro_virtuel():
    """Nom du micro à choisir dans l'application de visio."""
    return MICRO_VB_CABLE if sys.platform == "win32" else NOM_MICRO_LINUX
