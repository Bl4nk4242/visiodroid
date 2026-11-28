# Protocole Visiodroid — version 1

Ce document décrit comment le téléphone envoie les images au PC. Il sert de
référence pour faire évoluer le protocole plus tard (par exemple vers H.264).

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

Juste après la connexion, le téléphone envoie une suite d'images, sans
en-tête global :

```
┌──────────────────────┬───────────────────────────┐
│ taille (4 octets)    │ image JPEG (taille octets)│   image 1
├──────────────────────┼───────────────────────────┤
│ taille (4 octets)    │ image JPEG (taille octets)│   image 2
└──────────────────────┴───────────────────────────┘
  …
```

| Champ   | Taille        | Description |
|---------|---------------|-------------|
| taille  | 4 octets      | Entier non signé, **big-endian** (octet de poids fort en premier) : nombre d'octets de l'image qui suit. Toujours > 0. |
| image   | `taille` octets | Une image JPEG complète (commence par `FF D8`, finit par `FF D9`). |

Exemple : une image de 70 000 octets est précédée de `00 01 11 70`.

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
- Le PC considère qu'un JPEG de plus de 20 Mo, ou de taille 0, indique des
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

## Pistes pour une version 2

- Un en-tête de départ (« VSD2 », version, codec, largeur, hauteur) pour que
  le PC sache tout de suite ce qu'il va recevoir.
- La vidéo en H.264 (via `MediaCodec` côté Android) : 5 à 10 fois moins de
  données que le JPEG, donc plus fluide en Wi-Fi.
- Un canal retour PC → téléphone pour régler la caméra à distance (zoom,
  lampe, mise au point).
