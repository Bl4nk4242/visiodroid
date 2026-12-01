// Image de test animée (« mire ») et conversions de couleurs.

#include "commun.h"

namespace {

// Petite police de 5 x 7 pixels, juste pour les lettres utiles.
// Chaque ligne : 5 bits, le bit de gauche en premier.
struct Lettre {
    char c;
    uint8_t lignes[7];
};
const Lettre POLICE[] = {
    {'A', {0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001}},
    {'D', {0b11110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b11110}},
    {'E', {0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111}},
    {'G', {0b01110, 0b10001, 0b10000, 0b10111, 0b10001, 0b10001, 0b01111}},
    {'H', {0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001}},
    {'I', {0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110}},
    {'L', {0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111}},
    {'M', {0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001}},
    {'N', {0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001}},
    {'O', {0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110}},
    {'P', {0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000}},
    {'R', {0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001}},
    {'S', {0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110}},
    {'T', {0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100}},
    {'U', {0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110}},
    {'V', {0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100}},
    {'\'', {0b00100, 0b00100, 0b01000, 0b00000, 0b00000, 0b00000, 0b00000}},
};

const uint8_t* formeLettre(char c) {
    for (const auto& l : POLICE)
        if (l.c == c) return l.lignes;
    return nullptr;  // espace ou lettre inconnue : rien à dessiner
}

void remplir(uint8_t* bgra, UINT32 largeur, UINT32 hauteur, int x0, int y0, int l, int h,
             uint8_t b, uint8_t v, uint8_t r) {
    for (int y = (y0 < 0 ? 0 : y0); y < y0 + h && y < (int)hauteur; y++)
        for (int x = (x0 < 0 ? 0 : x0); x < x0 + l && x < (int)largeur; x++) {
            uint8_t* p = bgra + (static_cast<size_t>(y) * largeur + x) * 4;
            p[0] = b; p[1] = v; p[2] = r; p[3] = 255;
        }
}

// Écrit un texte centré horizontalement, en blanc avec une ombre noire.
// Le texte est dessiné à l'envers (en miroir) : les applications de visio
// retournent l'aperçu de sa propre caméra, il s'y lit donc à l'endroit.
void ecrire(uint8_t* bgra, UINT32 largeur, UINT32 hauteur, const char* texte, int yHaut, int taille) {
    int n = 0;
    while (texte[n]) n++;
    const int pasLettre = 6 * taille;
    int x0 = (static_cast<int>(largeur) - n * pasLettre + taille) / 2;
    for (int passe = 0; passe < 2; passe++) {  // 0 : ombre, 1 : texte
        const int decalage = passe == 0 ? (taille + 3) / 4 : 0;
        const uint8_t c = passe == 0 ? 0 : 255;
        for (int i = 0; i < n; i++) {
            const uint8_t* forme = formeLettre(texte[i]);
            if (!forme) continue;
            for (int ligne = 0; ligne < 7; ligne++)
                for (int col = 0; col < 5; col++)
                    if (forme[ligne] & (0b10000 >> col)) {
                        const int xEndroit = x0 + i * pasLettre + col * taille;
                        const int xMiroir = static_cast<int>(largeur) - xEndroit - taille;
                        remplir(bgra, largeur, hauteur, xMiroir + decalage,
                                yHaut + ligne * taille + decalage, taille, taille, c, c, c);
                    }
        }
    }
}

}  // namespace

void dessinerMire(uint8_t* bgra, UINT32 largeur, UINT32 hauteur, uint64_t numero) {
    // Huit bandes de couleur qui défilent lentement vers la gauche.
    static const uint8_t BANDES[8][3] = {  // (bleu, vert, rouge)
        {235, 235, 235}, {16, 235, 235}, {235, 235, 16}, {16, 235, 16},
        {235, 16, 235},  {16, 16, 235},  {235, 16, 16}, {16, 16, 16},
    };
    const UINT32 decalage = static_cast<UINT32>(numero * 4 % largeur);
    for (UINT32 x = 0; x < largeur; x++) {
        const uint8_t* coul = BANDES[((x + decalage) % largeur) * 8 / largeur];
        uint8_t* p = bgra + x * 4;
        p[0] = coul[0]; p[1] = coul[1]; p[2] = coul[2]; p[3] = 255;
    }
    for (UINT32 y = 1; y < hauteur; y++)  // toutes les lignes sont identiques
        memcpy(bgra + static_cast<size_t>(y) * largeur * 4, bgra, static_cast<size_t>(largeur) * 4);

    // Un carré blanc qui fait des allers-retours (pour voir que l'image bouge).
    const int cote = static_cast<int>(hauteur) / 6;
    const int course = static_cast<int>(largeur) - cote;
    const int pos = static_cast<int>(numero * 8 % (2 * course));
    const int x = pos < course ? pos : 2 * course - pos;
    remplir(bgra, largeur, hauteur, x, static_cast<int>(hauteur) - cote - cote / 2, cote, cote, 255, 255, 255);

    // Le nom de la caméra et « EN ATTENTE D'UN SIGNAL ».
    // (Le titre occupe environ 60 % de la largeur ; une lettre = 6 « pixels » de police.)
    const int titre = static_cast<int>(largeur) / 100 > 1 ? static_cast<int>(largeur) / 100 : 1;
    const int sousTitre = titre / 2 > 1 ? titre / 2 : 1;
    const int haut = static_cast<int>(hauteur) / 5;
    ecrire(bgra, largeur, hauteur, "VISIODROID", haut, titre);
    ecrire(bgra, largeur, hauteur, "EN ATTENTE D'UN SIGNAL", haut + 9 * titre, sousTitre);
}

// NV12 : d'abord la luminosité (Y) de chaque pixel, puis la couleur (U, V)
// d'un carré de 2 x 2 pixels, entrelacée. Formules BT.601 « vidéo » (16-235).
void bgraVersNv12(const uint8_t* bgra, UINT32 largeur, UINT32 hauteur, uint8_t* sortie) {
    uint8_t* planY = sortie;
    uint8_t* planUV = sortie + static_cast<size_t>(largeur) * hauteur;
    for (UINT32 y = 0; y < hauteur; y++) {
        const uint8_t* p = bgra + static_cast<size_t>(y) * largeur * 4;
        uint8_t* ligneY = planY + static_cast<size_t>(y) * largeur;
        for (UINT32 x = 0; x < largeur; x++, p += 4)
            ligneY[x] = static_cast<uint8_t>(((66 * p[2] + 129 * p[1] + 25 * p[0] + 128) >> 8) + 16);
    }
    for (UINT32 y = 0; y + 1 < hauteur; y += 2) {
        const uint8_t* haut = bgra + static_cast<size_t>(y) * largeur * 4;
        const uint8_t* bas = haut + static_cast<size_t>(largeur) * 4;
        uint8_t* ligneUV = planUV + static_cast<size_t>(y / 2) * largeur;
        for (UINT32 x = 0; x + 1 < largeur; x += 2) {
            const uint8_t* a = haut + x * 4;
            const uint8_t* c = bas + x * 4;
            const int b = (a[0] + a[4] + c[0] + c[4]) / 4;
            const int v = (a[1] + a[5] + c[1] + c[5]) / 4;
            const int r = (a[2] + a[6] + c[2] + c[6]) / 4;
            ligneUV[x] = static_cast<uint8_t>(((-38 * r - 74 * v + 112 * b + 128) >> 8) + 128);
            ligneUV[x + 1] = static_cast<uint8_t>(((112 * r - 94 * v - 18 * b + 128) >> 8) + 128);
        }
    }
}

// RGB32 : même disposition que notre image BGRA, de haut en bas.
void bgraVersRgb32(const uint8_t* bgra, UINT32 largeur, UINT32 hauteur, uint8_t* sortie) {
    memcpy(sortie, bgra, static_cast<size_t>(largeur) * hauteur * 4);
}
