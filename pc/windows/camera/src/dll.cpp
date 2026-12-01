// Points d'entrée du module (VisiodroidCam.dll) : création des objets par
// Windows, et inscription dans le registre (faite par l'installateur).

#include "source.h"

#include <wrl/module.h>

using Microsoft::WRL::InProc;
using Microsoft::WRL::Module;

CoCreatableClass(Activateur);

namespace {
HMODULE g_module = nullptr;
const wchar_t CLE_CLSID[] = L"SOFTWARE\\Classes\\CLSID\\" CLSID_TEXTE_VISIODROID;
}  // namespace

BOOL APIENTRY DllMain(HMODULE module, DWORD raison, LPVOID) {
    if (raison == DLL_PROCESS_ATTACH) {
        g_module = module;
        DisableThreadLibraryCalls(module);
    }
    return TRUE;
}

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void** objet) {
    return Module<InProc>::GetModule().GetClassObject(clsid, riid, objet);
}

STDAPI DllCanUnloadNow() {
    return Module<InProc>::GetModule().Terminate() ? S_OK : S_FALSE;
}

// Inscrit le module pour tous les comptes du PC (HKEY_LOCAL_MACHINE) :
// le service « Serveur de trames de caméra » doit pouvoir le trouver.
STDAPI DllRegisterServer() {
    wchar_t chemin[MAX_PATH];
    const DWORD n = GetModuleFileNameW(g_module, chemin, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) return HRESULT_FROM_WIN32(GetLastError());

    HKEY cle = nullptr, cleServeur = nullptr;
    LSTATUS r = RegCreateKeyExW(HKEY_LOCAL_MACHINE, CLE_CLSID, 0, nullptr, 0, KEY_WRITE, nullptr, &cle, nullptr);
    if (r != ERROR_SUCCESS) return HRESULT_FROM_WIN32(r);
    const wchar_t nom[] = L"Visiodroid (caméra virtuelle)";
    RegSetValueExW(cle, nullptr, 0, REG_SZ, reinterpret_cast<const BYTE*>(nom), sizeof(nom));
    r = RegCreateKeyExW(cle, L"InprocServer32", 0, nullptr, 0, KEY_WRITE, nullptr, &cleServeur, nullptr);
    if (r == ERROR_SUCCESS) {
        r = RegSetValueExW(cleServeur, nullptr, 0, REG_SZ, reinterpret_cast<const BYTE*>(chemin),
                           (n + 1) * sizeof(wchar_t));
        const wchar_t modele[] = L"Both";
        if (r == ERROR_SUCCESS)
            r = RegSetValueExW(cleServeur, L"ThreadingModel", 0, REG_SZ, reinterpret_cast<const BYTE*>(modele),
                               sizeof(modele));
        RegCloseKey(cleServeur);
    }
    RegCloseKey(cle);
    return HRESULT_FROM_WIN32(r);
}

STDAPI DllUnregisterServer() {
    const LSTATUS r = RegDeleteTreeW(HKEY_LOCAL_MACHINE, CLE_CLSID);
    return (r == ERROR_SUCCESS || r == ERROR_FILE_NOT_FOUND) ? S_OK : HRESULT_FROM_WIN32(r);
}
