// Caméra virtuelle « Visiodroid » pour Windows 11, sans OBS.
//
// Principe : Windows 11 sait créer des caméras « logicielles »
// (MFCreateVirtualCamera). Quand une application (Discord, Teams, l'appli
// Caméra…) ouvre la caméra « Visiodroid », le service Windows « Serveur de
// trames de caméra » (Frame Server) charge ce module (VisiodroidCam.dll) et
// lui demande des images, une par une.
//
// Ce module est une « source média » au sens de Media Foundation (la
// bibliothèque vidéo de Windows) :
//   - Activateur  : l'objet que Windows crée en premier (activateur.cpp) ;
//   - SourceVideo : la caméra elle-même (source.cpp) ;
//   - FluxVideo   : son unique flux d'images (flux.cpp) ;
//   - la mire     : l'image de test dessinée en attendant (mire.cpp).
//
// Inspiré de VCamSample (Simon Mourier, licence MIT) et de l'exemple
// « VirtualCamera » de Microsoft (licence MIT).

#pragma once

#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mferror.h>
#include <mfvirtualcamera.h>
#include <ks.h>
#include <ksproxy.h>
#include <ksmedia.h>
#include <wrl.h>
#include <wrl/implements.h>

#include <atomic>
#include <cstdint>
#include <mutex>
#include <vector>

using Microsoft::WRL::ComPtr;

// Identifiant (CLSID) du module : Windows le retrouve grâce à lui dans le registre.
#define CLSID_TEXTE_VISIODROID L"{75E5BF9D-0BA9-4B6D-B831-CA1A764F65DC}"
class DECLSPEC_UUID("75E5BF9D-0BA9-4B6D-B831-CA1A764F65DC") Activateur;

// Nom affiché dans la liste des caméras.
#define NOM_CAMERA L"Visiodroid"

// Renvoie l'erreur à l'appelant si l'appel a échoué.
#define VERIFIER(appel)                      \
    do {                                     \
        HRESULT hr_ = (appel);               \
        if (FAILED(hr_)) return hr_;         \
    } while (0)

// Une des définitions d'image proposées aux applications.
struct Format {
    UINT32 largeur;
    UINT32 hauteur;
    UINT32 imagesParSeconde;
    bool nv12;  // NV12 (le format habituel des webcams) ou RGB32
};

// Image de test animée, au format BGRA (4 octets par pixel).
void dessinerMire(uint8_t* bgra, UINT32 largeur, UINT32 hauteur, uint64_t numero);

// Conversions de l'image BGRA vers le format demandé par l'application.
void bgraVersNv12(const uint8_t* bgra, UINT32 largeur, UINT32 hauteur, uint8_t* sortie);
void bgraVersRgb32(const uint8_t* bgra, UINT32 largeur, UINT32 hauteur, uint8_t* sortie);
