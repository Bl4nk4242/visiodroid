// La caméra (SourceVideo), son flux d'images (FluxVideo) et l'objet que
// Windows crée en premier (Activateur).

#pragma once

#include "commun.h"
#include "partage.h"

#include <chrono>
#include <condition_variable>
#include <deque>
#include <thread>

using Microsoft::WRL::ChainInterfaces;
using Microsoft::WRL::ClassicCom;
using Microsoft::WRL::RuntimeClass;
using Microsoft::WRL::RuntimeClassFlags;

class SourceVideo;

// Le flux d'images de la caméra. L'application demande des images une par
// une (RequestSample) ; un fil d'exécution dédié les fabrique au rythme
// choisi (30 ou 60 par seconde) et les lui envoie.
class FluxVideo
    : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
                          ChainInterfaces<IMFMediaStream2, IMFMediaStream, IMFMediaEventGenerator>, IKsControl> {
public:
    ~FluxVideo() { arreterFil(); }
    HRESULT Initialiser(SourceVideo* source);
    HRESULT Demarrer(const PROPVARIANT* debut);
    HRESULT Arreter();
    void Fermer();
    IMFAttributes* Attributs() { return attributs_.Get(); }
    IMFStreamDescriptor* Descripteur() { return descripteur_.Get(); }

    // IMFMediaEventGenerator
    IFACEMETHODIMP BeginGetEvent(IMFAsyncCallback* rappel, IUnknown* etat) override;
    IFACEMETHODIMP EndGetEvent(IMFAsyncResult* resultat, IMFMediaEvent** evenement) override;
    IFACEMETHODIMP GetEvent(DWORD drapeaux, IMFMediaEvent** evenement) override;
    IFACEMETHODIMP QueueEvent(MediaEventType type, REFGUID etendu, HRESULT statut,
                              const PROPVARIANT* valeur) override;

    // IMFMediaStream
    IFACEMETHODIMP GetMediaSource(IMFMediaSource** source) override;
    IFACEMETHODIMP GetStreamDescriptor(IMFStreamDescriptor** descripteur) override;
    IFACEMETHODIMP RequestSample(IUnknown* jeton) override;

    // IMFMediaStream2
    IFACEMETHODIMP SetStreamState(MF_STREAM_STATE etat) override;
    IFACEMETHODIMP GetStreamState(MF_STREAM_STATE* etat) override;

    // IKsControl : aucun réglage proposé (luminosité, zoom…).
    IFACEMETHODIMP KsProperty(PKSPROPERTY, ULONG, LPVOID, ULONG, ULONG*) override;
    IFACEMETHODIMP KsMethod(PKSMETHOD, ULONG, LPVOID, ULONG, ULONG*) override;
    IFACEMETHODIMP KsEvent(PKSEVENT, ULONG, LPVOID, ULONG, ULONG*) override;

private:
    void boucleImages();
    HRESULT envoyerImage(IUnknown* jeton);
    void arreterFil();

    std::recursive_mutex verrou_;
    ComPtr<IMFMediaEventQueue> file_;
    ComPtr<IMFStreamDescriptor> descripteur_;
    ComPtr<IMFAttributes> attributs_;
    SourceVideo* source_ = nullptr;  // la source vit plus longtemps que son flux
    bool ferme_ = false;
    MF_STREAM_STATE etat_ = MF_STREAM_STATE_STOPPED;

    // Demandes d'images en attente (le « jeton » de chaque demande, parfois nul).
    std::deque<ComPtr<IUnknown>> demandes_;

    // Fabrication des images.
    std::thread fil_;
    std::atomic<bool> filActif_{false};
    std::condition_variable_any signal_;  // réveille le fil (nouvelle demande, arrêt…)
    std::chrono::steady_clock::time_point dernierEnvoi_{};
    Format format_{};
    std::vector<uint8_t> image_;  // la mire, en BGRA
    uint64_t numero_ = 0;

    // Les images du téléphone, déposées par le programme PC.
    MemoirePartagee partage_;
};

// La caméra elle-même : une source « en direct » avec un seul flux.
class SourceVideo
    : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
                          ChainInterfaces<IMFMediaSourceEx, IMFMediaSource, IMFMediaEventGenerator>,
                          IMFGetService, IKsControl, IMFSampleAllocatorControl> {
public:
    HRESULT Initialiser(IMFAttributes* reglages);

    // IMFMediaEventGenerator
    IFACEMETHODIMP BeginGetEvent(IMFAsyncCallback* rappel, IUnknown* etat) override;
    IFACEMETHODIMP EndGetEvent(IMFAsyncResult* resultat, IMFMediaEvent** evenement) override;
    IFACEMETHODIMP GetEvent(DWORD drapeaux, IMFMediaEvent** evenement) override;
    IFACEMETHODIMP QueueEvent(MediaEventType type, REFGUID etendu, HRESULT statut,
                              const PROPVARIANT* valeur) override;

    // IMFMediaSource
    IFACEMETHODIMP GetCharacteristics(DWORD* caracteristiques) override;
    IFACEMETHODIMP CreatePresentationDescriptor(IMFPresentationDescriptor** descripteur) override;
    IFACEMETHODIMP Start(IMFPresentationDescriptor* descripteur, const GUID* formatTemps,
                         const PROPVARIANT* debut) override;
    IFACEMETHODIMP Stop() override;
    IFACEMETHODIMP Pause() override;
    IFACEMETHODIMP Shutdown() override;

    // IMFMediaSourceEx
    IFACEMETHODIMP GetSourceAttributes(IMFAttributes** attributs) override;
    IFACEMETHODIMP GetStreamAttributes(DWORD numeroFlux, IMFAttributes** attributs) override;
    IFACEMETHODIMP SetD3DManager(IUnknown* gestionnaire) override;

    // IMFGetService
    IFACEMETHODIMP GetService(REFGUID service, REFIID riid, LPVOID* objet) override;

    // IKsControl
    IFACEMETHODIMP KsProperty(PKSPROPERTY, ULONG, LPVOID, ULONG, ULONG*) override;
    IFACEMETHODIMP KsMethod(PKSMETHOD, ULONG, LPVOID, ULONG, ULONG*) override;
    IFACEMETHODIMP KsEvent(PKSEVENT, ULONG, LPVOID, ULONG, ULONG*) override;

    // IMFSampleAllocatorControl : nous fabriquons nos images nous-mêmes.
    IFACEMETHODIMP SetDefaultAllocator(DWORD numeroFlux, IUnknown* allocateur) override;
    IFACEMETHODIMP GetAllocatorUsage(DWORD numeroFlux, DWORD* numeroEntree,
                                     MFSampleAllocatorUsage* usage) override;

private:
    std::recursive_mutex verrou_;
    ComPtr<IMFMediaEventQueue> file_;
    ComPtr<IMFAttributes> attributs_;
    ComPtr<IMFPresentationDescriptor> presentation_;
    ComPtr<FluxVideo> flux_;
    bool fluxAnnonce_ = false;  // MENewStream déjà envoyé ?
    bool ferme_ = false;
};

// Premier objet créé par Windows (grâce au CLSID) : il fabrique la source à la demande.
class Activateur : public RuntimeClass<RuntimeClassFlags<ClassicCom>, ChainInterfaces<IMFActivate, IMFAttributes>> {
public:
    Activateur();

    // IMFActivate
    IFACEMETHODIMP ActivateObject(REFIID riid, void** objet) override;
    IFACEMETHODIMP ShutdownObject() override;
    IFACEMETHODIMP DetachObject() override;

    // IMFAttributes : tout est confié à un magasin d'attributs ordinaire.
    IFACEMETHODIMP GetItem(REFGUID k, PROPVARIANT* v) override { return a_->GetItem(k, v); }
    IFACEMETHODIMP GetItemType(REFGUID k, MF_ATTRIBUTE_TYPE* t) override { return a_->GetItemType(k, t); }
    IFACEMETHODIMP CompareItem(REFGUID k, REFPROPVARIANT v, BOOL* r) override { return a_->CompareItem(k, v, r); }
    IFACEMETHODIMP Compare(IMFAttributes* t, MF_ATTRIBUTES_MATCH_TYPE m, BOOL* r) override { return a_->Compare(t, m, r); }
    IFACEMETHODIMP GetUINT32(REFGUID k, UINT32* v) override { return a_->GetUINT32(k, v); }
    IFACEMETHODIMP GetUINT64(REFGUID k, UINT64* v) override { return a_->GetUINT64(k, v); }
    IFACEMETHODIMP GetDouble(REFGUID k, double* v) override { return a_->GetDouble(k, v); }
    IFACEMETHODIMP GetGUID(REFGUID k, GUID* v) override { return a_->GetGUID(k, v); }
    IFACEMETHODIMP GetStringLength(REFGUID k, UINT32* n) override { return a_->GetStringLength(k, n); }
    IFACEMETHODIMP GetString(REFGUID k, LPWSTR v, UINT32 n, UINT32* l) override { return a_->GetString(k, v, n, l); }
    IFACEMETHODIMP GetAllocatedString(REFGUID k, LPWSTR* v, UINT32* l) override { return a_->GetAllocatedString(k, v, l); }
    IFACEMETHODIMP GetBlobSize(REFGUID k, UINT32* n) override { return a_->GetBlobSize(k, n); }
    IFACEMETHODIMP GetBlob(REFGUID k, UINT8* v, UINT32 n, UINT32* l) override { return a_->GetBlob(k, v, n, l); }
    IFACEMETHODIMP GetAllocatedBlob(REFGUID k, UINT8** v, UINT32* n) override { return a_->GetAllocatedBlob(k, v, n); }
    IFACEMETHODIMP GetUnknown(REFGUID k, REFIID r, LPVOID* v) override { return a_->GetUnknown(k, r, v); }
    IFACEMETHODIMP SetItem(REFGUID k, REFPROPVARIANT v) override { return a_->SetItem(k, v); }
    IFACEMETHODIMP DeleteItem(REFGUID k) override { return a_->DeleteItem(k); }
    IFACEMETHODIMP DeleteAllItems() override { return a_->DeleteAllItems(); }
    IFACEMETHODIMP SetUINT32(REFGUID k, UINT32 v) override { return a_->SetUINT32(k, v); }
    IFACEMETHODIMP SetUINT64(REFGUID k, UINT64 v) override { return a_->SetUINT64(k, v); }
    IFACEMETHODIMP SetDouble(REFGUID k, double v) override { return a_->SetDouble(k, v); }
    IFACEMETHODIMP SetGUID(REFGUID k, REFGUID v) override { return a_->SetGUID(k, v); }
    IFACEMETHODIMP SetString(REFGUID k, LPCWSTR v) override { return a_->SetString(k, v); }
    IFACEMETHODIMP SetBlob(REFGUID k, const UINT8* v, UINT32 n) override { return a_->SetBlob(k, v, n); }
    IFACEMETHODIMP SetUnknown(REFGUID k, IUnknown* v) override { return a_->SetUnknown(k, v); }
    IFACEMETHODIMP LockStore() override { return a_->LockStore(); }
    IFACEMETHODIMP UnlockStore() override { return a_->UnlockStore(); }
    IFACEMETHODIMP GetCount(UINT32* n) override { return a_->GetCount(n); }
    IFACEMETHODIMP GetItemByIndex(UINT32 i, GUID* k, PROPVARIANT* v) override { return a_->GetItemByIndex(i, k, v); }
    IFACEMETHODIMP CopyAllItems(IMFAttributes* d) override { return a_->CopyAllItems(d); }

private:
    ComPtr<IMFAttributes> a_;
    ComPtr<SourceVideo> source_;
};
