// La caméra (SourceVideo) et l'objet que Windows crée en premier (Activateur).

#include "source.h"

#include <propvarutil.h>

using Microsoft::WRL::Make;

namespace {
HRESULT pasDeReglage() { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
}  // namespace

// ===================== SourceVideo =====================

HRESULT SourceVideo::Initialiser(IMFAttributes* reglages) {
    VERIFIER(MFCreateAttributes(&attributs_, 8));
    if (reglages) VERIFIER(reglages->CopyAllItems(attributs_.Get()));
    VERIFIER(MFCreateEventQueue(&file_));

    flux_ = Make<FluxVideo>();
    if (!flux_) return E_OUTOFMEMORY;
    VERIFIER(flux_->Initialiser(this));

    IMFStreamDescriptor* descripteurs[] = {flux_->Descripteur()};
    VERIFIER(MFCreatePresentationDescriptor(1, descripteurs, &presentation_));
    VERIFIER(presentation_->SelectStream(0));
    return S_OK;
}

// --- IMFMediaEventGenerator ---

IFACEMETHODIMP SourceVideo::BeginGetEvent(IMFAsyncCallback* rappel, IUnknown* etat) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return file_->BeginGetEvent(rappel, etat);
}

IFACEMETHODIMP SourceVideo::EndGetEvent(IMFAsyncResult* resultat, IMFMediaEvent** evenement) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return file_->EndGetEvent(resultat, evenement);
}

IFACEMETHODIMP SourceVideo::GetEvent(DWORD drapeaux, IMFMediaEvent** evenement) {
    ComPtr<IMFMediaEventQueue> file;
    {
        std::lock_guard<std::recursive_mutex> l(verrou_);
        if (ferme_) return MF_E_SHUTDOWN;
        file = file_;
    }
    return file->GetEvent(drapeaux, evenement);  // peut attendre : sans le verrou
}

IFACEMETHODIMP SourceVideo::QueueEvent(MediaEventType type, REFGUID etendu, HRESULT statut, const PROPVARIANT* valeur) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return file_->QueueEventParamVar(type, etendu, statut, valeur);
}

// --- IMFMediaSource ---

IFACEMETHODIMP SourceVideo::GetCharacteristics(DWORD* caracteristiques) {
    if (!caracteristiques) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    *caracteristiques = MFMEDIASOURCE_IS_LIVE;  // images en direct : ni pause, ni retour en arrière
    return S_OK;
}

IFACEMETHODIMP SourceVideo::CreatePresentationDescriptor(IMFPresentationDescriptor** descripteur) {
    if (!descripteur) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return presentation_->Clone(descripteur);
}

IFACEMETHODIMP SourceVideo::Start(IMFPresentationDescriptor* descripteur, const GUID* formatTemps,
                                  const PROPVARIANT*) {
    if (!descripteur) return E_INVALIDARG;
    if (formatTemps && *formatTemps != GUID_NULL) return MF_E_UNSUPPORTED_TIME_FORMAT;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;

    // En direct : le départ, c'est maintenant.
    PROPVARIANT debut;
    InitPropVariantFromInt64(MFGetSystemTime(), &debut);

    DWORD nombre = 0;
    VERIFIER(descripteur->GetStreamDescriptorCount(&nombre));
    for (DWORD i = 0; i < nombre; i++) {
        BOOL choisi = FALSE;
        ComPtr<IMFStreamDescriptor> flux;
        DWORD numero = 0;
        VERIFIER(descripteur->GetStreamDescriptorByIndex(i, &choisi, &flux));
        VERIFIER(flux->GetStreamIdentifier(&numero));
        if (numero != 0) continue;  // un seul flux : le n° 0
        if (choisi) {
            VERIFIER(presentation_->SelectStream(0));
            ComPtr<IMFMediaStream> interfaceFlux;
            VERIFIER(flux_.As(&interfaceFlux));
            VERIFIER(file_->QueueEventParamUnk(fluxAnnonce_ ? MEUpdatedStream : MENewStream, GUID_NULL, S_OK,
                                               interfaceFlux.Get()));
            fluxAnnonce_ = true;
            VERIFIER(flux_->Demarrer(&debut));
        } else {
            VERIFIER(presentation_->DeselectStream(0));
            flux_->Arreter();
        }
    }
    return file_->QueueEventParamVar(MESourceStarted, GUID_NULL, S_OK, &debut);
}

IFACEMETHODIMP SourceVideo::Stop() {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    VERIFIER(flux_->Arreter());
    return file_->QueueEventParamVar(MESourceStopped, GUID_NULL, S_OK, nullptr);
}

IFACEMETHODIMP SourceVideo::Pause() {
    return MF_E_INVALID_STATE_TRANSITION;  // une caméra en direct ne se met pas en pause
}

IFACEMETHODIMP SourceVideo::Shutdown() {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    ferme_ = true;
    if (flux_) flux_->Fermer();
    if (file_) file_->Shutdown();
    return S_OK;
}

// --- IMFMediaSourceEx ---

IFACEMETHODIMP SourceVideo::GetSourceAttributes(IMFAttributes** attributs) {
    if (!attributs) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return attributs_.CopyTo(attributs);
}

IFACEMETHODIMP SourceVideo::GetStreamAttributes(DWORD numeroFlux, IMFAttributes** attributs) {
    if (!attributs) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    if (numeroFlux != 0) return MF_E_INVALIDSTREAMNUMBER;
    *attributs = flux_->Attributs();
    (*attributs)->AddRef();
    return S_OK;
}

IFACEMETHODIMP SourceVideo::SetD3DManager(IUnknown*) {
    return S_OK;  // nos images sont en mémoire ordinaire : la carte graphique n'est pas utilisée
}

// --- IMFGetService, IKsControl, IMFSampleAllocatorControl ---

IFACEMETHODIMP SourceVideo::GetService(REFGUID, REFIID, LPVOID*) { return MF_E_UNSUPPORTED_SERVICE; }

IFACEMETHODIMP SourceVideo::KsProperty(PKSPROPERTY, ULONG, LPVOID, ULONG, ULONG*) { return pasDeReglage(); }
IFACEMETHODIMP SourceVideo::KsMethod(PKSMETHOD, ULONG, LPVOID, ULONG, ULONG*) { return pasDeReglage(); }
IFACEMETHODIMP SourceVideo::KsEvent(PKSEVENT, ULONG, LPVOID, ULONG, ULONG*) { return pasDeReglage(); }

IFACEMETHODIMP SourceVideo::SetDefaultAllocator(DWORD, IUnknown*) { return S_OK; }

IFACEMETHODIMP SourceVideo::GetAllocatorUsage(DWORD numeroFlux, DWORD* numeroEntree, MFSampleAllocatorUsage* usage) {
    if (!numeroEntree || !usage) return E_POINTER;
    *numeroEntree = numeroFlux;
    *usage = MFSampleAllocatorUsage_UsesCustomAllocator;
    return S_OK;
}

// ===================== Activateur =====================

Activateur::Activateur() { MFCreateAttributes(&a_, 1); }

IFACEMETHODIMP Activateur::ActivateObject(REFIID riid, void** objet) {
    if (!objet) return E_POINTER;
    *objet = nullptr;
    if (!a_) return E_OUTOFMEMORY;
    if (!source_) {
        auto source = Make<SourceVideo>();
        if (!source) return E_OUTOFMEMORY;
        VERIFIER(source->Initialiser(a_.Get()));
        source_ = source;
    }
    return source_->QueryInterface(riid, objet);
}

IFACEMETHODIMP Activateur::ShutdownObject() {
    if (source_) {
        source_->Shutdown();
        source_.Reset();
    }
    return S_OK;
}

IFACEMETHODIMP Activateur::DetachObject() {
    source_.Reset();
    return S_OK;
}
