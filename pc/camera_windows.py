"""Sortie vers la caméra virtuelle « Visiodroid » de Windows 11 (sans OBS).

La caméra est un module installé dans Windows (voir pc/windows/camera). Quand
une application de visio l'utilise, ce module crée une zone de mémoire
partagée et y indique la taille d'image voulue ; ce programme y dépose les
images du téléphone, à cette taille. Si rien n'arrive pendant une seconde
(téléphone déconnecté, Visiodroid fermé…), la caméra montre sa mire.

La disposition de la zone doit rester identique à pc/windows/camera/src/partage.h.
"""

import ctypes
import time
import winreg
from ctypes import wintypes

import cv2
import numpy as np

from sortie import ErreurSortie, adapter_taille

CLSID = "{75E5BF9D-0BA9-4B6D-B831-CA1A764F65DC}"
NOM_CAMERA = "Visiodroid (Caméra virtuelle Windows)"
NOMS_ZONE = ("Global\\VisiodroidCamera", "Local\\VisiodroidCamera")

MAGIE = 0x43445356  # « VSDC »
TAILLE_EN_TETE = 4096
TAILLE_IMAGE_MAX = 1920 * 1080 * 3 // 2
TAILLE_ZONE = TAILLE_EN_TETE + 2 * TAILLE_IMAGE_MAX

# Sans lecture par une application depuis ce délai, on cesse de préparer les images.
DELAI_SANS_LECTEUR = 1.0  # secondes
PAUSE_ENTRE_ESSAIS = 0.5  # secondes entre deux tentatives d'ouverture de la zone


class EnTete(ctypes.Structure):
    _fields_ = [
        ("magie", ctypes.c_uint32),
        ("version", ctypes.c_uint32),
        ("largeur_voulue", ctypes.c_uint32),  # écrit par la caméra
        ("hauteur_voulue", ctypes.c_uint32),
        ("ips_voulu", ctypes.c_uint32),
        ("pc_actif", ctypes.c_uint32),        # écrit par ce programme
        ("lectures", ctypes.c_uint64),        # écrit par la caméra (+1 par image servie)
        ("numero", ctypes.c_uint64),          # écrit par ce programme (+1 par image déposée)
        ("largeur", ctypes.c_uint32 * 2),     # taille de l'image de chaque case
        ("hauteur", ctypes.c_uint32 * 2),
    ]


assert ctypes.sizeof(EnTete) == 56

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_kernel32.OpenFileMappingW.restype = wintypes.HANDLE
_kernel32.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
_kernel32.MapViewOfFile.restype = ctypes.c_void_p
_kernel32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
FILE_MAP_WRITE = 0x0002
FILE_MAP_READ = 0x0004


def camera_installee():
    """La caméra « Visiodroid » est-elle installée dans Windows ?"""
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                       rf"SOFTWARE\Classes\CLSID\{CLSID}\InprocServer32"))
        return True
    except OSError:
        return False


class CameraVisiodroid:
    """Envoie les images dans la caméra virtuelle « Visiodroid »."""

    # Pas d'image « En attente du telephone » : la caméra montre sa mire.
    mire_si_attente = True
    module_charge = False

    def __init__(self):
        if not camera_installee():
            raise ErreurSortie(
                "La caméra virtuelle « Visiodroid » n'est pas installée.\n"
                "  Installe-la (voir le README), ou choisis la caméra d'OBS."
            )
        self.nom = NOM_CAMERA
        self._zone = None
        self._adresse = None
        self._en_tete = None
        self._cases = None
        self._prochain_essai = 0.0
        self._lectures = None
        self._derniere_lecture = 0.0

    def envoyer(self, image):
        """Dépose une image pour la caméra. Renvoie toujours True (on continue)."""
        maintenant = time.monotonic()
        if self._en_tete is None:
            # La zone n'existe que pendant qu'une application utilise la caméra.
            if maintenant < self._prochain_essai:
                return True
            self._prochain_essai = maintenant + PAUSE_ENTRE_ESSAIS
            if not self._ouvrir():
                return True
            self._derniere_lecture = maintenant

        e = self._en_tete
        # Une application regarde-t-elle la caméra ? Sinon, inutile de travailler.
        if e.lectures != self._lectures:
            self._lectures = e.lectures
            self._derniere_lecture = maintenant
        elif maintenant - self._derniere_lecture > DELAI_SANS_LECTEUR:
            return True

        largeur, hauteur = e.largeur_voulue, e.hauteur_voulue
        if not largeur or not hauteur or largeur * hauteur * 3 // 2 > TAILLE_IMAGE_MAX:
            return True
        i420 = cv2.cvtColor(adapter_taille(image, largeur, hauteur), cv2.COLOR_BGR2YUV_I420)

        # On remplit la case libre, puis on la « publie » en augmentant le numéro.
        numero = e.numero + 1
        case = numero & 1
        self._cases[case][:i420.size] = i420.reshape(-1)
        e.largeur[case] = largeur
        e.hauteur[case] = hauteur
        e.pc_actif = 1
        e.numero = numero
        return True

    def fermer(self):
        """La caméra repasse tout de suite sur sa mire."""
        if self._en_tete is not None:
            self._en_tete.pc_actif = 0
        self._en_tete = None
        self._cases = None
        if self._adresse:
            _kernel32.UnmapViewOfFile(self._adresse)
            self._adresse = None
        if self._zone:
            _kernel32.CloseHandle(self._zone)
            self._zone = None

    def _ouvrir(self):
        """Ouvre la zone partagée créée par la caméra. Renvoie False si elle n'existe pas (encore)."""
        for nom in NOMS_ZONE:
            zone = _kernel32.OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, False, nom)
            if zone:
                break
        else:
            return False
        adresse = _kernel32.MapViewOfFile(zone, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, TAILLE_ZONE)
        if not adresse:
            _kernel32.CloseHandle(zone)
            return False
        en_tete = EnTete.from_address(adresse)
        if en_tete.magie != MAGIE:
            _kernel32.UnmapViewOfFile(adresse)
            _kernel32.CloseHandle(zone)
            return False
        octets = (ctypes.c_uint8 * (2 * TAILLE_IMAGE_MAX)).from_address(adresse + TAILLE_EN_TETE)
        tout = np.ctypeslib.as_array(octets)
        self._zone, self._adresse, self._en_tete = zone, adresse, en_tete
        self._cases = (tout[:TAILLE_IMAGE_MAX], tout[TAILLE_IMAGE_MAX:])
        self._lectures = en_tete.lectures
        return True
