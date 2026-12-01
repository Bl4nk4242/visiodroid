# Recette PyInstaller de Visiodroid en UN SEUL fichier : pc\dist\Visiodroid-windows.exe
# (tout est rangé dans le .exe, qui se décompresse tout seul à chaque lancement).
# Utilisée par construire-exe.ps1 : pas besoin de la lancer à la main.
import os

from PyInstaller.utils.hooks import collect_all

PC = os.path.dirname(SPECPATH)           # le dossier pc\
PROJET = os.path.dirname(PC)             # le dossier du projet

# Icônes (utilisées par la fenêtre), licence de Visiodroid et composants tiers.
datas = [
    (os.path.join(PC, "visiodroid.ico"), "."),
    (os.path.join(PC, "visiodroid.png"), "."),
    (os.path.join(PROJET, "LICENSE"), "."),
    (os.path.join(PROJET, "LICENCES-TIERCES.md"), "."),
]
# Caméra virtuelle Visiodroid et son outil d'installation, si construire-exe.ps1
# les a fabriqués (sous-dossier « camera » du programme).
for nom in ("VisiodroidCam.dll", "VisiodroidCamera.exe"):
    chemin = os.path.join(PC, "windows", "camera", "build", "Release", nom)
    if os.path.isfile(chemin):
        datas.append((chemin, "camera"))
binaries, imports_caches = [], []
# pyvirtualcam (lien avec la caméra d'OBS) et av (décodage H.264, avec FFmpeg)
# contiennent des modules natifs à embarquer en entier.
for paquet in ("pyvirtualcam", "av"):
    d, b, h = collect_all(paquet)
    datas += d
    binaries += b
    imports_caches += h

a = Analysis(
    [os.path.join(PC, "interface.py")],
    pathex=[PC],
    datas=datas,
    binaries=binaries,
    hiddenimports=imports_caches,
    # Pillow (images) : parfois installé sur le PC, mais Visiodroid ne s'en sert pas.
    excludes=["PIL"],
)
# OpenCV livre de quoi lire des fichiers vidéo (39 Mo) : Visiodroid n'en a pas besoin.
a.binaries = [x for x in a.binaries if "opencv_videoio_ffmpeg" not in x[0]]
# Fichiers Python précompilés copiés avec les licences de PyAV : inutiles, et ils
# contiennent le chemin de Python sur le PC qui fabrique (nom de session Windows).
a.datas = [x for x in a.datas if "__pycache__" not in x[0]]
# PortAudio (son) : seule la version Windows 64 bits sert (pas Mac, 32 bits, ARM ni ASIO).
a.datas = [x for x in a.datas if "portaudio-binaries" not in x[0]
           or os.path.basename(x[0]) in ("libportaudio64bit.dll", "README.md")]
a.binaries = [x for x in a.binaries if "portaudio-binaries" not in x[0]
              or os.path.basename(x[0]) == "libportaudio64bit.dll"]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas,
    name="Visiodroid-windows",
    icon=os.path.join(PC, "visiodroid.ico"),
    console=False,   # pas de fenêtre noire de console
    upx=False,
)
