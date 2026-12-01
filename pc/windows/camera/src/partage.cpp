// Zone de mémoire partagée avec le programme PC (voir partage.h).

#include "partage.h"

#include <sddl.h>

namespace {

EnTetePartage* enTete(uint8_t* base) { return reinterpret_cast<EnTetePartage*>(base); }

// Lecture d'un nombre écrit par l'autre programme (sans le garder en cache).
uint64_t lire64(const uint64_t& v) { return static_cast<uint64_t>(ReadAcquire64(reinterpret_cast<const volatile LONG64*>(&v))); }
uint32_t lire32(const uint32_t& v) { return static_cast<uint32_t>(ReadAcquire(reinterpret_cast<const volatile LONG*>(&v))); }
void ecrire32(uint32_t& v, uint32_t x) { WriteRelease(reinterpret_cast<volatile LONG*>(&v), static_cast<LONG>(x)); }

uint8_t borner(int v) { return static_cast<uint8_t>(v < 0 ? 0 : (v > 255 ? 255 : v)); }

// I420 -> NV12 : même luminosité ; U et V passent de deux plans à un seul, entrelacé.
void i420VersNv12(const uint8_t* src, UINT32 l, UINT32 h, uint8_t* dst) {
    const size_t tailleY = static_cast<size_t>(l) * h;
    memcpy(dst, src, tailleY);
    const uint8_t* u = src + tailleY;
    const uint8_t* v = u + tailleY / 4;
    uint8_t* uv = dst + tailleY;
    for (size_t i = 0; i < tailleY / 4; i++) {
        uv[2 * i] = u[i];
        uv[2 * i + 1] = v[i];
    }
}

// I420 -> BGRA (formules BT.601 « vidéo », comme pour la mire).
void i420VersRgb32(const uint8_t* src, UINT32 l, UINT32 h, uint8_t* dst) {
    const uint8_t* planY = src;
    const uint8_t* planU = src + static_cast<size_t>(l) * h;
    const uint8_t* planV = planU + static_cast<size_t>(l) * h / 4;
    for (UINT32 y = 0; y < h; y++) {
        uint8_t* p = dst + static_cast<size_t>(y) * l * 4;
        for (UINT32 x = 0; x < l; x++, p += 4) {
            const size_t iuv = static_cast<size_t>(y / 2) * (l / 2) + x / 2;
            const int c = planY[static_cast<size_t>(y) * l + x] - 16;
            const int d = planU[iuv] - 128;
            const int e = planV[iuv] - 128;
            p[0] = borner((298 * c + 516 * d + 128) >> 8);
            p[1] = borner((298 * c - 100 * d - 208 * e + 128) >> 8);
            p[2] = borner((298 * c + 409 * e + 128) >> 8);
            p[3] = 255;
        }
    }
}

}  // namespace

MemoirePartagee::~MemoirePartagee() {
    if (base_) {
        ecrire32(enTete(base_)->largeurVoulue, 0);
        UnmapViewOfFile(base_);
    }
    if (zone_) CloseHandle(zone_);
}

bool MemoirePartagee::ouvrir() {
    if (base_) return true;

    // Le module tourne dans un service Windows (compte « Service local »),
    // le programme PC dans la session de l'utilisateur : la zone est créée
    // dans l'espace « Global » et autorisée en lecture-écriture aux
    // utilisateurs connectés (AU), au système (SY), aux administrateurs (BA)
    // et aux services locaux (LS).
    SECURITY_ATTRIBUTES securite{sizeof(securite), nullptr, FALSE};
    ConvertStringSecurityDescriptorToSecurityDescriptorW(
        L"D:P(A;;GA;;;SY)(A;;GA;;;LS)(A;;GA;;;BA)(A;;GRGW;;;AU)", SDDL_REVISION_1, &securite.lpSecurityDescriptor,
        nullptr);
    LARGE_INTEGER taille;
    taille.QuadPart = static_cast<LONGLONG>(TAILLE_PARTAGE);
    zone_ = CreateFileMappingW(INVALID_HANDLE_VALUE, &securite, PAGE_READWRITE, taille.HighPart, taille.LowPart,
                               L"Global\\VisiodroidCamera");
    if (!zone_) {
        // Sans le droit de créer dans « Global » (essais hors du service) : espace de la session.
        zone_ = CreateFileMappingW(INVALID_HANDLE_VALUE, &securite, PAGE_READWRITE, taille.HighPart, taille.LowPart,
                                   L"Local\\VisiodroidCamera");
    }
    if (securite.lpSecurityDescriptor) LocalFree(securite.lpSecurityDescriptor);
    if (!zone_) return false;

    base_ = static_cast<uint8_t*>(MapViewOfFile(zone_, FILE_MAP_ALL_ACCESS, 0, 0, TAILLE_PARTAGE));
    if (!base_) {
        CloseHandle(zone_);
        zone_ = nullptr;
        return false;
    }
    EnTetePartage* e = enTete(base_);
    if (e->magie != MAGIE_PARTAGE) {
        e->version = 1;
        ecrire32(e->magie, MAGIE_PARTAGE);
    }
    dernierNumero_ = lire64(e->numero);
    instantDernierNumero_ = std::chrono::steady_clock::now() - std::chrono::seconds(10);
    return true;
}

void MemoirePartagee::annoncer(const Format& format) {
    if (!base_) return;
    EnTetePartage* e = enTete(base_);
    ecrire32(e->ipsVoulu, format.imagesParSeconde);
    ecrire32(e->hauteurVoulue, format.hauteur);
    ecrire32(e->largeurVoulue, format.largeur);
}

void MemoirePartagee::compterLecture() {
    if (base_) InterlockedIncrement64(reinterpret_cast<volatile LONG64*>(&enTete(base_)->lectures));
}

bool MemoirePartagee::lireImage(const Format& format, uint8_t* sortie) {
    if (!base_) return false;
    EnTetePartage* e = enTete(base_);
    if (!lire32(e->pcActif)) return false;

    // Le téléphone envoie-t-il encore ? (une nouvelle image depuis moins d'une seconde)
    const uint64_t numero = lire64(e->numero);
    const auto maintenant = std::chrono::steady_clock::now();
    if (numero != dernierNumero_) {
        dernierNumero_ = numero;
        instantDernierNumero_ = maintenant;
    } else if (maintenant - instantDernierNumero_ > std::chrono::seconds(1)) {
        return false;
    }
    if (numero == 0) return false;

    // Si le PC a déposé deux images pendant la lecture, la case a pu changer :
    // on recommence une fois avec la plus récente.
    for (int essai = 0; essai < 2; essai++) {
        const uint64_t lu = lire64(e->numero);
        if (!convertir(format, lu, sortie)) return false;
        if (lire64(e->numero) - lu < 2) return true;
    }
    return true;  // rare : au pire, une image un peu mélangée
}

bool MemoirePartagee::convertir(const Format& format, uint64_t numero, uint8_t* sortie) {
    EnTetePartage* e = enTete(base_);
    const int c = static_cast<int>(numero & 1);
    if (lire32(e->largeur[c]) != format.largeur || lire32(e->hauteur[c]) != format.hauteur) return false;
    if (static_cast<size_t>(format.largeur) * format.hauteur * 3 / 2 > TAILLE_IMAGE_MAX) return false;
    const uint8_t* image = base_ + TAILLE_EN_TETE + c * TAILLE_IMAGE_MAX;
    if (format.nv12)
        i420VersNv12(image, format.largeur, format.hauteur, sortie);
    else
        i420VersRgb32(image, format.largeur, format.hauteur, sortie);
    return true;
}
