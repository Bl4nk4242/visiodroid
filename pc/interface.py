"""Visiodroid - interface graphique (Windows 11 et Linux).

Une fenêtre pour tout régler à la souris : Wi-Fi ou USB, adresse du
téléphone, taille de la webcam, effet miroir… avec un aperçu de l'image et
un journal des messages. Les réglages sont retenus d'une fois sur l'autre.

Lancement :
    python interface.py          (ou double-clic sur le raccourci « Visiodroid »)
"""

import json
import os
import queue
import socket
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from version import VERSION

try:
    import cv2
    from decouverte import chercher_telephones
    from moteur import (ARRETE, ATTENTE, CONNECTE, DEMARRAGE, ERREUR, IP_AUTOMATIQUE, PORT_PAR_DEFAUT,
                        RESOLUTIONS, Moteur, Reglages)
    from sortie import ErreurSortie, adapter_taille, image_attente
    from liaison_usb import ErreurAdb
except ImportError as erreur_import:
    tk.Tk().withdraw()
    messagebox.showerror(
        "Visiodroid",
        "Une bibliothèque Python manque :\n"
        f"{erreur_import}\n\n"
        "Dans le dossier pc, lance :\n"
        "python -m pip install -r requirements.txt",
    )
    sys.exit(1)

LARGEUR_APERCU, HAUTEUR_APERCU = 384, 216

CHOIX_FPS = ["15", "24", "30", "60"]

# Windows : caméra virtuelle Visiodroid (sans OBS), à installer une fois.
if sys.platform == "win32":
    import camera_windows
else:
    camera_windows = None

# État de la caméra Visiodroid : (texte affiché, bouton d'action ou None).
# Quand elle est installée, un bouton « Désinstaller… » s'y ajoute.
ETAT_CAMERA = {
    "absente": ("Caméra Visiodroid non installée.", "Installer…"),
    "a_jour": ("Caméra Visiodroid installée.", None),
    "ancienne": ("Nouvelle version de la caméra disponible.", "Mettre à jour…"),
}
ACTION_CAMERA = {"absente": "installer", "ancienne": "installer", "a_jour": None}

# Texte et couleur affichés pour chaque état du moteur
ETATS = {
    ARRETE: ("● Arrêté", "#777777"),
    DEMARRAGE: ("● Démarrage…", "#777777"),
    ATTENTE: ("● En attente du téléphone…", "#d08000"),
    CONNECTE: ("● Connecté", "#1a8f3c"),
    ERREUR: ("● Erreur", "#c62828"),
}


# ---------------------------------------------------------------------------
# Réglages enregistrés
# ---------------------------------------------------------------------------

def chemin_reglages():
    """Fichier où sont retenus les réglages de l'interface."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "Visiodroid", "reglages.json")


REGLAGES_PAR_DEFAUT = {
    "mode": "wifi",           # "wifi" ou "usb"
    "ip": "",
    "port": PORT_PAR_DEFAUT,
    "resolution": "720p",
    "fps": "30",
    "miroir": False,
    "portrait": False,
    "webcam": True,
    "peripherique": "/dev/video10",
    "camera_windows": "auto",  # Windows : "visiodroid", "obs", ou "auto" (Visiodroid si installée)
    "ecouter": False,          # jouer le son du téléphone sur les haut-parleurs du PC
    "micro_virtuel": True,     # envoyer le son du téléphone dans le micro virtuel (Windows : VB-CABLE)
}


def charger_reglages():
    reglages = dict(REGLAGES_PAR_DEFAUT)
    try:
        with open(chemin_reglages(), encoding="utf-8") as fichier:
            enregistres = json.load(fichier)
        reglages.update({cle: valeur for cle, valeur in enregistres.items() if cle in reglages})
    except (OSError, ValueError):
        pass  # premier lancement, ou fichier abîmé : réglages par défaut
    return reglages


def enregistrer_reglages(reglages):
    try:
        os.makedirs(os.path.dirname(chemin_reglages()), exist_ok=True)
        with open(chemin_reglages(), "w", encoding="utf-8") as fichier:
            json.dump(reglages, fichier, indent=2, ensure_ascii=False)
    except OSError:
        pass  # pas grave : les réglages ne seront simplement pas retenus


# ---------------------------------------------------------------------------
# Une seule fenêtre Visiodroid à la fois
# ---------------------------------------------------------------------------

# Port local (sur ce PC uniquement) qui sert de « verrou » : la première fenêtre
# l'occupe ; une deuxième, en le trouvant occupé, demande simplement à la
# première de se montrer, puis se ferme. (Deux fenêtres se disputeraient la webcam.)
PORT_VERROU = 47474


def prendre_verrou():
    """
    Renvoie un socket en écoute si on est la seule fenêtre Visiodroid, ou None
    si une autre fenêtre est déjà ouverte (elle a alors été prévenue).
    """
    verrou = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        verrou.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        verrou.bind(("127.0.0.1", PORT_VERROU))
        verrou.listen(1)
        return verrou
    except OSError:
        verrou.close()
    try:  # une autre fenêtre est ouverte : on lui demande de se montrer
        socket.create_connection(("127.0.0.1", PORT_VERROU), timeout=2).close()
    except OSError:
        pass
    return None


# ---------------------------------------------------------------------------
# Fenêtre principale
# ---------------------------------------------------------------------------

class Application:
    def __init__(self, racine, verrou=None):
        self.racine = racine
        self.moteur = None
        self.thread = None
        self.evenements = queue.Queue()  # messages venant du thread du moteur
        self._photo = None               # garde l'image d'aperçu en vie (exigé par Tkinter)

        racine.title(f"Visiodroid {VERSION}")
        racine.resizable(False, False)
        racine.protocol("WM_DELETE_WINDOW", self.fermer)

        r = charger_reglages()
        self.mode = tk.StringVar(value=r["mode"])
        self.ip = tk.StringVar(value=r["ip"])
        self.port = tk.StringVar(value=str(r["port"]))
        self.resolution = tk.StringVar(value=r["resolution"])
        self.fps = tk.StringVar(value=str(r["fps"]))
        self.miroir = tk.BooleanVar(value=r["miroir"])
        self.portrait = tk.BooleanVar(value=r["portrait"])
        self.webcam = tk.BooleanVar(value=r["webcam"])
        self.peripherique = tk.StringVar(value=r["peripherique"])
        self.ecouter = tk.BooleanVar(value=r["ecouter"])
        self.micro_virtuel = tk.BooleanVar(value=r["micro_virtuel"])
        # Micro virtuel utilisable : VB-CABLE trouvé sous Windows (voir _afficher_etat_cable),
        # toujours sous Linux (créé par Visiodroid).
        self.micro_disponible = False
        # Windows : caméra Visiodroid (sans OBS) ou caméra d'OBS.
        self.etat_camera = camera_windows.etat_camera() if camera_windows else "absente"
        self.visiodroid_installee = self.etat_camera != "absente"
        self.installation_en_cours = False
        camera = r["camera_windows"]
        if camera not in ("visiodroid", "obs") or (camera == "visiodroid" and not self.visiodroid_installee):
            camera = "visiodroid" if self.visiodroid_installee else "obs"
        self.camera_windows = tk.StringVar(value=camera)

        self._construire()
        self._maj_champs()
        self._afficher_apercu(image_attente(LARGEUR_APERCU, HAUTEUR_APERCU, "Appuie sur Demarrer"))
        self.racine.after(100, self._actualiser)
        if verrou is not None:
            threading.Thread(target=self._ecouter_verrou, args=(verrou,), daemon=True).start()

    def _ecouter_verrou(self, verrou):
        """Une autre fenêtre Visiodroid vient d'être lancée : on se montre à sa place."""
        while True:
            try:
                connexion, _ = verrou.accept()
            except OSError:
                return
            connexion.close()
            self.evenements.put(("montrer", None))

    # --- Construction de la fenêtre --------------------------------------

    def _construire(self):
        cadre = ttk.Frame(self.racine, padding=12)
        cadre.grid(sticky="nsew")
        gris = "#666666"

        # Connexion
        connexion = ttk.LabelFrame(cadre, text="Connexion au téléphone", padding=8)
        connexion.grid(row=0, column=0, sticky="ew")
        self.radio_wifi = ttk.Radiobutton(connexion, text="Wi-Fi", variable=self.mode, value="wifi",
                                          command=self._maj_champs)
        self.radio_wifi.grid(row=0, column=0, sticky="w")
        ttk.Label(connexion, text="Adresse IP :").grid(row=0, column=1, padx=(12, 4))
        self.champ_ip = ttk.Entry(connexion, textvariable=self.ip, width=16)
        self.champ_ip.grid(row=0, column=2)
        self.bouton_chercher = ttk.Button(connexion, text="Chercher", command=self.chercher)
        self.bouton_chercher.grid(row=0, column=3, padx=(4, 0))
        ttk.Label(connexion, text="Port :").grid(row=0, column=4, padx=(12, 4))
        self.champ_port = ttk.Entry(connexion, textvariable=self.port, width=6)
        self.champ_port.grid(row=0, column=5)
        self.radio_usb = ttk.Radiobutton(connexion, text="Câble USB (adb est lancé automatiquement)",
                                         variable=self.mode, value="usb", command=self._maj_champs)
        self.radio_usb.grid(row=1, column=0, columnspan=6, sticky="w", pady=(4, 0))
        ttk.Label(connexion, foreground=gris,
                  text="Adresse vide : le téléphone est trouvé tout seul (appuie d'abord sur\n"
                       "« Démarrer » dans l'app). Son adresse est aussi affichée dans l'app.") \
            .grid(row=2, column=0, columnspan=6, sticky="w", pady=(4, 0))

        # Webcam virtuelle
        webcam = ttk.LabelFrame(cadre, text="Webcam virtuelle", padding=8)
        webcam.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        ligne = 0
        self.radio_visiodroid = self.radio_obs = None
        if sys.platform == "win32":
            # Quelle caméra : celle de Visiodroid (sans OBS) ou celle d'OBS.
            choix = ttk.Frame(webcam)
            choix.grid(row=ligne, column=0, columnspan=4, sticky="w", pady=(0, 6))
            ttk.Label(choix, text="Caméra :").grid(row=0, column=0, sticky="w")
            self.radio_visiodroid = ttk.Radiobutton(choix, variable=self.camera_windows,
                                                    value="visiodroid", command=self._maj_champs)
            self.radio_visiodroid.grid(row=0, column=1, padx=(8, 0))
            self.radio_obs = ttk.Radiobutton(choix, text="OBS", variable=self.camera_windows,
                                             value="obs", command=self._maj_champs)
            self.radio_obs.grid(row=0, column=2, padx=(12, 0))
            # Ligne suivante : état de la caméra Visiodroid, et de quoi l'installer,
            # la mettre à jour ou la désinstaller.
            installation = ttk.Frame(webcam)
            installation.grid(row=ligne + 1, column=0, columnspan=4, sticky="w", pady=(0, 8))
            self.etiquette_camera = ttk.Label(installation, foreground=gris)
            self.etiquette_camera.grid(row=0, column=0, sticky="w")
            self.bouton_camera = ttk.Button(installation,
                                            command=lambda: self.gerer_camera(ACTION_CAMERA[self.etat_camera]))
            self.bouton_camera.grid(row=0, column=1, padx=(8, 0))
            self.bouton_desinstaller = ttk.Button(installation, text="Désinstaller…",
                                                  command=lambda: self.gerer_camera("desinstaller"))
            self.bouton_desinstaller.grid(row=0, column=2, padx=(4, 0))
            self._afficher_etat_camera()
            ligne += 2
        ttk.Label(webcam, text="Résolution :").grid(row=ligne, column=0, sticky="w")
        self.choix_resolution = ttk.Combobox(webcam, textvariable=self.resolution, width=7,
                                             values=list(RESOLUTIONS), state="readonly")
        self.choix_resolution.grid(row=ligne, column=1, padx=(4, 16))
        ttk.Label(webcam, text="Images/s :").grid(row=ligne, column=2, sticky="w")
        self.choix_fps = ttk.Combobox(webcam, textvariable=self.fps, width=5,
                                      values=CHOIX_FPS, state="readonly")
        self.choix_fps.grid(row=ligne, column=3, padx=(4, 0))
        self.case_webcam = ttk.Checkbutton(webcam, text="Envoyer dans la webcam virtuelle", variable=self.webcam)
        self.case_webcam.grid(row=ligne + 1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.case_miroir = ttk.Checkbutton(webcam, text="Effet miroir (gauche/droite)", variable=self.miroir)
        self.case_miroir.grid(row=ligne + 2, column=0, columnspan=4, sticky="w")
        self.case_portrait = ttk.Checkbutton(webcam, text="Format portrait (téléphone tenu à la verticale)",
                                             variable=self.portrait)
        self.case_portrait.grid(row=ligne + 3, column=0, columnspan=4, sticky="w")
        ligne += 4
        self.champ_peripherique = None
        if sys.platform != "win32":
            ttk.Label(webcam, text="Périphérique :").grid(row=ligne, column=0, sticky="w", pady=(6, 0))
            self.champ_peripherique = ttk.Entry(webcam, textvariable=self.peripherique, width=14)
            self.champ_peripherique.grid(row=ligne, column=1, columnspan=2, sticky="w", padx=(4, 0), pady=(6, 0))
            ligne += 1
        self.aide_webcam = ttk.Label(webcam, foreground=gris)
        self.aide_webcam.grid(row=ligne, column=0, columnspan=4, sticky="w", pady=(6, 0))

        # Son du micro du téléphone (case « Envoyer le son » dans l'app)
        son = ttk.LabelFrame(cadre, text="Son du téléphone", padding=8)
        son.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ligne = 0
        self.case_micro = None
        if sys.platform == "win32":
            # Micro virtuel : VB-CABLE, à installer soi-même (gratuit).
            self.case_micro = ttk.Checkbutton(son, text="Envoyer dans le micro virtuel (VB-CABLE)",
                                              variable=self.micro_virtuel, command=self._changer_ecoute)
            self.case_micro.grid(row=0, column=0, sticky="w")
            etat_cable = ttk.Frame(son)
            etat_cable.grid(row=1, column=0, sticky="w", pady=(2, 6))
            self.etiquette_cable = ttk.Label(etat_cable, foreground=gris)
            self.etiquette_cable.grid(row=0, column=0, sticky="w")
            self.bouton_telecharger_cable = ttk.Button(etat_cable, text="Télécharger VB-CABLE…",
                                                       command=self.telecharger_vb_cable)
            self.bouton_telecharger_cable.grid(row=0, column=1, padx=(8, 0))
            self.bouton_verifier_cable = ttk.Button(etat_cable, text="Vérifier",
                                                    command=lambda: self._afficher_etat_cable(rafraichir=True))
            self.bouton_verifier_cable.grid(row=0, column=2, padx=(4, 0))
            self._afficher_etat_cable()
            ligne = 2
        else:
            # Linux : Visiodroid crée lui-même le micro « Visiodroid » (PipeWire ou PulseAudio).
            self.micro_disponible = True
            self.case_micro = ttk.Checkbutton(son, text="Envoyer dans le micro virtuel « Visiodroid »",
                                              variable=self.micro_virtuel, command=self._changer_ecoute)
            self.case_micro.grid(row=0, column=0, sticky="w")
            ttk.Label(son, foreground=gris,
                      text="Créé tout seul au démarrage : choisis le micro « Visiodroid » dans l'application.") \
                .grid(row=1, column=0, sticky="w", pady=(2, 6))
            ligne = 2
        ttk.Checkbutton(son, text="Écouter le son sur le PC (haut-parleurs ou casque)", variable=self.ecouter,
                        command=self._changer_ecoute).grid(row=ligne, column=0, sticky="w")
        ttk.Label(son, foreground=gris,
                  text="Coche aussi « Envoyer le son » dans l'app du téléphone.") \
            .grid(row=ligne + 1, column=0, sticky="w", pady=(4, 0))

        # Boutons
        boutons = ttk.Frame(cadre)
        boutons.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.bouton_demarrer = ttk.Button(boutons, text="▶  Démarrer", command=self.demarrer)
        self.bouton_demarrer.grid(row=0, column=0)
        self.bouton_arreter = ttk.Button(boutons, text="■  Arrêter", command=self.arreter, state="disabled")
        self.bouton_arreter.grid(row=0, column=1, padx=(8, 0))

        # État
        etat = ttk.Frame(cadre)
        etat.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        texte, couleur = ETATS[ARRETE]
        police_etat = tkfont.nametofont("TkDefaultFont").copy()
        police_etat.configure(size=police_etat.cget("size") + 2, weight="bold")
        self.etiquette_etat = tk.Label(etat, text=texte, fg=couleur, font=police_etat)
        self.etiquette_etat.grid(row=0, column=0, sticky="w")
        self.etiquette_debit = ttk.Label(etat, text="")
        self.etiquette_debit.grid(row=0, column=1, sticky="w", padx=(12, 0))

        # Aperçu
        self.apercu = tk.Label(cadre, background="black", borderwidth=1, relief="solid")
        self.apercu.grid(row=5, column=0, pady=(8, 0))

        # Journal des messages
        journal = ttk.Frame(cadre)
        journal.grid(row=6, column=0, sticky="ew", pady=(8, 0))
        self.journal = tk.Text(journal, height=7, width=62, wrap="word", state="disabled",
                               font="TkDefaultFont")
        defilement = ttk.Scrollbar(journal, command=self.journal.yview)
        self.journal.configure(yscrollcommand=defilement.set)
        self.journal.grid(row=0, column=0, sticky="ew")
        defilement.grid(row=0, column=1, sticky="ns")

    # --- Actions des boutons ---------------------------------------------

    def demarrer(self):
        reglages = self._lire_reglages()
        if reglages is None:
            return
        enregistrer_reglages(self._reglages_a_enregistrer())

        self.moteur = Moteur(
            reglages,
            sur_message=lambda texte: self.evenements.put(("message", texte)),
            sur_etat=lambda etat: self.evenements.put(("etat", etat)),
            sur_telephone=lambda ip, port: self.evenements.put(("telephone", (ip, port))),
        )
        self.thread = threading.Thread(target=self._faire_tourner, args=(self.moteur,), daemon=True)
        self.thread.start()
        self._maj_champs(en_marche=True)

    def chercher(self):
        """Bouton « Chercher » : trouve les téléphones sur le Wi-Fi et remplit l'adresse."""
        self.bouton_chercher.configure(state="disabled")
        self._journaliser("Recherche des téléphones sur le Wi-Fi...")
        threading.Thread(target=lambda: self.evenements.put(("trouves", chercher_telephones())),
                         daemon=True).start()

    def gerer_camera(self, action):
        """Boutons de la caméra Visiodroid : action = "installer" (ou mettre à jour) ou "desinstaller"."""
        if action == "desinstaller":
            if not messagebox.askyesno(
                    "Visiodroid",
                    "Désinstaller la caméra « Visiodroid » ?\n\n"
                    "Les applications de visio ne la verront plus (OBS reste utilisable).\n"
                    "Windows va demander l'accord d'un administrateur."):
                return
            self._journaliser("Désinstallation de la caméra Visiodroid : accepte la demande de Windows...")
        else:
            self._journaliser("Installation de la caméra Visiodroid : accepte la demande de Windows "
                              "(« Voulez-vous autoriser cette application… » : Oui)...")
        self.installation_en_cours = True
        self._maj_champs()
        threading.Thread(target=lambda: self.evenements.put(("camera", (action, camera_windows.lancer_outil(action)))),
                         daemon=True).start()

    def _fin_gestion_camera(self, action, erreur):
        """L'outil d'installation de la caméra a terminé."""
        self.installation_en_cours = False
        self.etat_camera = camera_windows.etat_camera()
        self.visiodroid_installee = self.etat_camera != "absente"
        if erreur:
            self._journaliser(erreur)
            if "annulée" not in erreur:
                messagebox.showwarning("Visiodroid", erreur)
        elif action == "installer":
            self.camera_windows.set("visiodroid")
            self._journaliser("Caméra Visiodroid installée. Dans ton application de visio, choisis "
                              "« Visiodroid (Caméra virtuelle Windows) ».")
        else:
            self.camera_windows.set("obs")
            self._journaliser("Caméra Visiodroid désinstallée.")
        if not self.visiodroid_installee:
            self.camera_windows.set("obs")
        enregistrer_reglages(self._reglages_a_enregistrer())
        self._afficher_etat_camera()
        self._maj_champs()

    def _afficher_etat_camera(self):
        """Textes et boutons de la caméra Visiodroid, selon qu'elle est installée (et à jour)."""
        self.radio_visiodroid.configure(
            text="Visiodroid (sans OBS)" if self.visiodroid_installee else "Visiodroid (non installée)")
        texte, bouton = ETAT_CAMERA[self.etat_camera]
        self.etiquette_camera.configure(text=texte)
        if bouton:
            self.bouton_camera.configure(text=bouton)
            self.bouton_camera.grid()
        else:
            self.bouton_camera.grid_remove()
        if self.visiodroid_installee:
            self.bouton_desinstaller.grid()
        else:
            self.bouton_desinstaller.grid_remove()

    def _afficher_trouves(self, telephones):
        """Résultat du bouton « Chercher »."""
        self._maj_champs()
        if not telephones:
            self._journaliser("Aucun téléphone trouvé. As-tu appuyé sur « Démarrer » dans l'app ? "
                              "Le PC et le téléphone sont-ils sur le même Wi-Fi ?")
            return
        choisi = telephones[0]
        self.ip.set(choisi.ip)
        self.port.set(str(choisi.port))
        if len(telephones) == 1:
            self._journaliser(f"Téléphone trouvé : {choisi}. Appuie sur Démarrer.")
        else:
            liste = ", ".join(str(t) for t in telephones)
            self._journaliser(f"Téléphones trouvés : {liste}. {choisi} est choisi "
                              "(tape une autre adresse pour en changer).")

    def arreter(self):
        if self.moteur is not None:
            self.bouton_arreter.configure(state="disabled")
            self._journaliser("Arrêt en cours...")
            self.moteur.arreter()

    def fermer(self):
        enregistrer_reglages(self._reglages_a_enregistrer())
        if self.thread is not None and self.thread.is_alive():
            self.moteur.arreter()
            self.thread.join(timeout=5)  # laisse le temps de libérer la webcam
        self.racine.destroy()

    def _faire_tourner(self, moteur):
        """Exécuté dans un thread séparé, pour que la fenêtre reste réactive."""
        try:
            moteur.executer()
            self.evenements.put(("fin", None))
        except (ErreurSortie, ErreurAdb) as erreur:
            self.evenements.put(("fin", str(erreur)))
        except Exception as erreur:  # imprévu : on l'affiche plutôt que de planter en silence
            self.evenements.put(("fin", f"Erreur inattendue : {erreur!r}"))

    # --- Lecture et vérification des champs ------------------------------

    def _lire_reglages(self):
        """Construit les Reglages à partir des champs, ou affiche ce qui ne va pas."""
        usb = self.mode.get() == "usb"
        ip = self.ip.get().strip() or IP_AUTOMATIQUE  # adresse vide : le moteur cherche le téléphone
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Visiodroid", "Le port doit être un nombre entre 1 et 65535 (4747 par défaut).")
            return None
        return Reglages(
            ip="" if usb else ip,
            port=port,
            resolution=self.resolution.get(),
            fps=int(self.fps.get()),
            miroir=self.miroir.get(),
            portrait=self.portrait.get(),
            webcam=self.webcam.get(),
            peripherique=self.peripherique.get().strip() if self.champ_peripherique else "",
            camera_windows=self.camera_windows.get() if sys.platform == "win32" else "auto",
            ecouter=self.ecouter.get(),
            micro_virtuel=self.micro_virtuel.get() and self.micro_disponible,
        )

    def _reglages_a_enregistrer(self):
        try:
            port = int(self.port.get())
        except ValueError:
            port = PORT_PAR_DEFAUT
        return {
            "mode": self.mode.get(),
            "ip": self.ip.get().strip(),
            "port": port,
            "resolution": self.resolution.get(),
            "fps": self.fps.get(),
            "miroir": self.miroir.get(),
            "portrait": self.portrait.get(),
            "webcam": self.webcam.get(),
            "peripherique": self.peripherique.get().strip(),
            "camera_windows": self.camera_windows.get(),
            "ecouter": self.ecouter.get(),
            "micro_virtuel": self.micro_virtuel.get(),
        }

    def _changer_ecoute(self):
        """Les cases du son agissent tout de suite, même pendant la diffusion."""
        if self.moteur is not None:
            self.moteur.reglages.ecouter = self.ecouter.get()
            self.moteur.reglages.micro_virtuel = self.micro_virtuel.get()
        enregistrer_reglages(self._reglages_a_enregistrer())

    def _afficher_etat_cable(self, rafraichir=False):
        """VB-CABLE est-il installé ? (rafraichir : relit la liste des appareils audio)"""
        from son import MICRO_VB_CABLE, trouver_vb_cable
        en_marche = self.thread is not None and self.thread.is_alive()
        installe = trouver_vb_cable(rafraichir=rafraichir and not en_marche) is not None
        self.micro_disponible = installe
        self.case_micro.configure(state="normal" if installe else "disabled")
        if installe:
            self.etiquette_cable.configure(text=f"VB-CABLE installé : dans l'application de visio, "
                                                f"choisis le micro « {MICRO_VB_CABLE} ».")
            self.bouton_telecharger_cable.grid_remove()
            self.bouton_verifier_cable.grid_remove()
        else:
            self.etiquette_cable.configure(text="VB-CABLE n'est pas installé (gratuit, à installer une fois).")
            self.bouton_telecharger_cable.grid()
            self.bouton_verifier_cable.grid()

    def telecharger_vb_cable(self):
        """Ouvre la page de VB-CABLE dans le navigateur, avec le mode d'emploi."""
        from son import URL_VB_CABLE
        webbrowser.open(URL_VB_CABLE)
        messagebox.showinfo(
            "Visiodroid",
            "La page de VB-CABLE s'ouvre dans le navigateur.\n\n"
            "1. Télécharge le « VBCABLE Driver Pack » (fichier .zip).\n"
            "2. Décompresse-le (clic droit › Extraire tout).\n"
            "3. Clic droit sur VBCABLE_Setup_x64.exe › Exécuter en tant qu'administrateur, "
            "puis « Install Driver ».\n"
            "4. Redémarre l'ordinateur.\n\n"
            "Ensuite, clique sur « Vérifier ». Dans l'application de visio, choisis le micro "
            "« CABLE Output ».",
        )

    # --- Mise à jour de l'affichage --------------------------------------

    def _maj_champs(self, en_marche=None):
        """Active/grise les champs selon le mode et selon que la diffusion tourne."""
        if en_marche is None:
            en_marche = self.thread is not None and self.thread.is_alive()
        normal = "disabled" if en_marche else "normal"
        lecture = "disabled" if en_marche else "readonly"
        for widget in (self.radio_wifi, self.radio_usb, self.champ_port, self.case_webcam, self.case_miroir,
                       self.case_portrait):
            widget.configure(state=normal)
        # Caméra Visiodroid : c'est l'application de visio qui choisit la taille et
        # le rythme ; le téléphone tenu debout y apparaît entre deux bandes noires.
        visiodroid = sys.platform == "win32" and self.camera_windows.get() == "visiodroid"
        for widget in (self.choix_resolution, self.choix_fps):
            widget.configure(state="disabled" if visiodroid else lecture)
        if visiodroid:
            self.case_portrait.configure(state="disabled")
        if self.radio_visiodroid is not None:
            self.radio_obs.configure(state=normal)
            self.radio_visiodroid.configure(
                state="normal" if self.visiodroid_installee and not en_marche else "disabled")
            # Pas d'installation pendant la diffusion (ni de démarrage pendant l'installation).
            occupe = en_marche or self.installation_en_cours
            for bouton in (self.bouton_camera, self.bouton_desinstaller):
                bouton.configure(state="disabled" if occupe else "normal")
        if visiodroid:
            self.aide_webcam.configure(
                text="La taille et les images/s sont choisies par l'application de visio.\n"
                     "Dans celle-ci, choisis la caméra « Visiodroid (Caméra virtuelle Windows) ».")
        else:
            self.aide_webcam.configure(
                text="Choisis la même résolution, les mêmes images/s et la même tenue\n"
                     "que dans l'app.")
        if self.champ_peripherique is not None:
            self.champ_peripherique.configure(state=normal)
        wifi_modifiable = "disabled" if en_marche or self.mode.get() == "usb" else "normal"
        self.champ_ip.configure(state=wifi_modifiable)
        self.bouton_chercher.configure(state=wifi_modifiable)
        self.bouton_demarrer.configure(state="disabled" if en_marche or self.installation_en_cours else "normal")
        self.bouton_arreter.configure(state="normal" if en_marche else "disabled")

    def _actualiser(self):
        """Toutes les 100 ms : messages du moteur, état, débit et aperçu."""
        while True:
            try:
                genre, contenu = self.evenements.get_nowait()
            except queue.Empty:
                break
            if genre == "message":
                self._journaliser(contenu)
            elif genre == "etat":
                texte, couleur = ETATS[contenu]
                self.etiquette_etat.configure(text=texte, fg=couleur)
                if contenu != CONNECTE:
                    self.etiquette_debit.configure(text="")
            elif genre == "trouves":
                self._afficher_trouves(contenu)
            elif genre == "telephone":
                # Téléphone trouvé à une nouvelle adresse : on la retient (sauf en
                # mode « adresse vide », où il sera de toute façon recherché).
                ip, port = contenu
                if self.ip.get().strip():
                    self.ip.set(ip)
                    self.port.set(str(port))
                    enregistrer_reglages(self._reglages_a_enregistrer())
            elif genre == "camera":
                self._fin_gestion_camera(*contenu)
            elif genre == "montrer":
                self.racine.deiconify()   # sort la fenêtre de la barre des tâches si réduite
                self.racine.lift()
                self.racine.attributes("-topmost", True)  # passe devant les autres fenêtres…
                self.racine.after(300, lambda: self.racine.attributes("-topmost", False))  # …sans y rester
                self.racine.focus_force()
            elif genre == "fin":
                self._maj_champs(en_marche=False)
                self._afficher_apercu(image_attente(LARGEUR_APERCU, HAUTEUR_APERCU, "Arrete"))
                if contenu:
                    texte, couleur = ETATS[ERREUR]
                    self.etiquette_etat.configure(text=texte, fg=couleur)
                    self._journaliser(f"Erreur : {contenu}")
                    messagebox.showerror("Visiodroid", contenu)
                else:
                    self._journaliser("Arrêté.")

        moteur = self.moteur
        if moteur is not None and self.thread is not None and self.thread.is_alive():
            # Le moteur décoche une sortie son qu'il n'a pas pu ouvrir (ex. VB-CABLE absent).
            if self.ecouter.get() and not moteur.reglages.ecouter:
                self.ecouter.set(False)
            if self.micro_virtuel.get() and not moteur.reglages.micro_virtuel and self.micro_disponible:
                self.micro_virtuel.set(False)
            image = moteur.prendre_image_apercu()
            if image is not None:
                self._afficher_apercu(image)
            if moteur.etat == CONNECTE:
                texte = f"{moteur.compteur.images_par_seconde:.0f} img/s reçues"
                if moteur.frequence_son:
                    texte += f" · son {moteur.frequence_son / 1000:g} kHz"
                self.etiquette_debit.configure(text=texte)

        self.racine.after(100, self._actualiser)

    def _afficher_apercu(self, image):
        """Affiche une image OpenCV (BGR) en petit dans la fenêtre."""
        petite = adapter_taille(image, LARGEUR_APERCU, HAUTEUR_APERCU)
        # Format PPM (pixels bruts, sans compression) : plus rapide à produire que le PNG.
        ok, ppm = cv2.imencode(".ppm", petite)
        if ok:
            self._photo = tk.PhotoImage(data=ppm.tobytes(), format="ppm")
            self.apercu.configure(image=self._photo)

    def _journaliser(self, texte):
        self.journal.configure(state="normal")
        self.journal.insert("end", texte.rstrip() + "\n")
        self.journal.see("end")
        self.journal.configure(state="disabled")


def chemin_ressource(nom):
    """Chemin d'un fichier livré avec Visiodroid (icône…), aussi dans le .exe Windows."""
    dossier = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(dossier, nom)


def mettre_icone(racine):
    """Icône de la fenêtre et de la barre des tâches (si le fichier est présent)."""
    try:
        if sys.platform == "win32" and os.path.exists(chemin_ressource("visiodroid.ico")):
            racine.iconbitmap(default=chemin_ressource("visiodroid.ico"))
        elif os.path.exists(chemin_ressource("visiodroid.png")):
            racine.iconphoto(True, tk.PhotoImage(file=chemin_ressource("visiodroid.png")))
    except tk.TclError:
        pass  # pas d'icône : sans importance


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            # Texte net sur les écrans à haute résolution (sinon Windows agrandit une image floue).
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            # Barre des tâches : montre l'icône Visiodroid au lieu de celle de Python.
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Visiodroid.Interface")
        except (AttributeError, OSError):
            pass
    verrou = prendre_verrou()
    if verrou is None:
        return  # Visiodroid est déjà ouvert : sa fenêtre vient de passer au premier plan
    racine = tk.Tk()
    mettre_icone(racine)
    style = ttk.Style(racine)
    if sys.platform != "win32" and "clam" in style.theme_names():
        style.theme_use("clam")  # thème plus moderne que celui par défaut sous Linux
    Application(racine, verrou)
    racine.mainloop()


if __name__ == "__main__":
    main()
