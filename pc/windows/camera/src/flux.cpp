// Le flux d'images de la caméra (voir source.h).

#include "source.h"

#include <chrono>

namespace {

// Définitions d'image proposées aux applications (la première sert par défaut).
// NV12 est le format des vraies webcams ; RGB32 sert aux applications qui ne
// savent pas convertir.
const Format FORMATS[] = {
    {1920, 1080, 30, true}, {1280, 720, 30, true}, {640, 480, 30, true}, {640, 360, 30, true},
    {1920, 1080, 60, true}, {1280, 720, 60, true},
    {1920, 1080, 30, false}, {1280, 720, 30, false},
};

HRESULT creerType(const Format& f, IMFMediaType** type) {
    ComPtr<IMFMediaType> t;
    VERIFIER(MFCreateMediaType(&t));
    VERIFIER(t->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video));
    VERIFIER(t->SetGUID(MF_MT_SUBTYPE, f.nv12 ? MFVideoFormat_NV12 : MFVideoFormat_RGB32));
    VERIFIER(MFSetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, f.largeur, f.hauteur));
    VERIFIER(MFSetAttributeRatio(t.Get(), MF_MT_FRAME_RATE, f.imagesParSeconde, 1));
    VERIFIER(MFSetAttributeRatio(t.Get(), MF_MT_PIXEL_ASPECT_RATIO, 1, 1));
    VERIFIER(t->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive));
    VERIFIER(t->SetUINT32(MF_MT_ALL_SAMPLES_INDEPENDENT, TRUE));
    VERIFIER(t->SetUINT32(MF_MT_FIXED_SIZE_SAMPLES, TRUE));
    // Couleurs : formules BT.601, valeurs 16 à 235 (celles de la mire et d'OpenCV).
    VERIFIER(t->SetUINT32(MF_MT_YUV_MATRIX, MFVideoTransferMatrix_BT601));
    VERIFIER(t->SetUINT32(MF_MT_VIDEO_NOMINAL_RANGE, MFNominalRange_16_235));
    // Octets par ligne ; positif = l'image est rangée de haut en bas.
    const UINT32 pas = f.nv12 ? f.largeur : f.largeur * 4;
    VERIFIER(t->SetUINT32(MF_MT_DEFAULT_STRIDE, pas));
    const UINT32 taille = f.nv12 ? f.largeur * f.hauteur * 3 / 2 : f.largeur * f.hauteur * 4;
    VERIFIER(t->SetUINT32(MF_MT_SAMPLE_SIZE, taille));
    *type = t.Detach();
    return S_OK;
}

HRESULT pasDeReglage() { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }

}  // namespace

HRESULT FluxVideo::Initialiser(SourceVideo* source) {
    source_ = source;
    VERIFIER(MFCreateEventQueue(&file_));

    std::vector<ComPtr<IMFMediaType>> types;
    std::vector<IMFMediaType*> pointeurs;
    for (const Format& f : FORMATS) {
        ComPtr<IMFMediaType> t;
        VERIFIER(creerType(f, &t));
        pointeurs.push_back(t.Get());
        types.push_back(t);
    }
    VERIFIER(MFCreateStreamDescriptor(0, static_cast<DWORD>(pointeurs.size()), pointeurs.data(), &descripteur_));
    ComPtr<IMFMediaTypeHandler> gestionnaire;
    VERIFIER(descripteur_->GetMediaTypeHandler(&gestionnaire));
    VERIFIER(gestionnaire->SetCurrentMediaType(pointeurs[0]));

    // Ce que Windows doit savoir du flux : c'est une capture vidéo en
    // couleur, partageable entre plusieurs applications.
    VERIFIER(MFCreateAttributes(&attributs_, 4));
    VERIFIER(attributs_->SetGUID(MF_DEVICESTREAM_STREAM_CATEGORY, PINNAME_VIDEO_CAPTURE));
    VERIFIER(attributs_->SetUINT32(MF_DEVICESTREAM_STREAM_ID, 0));
    VERIFIER(attributs_->SetUINT32(MF_DEVICESTREAM_FRAMESERVER_SHARED, 1));
    VERIFIER(attributs_->SetUINT32(MF_DEVICESTREAM_ATTRIBUTE_FRAMESOURCE_TYPES, MFFrameSourceTypes_Color));
    VERIFIER(attributs_->CopyAllItems(descripteur_.Get()));
    return S_OK;
}

HRESULT FluxVideo::Demarrer(const PROPVARIANT* debut) {
    {
        std::lock_guard<std::recursive_mutex> l(verrou_);
        if (ferme_) return MF_E_SHUTDOWN;

        // La définition choisie par l'application.
        ComPtr<IMFMediaTypeHandler> gestionnaire;
        ComPtr<IMFMediaType> type;
        VERIFIER(descripteur_->GetMediaTypeHandler(&gestionnaire));
        VERIFIER(gestionnaire->GetCurrentMediaType(&type));
        GUID sousType{};
        UINT32 num = 30, den = 1;
        VERIFIER(MFGetAttributeSize(type.Get(), MF_MT_FRAME_SIZE, &format_.largeur, &format_.hauteur));
        MFGetAttributeRatio(type.Get(), MF_MT_FRAME_RATE, &num, &den);
        VERIFIER(type->GetGUID(MF_MT_SUBTYPE, &sousType));
        format_.imagesParSeconde = den ? (num + den - 1) / den : 30;
        if (format_.imagesParSeconde == 0) format_.imagesParSeconde = 30;
        format_.nv12 = sousType == MFVideoFormat_NV12;
        image_.assign(static_cast<size_t>(format_.largeur) * format_.hauteur * 4, 0);

        // Le programme PC saura à quelle taille préparer les images.
        partage_.ouvrir();
        partage_.annoncer(format_);

        etat_ = MF_STREAM_STATE_RUNNING;
        demandes_.clear();
        signal_.notify_all();
        if (!filActif_) {
            filActif_ = true;
            fil_ = std::thread(&FluxVideo::boucleImages, this);
        }
    }
    return file_->QueueEventParamVar(MEStreamStarted, GUID_NULL, S_OK, debut);
}

HRESULT FluxVideo::Arreter() {
    {
        std::lock_guard<std::recursive_mutex> l(verrou_);
        if (ferme_) return MF_E_SHUTDOWN;
        const bool enMarche = etat_ != MF_STREAM_STATE_STOPPED;
        etat_ = MF_STREAM_STATE_STOPPED;
        demandes_.clear();
        if (!enMarche) return S_OK;
    }
    arreterFil();
    return file_->QueueEventParamVar(MEStreamStopped, GUID_NULL, S_OK, nullptr);
}

void FluxVideo::Fermer() {
    {
        std::lock_guard<std::recursive_mutex> l(verrou_);
        if (ferme_) return;
        ferme_ = true;
        etat_ = MF_STREAM_STATE_STOPPED;
        demandes_.clear();
        if (file_) file_->Shutdown();
    }
    arreterFil();
}

// Arrête le fil de fabrication des images (sans garder le verrou, qu'il utilise).
void FluxVideo::arreterFil() {
    std::thread fil;
    {
        std::lock_guard<std::recursive_mutex> l(verrou_);
        filActif_ = false;
        fil.swap(fil_);
    }
    signal_.notify_all();
    if (fil.joinable()) fil.join();
}

// Fil de fabrication : répond aux demandes d'images dès qu'elles arrivent,
// mais jamais plus vite que le rythme choisi (30 ou 60 images par seconde).
void FluxVideo::boucleImages() {
    using namespace std::chrono;
    std::unique_lock<std::recursive_mutex> l(verrou_);
    while (filActif_) {
        // 1. Attendre une demande.
        signal_.wait(l, [this] {
            return !filActif_ || (etat_ == MF_STREAM_STATE_RUNNING && !demandes_.empty());
        });
        if (!filActif_) break;

        // 2. Attendre l'heure de l'image suivante.
        const auto intervalle =
            duration_cast<steady_clock::duration>(duration<double>(1.0 / format_.imagesParSeconde));
        const auto echeance = dernierEnvoi_ + intervalle;
        if (steady_clock::now() < echeance) {
            signal_.wait_until(l, echeance, [this] { return !filActif_.load(); });
            continue;  // revérifie tout (arrêt, demande annulée…)
        }

        // 3. Envoyer. Le rythme reste régulier, sauf après une pause.
        const auto maintenant = steady_clock::now();
        dernierEnvoi_ = maintenant - echeance < intervalle ? echeance : maintenant;
        ComPtr<IUnknown> jeton = demandes_.front();
        demandes_.pop_front();
        envoyerImage(jeton.Get());
    }
}

// Fabrique une image et l'envoie à l'application (appelé avec le verrou) :
// l'image du téléphone si le programme PC en dépose, sinon la mire.
HRESULT FluxVideo::envoyerImage(IUnknown* jeton) {
    const UINT32 l = format_.largeur, h = format_.hauteur;
    const DWORD taille = format_.nv12 ? l * h * 3 / 2 : l * h * 4;
    ComPtr<IMFMediaBuffer> tampon;
    VERIFIER(MFCreateMemoryBuffer(taille, &tampon));
    BYTE* donnees = nullptr;
    VERIFIER(tampon->Lock(&donnees, nullptr, nullptr));

    if (partage_.ouvrir()) {
        partage_.annoncer(format_);  // redit à chaque image : simple, et ne coûte rien
        partage_.compterLecture();
    }
    if (partage_.lireImage(format_, donnees)) {
        numero_ = 0;  // la mire repartira du début
    } else {
        dessinerMire(image_.data(), l, h, numero_++);
        if (format_.nv12)
            bgraVersNv12(image_.data(), l, h, donnees);
        else
            bgraVersRgb32(image_.data(), l, h, donnees);
    }
    tampon->Unlock();
    VERIFIER(tampon->SetCurrentLength(taille));

    ComPtr<IMFSample> echantillon;
    VERIFIER(MFCreateSample(&echantillon));
    VERIFIER(echantillon->AddBuffer(tampon.Get()));
    VERIFIER(echantillon->SetSampleTime(MFGetSystemTime()));
    VERIFIER(echantillon->SetSampleDuration(10'000'000LL / format_.imagesParSeconde));
    if (jeton) VERIFIER(echantillon->SetUnknown(MFSampleExtension_Token, jeton));
    return file_->QueueEventParamUnk(MEMediaSample, GUID_NULL, S_OK, echantillon.Get());
}

// --- IMFMediaEventGenerator : tout passe par la file d'événements ---

IFACEMETHODIMP FluxVideo::BeginGetEvent(IMFAsyncCallback* rappel, IUnknown* etat) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return file_->BeginGetEvent(rappel, etat);
}

IFACEMETHODIMP FluxVideo::EndGetEvent(IMFAsyncResult* resultat, IMFMediaEvent** evenement) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return file_->EndGetEvent(resultat, evenement);
}

IFACEMETHODIMP FluxVideo::GetEvent(DWORD drapeaux, IMFMediaEvent** evenement) {
    ComPtr<IMFMediaEventQueue> file;
    {
        std::lock_guard<std::recursive_mutex> l(verrou_);
        if (ferme_) return MF_E_SHUTDOWN;
        file = file_;
    }
    return file->GetEvent(drapeaux, evenement);  // peut attendre : sans le verrou
}

IFACEMETHODIMP FluxVideo::QueueEvent(MediaEventType type, REFGUID etendu, HRESULT statut, const PROPVARIANT* valeur) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return file_->QueueEventParamVar(type, etendu, statut, valeur);
}

// --- IMFMediaStream ---

IFACEMETHODIMP FluxVideo::GetMediaSource(IMFMediaSource** source) {
    if (!source) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_ || !source_) return MF_E_SHUTDOWN;
    return source_->QueryInterface(IID_PPV_ARGS(source));
}

IFACEMETHODIMP FluxVideo::GetStreamDescriptor(IMFStreamDescriptor** descripteur) {
    if (!descripteur) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    return descripteur_.CopyTo(descripteur);
}

IFACEMETHODIMP FluxVideo::RequestSample(IUnknown* jeton) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    if (etat_ != MF_STREAM_STATE_RUNNING) return MF_E_MEDIA_SOURCE_WRONGSTATE;
    if (demandes_.size() >= 8) demandes_.pop_front();  // ne garde que les plus récentes
    demandes_.emplace_back(jeton);
    signal_.notify_all();
    return S_OK;
}

// --- IMFMediaStream2 ---

IFACEMETHODIMP FluxVideo::SetStreamState(MF_STREAM_STATE etat) {
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    etat_ = etat;
    if (etat != MF_STREAM_STATE_RUNNING) demandes_.clear();
    signal_.notify_all();
    return S_OK;
}

IFACEMETHODIMP FluxVideo::GetStreamState(MF_STREAM_STATE* etat) {
    if (!etat) return E_POINTER;
    std::lock_guard<std::recursive_mutex> l(verrou_);
    if (ferme_) return MF_E_SHUTDOWN;
    *etat = etat_;
    return S_OK;
}

// --- IKsControl ---

IFACEMETHODIMP FluxVideo::KsProperty(PKSPROPERTY, ULONG, LPVOID, ULONG, ULONG*) { return pasDeReglage(); }
IFACEMETHODIMP FluxVideo::KsMethod(PKSMETHOD, ULONG, LPVOID, ULONG, ULONG*) { return pasDeReglage(); }
IFACEMETHODIMP FluxVideo::KsEvent(PKSEVENT, ULONG, LPVOID, ULONG, ULONG*) { return pasDeReglage(); }
