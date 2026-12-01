// VisiodroidEssai.exe : vérifie le module caméra SANS l'installer.
//
// Charge VisiodroidCam.dll (à côté de cet outil), lit des images comme le
// ferait une application de visio, mesure leur rythme et enregistre la
// dernière dans « essai-camera.bmp ». Sert aux développeurs.
//
//   VisiodroidEssai.exe [--windows] [largeur hauteur images_par_seconde]
//   (--windows : passe par la caméra installée, comme une application de visio)

#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>

#include <chrono>
#include <cstdio>
#include <cwchar>
#include <fcntl.h>
#include <fstream>
#include <io.h>
#include <string>
#include <vector>

using Microsoft::WRL::ComPtr;

static const DWORD PREMIER_FLUX = static_cast<DWORD>(MF_SOURCE_READER_FIRST_VIDEO_STREAM);
static const CLSID CLSID_VISIODROID = {0x75e5bf9d, 0x0ba9, 0x4b6d, {0xb8, 0x31, 0xca, 0x1a, 0x76, 0x4f, 0x65, 0xdc}};

#define VERIFIER(appel, quoi)                                                     \
    do {                                                                          \
        HRESULT hr_ = (appel);                                                    \
        if (FAILED(hr_)) {                                                        \
            wprintf(L"ÉCHEC : %ls (0x%08lX)\n", quoi, static_cast<unsigned long>(hr_)); \
            return 1;                                                             \
        }                                                                         \
    } while (0)

static void enregistrerBmp(const wchar_t* nom, const BYTE* bgra, LONG pas, UINT32 l, UINT32 h) {
    BITMAPFILEHEADER f{};
    BITMAPINFOHEADER i{};
    i.biSize = sizeof(i);
    i.biWidth = static_cast<LONG>(l);
    i.biHeight = -static_cast<LONG>(h);  // de haut en bas
    i.biPlanes = 1;
    i.biBitCount = 32;
    f.bfType = 0x4D42;
    f.bfOffBits = sizeof(f) + sizeof(i);
    f.bfSize = f.bfOffBits + l * h * 4;
    std::ofstream s(nom, std::ios::binary);
    s.write(reinterpret_cast<const char*>(&f), sizeof(f));
    s.write(reinterpret_cast<const char*>(&i), sizeof(i));
    for (UINT32 y = 0; y < h; y++) s.write(reinterpret_cast<const char*>(bgra + y * pas), l * 4);
}

int wmain(int argc, wchar_t** argv) {
    _setmode(_fileno(stdout), _O_U8TEXT);  // accents (UTF-8)
    UINT32 largeur = 1280, hauteur = 720, ips = 30;
    // --windows : passe par la caméra installée (comme une application),
    // sinon charge directement le module posé à côté de cet outil.
    const bool parWindows = argc > 1 && wcscmp(argv[1], L"--windows") == 0;
    const int premier = parWindows ? 2 : 1;
    if (argc >= premier + 3) {
        largeur = _wtoi(argv[premier]);
        hauteur = _wtoi(argv[premier + 1]);
        ips = _wtoi(argv[premier + 2]);
    }
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    VERIFIER(MFStartup(MF_VERSION), L"MFStartup");

    ComPtr<IMFMediaSource> source;
    if (parWindows) {
        // La caméra installée, telle que les applications la voient.
        ComPtr<IMFAttributes> filtre;
        MFCreateAttributes(&filtre, 1);
        filtre->SetGUID(MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE, MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_GUID);
        IMFActivate** cameras = nullptr;
        UINT32 nombre = 0;
        VERIFIER(MFEnumDeviceSources(filtre.Get(), &cameras, &nombre), L"liste des caméras");
        wprintf(L"Caméras vues par les applications :\n");
        for (UINT32 i = 0; i < nombre; i++) {
            wchar_t* nom = nullptr;
            UINT32 lg = 0;
            cameras[i]->GetAllocatedString(MF_DEVSOURCE_ATTRIBUTE_FRIENDLY_NAME, &nom, &lg);
            wprintf(L"  - %ls\n", nom ? nom : L"?");
            // (Windows ajoute « (Caméra virtuelle Windows) » après le nom.)
            if (nom && wcsncmp(nom, L"Visiodroid", 10) == 0 && !source)
                VERIFIER(cameras[i]->ActivateObject(IID_PPV_ARGS(&source)), L"ouverture de la caméra Visiodroid");
            CoTaskMemFree(nom);
            cameras[i]->Release();
        }
        CoTaskMemFree(cameras);
        if (!source) { wprintf(L"ÉCHEC : caméra « Visiodroid » absente.\n"); return 1; }
    } else {
    // Charge le module comme le ferait Windows (sans passer par le registre).
    wchar_t chemin[MAX_PATH];
    GetModuleFileNameW(nullptr, chemin, MAX_PATH);
    std::wstring module = chemin;
    module = module.substr(0, module.find_last_of(L'\\')) + L"\\VisiodroidCam.dll";
    HMODULE m = LoadLibraryW(module.c_str());
    if (!m) { wprintf(L"ÉCHEC : impossible de charger %ls\n", module.c_str()); return 1; }
    using Fabrique = HRESULT(STDAPICALLTYPE*)(REFCLSID, REFIID, void**);
    auto obtenir = reinterpret_cast<Fabrique>(GetProcAddress(m, "DllGetClassObject"));
    ComPtr<IClassFactory> usine;
    VERIFIER(obtenir(CLSID_VISIODROID, IID_PPV_ARGS(&usine)), L"DllGetClassObject");
    ComPtr<IMFActivate> activateur;
    VERIFIER(usine->CreateInstance(nullptr, IID_PPV_ARGS(&activateur)), L"création de l'activateur");
    VERIFIER(activateur->ActivateObject(IID_PPV_ARGS(&source)), L"création de la source");
    }

    // Liste des définitions proposées.
    ComPtr<IMFPresentationDescriptor> pd;
    VERIFIER(source->CreatePresentationDescriptor(&pd), L"descripteur");
    BOOL choisi;
    ComPtr<IMFStreamDescriptor> sd;
    VERIFIER(pd->GetStreamDescriptorByIndex(0, &choisi, &sd), L"flux 0");
    ComPtr<IMFMediaTypeHandler> gest;
    VERIFIER(sd->GetMediaTypeHandler(&gest), L"types");
    DWORD n = 0;
    gest->GetMediaTypeCount(&n);
    wprintf(L"Définitions proposées :\n");
    for (DWORD i = 0; i < n; i++) {
        ComPtr<IMFMediaType> t;
        gest->GetMediaTypeByIndex(i, &t);
        UINT32 l, h, num, den;
        GUID st;
        MFGetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, &l, &h);
        MFGetAttributeRatio(t.Get(), MF_MT_FRAME_RATE, &num, &den);
        t->GetGUID(MF_MT_SUBTYPE, &st);
        wprintf(L"  %ux%u %u img/s %ls\n", l, h, num / den, st == MFVideoFormat_NV12 ? L"NV12" : L"RGB32");
    }

    // Lecteur avec conversion en RGB32 (comme une application de visio).
    ComPtr<IMFAttributes> reglages;
    MFCreateAttributes(&reglages, 1);
    reglages->SetUINT32(MF_SOURCE_READER_ENABLE_VIDEO_PROCESSING, TRUE);
    ComPtr<IMFSourceReader> lecteur;
    VERIFIER(MFCreateSourceReaderFromMediaSource(source.Get(), reglages.Get(), &lecteur), L"lecteur");
    ComPtr<IMFMediaType> voulu;
    MFCreateMediaType(&voulu);
    voulu->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    voulu->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_NV12);
    MFSetAttributeSize(voulu.Get(), MF_MT_FRAME_SIZE, largeur, hauteur);
    MFSetAttributeRatio(voulu.Get(), MF_MT_FRAME_RATE, ips, 1);
    VERIFIER(lecteur->SetCurrentMediaType(PREMIER_FLUX, nullptr, voulu.Get()),
             L"choix de la définition (NV12)");
    ComPtr<IMFMediaType> rgb;
    MFCreateMediaType(&rgb);
    rgb->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    rgb->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_RGB32);
    MFSetAttributeSize(rgb.Get(), MF_MT_FRAME_SIZE, largeur, hauteur);
    MFSetAttributeRatio(rgb.Get(), MF_MT_FRAME_RATE, ips, 1);
    VERIFIER(lecteur->SetCurrentMediaType(PREMIER_FLUX, nullptr, rgb.Get()),
             L"conversion en RGB32");

    wprintf(L"Lecture de 90 images en %ux%u à %u img/s…\n", largeur, hauteur, ips);
    // Le chronomètre part à la première image (le démarrage de la caméra n'est pas compté).
    auto debut = std::chrono::steady_clock::now();
    ComPtr<IMFSample> derniere;
    int recues = 0;
    while (recues < 91) {
        DWORD flux, drapeaux;
        LONGLONG t;
        ComPtr<IMFSample> e;
        VERIFIER(lecteur->ReadSample(PREMIER_FLUX, 0, &flux, &drapeaux, &t, &e),
                 L"lecture d'une image");
        if (drapeaux & MF_SOURCE_READERF_ERROR) { wprintf(L"ÉCHEC : erreur du flux\n"); return 1; }
        if (e) {
            if (recues == 0) {
                const double attente = std::chrono::duration<double>(std::chrono::steady_clock::now() - debut).count();
                wprintf(L"Première image après %.2f s\n", attente);
                debut = std::chrono::steady_clock::now();
            }
            derniere = e;
            recues++;
        }
    }
    const double secondes = std::chrono::duration<double>(std::chrono::steady_clock::now() - debut).count();
    wprintf(L"90 images suivantes en %.2f s : %.1f img/s\n", secondes, 90 / secondes);

    ComPtr<IMFMediaType> actuel;
    lecteur->GetCurrentMediaType(PREMIER_FLUX, &actuel);
    UINT32 l, h;
    MFGetAttributeSize(actuel.Get(), MF_MT_FRAME_SIZE, &l, &h);
    ComPtr<IMFMediaBuffer> tampon;
    VERIFIER(derniere->ConvertToContiguousBuffer(&tampon), L"tampon");
    BYTE* p;
    DWORD taille;
    tampon->Lock(&p, nullptr, &taille);
    // Le RGB32 de Media Foundation est rangé de bas en haut sauf indication contraire.
    INT32 pasSigne = 0;
    if (FAILED(actuel->GetUINT32(MF_MT_DEFAULT_STRIDE, reinterpret_cast<UINT32*>(&pasSigne))))
        pasSigne = -static_cast<INT32>(l * 4);
    if (pasSigne < 0)
        enregistrerBmp(L"essai-camera.bmp", p + (h - 1) * l * 4, -static_cast<LONG>(l * 4), l, h);
    else
        enregistrerBmp(L"essai-camera.bmp", p, pasSigne, l, h);
    tampon->Unlock();
    wprintf(L"Image enregistrée : essai-camera.bmp (%ux%u)\n", l, h);

    source->Shutdown();
    MFShutdown();
    return 0;
}
