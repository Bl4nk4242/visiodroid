# Protocole Visiodroid — versions 2 et 3

Ce document décrit comment le téléphone envoie les images au PC. La
version 2 (app 0.8) ajoute un en-tête qui annonce le format : images JPEG
ou vidéo H.264. Depuis l'app 0.9, il annonce aussi la rotation à appliquer
(60 img/s). (Ces numéros d'app sont ceux d'avant Visiodroid 0.3 : depuis,
l'app, le programme PC et la release portent le même numéro.) La version 3
(Visiodroid 0.3) ajoute le **son du micro**, seulement si
« Envoyer le son » est coché dans l'app : sinon, l'app parle toujours la
version 2 (voir [Son](#son-protocole-3)).

## Rôles

- **Téléphone = serveur TCP.** Il écoute sur le port **4747** (toutes les
  interfaces réseau) dès qu'on appuie sur « Démarrer » dans l'app.
- **PC = client TCP.** Il se connecte au téléphone :
  - en **Wi-Fi** : à l'adresse IP affichée dans l'app (ex. `192.168.1.42:4747`) ;
  - en **USB** : à `127.0.0.1:4747`, après avoir lancé
    `adb forward tcp:4747 tcp:4747` (adb relaie la connexion par le câble).
- **Un seul PC à la fois.** Si un deuxième PC se connecte, le premier est
  déconnecté.

## Format des données

La communication va dans un seul sens : du téléphone vers le PC. Le PC
n'envoie rien.

Juste après la connexion, le téléphone envoie un **en-tête de 8 octets**,
puis une suite de morceaux :

```
┌──────┬────────┬──────────────┐
│ VSD2 │ format │ rotation │ 2 octets à 0 │             en-tête (8 octets)
├──────┴────────┴──────────┴──────────────┴────────┐
│ taille (4 octets)    │ données (taille octets)   │   morceau 1
├──────────────────────┼───────────────────────────┤
│ taille (4 octets)    │ données (taille octets)   │   morceau 2
└──────────────────────┴───────────────────────────┘
  …
```

| Champ   | Taille        | Description |
|---------|---------------|-------------|
| `VSD2`  | 4 octets      | Les caractères ASCII `V S D 2` : « Visiodroid, protocole 2 ». |
| format  | 1 octet       | `0` = images **JPEG**, `1` = vidéo **H.264**. |
| rotation | 1 octet      | Quarts de tour, dans le sens des aiguilles d'une montre (0 à 3), que le PC doit appliquer à chaque image pour la redresser. `0` sauf à 60 img/s (voir plus bas). Ancienne app : toujours `0`. |
| réservé | 2 octets      | À zéro (pour plus tard). |
| taille  | 4 octets      | Entier non signé, **big-endian** (octet de poids fort en premier) : nombre d'octets qui suivent. Toujours > 0. |
| données | `taille` octets | **JPEG** : une image complète (commence par `FF D8`, finit par `FF D9`). **H.264** : une image compressée au format « Annex B » (découpée par des codes de départ `00 00 00 01`). |

Exemple : une image de 70 000 octets est précédée de `00 01 11 70`.

**Compatibilité** : l'ancienne app (protocole 1, jusqu'à la version 0.7)
n'envoie pas d'en-tête et seulement du JPEG. Le PC le reconnaît : si les
4 premiers octets ne sont pas `VSD2`, ils sont la taille de la première
image JPEG. (À l'inverse, un ancien programme PC ne comprend pas la nouvelle
app : il lit `VSD2` comme une taille de 1 448 297 522 octets et refuse.)

### Son (protocole 3)

Quand « Envoyer le son » est coché dans l'app (et le micro autorisé),
l'en-tête fait **12 octets** et commence par `VSD3` :

| Octets | Champ | Description |
|--------|-------|-------------|
| 0–3 | `VSD3` | « Visiodroid, protocole 3 ». |
| 4 | format | Comme en version 2 (`0` = JPEG, `1` = H.264). |
| 5 | rotation | Comme en version 2. |
| 6 | son | `1` = PCM 16 bits signé, little-endian, mono. |
| 7 | réservé | À zéro. |
| 8–11 | fréquence | Entier big-endian : échantillons par seconde, `48000` en général (`44100` si le téléphone ne permet pas 48 kHz). |

Ensuite, des **morceaux de son** s'intercalent entre les images. Ils ont la
même forme (taille sur 4 octets, puis les données), mais le **bit de poids
fort** de leur taille est à 1 : `taille & 0x80000000`. Les 31 autres bits
donnent le nombre d'octets de son (un nombre pair). Les images ne dépassent
jamais 20 Mo : ce bit est toujours à 0 pour elles.

- Chaque morceau contient **20 ms** de son : 960 échantillons, soit
  1 920 octets à 48 kHz. Le débit est de 768 kbit/s, peu par rapport à la
  vidéo.
- Le son vient du micro en mode « communication » (`VOICE_COMMUNICATION`) :
  si le téléphone le permet, Android y retire le bruit de fond et égalise le
  volume, comme pour un appel.
- Aucun horodatage : le PC joue le son dès qu'il arrive, avec une petite
  réserve (environ 60 ms) pour absorber les à-coups du réseau. Si la
  réserve dépasse 200 ms, il jette le son le plus ancien pour rester en
  direct.
- Quand l'app passe en arrière-plan, le micro s'arrête comme la caméra.

**Compatibilité** : un programme PC trop ancien lit `VSD3` comme la taille
d'une image (1 448 297 523 octets) et refuse la connexion. Il suffit de
décocher « Envoyer le son » dans l'app, ou de mettre le programme PC à jour.

### Vidéo H.264

- Encodée par la puce vidéo du téléphone (`MediaCodec`), sans images B :
  chaque morceau peut être décodé et affiché dès son arrivée.
- Une **image clé** (image complète) part chaque seconde, et tout de suite
  quand un PC se connecte. Elle est toujours précédée des paramètres de la
  vidéo (SPS et PPS) : un PC peut donc prendre le flux en route. Le premier
  morceau envoyé à un nouveau PC est toujours une image clé.
- Débit selon la « Qualité » : environ 0,06 / 0,12 / 0,32 bit par pixel et
  par image (Basse / Normale / Haute). À 60 img/s, le débit est celui de
  45 img/s (deux images qui se suivent se ressemblent davantage). Ex. 720p à 30 img/s en Normale :
  environ 3,3 Mbit/s, contre 15 à 20 Mbit/s en JPEG.

### Détails

- Les images sont **déjà redressées** (sauf à 60 img/s : voir ci-dessous) : le haut de l'image est en haut, en
  **paysage** (ex. 1280×720) ou en **portrait** (ex. 720×1280) selon la
  « Tenue du téléphone » choisie dans l'app. Elles ne sont **pas mises en
  miroir**, même avec la caméra avant.
- La **taille** des images (ex. 1280×720) est celle choisie dans l'app ; elle
  est lisible dans l'en-tête JPEG. Elle peut changer si l'utilisateur arrête,
  change de résolution et redémarre. Le PC doit donc lire la taille de chaque
  image décodée.
- **Débit** : l'utilisateur choisit dans l'app 15, 30 ou 60 images/s (les
  valeurs que la caméra ne sait pas produire à la résolution choisie sont
  grisées). Le téléphone envoie au plus ce nombre d'images ; si le réseau ou
  la compression JPEG sont trop lents, il **saute des images** au lieu de les
  accumuler : le flux reste en direct. Aucune information de débit ou
  d'horodatage n'est transmise : le PC mesure lui-même ce qu'il reçoit.
- **Qualité JPEG** : choisie dans l'app : Basse (60), Normale (80, par défaut)
  ou Haute (92).
- Le PC considère qu'un morceau de plus de 20 Mo, ou de taille 0, indique des
  données corrompues et ferme la connexion.

### 60 images/s

La plupart des téléphones plafonnent à 30 img/s en mode normal. Pour le 60,
l'app passe la caméra en mode « haute vitesse » (Camera2,
`createCaptureSession` avec `SESSION_HIGH_SPEED`), seulement en H.264 :

- Le capteur filme à cadence fixe (ex. 120 img/s), ou de 60 à 120 img/s si
  la caméra le propose (plus de lumière par image). L'app essaie d'abord
  cette plage variable, puis la cadence fixe si la caméra la refuse.
- La caméra dessine directement dans l'encodeur vidéo, qui jette les images
  en trop (`KEY_MAX_FPS_TO_ENCODER` = 60, Android 10 ou plus). Certains
  encodeurs ignorent cette consigne (Redmi : 120 img/s) : l'app le détecte
  en 2 s et intercale alors un relais (`ImageReader` → `ImageWriter`, sans
  copie) qui ne transmet qu'une image sur deux, avec un encodeur neuf (celui
  du Redmi refuse toute image une fois lâché par la caméra). Pas d'office,
  car la caméra du Mi 10T se bloque avec ce relais.
- Les images sortent du capteur **sans être tournées** : l'octet `rotation`
  de l'en-tête dit au PC comment les redresser (ex. `1` en portrait avec la
  caméra arrière : une image 1280×720 devient 720×1280). Elles ne sont pas
  mises en miroir, comme à 30 img/s.
- Dans ce mode, le temps de pose est court (au plus 1/120 s) : l'image est
  plus sombre dans une pièce peu éclairée. L'exposition automatique de
  certains téléphones (Mi 10T) se contente alors d'une image très sombre :
  l'app mesure deux fois par seconde la clarté de l'aperçu et ajuste la
  correction d'exposition (`CONTROL_AE_EXPOSURE_COMPENSATION`) pour viser une
  clarté normale, dans la limite de la sensibilité du capteur.

## Découverte automatique (Wi-Fi)

Pour que le PC trouve le téléphone sans qu'on tape son adresse IP :

1. Pendant la diffusion, le téléphone écoute aussi en **UDP** sur le même
   numéro de port (4747).
2. Le PC envoie le texte `VISIODROID?` (UTF-8) « à tout le réseau » :
   à l'adresse de diffusion de chacun de ses réseaux (ex. `192.168.1.255`)
   et à `255.255.255.255`. Il le répète 3 fois en 1,2 s (l'UDP peut se perdre).
3. Chaque téléphone répond, à l'adresse et au port d'où vient la question :
   `VISIODROID <version> <port TCP> <nom du téléphone>`,
   par exemple `VISIODROID 1 4747 Redmi Note 14`.
4. L'adresse IP du téléphone est celle d'où vient la réponse ; le PC se
   connecte ensuite en TCP comme d'habitude.

Le PC s'en sert quand l'adresse est laissée vide (`--ip auto` en ligne de
commande) et, si une adresse indiquée ne répond plus, pour retrouver le
téléphone à sa nouvelle adresse. Côté Android, un `MulticastLock` empêche le
Wi-Fi d'ignorer ces messages pour économiser la batterie.

## Fin de connexion

- Le téléphone ferme la connexion quand on appuie sur « Arrêter » ou qu'on
  quitte l'app.
- Si l'app passe en arrière-plan, la caméra s'arrête : la connexion reste
  ouverte mais plus aucune image n'arrive. Le PC ferme la connexion après
  10 s sans image, puis réessaie de se connecter toutes les 2 s.
- Si le PC ferme la connexion, le téléphone s'en aperçoit au prochain envoi
  et attend un nouveau PC.

## Sur le PC : caméra Visiodroid de Windows 11

Cette partie ne concerne pas le téléphone. Sous Windows 11, la caméra
« Visiodroid (Caméra virtuelle Windows) » est un module (`VisiodroidCam.dll`,
code dans `pc/windows/camera`) que Windows charge dans son service caméra
(*Frame Server*) dès qu'une application l'utilise. Le programme PC lui passe
les images par une **zone de mémoire partagée**.

- **Nom** : `Global\VisiodroidCamera` (ou `Local\VisiodroidCamera` si le
  module n'a pas le droit de créer un nom global). C'est le **module** qui la
  crée, à l'ouverture de la caméra ; le programme PC l'ouvre ensuite (il
  réessaie toutes les 0,5 s tant qu'elle n'existe pas).
- **Taille** : 4096 octets d'en-tête, puis deux **cases** d'image de
  1920 × 1080 × 3/2 = 3 110 400 octets chacune.
- **Images** : au format **I420** (le plan Y, puis U, puis V en quart de
  taille), à la taille demandée par l'application de visio.

En-tête (entiers « petit-boutistes », 56 octets utilisés) :

| Octets | Champ | Écrit par | Rôle |
|--------|-------|-----------|------|
| 0–3 | `magie` | module | `0x43445356` (« VSDC ») : zone prête |
| 4–7 | `version` | module | `1` |
| 8–19 | `largeur_voulue`, `hauteur_voulue`, `ips_voulu` | module | format choisi par l'application de visio |
| 20–23 | `pc_actif` | PC | `1` pendant l'envoi, `0` à l'arrêt (retour immédiat à la mire) |
| 24–31 | `lectures` | module | +1 à chaque image servie à l'application |
| 32–39 | `numero` | PC | +1 à chaque image déposée |
| 40–47 | `largeur[2]` | PC | largeur de l'image de chaque case |
| 48–55 | `hauteur[2]` | PC | hauteur de l'image de chaque case |

Déroulement :

1. Le PC remplit la case `(numero + 1) % 2` (celle que le module ne lit pas),
   y note la taille, met `pc_actif` à 1, puis augmente `numero` : l'image est
   « publiée ».
2. Le module lit la case `numero % 2`, puis relit `numero` : s'il a augmenté
   de 2 ou plus pendant la copie (le PC a pu réécrire cette case), il
   recommence. Il ne sert donc jamais une image à moitié écrite. Il la convertit en NV12 ou RGB32 selon le format demandé.
3. Le module montre sa **mire** si `pc_actif` vaut 0, si la dernière image
   date de plus d'une seconde, ou si sa taille n'est pas celle demandée.
4. Le PC ne prépare d'images que si `lectures` a changé depuis moins d'une
   seconde : quand aucune application ne regarde, il ne travaille pas pour
   rien.

## Pistes pour la suite

- La vidéo H.265 (format `2`) : environ 30 % de données en moins, mais plus
  lourde à décoder pour le PC.
- Un canal retour PC → téléphone pour régler la caméra à distance (zoom,
  lampe, mise au point).
