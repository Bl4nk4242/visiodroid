"""Son du micro du téléphone : lecture sur une sortie audio du PC.

Le téléphone envoie son micro en PCM 16 bits mono (protocole 3, voir
docs/protocole.md), par morceaux de 20 ms. Ce module les joue sur une sortie
audio du PC : les haut-parleurs (pour écouter), et/ou un micro virtuel.

Micro virtuel sous Windows : VB-CABLE (https://vb-audio.com/Cable/, à
installer soi-même). Il ajoute une sortie audio « CABLE Input » : tout ce
qu'on y joue ressort par le micro « CABLE Output », que l'on choisit dans
l'application de visio.

Le réseau livre le son par à-coups : on garde une petite réserve (environ
60 ms) avant de jouer. Si la réserve grossit trop (le Wi-Fi a bloqué puis
tout livré d'un coup), on jette le son en trop : mieux vaut perdre un
instant de son que garder du retard sur l'image.
"""

import threading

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
        octets_par_seconde = frequence * OCTETS_PAR_ECHANTILLON
        self._depart = int(RESERVE_DEPART * octets_par_seconde) & ~1
        self._max = int(RESERVE_MAX * octets_par_seconde) & ~1
        self._reserve = bytearray()
        self._pret = False
        self._verrou = threading.Lock()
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
        with self._verrou:
            self._reserve += donnees
            if len(self._reserve) > self._max:
                del self._reserve[:len(self._reserve) - self._depart]

    def fermer(self):
        try:
            self._flux.stop()
            self._flux.close()
        except Exception:
            pass

    def _remplir(self, sortie, images, _temps, _etat):
        """Appelé par la carte son quand elle a besoin de son (thread audio)."""
        voulu = len(sortie)
        with self._verrou:
            if not self._pret and len(self._reserve) >= self._depart:
                self._pret = True
            if not self._pret:
                sortie[:] = bytes(voulu)  # silence en attendant la réserve
                return
            n = min(voulu, len(self._reserve))
            sortie[:n] = self._reserve[:n]
            del self._reserve[:n]
            if n < voulu:
                # Réserve vide (le son n'arrive plus assez vite) : silence, puis on
                # attend de nouveau une petite réserve avant de reprendre.
                sortie[n:] = bytes(voulu - n)
                self._pret = False
