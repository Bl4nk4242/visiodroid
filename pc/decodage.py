"""Transforme ce qu'envoie le téléphone (JPEG ou vidéo H.264) en images.

Le format est annoncé par le téléphone au début de la connexion (voir
recepteur.py) : creer_decodeur() choisit le bon décodeur.

Le H.264 est décodé par la bibliothèque PyAV (« av »), qui contient FFmpeg.
"""

from sortie import ErreurSortie, decoder_jpeg


def creer_decodeur(format_video):
    """Renvoie un décodeur pour "jpeg" ou "h264"."""
    if format_video == "h264":
        return DecodeurH264()
    return DecodeurJpeg()


class DecodeurJpeg:
    nom = "images JPEG"

    def decoder(self, donnees):
        """Renvoie l'image (BGR, pour OpenCV), ou None si elle est abîmée."""
        return decoder_jpeg(donnees)


class DecodeurH264:
    nom = "vidéo H.264"

    def __init__(self):
        try:
            import av
        except ImportError:
            raise ErreurSortie(
                "Le téléphone envoie de la vidéo H.264, mais la bibliothèque « av » n'est pas installée.\n"
                "  - Dans le dossier pc : python -m pip install -r requirements.txt\n"
                "  - Ou choisis « JPEG » dans l'app Visiodroid (Format vidéo)."
            )
        self._av = av
        self._codec = av.CodecContext.create("h264", "r")
        # Le moins de retard possible : chaque image est rendue dès qu'elle est
        # décodée (par défaut, FFmpeg en garde plusieurs en réserve pour décoder
        # sur plusieurs cœurs, ce qui ajoute du retard).
        self._codec.thread_type = "SLICE"
        self._codec.options = {"flags": "low_delay"}

    def decoder(self, donnees):
        """
        Renvoie la dernière image décodée (BGR), ou None (morceau abîmé, ou
        début du flux avant la première image complète).
        """
        try:
            images = self._codec.decode(self._av.Packet(donnees))
        except self._av.FFmpegError:
            return None  # morceau abîmé : on attend la suite (au pire, la prochaine image clé)
        if not images:
            return None
        return images[-1].to_ndarray(format="bgr24")
