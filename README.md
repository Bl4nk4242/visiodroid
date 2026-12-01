# Visiodroid

Utilise la caméra de ton smartphone Android comme webcam sur ton PC
(Windows 11 ou Linux), en Wi-Fi ou par câble USB.

Le projet a trois dossiers :

| Dossier    | Contenu |
|------------|---------|
| `android/` | L'application du téléphone (Kotlin + CameraX). Elle filme et envoie les images. |
| `pc/`      | Le programme du PC (Python). Il reçoit les images et les envoie dans une webcam virtuelle, utilisable dans Teams, Discord, Zoom, OBS, le navigateur… |
| `docs/`    | La description technique du protocole réseau. |

> **Version 0.3 alpha.** Ce que sait faire Visiodroid :
> - webcam virtuelle utilisable dans Discord, Teams, Zoom, le navigateur…
>   (sous Windows 11 : sa propre caméra, **sans OBS**, installée d'un clic ;
>   sous Linux : via v4l2loopback) ;
> - **le micro du téléphone** envoyé au PC : dans un micro virtuel pour la
>   visio (Windows : avec VB-CABLE, gratuit ; Linux : micro « Visiodroid »
>   créé tout seul), ou écouté sur les haut-parleurs du PC ;
> - vidéo **H.264** compressée par la puce du téléphone (ou images JPEG) ;
> - jusqu'à **60 images/s**, en 480p, 720p ou 1080p, paysage ou portrait ;
> - le PC **trouve le téléphone tout seul** sur le Wi-Fi ; USB possible ;
> - reconnexion automatique, réglages mémorisés.
>
> Testé sur un Xiaomi Mi 10T (LineageOS), un Redmi Note 14 Pro+ 5G, Windows 11
> et CachyOS. C'est une version alpha : signale les problèmes dans l'onglet
> **Issues** du projet sur GitHub.

## Démarrage rapide

1. **Télécharge** les fichiers de la dernière version dans les
   [Releases](https://github.com/Bl4nk4242/visiodroid/releases) :
   - `Visiodroid-…-android.apk` pour le téléphone (Android 8 ou plus) ;
   - `Visiodroid-…-windows.exe` pour un PC Windows 11 (ou le `.zip`, qui
     démarre un peu plus vite).
2. **Téléphone** : ouvre l'APK pour l'installer (Android demande d'autoriser
   l'installation depuis cette source), puis lance **Visiodroid**.
3. **PC Windows** : double-clique sur `Visiodroid-…-windows.exe` (avec le
   .zip : clic droit › **Extraire tout**, puis lance `Visiodroid.exe`). La
   première fois, clique sur **Installer…** à côté de « Caméra Visiodroid non
   installée » et accepte la demande de Windows (voir
   [La caméra Visiodroid](#la-caméra-visiodroid-windows-11-sans-obs)).
   **PC Linux** : voir [Installer le programme PC](#2-installer-le-programme-pc).
4. Le PC et le téléphone sur **le même Wi-Fi** : appuie sur **Démarrer**
   dans l'app, puis sur **▶ Démarrer** dans la fenêtre du PC (laisse
   l'adresse IP vide : le PC trouve le téléphone tout seul).
5. Dans ton application de visio, choisis la webcam **« Visiodroid (Caméra
   virtuelle Windows) »** (Windows) ou **« Visiodroid »** (Linux).
6. *Facultatif, pour le son* : coche **Envoyer le son (micro)** dans l'app
   avant **Démarrer**, puis choisis le micro **« CABLE Output »** (Windows,
   après avoir installé VB-CABLE) ou **« Visiodroid »** (Linux) dans ton
   application de visio. Voir [Le son du téléphone](#le-son-du-téléphone).

La suite de ce document détaille l'installation (y compris pour compiler
soi-même), l'utilisation et les problèmes fréquents.

---

## 1. Installer l'app sur le téléphone

**Le plus simple** : télécharge l'APK dans les [Releases](https://github.com/Bl4nk4242/visiodroid/releases) et
ouvre-le sur le téléphone (voir le [Démarrage rapide](#démarrage-rapide)).

Pour **compiler l'app soi-même** (pour la modifier), suis les étapes
ci-dessous. Il faut le faire une seule fois (et après chaque modification
de l'app).

### 1.1 Préparer le téléphone

1. **Activer le mode développeur** : *Paramètres › À propos du téléphone*,
   puis touche **7 fois** « Numéro de build » (sur Xiaomi : « Version MIUI »
   ou « Version du SE »). Un message confirme « Vous êtes développeur ».
2. **Activer le débogage USB** : *Paramètres › Options pour les
   développeurs* (parfois dans *Système* ou *Paramètres supplémentaires*),
   active **Débogage USB**. Sur Xiaomi, active aussi **Installer via USB**.
3. Branche le téléphone au PC. Sur le téléphone, accepte la fenêtre
   « Autoriser le débogage USB ? » (coche « Toujours autoriser »).

### 1.2 Compiler et lancer l'app avec Android Studio

1. Ouvre **Android Studio**.
2. Menu **File › Open…**, choisis le dossier `android` du projet
   (pas le dossier du projet lui-même), puis **OK**.
   Si on te demande « Trust Project? », clique **Trust Project**.
3. Attends la fin de la « synchronisation Gradle » (barre de progression en
   bas à droite). **La première fois, ça peut prendre 5 à 15 minutes** :
   Android Studio télécharge Gradle et les bibliothèques.
4. En haut de la fenêtre, à côté du bouton ▶ vert, vérifie que le nom de ton
   téléphone est sélectionné.
5. Clique sur **▶ (Run 'app')**. L'app s'installe et s'ouvre sur le téléphone.
6. Au premier lancement, accepte l'accès à la caméra.

Ensuite l'app reste installée : tu peux la lancer depuis l'icône
**Visiodroid** du téléphone, sans Android Studio.

> **Sans câble ni adb** : on peut aussi copier le fichier
> `app/build/outputs/apk/debug/app-debug.apk` sur le téléphone (par
> l'Explorateur Windows) et le toucher dans l'app *Fichiers* pour l'installer.

> En cas d'erreur rouge dans Android Studio, copie le message (onglet
> **Build** en bas) et joins-le à ton signalement dans l'onglet **Issues**
> du projet sur GitHub.

---

## 2. Installer le programme PC

### Windows 11

#### Le plus simple : le programme tout prêt (Visiodroid.exe)

Pas besoin d'installer Python. Dans les [Releases](https://github.com/Bl4nk4242/visiodroid/releases),
deux formes au choix :

- `Visiodroid-…-windows.exe` : **un seul fichier**, à lancer d'un
  double-clic, où tu veux. Il met quelques secondes à démarrer (il se
  décompresse tout seul à chaque lancement).
- `Visiodroid-…-windows.zip` : clic droit › **Extraire tout**, puis
  double-clic sur `Visiodroid.exe` (garde tout le dossier `Visiodroid` avec
  lui, le `.exe` seul ne suffit pas). Démarre plus vite.

Pour **fabriquer ce programme soi-même**, sur un PC qui a Python : ouvre
PowerShell dans le dossier du projet et lance

```powershell
powershell -ExecutionPolicy Bypass -File pc\windows\construire-exe.ps1
```

On obtient `pc\dist\Visiodroid\Visiodroid.exe` (le programme et son
dossier), `pc\dist\Visiodroid-windows.zip` (le même dossier en une archive,
à copier sur un autre PC) et `pc\dist\Visiodroid-windows.exe` (le programme
en un seul fichier).

Le raccourci du Bureau (voir [Utilisation](#avec-linterface-graphique-le-plus-simple))
ouvre directement ce programme s'il existe.

> Au premier lancement, Windows SmartScreen ou l'antivirus peuvent se méfier
> d'un programme « inconnu » : clique **Informations complémentaires ›
> Exécuter quand même**.

#### Avec Python (pour modifier le code)

1. **Python 3** : s'il n'est pas installé, ouvre PowerShell et tape
   `winget install Python.Python.3.13`, ou télécharge-le sur
   <https://www.python.org/downloads/>.
2. Ouvre PowerShell dans le dossier `pc` du projet et installe les
   bibliothèques :

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Pour la caméra Visiodroid, il faut aussi la fabriquer (voir
   [Fabriquer la caméra soi-même](#fabriquer-la-caméra-soi-même)) ; sinon,
   utilise la caméra d'OBS.

#### La caméra Visiodroid (Windows 11, sans OBS)

Visiodroid apporte sa propre webcam virtuelle, que Windows 11 présente aux
applications comme une vraie caméra. Elle s'installe **une seule fois**,
depuis la fenêtre de Visiodroid :

1. Dans le cadre *Webcam virtuelle*, choisis **Caméra : Visiodroid** (marquée
   « non installée » tant qu'elle ne l'est pas).
2. Clique sur **Installer…** à côté de « Caméra Visiodroid non installée ».
3. Windows demande l'accord d'un administrateur : clique **Oui**. Une fenêtre
   noire s'ouvre un instant, puis la ligne affiche « Caméra Visiodroid
   installée ».

Dans les applications (Teams, Discord, Zoom, le navigateur…), la webcam
s'appelle **« Visiodroid (Caméra virtuelle Windows) »**. Elle reste installée
même quand Visiodroid est fermé : elle affiche alors une **mire** (bandes de
couleur et « VISIODROID ») au lieu de l'image du téléphone.

- **Taille et images/s** : c'est l'application de visio qui les choisit
  (480p, 720p ou 1080p, 30 ou 60 img/s) ; Visiodroid adapte l'image du
  téléphone. Les champs *Résolution*, *Images/s* et *Format portrait* sont
  donc grisés.
- **Mise à jour** : après avoir téléchargé une nouvelle version de
  Visiodroid, la ligne peut afficher « Nouvelle version de la caméra
  disponible » : clique sur **Mettre à jour…**.
- **Désinstallation** : bouton **Désinstaller…**. Visiodroid enlève la
  caméra et le dossier `C:\Program Files\Visiodroid`.
- Elle fonctionne **seulement sous Windows 11** (la fonction de Windows
  utilisée n'existe pas sous Windows 10). Sous Windows 10, ou en cas de
  souci, choisis **Caméra : OBS** (voir ci-dessous).

> Pendant l'installation ou la mise à jour, Windows redémarre son service
> caméra : une application qui filme à ce moment-là perd l'image quelques
> secondes.

#### La caméra d'OBS (solution de secours)

Visiodroid sait aussi utiliser la caméra virtuelle installée avec **OBS
Studio** : installe-le avec `winget install OBSProject.OBSStudio`, ou
télécharge-le sur <https://obsproject.com> (**inutile de lancer OBS**
ensuite). Dans la fenêtre de Visiodroid, choisis **Caméra : OBS**. Dans les
applications, la webcam s'appelle alors **« OBS Virtual Camera »**. Avec
cette caméra, choisis dans Visiodroid la même résolution, les mêmes
images/s et la même tenue que dans l'app.

#### Fabriquer la caméra soi-même

La caméra est écrite en C++ (dossier `pc/windows/camera`). Pour la fabriquer,
il faut les **Build Tools de Visual Studio 2022** (avec « Développement
Desktop en C++ ») et **CMake** :

```powershell
winget install Microsoft.VisualStudio.2022.BuildTools Kitware.CMake
```

(Dans l'installateur des Build Tools, coche **Développement Desktop en C++**.)
Ensuite, `construire-exe.ps1` fabrique la caméra et la range dans le
programme tout seul. Pour la fabriquer à part, depuis le dossier du projet :

```powershell
cmake -S pc\windows\camera -B pc\windows\camera\build -G "Visual Studio 17 2022" -A x64
```

```powershell
cmake --build pc\windows\camera\build --config Release
```

On obtient, dans `pc\windows\camera\build\Release` : `VisiodroidCam.dll`
(la caméra), `VisiodroidCamera.exe` (l'outil d'installation, que le bouton
**Installer…** lance ; utilisable aussi à la main :
`VisiodroidCamera.exe installer` ou `desinstaller`) et `VisiodroidEssai.exe`
(un outil de vérification pour les développeurs). Lancé avec Python depuis
le code source, Visiodroid trouve ces fichiers tout seul.

### Linux (Ubuntu, Debian, Mint…)

1. Installe Python, adb et le module de webcam virtuelle :

   ```bash
   sudo apt install python3 python3-venv python3-pip python3-tk adb v4l2loopback-dkms pulseaudio-utils
   ```

   (`pulseaudio-utils` fournit `pactl` et `pacat`, qui servent au son du
   téléphone ; ils fonctionnent aussi avec PipeWire.)

2. Crée la webcam virtuelle (voir [Le module v4l2loopback](#le-module-v4l2loopback)
   ci-dessous).
3. Dans le dossier `pc/`, crée un environnement Python dédié (les
   distributions récentes interdisent d'installer des bibliothèques dans le
   Python du système) et installe les bibliothèques :

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

   Pour les fois suivantes, il suffit de refaire `source .venv/bin/activate`
   avant de lancer le programme.

### CachyOS / Arch Linux (paquet installable)

Sur CachyOS, le plus simple est d'installer Visiodroid comme un vrai paquet.
Il apporte la commande `visiodroid`, et pacman gère les dépendances.

1. Installe les outils, adb et le module de webcam virtuelle. Il faut aussi
   les *en-têtes* de ton noyau pour compiler le module
   (`linux-cachyos-headers` pour le noyau CachyOS par défaut ; tape
   `uname -r` pour voir ton noyau) :

   ```bash
   sudo pacman -S --needed base-devel android-tools v4l2loopback-dkms linux-cachyos-headers
   ```

2. Crée la webcam virtuelle (voir [Le module v4l2loopback](#le-module-v4l2loopback)).
3. Récupère le projet complet (le paquet a besoin de tout le projet, pas
   seulement du dossier `pc/`), puis construis et installe le paquet :

   ```bash
   git clone https://github.com/Bl4nk4242/visiodroid.git ~/visiodroid
   cd ~/visiodroid/pc/packaging/arch
   makepkg -si
   ```

   `makepkg` fabrique le paquet puis l'installe (il demande ton mot de
   passe). Il télécharge au passage la bibliothèque `pyvirtualcam`, absente
   des dépôts Arch.
4. Ensuite, depuis n'importe quel dossier : `visiodroid --ip auto` (Wi-Fi)
   ou simplement `visiodroid` (USB).

Pour mettre à jour : `git pull` dans `~/visiodroid`, puis refais
`makepkg -sif` dans `pc/packaging/arch` (`-f` force la reconstruction). Pour désinstaller :
`sudo pacman -R visiodroid`.

### Le module v4l2loopback

Sous Linux, la webcam virtuelle est créée par le module du noyau
**v4l2loopback** (paquet `v4l2loopback-dkms`). **En général, tu n'as rien
à faire** :

- **avec le paquet CachyOS/Arch** (`makepkg -si`), la webcam « Visiodroid »
  (`/dev/video10`) est créée dès l'installation, puis à chaque démarrage
  du PC ;
- **dans tous les cas**, si elle n'existe pas quand tu cliques
  **Démarrer**, Visiodroid la crée lui-même : une fenêtre système demande
  ton mot de passe (une seule fois jusqu'au prochain redémarrage).

Pour la créer à la main (par exemple sans le paquet) :

```bash
sudo modprobe v4l2loopback devices=1 video_nr=10 card_label="Visiodroid" exclusive_caps=1
```

Cela crée `/dev/video10`, nommée **« Visiodroid »** dans les applications.
(`exclusive_caps=1` est nécessaire pour que Chrome, Firefox et Zoom la
voient.)

Pour qu'elle soit créée **automatiquement à chaque démarrage** :

```bash
echo "v4l2loopback" | sudo tee /etc/modules-load.d/v4l2loopback.conf
echo 'options v4l2loopback devices=1 video_nr=10 card_label="Visiodroid" exclusive_caps=1' | sudo tee /etc/modprobe.d/v4l2loopback.conf
```

**Cas du Secure Boot.** Si `modprobe` répond *« Key was rejected by
service »*, c'est que le Secure Boot est activé et que le module compilé sur
ta machine n'est pas signé :

- **Ubuntu / Debian / Mint** : à l'installation de `v4l2loopback-dkms`, un
  écran demande de choisir un mot de passe. Redémarre : un écran bleu
  *« MOK management »* apparaît, choisis **Enroll MOK › Continue › Yes**,
  tape ce mot de passe, puis redémarre. Si tu as raté cet écran :
  `sudo dpkg-reconfigure v4l2loopback-dkms`, puis redémarre.
- **CachyOS / Arch** : le Secure Boot y est rarement actif. S'il l'est et que
  le module est refusé, le plus simple est de désactiver le Secure Boot dans
  le BIOS/UEFI. On peut aussi signer le module avec ta propre clé (via
  `sbctl` ou la configuration de DKMS), mais c'est plus technique.

Pour vérifier que la webcam existe : `v4l2-ctl --list-devices` (paquet
`v4l-utils`), ou `ls /dev/video*`.

---

## 3. Utilisation

Dans l'app du téléphone : choisis la caméra, la résolution, le nombre
d'images par seconde (15, 30 ou 60) et la qualité de l'image (Basse,
Normale, Haute), puis appuie sur **Démarrer**. L'app affiche l'adresse à
utiliser, puis, une fois le PC connecté, la taille et le débit réellement
envoyés. Tes choix sont **retenus** pour le prochain lancement.

> **Format vidéo** : **H.264** (par défaut) envoie une vraie vidéo,
> compressée par la puce du téléphone : 4 à 5 fois moins de données que le
> **JPEG** (environ 4 Mbit/s en 720p), donc plus fluide en Wi-Fi. Le JPEG
> reste disponible en secours. Le programme PC reconnaît tout seul le format
> reçu. Il faut un programme PC à jour : un ancien affiche « Données
> invalides (taille d'image annoncée : 1448297522 octets) ».

> **Qualité** : « Haute » donne l'image la plus nette, mais envoie beaucoup
> plus de données : en H.264, environ 5 fois plus que « Basse » (ex. 1080p à
> 60 img/s : environ 30 Mbit/s, sans souci en Wi-Fi 5 ou 6 près de la box).
> Si l'image saccade en Wi-Fi, choisis « Normale », ou baisse la résolution.

> **Tenue du téléphone** : choisis **Portrait** dans l'app pour tenir le
> téléphone à la verticale ; les images deviennent verticales (ex. 720×1280).
> Sur le PC, coche alors **Format portrait** dans la fenêtre (ou ajoute
> `--portrait` en ligne de commande) pour que la webcam soit verticale elle
> aussi ; sinon l'image est affichée avec de larges bandes noires.

> Les choix grisés ne sont pas possibles avec cette caméra et cette
> résolution. Le débit réel peut être plus bas que demandé si le Wi-Fi est
> lent ou la pièce sombre.

> **60 img/s** : la plupart des téléphones plafonnent à 30 img/s en temps
> normal. Pour le 60, l'app utilise le mode « haute vitesse » de la caméra
> (celui des ralentis) : il n'existe qu'en **H.264**, et pas à toutes les
> résolutions ni avec toutes les caméras (ex. Mi 10T : 720p et 1080p avec la
> caméra arrière, 720p avec l'avant). Dans ce mode, le capteur prend moins de
> lumière par image : l'image est **plus sombre dans une pièce peu éclairée**.
> Le soir, le 30 img/s donne souvent une plus belle image. Pense aussi à
> choisir **60** dans « Images/s » sur le PC. Il faut un programme PC à jour
> (sinon l'image arrive couchée sur le côté en mode portrait).

Sur le PC, lance le programme **avec la même résolution que dans l'app**
(par défaut 720p ; avec la caméra Visiodroid sous Windows, c'est
l'application de visio qui choisit). Ensuite, dans Teams, Discord, Zoom ou
le navigateur, choisis la webcam **« Visiodroid (Caméra virtuelle
Windows) »** (ou « OBS Virtual Camera » si tu utilises la caméra d'OBS)
sous Windows, **« Visiodroid »** sous Linux.

### Avec l'interface graphique (le plus simple)

Une fenêtre regroupe tous les réglages : Wi-Fi ou USB, adresse IP, port,
résolution, images/s, effet miroir, format portrait, webcam virtuelle oui/non (sous
Windows, le choix entre la caméra Visiodroid et celle d'OBS, avec les boutons
pour installer la caméra Visiodroid ; sous Linux, le périphérique `/dev/videoN`). Elle affiche l'état de la connexion,
le débit reçu, un **aperçu** de l'image et un journal des messages. Les
réglages sont **retenus** pour la fois suivante.

- **Windows, avec le .exe ou le .zip** : double-clique sur le `.exe`. Pour un
  raccourci sur le Bureau : clic droit sur le `.exe` › **Afficher
  d'autres options › Envoyer vers › Bureau (créer un raccourci)**.
- **Windows, avec le code source** : crée une fois pour toutes un raccourci
  sur le Bureau, depuis PowerShell ouvert dans le dossier du projet :

  ```powershell
  pwsh -ExecutionPolicy Bypass -File pc\windows\creer-raccourci.ps1
  ```

  Ensuite, double-clique sur **Visiodroid** sur le Bureau. (Ou, dans le
  dossier `pc` : `python interface.py`.)
- **CachyOS / Arch** (paquet installé avec `makepkg -si`) : **Visiodroid**
  apparaît dans le menu des applications, ou tape `visiodroid-interface`.
- **Autre Linux** : dans le dossier `pc/`, environnement activé :
  `python interface.py` (Tkinter est fourni par le paquet `python3-tk`).

Remplis les champs, clique **▶ Démarrer**, puis **■ Arrêter** quand tu as
fini. La ligne de commande ci-dessous reste disponible pour ceux qui la
préfèrent.

**L'adresse IP n'est pas obligatoire.** Laisse le champ *Adresse IP* vide :
Visiodroid trouve tout seul le téléphone sur le Wi-Fi (il faut d'abord
appuyer sur **Démarrer** dans l'app). Le bouton **Chercher** fait la même
recherche et remplit le champ. Et si une adresse tapée ne répond plus
(le téléphone en a reçu une nouvelle de la box), Visiodroid retrouve le
téléphone et continue à sa nouvelle adresse.

### En ligne de commande : en Wi-Fi

Le PC et le téléphone doivent être sur **le même réseau Wi-Fi**. Lance :

```powershell
python visiodroid.py --ip auto
```

`auto` : le téléphone est trouvé tout seul. On peut aussi donner l'adresse
affichée dans l'app (« Wi-Fi : … »), par exemple `--ip 192.168.1.42`.
Pour simplement voir quels téléphones répondent : `python decouverte.py`.

### En ligne de commande : en USB (plus stable, sans Wi-Fi)

Le téléphone doit être branché avec le débogage USB activé. Lance le
programme **sans `--ip`** :

```powershell
python visiodroid.py
```

Le programme utilise adb tout seul pour passer par le câble (il cherche adb
dans le PATH, dans `C:\platform-tools` et dans le SDK d'Android Studio).
Si tu débranches puis rebranches le téléphone, il refait la liaison
automatiquement.

### Le son du téléphone

Visiodroid peut aussi envoyer **le micro du téléphone** au PC (son mono,
48 kHz, environ 0,1 s de retard). Dans l'app, coche **Envoyer le son
(micro)** avant d'appuyer sur **Démarrer** ; Android demande la première
fois l'autorisation d'utiliser le micro. Sur le PC, dans le cadre **Son du
téléphone** de la fenêtre, deux cases :

- **Envoyer dans le micro virtuel** (cochée par défaut) : le son arrive dans
  un micro que tu choisis dans Discord, Teams, Zoom… comme un vrai micro ;
- **Écouter le son sur le PC** : le son sort des haut-parleurs ou du casque
  (pratique pour vérifier ; décoche-la pendant une visio, sinon les autres
  t'entendent en écho).

**Windows : installer VB-CABLE (une fois).** Windows ne sait pas créer de
micro virtuel tout seul : Visiodroid utilise **VB-CABLE**, un pilote gratuit
de VB-Audio (non fourni avec Visiodroid, à installer soi-même) :

1. Dans la fenêtre de Visiodroid, clique sur **Télécharger VB-CABLE…** : la
   page de VB-Audio s'ouvre.
2. Télécharge le **VBCABLE Driver Pack** (fichier .zip), puis décompresse-le
   (clic droit › **Extraire tout**).
3. Clic droit sur **VBCABLE_Setup_x64.exe** › **Exécuter en tant
   qu'administrateur**, puis **Install Driver**.
4. **Redémarre** l'ordinateur, relance Visiodroid et clique sur **Vérifier** :
   la ligne affiche « VB-CABLE installé ».
5. Dans l'application de visio, choisis le micro **« CABLE Output (VB-Audio
   Virtual Cable) »**.

> Après l'installation, Windows choisit parfois **« CABLE Input »** comme
> haut-parleur par défaut : tu n'entends alors plus rien sur le PC. Remets
> tes haut-parleurs habituels dans *Paramètres › Système › Son › Sortie*.

**Linux : rien à installer.** Au premier démarrage avec la case cochée,
Visiodroid crée lui-même un micro **« Visiodroid »** (avec PipeWire ou
PulseAudio, via les commandes `pactl` et `pacat`). Il reste disponible
jusqu'à la fin de la session, même si le téléphone se déconnecte : choisis-le
dans l'application de visio. (Il disparaît à la déconnexion de la session ;
Visiodroid le recrée la fois suivante.)

En ligne de commande : options `--micro-virtuel` et `--ecouter`.

### Coupures et reconnexion automatique

Si le téléphone n'est pas encore prêt, ou si la connexion se coupe (app
arrêtée ou passée en arrière-plan, écran éteint, Wi-Fi perdu, câble
débranché…), **le programme ne s'arrête pas** : il réessaie toutes les
2 secondes. Pendant ce temps, la webcam affiche « En attente du
telephone… » (avec la caméra Visiodroid : une mire « En attente d'un
signal »), puis l'image revient dès que tu appuies de nouveau sur
**Démarrer** dans l'app. Inutile de relancer le programme, ni de changer de
caméra dans Discord ou Teams.

### Quitter

Appuie sur **Ctrl+C** dans le terminal (ou **Q** dans la fenêtre d'aperçu).
Sur le téléphone, appuie sur **Arrêter**.

### Options

```text
python visiodroid.py --help
  --ip IP                adresse IP du téléphone (Wi-Fi), ou « auto » pour le trouver
                         tout seul ; sans --ip : USB automatique
  --port PORT            port du téléphone (par défaut 4747)
  --resolution RES       taille de la webcam : 480p, 720p (par défaut) ou 1080p
  --fps N                images/seconde annoncées par la webcam (par défaut 30)
  --miroir               retourne l'image gauche/droite
  --portrait             webcam verticale (ex. 720x1280), avec « Portrait » dans l'app
  --apercu               affiche aussi le flux dans une fenêtre
  --sans-webcam          fenêtre d'aperçu seulement, sans webcam virtuelle (test)
  --peripherique CHEMIN  Linux : webcam v4l2loopback à utiliser, ex. /dev/video10
  --camera CAMERA        Windows : visiodroid (sans OBS), obs, ou auto (par défaut :
                         la caméra Visiodroid si elle est installée, sinon celle d'OBS)
  --micro-virtuel        envoie le son du téléphone dans le micro virtuel
                         (Windows : « CABLE Output » de VB-CABLE ; Linux : « Visiodroid »)
  --ecouter              joue le son du téléphone sur les haut-parleurs du PC
  --version              affiche le numéro de version
```

Exemple : webcam 1080p à 30 img/s avec aperçu :

```powershell
python visiodroid.py --ip 192.168.1.42 --resolution 1080p --fps 30 --apercu
```

Si l'image du téléphone n'a pas la taille de la webcam (autre résolution ou
autres proportions), elle est redimensionnée sans être déformée, avec des
bandes noires si besoin.

---

## 4. Problèmes fréquents

| Message | Solution |
|---------|----------|
| « Données invalides reçues (taille d'image annoncée : 1448297522 octets) » | Le programme PC est trop ancien pour l'app (format H.264) : mets-le à jour (`git pull`, puis refabrique le `.exe` ou le paquet), ou choisis **JPEG** dans l'app. |
| « La bibliothèque « av » n'est pas installée » | Dans le dossier `pc` : `python -m pip install -r requirements.txt`, ou choisis **JPEG** dans l'app. |
| « Connexion refusée » | Appuie sur **Démarrer** dans l'app. Vérifie l'adresse IP. |
| « Aucun téléphone Visiodroid trouvé sur le Wi-Fi » | Appuie sur **Démarrer** dans l'app (le téléphone ne répond que pendant la diffusion). Même Wi-Fi des deux côtés ? Certaines box ou pare-feu bloquent la recherche : tape alors l'adresse affichée dans l'app. |
| « Le téléphone ne répond pas » | PC et téléphone sur le même Wi-Fi ? Certaines box « invités » isolent les appareils : utilise l'USB. Sur Android 17+, autorise **Appareils à proximité** pour Visiodroid (*Paramètres › Applis › Visiodroid › Autorisations*). |
| « Le téléphone a fermé la connexion » | L'app a arrêté de diffuser : appuie sur **Démarrer**. Le programme se reconnecte tout seul. |
| « Plus d'image reçue depuis 10 s » | Garde l'app Visiodroid au premier plan, écran allumé. Le programme se reconnecte dès que l'app diffuse de nouveau. |
| « La caméra virtuelle « Visiodroid » n'est pas installée » | Clique sur **Installer…** dans la fenêtre (voir [La caméra Visiodroid](#la-caméra-visiodroid-windows-11-sans-obs)), ou choisis **Caméra : OBS**. |
| « L'outil d'installation de la caméra est introuvable » | Le programme a été lancé depuis le code source sans fabriquer la caméra : voir [Fabriquer la caméra soi-même](#fabriquer-la-caméra-soi-même), ou utilise le `.exe` des Releases. |
| « Opération annulée (l'accord administrateur a été refusé) » | Il faut cliquer **Oui** dans la fenêtre de Windows. Sur un PC professionnel sans droits d'administrateur, demande au service informatique, ou utilise la caméra d'OBS. |
| La webcam « Visiodroid (Caméra virtuelle Windows) » n'apparaît pas dans l'application | Ferme complètement l'application de visio puis rouvre-la (certaines ne regardent la liste des caméras qu'au démarrage). Vérifie que la fenêtre de Visiodroid affiche « Caméra Visiodroid installée ». Windows 10 n'est pas pris en charge. |
| La caméra Visiodroid montre la mire au lieu du téléphone | Visiodroid doit être lancé avec **▶ Démarrer**, *Caméra : Visiodroid* choisie, et le téléphone connecté (état « Connecté »). L'image arrive environ une seconde après. |
| « Caméra virtuelle introuvable » (Windows) | (Caméra d'OBS) Installe OBS Studio. S'il est installé : ouvre-le une fois, clique « Démarrer la caméra virtuelle » puis « Arrêter », et ferme-le. |
| « La caméra virtuelle d'OBS est déjà utilisée » | La caméra virtuelle est déjà démarrée dans OBS : arrête-la, ou ferme OBS. |
| « Caméra virtuelle introuvable » (Linux) | Charge le module v4l2loopback (voir plus haut). |
| Webcam virtuelle absente après une mise à jour de CachyOS | Le module v4l2loopback n'a pas été reconstruit pour le nouveau noyau. Finis la mise à jour (`sudo pacman -Syu`), vérifie que les en-têtes du noyau sont installés (`sudo pacman -S --needed linux-cachyos-headers`), puis redémarre l'ordinateur. |
| La webcam n'apparaît pas dans Chrome / Zoom (Linux) | Recharge le module avec `exclusive_caps=1` : `sudo modprobe -r v4l2loopback` puis la commande `modprobe` ci-dessus. |
| « Aucun téléphone détecté en USB » | Câble de données (pas seulement de charge) ? Débogage USB activé et autorisé sur le téléphone ? |
| Image saccadée en Wi-Fi | Choisis 480p ou 720p, rapproche-toi de la box, ou passe en USB. |
| 60 img/s grisé | Choisis le format H.264. Sinon, la caméra ne le permet pas à cette résolution : essaie 720p, ou l'autre caméra. |
| Image sombre à 60 img/s | Normal dans une pièce peu éclairée (voir « 60 img/s » plus haut) : allume la lumière ou repasse à 30 img/s. |
| Image couchée sur le côté à 60 img/s | Le programme PC est trop ancien : mets-le à jour. |
| « Données invalides reçues (taille d'image annoncée : 1448297523 octets) », ou dans l'app « Son activé : il faut un programme PC à jour » | Le son demande un programme PC 0.3 ou plus récent : mets-le à jour, ou décoche **Envoyer le son (micro)** dans l'app. |
| « Le téléphone n'envoie pas de son » | Coche **Envoyer le son (micro)** dans l'app, puis appuie sur **Arrêter** et **Démarrer**. |
| Dans l'app : « Son : accès au micro refusé » | Autorise le micro : *Paramètres › Applis › Visiodroid › Autorisations › Micro*. |
| La case « Envoyer dans le micro virtuel » est grisée (Windows) | VB-CABLE n'est pas installé : voir [Le son du téléphone](#le-son-du-téléphone). Après l'installation, redémarre le PC puis clique **Vérifier**. |
| Plus aucun son sur le PC après l'installation de VB-CABLE | Windows a pris « CABLE Input » comme haut-parleur : remets tes haut-parleurs dans *Paramètres › Système › Son › Sortie*. |
| Les autres entendent un écho | Décoche **Écouter le son sur le PC**, ou utilise un casque. |
| « Son : la commande « pactl » est introuvable » (Linux) | Installe `libpulse` (Arch/CachyOS) ou `pulseaudio-utils` (Ubuntu/Debian). Avec PipeWire, il faut aussi `pipewire-pulse` (présent par défaut sur la plupart des distributions). |
| Le micro « Visiodroid » n'apparaît pas dans l'application (Linux) | Démarre d'abord Visiodroid avec la case cochée, puis ferme et rouvre l'application de visio. |

Le fonctionnement technique est décrit dans [docs/protocole.md](docs/protocole.md).

## Licence

Visiodroid — Copyright (C) 2026 Bl4nk4242

Visiodroid est un logiciel libre : tu peux le redistribuer et le modifier
selon les termes de la **GNU General Public License**, version 2 ou (à ton
choix) toute version ultérieure, telle que publiée par la Free Software
Foundation. En résumé : chacun peut utiliser, copier, modifier et partager
Visiodroid, à condition que les versions partagées restent libres, avec leur
code source.

Visiodroid est fourni **sans aucune garantie**. Le texte complet de la
licence est dans [LICENSE](LICENSE). Les composants utilisés par Visiodroid
(pyvirtualcam, FFmpeg, OpenCV, CameraX…) et leurs licences sont listés dans
[LICENCES-TIERCES.md](LICENCES-TIERCES.md).
