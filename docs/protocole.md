# Protocole Visiodroid — version 2

Ce document décrit comment le téléphone envoie les images au PC. La
version 2 (app 0.8) ajoute un en-tête qui annonce le format : images JPEG
ou vidéo H.264.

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
│ VSD2 │ format │ 3 octets à 0 │                       en-tête (8 octets)
├──────┴────────┴──────────────┴───────────────────┐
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
| réservé | 3 octets      | À zéro (pour plus tard). |
| taille  | 4 octets      | Entier non signé, **big-endian** (octet de poids fort en premier) : nombre d'octets qui suivent. Toujours > 0. |
| données | `taille` octets | **JPEG** : une image complète (commence par `FF D8`, finit par `FF D9`). **H.264** : une image compressée au format « Annex B » (découpée par des codes de départ `00 00 00 01`). |

Exemple : une image de 70 000 octets est précédée de `00 01 11 70`.

**Compatibilité** : l'ancienne app (protocole 1, jusqu'à la version 0.7)
n'envoie pas d'en-tête et seulement du JPEG. Le PC le reconnaît : si les
4 premiers octets ne sont pas `VSD2`, ils sont la taille de la première
image JPEG. (À l'inverse, un ancien programme PC ne comprend pas la nouvelle
app : il lit `VSD2` comme une taille de 1 448 297 522 octets et refuse.)

### Vidéo H.264

- Encodée par la puce vidéo du téléphone (`MediaCodec`), sans images B :
  chaque morceau peut être décodé et affiché dès son arrivée.
- Une **image clé** (image complète) part chaque seconde, et tout de suite
  quand un PC se connecte. Elle est toujours précédée des paramètres de la
  vidéo (SPS et PPS) : un PC peut donc prendre le flux en route. Le premier
  morceau envoyé à un nouveau PC est toujours une image clé.
- Débit selon la « Qualité » : environ 0,06 / 0,12 / 0,20 bit par pixel et
  par image (Basse / Normale / Haute). Ex. 720p à 30 img/s en Normale :
  environ 3,3 Mbit/s, contre 15 à 20 Mbit/s en JPEG.

### Détails

- Les images sont **déjà redressées** (le haut de l'image est en haut), en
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

## Pistes pour la suite

- Le 60 img/s : demande une session caméra « haute vitesse », qui n'alimente
  que l'encodeur vidéo (pas l'analyse d'images utilisée aujourd'hui).
- La vidéo H.265 (format `2`) : environ 30 % de données en moins, mais plus
  lourde à décoder pour le PC.
- Un canal retour PC → téléphone pour régler la caméra à distance (zoom,
  lampe, mise au point).
