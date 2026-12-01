// Zone de mémoire partagée entre le programme PC (Visiodroid.exe) et le module caméra.
//
// Le module (dans le service caméra de Windows) crée la zone ; le programme
// PC l'ouvre et y dépose les images du téléphone. Disposition (à garder
// identique à pc/camera_windows.py) :
//
//   octets 0 à 4095 : en-tête (EnTetePartage) ;
//   puis deux « cases » d'image, chacune de TAILLE_IMAGE_MAX octets.
//
// Le programme PC remplit la case libre, puis augmente « numero » : le module
// lit la case (numero % 2). Ainsi, il ne lit jamais une image à moitié écrite.
// Les images sont au format I420 : luminosité (Y), puis U, puis V (en quart
// de taille chacun).

#pragma once

#include "commun.h"

#include <chrono>

struct EnTetePartage {
    uint32_t magie;          // 'VSDC' : zone bien initialisée
    uint32_t version;        // 1
    uint32_t largeurVoulue;  // écrit par le module : taille demandée par l'application de visio
    uint32_t hauteurVoulue;
    uint32_t ipsVoulu;
    uint32_t pcActif;        // écrit par le PC : 1 pendant l'envoi, 0 à la fermeture
    uint64_t lectures;       // écrit par le module : +1 à chaque image servie (une application regarde)
    uint64_t numero;         // écrit par le PC : nombre d'images déposées
    uint32_t largeur[2];     // écrit par le PC : taille de l'image de chaque case
    uint32_t hauteur[2];
};
static_assert(sizeof(EnTetePartage) == 56, "disposition partagée avec Python");

constexpr uint32_t MAGIE_PARTAGE = 0x43445356;  // « VSDC »
constexpr size_t TAILLE_EN_TETE = 4096;
constexpr size_t TAILLE_IMAGE_MAX = 1920 * 1080 * 3 / 2;
constexpr size_t TAILLE_PARTAGE = TAILLE_EN_TETE + 2 * TAILLE_IMAGE_MAX;

class MemoirePartagee {
public:
    ~MemoirePartagee();

    // Crée (ou retrouve) la zone. Sans effet si elle est déjà ouverte.
    bool ouvrir();

    // Indique au PC la taille et le rythme voulus par l'application.
    void annoncer(const Format& format);

    // Compte une image servie (le PC sait ainsi qu'une application regarde).
    void compterLecture();

    // Écrit l'image du téléphone dans « sortie », au format demandé.
    // Renvoie false s'il n'y a pas d'image récente (moins d'une seconde) de
    // la bonne taille : il faut alors montrer la mire.
    bool lireImage(const Format& format, uint8_t* sortie);

private:
    bool convertir(const Format& format, uint64_t numero, uint8_t* sortie);

    HANDLE zone_ = nullptr;
    uint8_t* base_ = nullptr;
    uint64_t dernierNumero_ = 0;
    std::chrono::steady_clock::time_point instantDernierNumero_{};
};
