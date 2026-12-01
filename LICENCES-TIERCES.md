# Licences tierces

Visiodroid est un logiciel libre sous licence **GPL-2.0 ou ultérieure**
(voir [LICENSE](LICENSE) et la section « Licence » du README). Il s'appuie
sur les composants libres ci-dessous, qui restent sous leur propre licence.
Merci à leurs auteurs.

## Programme Windows (`Visiodroid.exe` et son dossier)

Le programme Windows est fabriqué avec PyInstaller et embarque :

| Composant | Version | Licence | Code source |
|---|---|---|---|
| pyvirtualcam | 0.15.0 | GPL-2.0 | https://github.com/letmaik/pyvirtualcam |
| PyAV (`av`) | 19.0.2 | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| FFmpeg (fourni avec PyAV, compilé avec x264 et x265) | 9.0.2 | GPL-2.0 ou ultérieure | https://ffmpeg.org — compilation : https://github.com/PyAV-Org/pyav-ffmpeg |
| x264 / x265 (dans FFmpeg) | — | GPL-2.0 ou ultérieure | https://code.videolan.org/videolan/x264 — https://bitbucket.org/multicoreware/x265_git |
| Autres bibliothèques fournies avec PyAV (dav1d, SVT-AV1, Opus, libiconv…) | — | licences libres (BSD, LGPL…) | voir le paquet PyAV |
| OpenCV (`opencv-python`) | 5.1.0 | Apache-2.0 | https://github.com/opencv/opencv-python |
| NumPy | 2.5.5 | BSD-3-Clause (et licences compatibles) | https://github.com/numpy/numpy |
| sounddevice (son) | 0.5.6 | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio (fourni avec sounddevice, `libportaudio64bit.dll`) | 19.7 | MIT | https://github.com/PortAudio/portaudio — compilation : https://github.com/spatialaudio/portaudio-binaries |
| Python | 3.14 | PSF License | https://www.python.org |
| Tcl/Tk (fenêtre) | 9.0 | licence BSD de Tcl/Tk | https://www.tcl-lang.org |
| PyInstaller (chargeur du .exe) | 6.22.3 | GPL-2.0 ou ultérieure, avec exception pour le chargeur | https://github.com/pyinstaller/pyinstaller |

Les textes de licence de la plupart de ces composants sont aussi présents
dans le dossier `_internal` du programme (dossiers `*.dist-info`).

### Caméra Visiodroid (`VisiodroidCam.dll`, `VisiodroidCamera.exe`)

La caméra virtuelle Windows 11 est écrite pour Visiodroid (GPL-2.0 ou
ultérieure) et n'embarque aucun code tiers. Elle utilise seulement des
fonctions fournies par Windows (Media Foundation, WRL) et la bibliothèque
C++ de Microsoft Visual C++, intégrée au fichier comme le permet sa licence.

Son fonctionnement s'inspire de deux exemples publiés sous licence MIT,
merci à leurs auteurs :

| Exemple | Auteur | Licence | Adresse |
|---|---|---|---|
| VCamSample | Simon Mourier | MIT | https://github.com/smourier/VCamSample |
| VirtualCamera (exemples Windows) | Microsoft | MIT | https://github.com/microsoft/Windows-Camera |

## App Android

| Composant | Licence | Code source |
|---|---|---|
| AndroidX CameraX 1.7.0 (camera2, lifecycle, view) | Apache-2.0 | https://developer.android.com/jetpack/androidx |
| AndroidX Activity 1.13.0, Core 1.19.1 (et leurs dépendances AndroidX) | Apache-2.0 | https://developer.android.com/jetpack/androidx |
| Bibliothèque standard Kotlin | Apache-2.0 | https://github.com/JetBrains/kotlin |

## Paquet Linux (CachyOS / Arch)

Le paquet est construit chez soi à partir du code source (`PKGBUILD`). Il
utilise les paquets du système (Python, OpenCV, NumPy, PyAV…) et télécharge
pyvirtualcam (GPL-2.0) pendant la construction.

## Logiciels utilisés mais non fournis

À installer séparément, sous leur propre licence : OBS Studio (GPL-2.0 ou
ultérieure, caméra virtuelle de secours sous Windows), v4l2loopback (GPL-2.0, webcam
virtuelle sous Linux), Android Platform Tools / adb (Apache-2.0, connexion USB),
VB-CABLE de VB-Audio (gratuit, « donationware », micro virtuel sous Windows),
PipeWire / PulseAudio et leurs outils `pactl` et `pacat` (MIT / LGPL-2.1, son
sous Linux).
