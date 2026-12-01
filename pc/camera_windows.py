"""Sortie vers la caméra virtuelle « Visiodroid » de Windows 11 (sans OBS).

La caméra est un module installé dans Windows (voir pc/windows/camera). Quand
une application de visio l'utilise, ce module crée une zone de mémoire
partagée et y indique la taille d'image voulue ; ce programme y dépose les
images du téléphone, à cette taille. Si rien n'arrive pendant une seconde
(téléphone déconnecté, Visiodroid fermé…), la caméra montre sa mire.

La disposition de la zone doit rester identique à pc/windows/camera/src/partage.h.
"""

import ctypes
import os
import sys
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
_kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
FILE_MAP_WRITE = 0x0002
FILE_MAP_READ = 0x0004


def module_installe():
    """Chemin du module de la caméra installée (ou None si elle n'est pas installée)."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Classes\CLSID\{CLSID}\InprocServer32") as cle:
            chemin, _ = winreg.QueryValueEx(cle, "")
        return chemin if os.path.isfile(chemin) else None
    except OSError:
        return None


def camera_installee():
    """La caméra « Visiodroid » est-elle installée dans Windows ?"""
    return module_installe() is not None


# --- Installation (outil VisiodroidCamera.exe, livré avec Visiodroid) ---------

def dossier_outils():
    """
    Dossier contenant VisiodroidCamera.exe et VisiodroidCam.dll, ou None :
    dans le programme tout prêt (sous-dossier « camera »), ou, depuis le code
    source, là où pc/windows/camera les fabrique.
    """
    candidats = []
    if getattr(sys, "_MEIPASS", None):
        candidats.append(os.path.join(sys._MEIPASS, "camera"))
    ici = os.path.dirname(os.path.abspath(__file__))
    candidats.append(os.path.join(ici, "windows", "camera", "build", "Release"))
    for dossier in candidats:
        if all(os.path.isfile(os.path.join(dossier, f)) for f in ("VisiodroidCamera.exe", "VisiodroidCam.dll")):
            return dossier
    return None


# États de la caméra, pour la fenêtre
ABSENTE = "absente"          # pas installée
A_JOUR = "a_jour"            # installée, identique à celle livrée avec ce Visiodroid
ANCIENNE = "ancienne"        # installée, mais différente : à mettre à jour


def etat_camera():
    installe = module_installe()
    if installe is None:
        return ABSENTE
    dossier = dossier_outils()
    if dossier is None:
        return A_JOUR  # rien à comparer : on fait confiance à ce qui est installé
    try:
        with open(installe, "rb") as a, open(os.path.join(dossier, "VisiodroidCam.dll"), "rb") as b:
            return A_JOUR if a.read() == b.read() else ANCIENNE
    except OSError:
        return A_JOUR


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


def lancer_outil(action):
    """
    Lance « VisiodroidCamera.exe installer » ou « desinstaller » avec les droits
    d'administrateur (Windows demande l'accord) et attend la fin. Bloquant :
    à appeler depuis un thread. Renvoie un message d'erreur, ou None si tout s'est bien passé.
    """
    dossier = dossier_outils()
    if dossier is None:
        return ("L'outil d'installation de la caméra est introuvable.\n"
                "  Télécharge le programme Visiodroid complet (Releases), ou fabrique la caméra :\n"
                "  voir pc/windows/camera/CMakeLists.txt.")
    ctypes.windll.ole32.CoInitializeEx(None, 2)  # conseillé avant ShellExecuteEx
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040 | 0x00000100  # garder le processus, attendre le lancement
    info.lpVerb = "runas"                 # « en tant qu'administrateur »
    info.lpFile = os.path.join(dossier, "VisiodroidCamera.exe")
    info.lpParameters = f"{action} --pause-si-erreur"
    info.lpDirectory = dossier
    info.nShow = 1
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = (ctypes.POINTER(_ShellExecuteInfo),)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        erreur = ctypes.get_last_error()
        if erreur == 1223:  # ERROR_CANCELLED : « Non » dans la fenêtre de Windows
            return "Opération annulée (l'accord administrateur a été refusé)."
        return f"Impossible de lancer l'outil d'installation (erreur Windows {erreur})."
    _kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
    code = wintypes.DWORD()
    _kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    _kernel32.CloseHandle(info.hProcess)
    if code.value != 0:
        return f"L'outil d'installation a échoué (code {code.value}) : voir sa fenêtre."
    return None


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
