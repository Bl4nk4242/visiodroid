#!/bin/sh
# Diagnostic de la webcam virtuelle Visiodroid sous Linux (CachyOS, Arch, Ubuntu…).
#
# Utilisation, dans le dossier pc/ :
#     sh diagnostic-linux.sh
# Puis copie TOUT ce qui s'affiche et joins-le à ton signalement (onglet
# « Issues » du projet sur GitHub).
#
# Le script ne modifie rien, sauf l'étape « chargement du module » qui
# demande ton mot de passe (sudo) pour créer la webcam /dev/video10.

titre() { printf '\n===== %s =====\n' "$1"; }

titre "Système"
uname -r
cat /etc/os-release 2>/dev/null | grep -E '^(NAME|VERSION_ID)='

titre "Secure Boot"
if command -v mokutil >/dev/null 2>&1; then mokutil --sb-state; else
    echo "mokutil absent (sudo pacman -S mokutil pour vérifier)"; fi

titre "Paquets installés"
if command -v pacman >/dev/null 2>&1; then
    pacman -Q v4l2loopback-dkms v4l2loopback-utils android-tools visiodroid 2>&1
    echo "En-têtes du noyau :"; pacman -Qq | grep -E '^linux.*-headers$' || echo "  AUCUN paquet *-headers installé"
    echo "Noyaux installés :"; pacman -Qq | grep -E '^linux(-cachyos[a-z0-9-]*|-lts|-zen)?$'
else
    dpkg -l 2>/dev/null | grep -E 'v4l2loopback|linux-headers-'"$(uname -r)" || echo "dpkg : rien trouvé"
fi

titre "Module dans DKMS"
if command -v dkms >/dev/null 2>&1; then dkms status 2>&1 | grep -i v4l2 || echo "v4l2loopback ABSENT de DKMS"; else
    echo "dkms absent"; fi
modinfo v4l2loopback >/dev/null 2>&1 && echo "Module trouvé pour le noyau $(uname -r)" \
    || echo "Module INTROUVABLE pour le noyau $(uname -r)"

titre "Module chargé ?"
lsmod | grep v4l2loopback || echo "v4l2loopback n'est PAS chargé"

titre "Chargement du module (sudo)"
if ! lsmod | grep -q v4l2loopback; then
    sudo modprobe v4l2loopback devices=1 video_nr=10 card_label="Visiodroid" exclusive_caps=1 \
        && echo "Chargé : OK" || echo "ÉCHEC du chargement (voir le message ci-dessus)"
else
    echo "Déjà chargé"
fi

titre "Webcams présentes"
for d in /sys/class/video4linux/video*; do
    [ -e "$d" ] && echo "/dev/$(basename "$d") : $(cat "$d/name")"
done
ls -l /dev/video* 2>&1

titre "Droits sur /dev/video10"
if [ -e /dev/video10 ]; then
    [ -w /dev/video10 ] && echo "Écriture autorisée pour $(whoami)" || echo "PAS le droit d'écrire dans /dev/video10"
else
    echo "/dev/video10 n'existe pas"
fi

titre "Bibliothèque pyvirtualcam"
PYTHONPATH="/usr/lib/visiodroid/lib${PYTHONPATH:+:$PYTHONPATH}" python3 -c \
    "import pyvirtualcam; print('pyvirtualcam', pyvirtualcam.__version__)" 2>&1

titre "Essai d'écriture dans la webcam (3 s)"
PYTHONPATH="/usr/lib/visiodroid/lib${PYTHONPATH:+:$PYTHONPATH}" python3 - <<'FIN' 2>&1
import time
try:
    import numpy as np, pyvirtualcam
    with pyvirtualcam.Camera(1280, 720, 30, backend="v4l2loopback", device="/dev/video10") as cam:
        print("Webcam ouverte :", cam.device)
        image = np.zeros((720, 1280, 3), np.uint8); image[:, :, 1] = 160
        fin = time.time() + 3
        while time.time() < fin:
            cam.send(image); cam.sleep_until_next_frame()
        print("Écriture OK")
except Exception as erreur:
    print("ÉCHEC :", erreur)
FIN

titre "Fin du diagnostic"
echo "Copie tout le texte ci-dessus et joins-le à ton signalement (onglet Issues sur GitHub)."
