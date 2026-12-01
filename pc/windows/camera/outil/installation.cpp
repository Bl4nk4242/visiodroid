// VisiodroidCamera.exe : installe ou désinstalle la caméra virtuelle « Visiodroid ».
//
//   VisiodroidCamera.exe installer      (copie le module, l'inscrit, crée la caméra)
//   VisiodroidCamera.exe desinstaller   (supprime la caméra et le module)
//
// Windows demande l'accord d'un administrateur au lancement : la caméra est
// créée pour tous les comptes du PC, et le module est copié dans
// C:\Program Files\Visiodroid, où le service caméra de Windows peut le lire.
// À la fin, l'outil attend la touche Entrée (pour laisser lire). Options :
//   --sans-pause        : ne jamais attendre ;
//   --pause-si-erreur   : attendre seulement en cas d'échec (utilisé par Visiodroid).
// Codes de sortie : 0 = réussi, 1 = échec, 2 = mauvaise utilisation.

#include <windows.h>
#include <mfapi.h>
#include <mfvirtualcamera.h>
#include <shlobj.h>

#include <cstdio>
#include <cwchar>
#include <fcntl.h>
#include <io.h>
#include <string>

#define CLSID_TEXTE_VISIODROID L"{75E5BF9D-0BA9-4B6D-B831-CA1A764F65DC}"
#define NOM_CAMERA L"Visiodroid"
#define NOM_MODULE L"VisiodroidCam.dll"

namespace {

void afficherErreur(const wchar_t* quoi, HRESULT hr) {
    wchar_t* texte = nullptr;
    FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
                   nullptr, static_cast<DWORD>(hr), 0, reinterpret_cast<LPWSTR>(&texte), 0, nullptr);
    wprintf(L"ÉCHEC : %ls (erreur 0x%08lX%ls%ls)\n", quoi, static_cast<unsigned long>(hr), texte ? L" : " : L"",
            texte ? texte : L"");
    if (texte) LocalFree(texte);
}

std::wstring dossierProgramme() {
    wchar_t* chemin = nullptr;
    std::wstring resultat;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_ProgramFiles, 0, nullptr, &chemin))) resultat = chemin;
    CoTaskMemFree(chemin);
    return resultat + L"\\Visiodroid";
}

std::wstring dossierDeCetOutil() {
    wchar_t chemin[MAX_PATH];
    GetModuleFileNameW(nullptr, chemin, MAX_PATH);
    std::wstring s = chemin;
    return s.substr(0, s.find_last_of(L'\\'));
}

// Appelle DllRegisterServer ou DllUnregisterServer du module.
HRESULT appelerModule(const std::wstring& module, const char* fonction) {
    HMODULE m = LoadLibraryExW(module.c_str(), nullptr, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!m) return HRESULT_FROM_WIN32(GetLastError());
    using Fonction = HRESULT(STDAPICALLTYPE*)();
    auto f = reinterpret_cast<Fonction>(GetProcAddress(m, fonction));
    const HRESULT hr = f ? f() : HRESULT_FROM_WIN32(GetLastError());
    FreeLibrary(m);
    return hr;
}

// Ouvre la caméra « Visiodroid » (la crée si elle n'existe pas encore).
HRESULT ouvrirCamera(IMFVirtualCamera** camera) {
    return MFCreateVirtualCamera(MFVirtualCameraType_SoftwareCameraSource, MFVirtualCameraLifetime_System,
                                 MFVirtualCameraAccess_AllUsers, NOM_CAMERA, CLSID_TEXTE_VISIODROID, nullptr, 0,
                                 camera);
}

// Arrête un service Windows (il redémarre tout seul à la prochaine utilisation).
void arreterService(const wchar_t* nom) {
    SC_HANDLE gestionnaire = OpenSCManagerW(nullptr, nullptr, SC_MANAGER_CONNECT);
    if (!gestionnaire) return;
    SC_HANDLE service = OpenServiceW(gestionnaire, nom, SERVICE_STOP | SERVICE_QUERY_STATUS);
    if (service) {
        SERVICE_STATUS etat{};
        if (ControlService(service, SERVICE_CONTROL_STOP, &etat)) {
            for (int i = 0; i < 100 && etat.dwCurrentState != SERVICE_STOPPED; i++) {  // 10 s au plus
                Sleep(100);
                if (!QueryServiceStatus(service, &etat)) break;
            }
        }
        CloseServiceHandle(service);
    }
    CloseServiceHandle(gestionnaire);
}

// Le service caméra de Windows garde le module ouvert tant qu'il tourne :
// on l'arrête pour pouvoir remplacer ou supprimer le module.
void libererModule() {
    arreterService(L"FrameServerMonitor");
    arreterService(L"FrameServer");
}

// Copie le module ; s'il est en cours d'utilisation, l'ancien est d'abord mis de côté.
HRESULT copierModule(const std::wstring& source, const std::wstring& destination) {
    if (CopyFileW(source.c_str(), destination.c_str(), FALSE)) return S_OK;
    const DWORD erreur = GetLastError();
    if (erreur != ERROR_SHARING_VIOLATION && erreur != ERROR_ACCESS_DENIED) return HRESULT_FROM_WIN32(erreur);
    const std::wstring ancien = destination + L".ancien";
    DeleteFileW(ancien.c_str());
    if (!MoveFileExW(destination.c_str(), ancien.c_str(), MOVEFILE_REPLACE_EXISTING))
        return HRESULT_FROM_WIN32(GetLastError());
    MoveFileExW(ancien.c_str(), nullptr, MOVEFILE_DELAY_UNTIL_REBOOT);  // supprimé au prochain démarrage
    if (!CopyFileW(source.c_str(), destination.c_str(), FALSE)) return HRESULT_FROM_WIN32(GetLastError());
    return S_OK;
}

int installer() {
    const std::wstring dossier = dossierProgramme();
    const std::wstring source = dossierDeCetOutil() + L"\\" NOM_MODULE;
    const std::wstring module = dossier + L"\\" NOM_MODULE;

    wprintf(L"1/3 Copie du module dans %ls\n", dossier.c_str());
    if (GetFileAttributesW(source.c_str()) == INVALID_FILE_ATTRIBUTES) {
        wprintf(L"ÉCHEC : %ls est introuvable (il doit être à côté de cet outil).\n", source.c_str());
        return 1;
    }
    CreateDirectoryW(dossier.c_str(), nullptr);
    libererModule();
    HRESULT hr = copierModule(source, module);
    if (FAILED(hr)) { afficherErreur(L"copie du module", hr); return 1; }

    wprintf(L"2/3 Inscription du module auprès de Windows\n");
    hr = appelerModule(module, "DllRegisterServer");
    if (FAILED(hr)) { afficherErreur(L"inscription du module", hr); return 1; }

    wprintf(L"3/3 Création de la caméra « %ls »\n", NOM_CAMERA);
    IMFVirtualCamera* camera = nullptr;
    hr = ouvrirCamera(&camera);
    if (SUCCEEDED(hr)) hr = camera->Start(nullptr);
    if (camera) camera->Release();
    if (FAILED(hr)) { afficherErreur(L"création de la caméra", hr); return 1; }

    wprintf(L"\nTerminé : la caméra « %ls » est installée.\n", NOM_CAMERA);
    return 0;
}

int desinstaller() {
    const std::wstring dossier = dossierProgramme();
    const std::wstring module = dossier + L"\\" NOM_MODULE;
    int code = 0;

    wprintf(L"1/3 Suppression de la caméra « %ls »\n", NOM_CAMERA);
    IMFVirtualCamera* camera = nullptr;
    HRESULT hr = ouvrirCamera(&camera);
    if (SUCCEEDED(hr)) hr = camera->Remove();
    if (camera) camera->Release();
    if (FAILED(hr)) { afficherErreur(L"suppression de la caméra", hr); code = 1; }

    wprintf(L"2/3 Désinscription du module\n");
    if (GetFileAttributesW(module.c_str()) != INVALID_FILE_ATTRIBUTES) {
        hr = appelerModule(module, "DllUnregisterServer");
        if (FAILED(hr)) { afficherErreur(L"désinscription du module", hr); code = 1; }
    }

    wprintf(L"3/3 Suppression du dossier %ls\n", dossier.c_str());
    libererModule();
    const std::wstring ancien = module + L".ancien";
    for (const std::wstring& f : {module, ancien})
        if (!DeleteFileW(f.c_str()) && GetLastError() != ERROR_FILE_NOT_FOUND)
            MoveFileExW(f.c_str(), nullptr, MOVEFILE_DELAY_UNTIL_REBOOT);  // encore utilisé : au redémarrage
    if (!RemoveDirectoryW(dossier.c_str()) && GetLastError() != ERROR_FILE_NOT_FOUND)
        MoveFileExW(dossier.c_str(), nullptr, MOVEFILE_DELAY_UNTIL_REBOOT);

    if (code == 0) wprintf(L"\nTerminé : la caméra « %ls » est désinstallée.\n", NOM_CAMERA);
    return code;
}

}  // namespace

int wmain(int argc, wchar_t** argv) {
    _setmode(_fileno(stdout), _O_U16TEXT);  // accents corrects dans la console
    std::wstring action = argc > 1 ? argv[1] : L"";
    bool pause = true, pauseSiErreur = false;
    for (int i = 2; i < argc; i++) {
        if (std::wstring(argv[i]) == L"--sans-pause") pause = false;
        if (std::wstring(argv[i]) == L"--pause-si-erreur") pauseSiErreur = true;
    }

    int code;
    if (action != L"installer" && action != L"desinstaller") {
        wprintf(L"Utilisation : VisiodroidCamera.exe installer | desinstaller [--sans-pause | --pause-si-erreur]\n");
        code = 2;
    } else {
        CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        MFStartup(MF_VERSION);
        code = action == L"installer" ? installer() : desinstaller();
        MFShutdown();
        CoUninitialize();
    }
    if (pauseSiErreur) pause = code != 0;
    if (pause) {
        wprintf(L"\nAppuie sur Entrée pour fermer cette fenêtre.");
        getwchar();
    }
    return code;
}
