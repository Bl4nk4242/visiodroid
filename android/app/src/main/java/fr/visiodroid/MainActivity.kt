package fr.visiodroid

import android.Manifest
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.content.pm.PackageManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.Range
import android.util.Size
import android.view.Surface
import android.view.TextureView
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.RadioGroup
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.SessionConfig
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import java.io.IOException
import java.net.Inet4Address
import java.net.NetworkInterface
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * L'écran unique de Visiodroid : aperçu caméra, réglages, bouton
 * Démarrer/Arrêter et adresse à taper sur le PC.
 */
class MainActivity : ComponentActivity() {

    companion object {
        /** Port TCP sur lequel le téléphone attend le PC. */
        const val PORT = 4747

        /** Accès au réseau local, obligatoire en Wi-Fi depuis Android 17 (API 37). */
        const val PERMISSION_RESEAU_LOCAL = "android.permission.ACCESS_LOCAL_NETWORK"

        /** Boutons "images par seconde" de l'écran et leur valeur. */
        val BOUTONS_FPS = mapOf(R.id.fps_15 to 15, R.id.fps_30 to 30, R.id.fps_60 to 60)

        /** Boutons "qualité" et la qualité JPEG correspondante (0 à 100). */
        val BOUTONS_QUALITE = mapOf(R.id.qualite_basse to 60, R.id.qualite_normale to 80, R.id.qualite_haute to 92)

        /** Valeur enregistrée pour chaque bouton de réglage (pour retrouver les choix au prochain lancement). */
        val VALEURS_BOUTONS = mapOf(
            R.id.camera_arriere to "arriere", R.id.camera_avant to "avant",
            R.id.res_480 to "480", R.id.res_720 to "720", R.id.res_1080 to "1080",
            R.id.fps_15 to "15", R.id.fps_30 to "30", R.id.fps_60 to "60",
            R.id.qualite_basse to "basse", R.id.qualite_normale to "normale", R.id.qualite_haute to "haute",
            R.id.orientation_paysage to "paysage", R.id.orientation_portrait to "portrait",
            R.id.format_h264 to "h264", R.id.format_jpeg to "jpeg",
        )
        const val FICHIER_REGLAGES = "reglages"
        const val CLE_SON = "son"
        const val CLE_PLANTAGE = "dernier_plantage"

        /** Vrai une fois le journal des plantages en place (une seule fois par lancement). */
        private var journalPlantageInstalle = false
    }

    // Éléments de l'écran
    private lateinit var apercu: PreviewView
    private lateinit var apercuRapide: TextureView
    private lateinit var groupeCamera: RadioGroup
    private lateinit var groupeResolution: RadioGroup
    private lateinit var groupeFps: RadioGroup
    private lateinit var groupeQualite: RadioGroup
    private lateinit var groupeOrientation: RadioGroup
    private lateinit var groupeFormat: RadioGroup
    private lateinit var caseSon: CheckBox
    private lateinit var panneau: ScrollView
    private lateinit var boutonDiffusion: Button
    private lateinit var texteEtat: TextView
    private lateinit var texteAdresse: TextView

    // Caméra et réseau
    private var fournisseurCamera: ProcessCameraProvider? = null
    private var chargementCamera = false
    private val executeurAnalyse: ExecutorService = Executors.newSingleThreadExecutor()
    private var serveur: TcpServer? = null
    private var decouverte: Decouverte? = null // répond au PC qui cherche le téléphone
    private var streamer: Diffuseur? = null // compresse et envoie les images (JPEG ou H.264)
    private var cameraRapide: CameraRapide? = null // à 60 img/s, remplace CameraX pendant la diffusion
    private var relancerCameraRapide = false // la caméra rapide a été arrêtée en quittant l'écran
    private var micro: Micro? = null // son du micro, si « Envoyer le son » est coché
    private var frequenceSon = 0 // fréquence du son envoyé (0 = sans son)

    // Ce que permet la caméra choisie
    private var aCameraAvant = true
    private var fpsDisponibles: Set<Int> = BOUTONS_FPS.values.toSet()

    /** Vrai quand le programme coche lui-même un bouton (évite de relancer la caméra en boucle). */
    private var miseAJourEnCours = false

    // État affiché à l'écran
    private var enDiffusion = false
    private var ipClient: String? = null
    private var statistiques: String? = null   // "Envoi : 1280 × 720, 30 img/s"
    private var noteFps: String? = null        // si les img/s demandées ont dû être changées
    private var messageErreur: String? = null
    private var notePlantage: String? = null   // cause de la dernière fermeture inattendue
    private var noteSon: String? = null        // problème de micro (permission refusée, micro occupé…)

    /** Fenêtres système "Autoriser l'accès à la caméra ?" et "aux appareils à proximité ?". */
    private val demandePermission =
        registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
            if (permissionCameraAccordee()) demarrerCamera()
            rafraichirEcran()
        }

    /** Fenêtre système « Autoriser l'enregistrement audio ? », quand on coche « Envoyer le son ». */
    private val demandeMicro =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { accordee ->
            noteSon = if (accordee) null else getString(R.string.etat_son_refuse)
            rafraichirEcran()
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        installerJournalPlantage()
        setContentView(R.layout.activity_main)

        apercu = findViewById(R.id.apercu)
        apercuRapide = findViewById(R.id.apercu_rapide)
        groupeCamera = findViewById(R.id.groupe_camera)
        groupeResolution = findViewById(R.id.groupe_resolution)
        groupeFps = findViewById(R.id.groupe_fps)
        groupeQualite = findViewById(R.id.groupe_qualite)
        groupeOrientation = findViewById(R.id.groupe_orientation)
        groupeFormat = findViewById(R.id.groupe_format)
        caseSon = findViewById(R.id.case_son)
        panneau = findViewById(R.id.panneau)
        boutonDiffusion = findViewById(R.id.bouton_diffusion)
        texteEtat = findViewById(R.id.texte_etat)
        texteAdresse = findViewById(R.id.texte_adresse)

        // Évite que l'écran passe sous la barre d'état, la barre de navigation
        // ou l'encoche de la caméra.
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.racine)) { vue, marges ->
            val m = marges.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            vue.setPadding(m.left, m.top, m.right, m.bottom)
            WindowInsetsCompat.CONSUMED
        }

        // Retrouve les réglages du dernier lancement (avant d'écouter les changements).
        chargerReglages()
        appliquerOrientation()
        appliquerDisposition()

        // Changer un réglage l'enregistre et relance la caméra
        // (sauf la qualité, utilisée seulement au démarrage de la diffusion).
        for (groupe in listOf(groupeCamera, groupeResolution, groupeFps, groupeQualite, groupeOrientation, groupeFormat)) {
            groupe.setOnCheckedChangeListener { _, _ ->
                if (miseAJourEnCours) return@setOnCheckedChangeListener // changement automatique : ni enregistré ni relancé
                enregistrerReglages()
                when (groupe) {
                    groupeQualite -> {} // utilisée seulement au démarrage de la diffusion
                    groupeOrientation -> appliquerOrientation() // la caméra sera relancée une fois l'écran tourné
                    else -> {
                        noteFps = null
                        lierCamera()
                    }
                }
            }
        }

        // Son : demande l'accès au micro dès qu'on coche la case.
        caseSon.setOnCheckedChangeListener { _, cochee ->
            enregistrerReglages()
            noteSon = null
            if (cochee && !permissionAccordee(Manifest.permission.RECORD_AUDIO)) {
                demandeMicro.launch(Manifest.permission.RECORD_AUDIO)
            }
            rafraichirEcran()
        }

        boutonDiffusion.setOnClickListener {
            when {
                !permissionCameraAccordee() -> redemanderPermission()
                enDiffusion -> arreterDiffusion()
                else -> demarrerDiffusion()
            }
        }

        val manquantes = permissionsManquantes()
        if (manquantes.isNotEmpty()) demandePermission.launch(manquantes)
    }

    /** L'écran a tourné (paysage <-> portrait) : on réorganise l'écran et on relance la caméra. */
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        appliquerDisposition()
        lierCamera()
    }

    /** Bloque l'écran en paysage ou en portrait, selon le choix « Tenue du téléphone ». */
    private fun appliquerOrientation() {
        requestedOrientation = if (groupeOrientation.checkedRadioButtonId == R.id.orientation_portrait) {
            ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        } else {
            ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
        }
    }

    /**
     * Range l'écran selon son orientation réelle : en paysage, aperçu à gauche
     * et réglages à droite ; en portrait, aperçu en haut et réglages en bas.
     */
    private fun appliquerDisposition() {
        val portrait = resources.configuration.orientation == Configuration.ORIENTATION_PORTRAIT
        val racine = findViewById<LinearLayout>(R.id.racine)
        val zoneApercu = findViewById<View>(R.id.zone_apercu)
        val plein = LinearLayout.LayoutParams.MATCH_PARENT
        if (portrait) {
            racine.orientation = LinearLayout.VERTICAL
            zoneApercu.layoutParams = LinearLayout.LayoutParams(plein, 0, 1.2f)
            panneau.layoutParams = LinearLayout.LayoutParams(plein, 0, 1f)
        } else {
            racine.orientation = LinearLayout.HORIZONTAL
            zoneApercu.layoutParams = LinearLayout.LayoutParams(0, plein, 1f)
            panneau.layoutParams = LinearLayout.LayoutParams((280 * resources.displayMetrics.density).toInt(), plein)
        }
    }

    override fun onResume() {
        super.onResume()
        // Au retour des réglages Android, la permission a peut-être été donnée.
        if (permissionCameraAccordee()) demarrerCamera()
        if (relancerCameraRapide) {
            relancerCameraRapide = false
            lierCamera()
        }
        micro?.demarrer() // le micro s'arrête avec la caméra quand l'app passe en arrière-plan
        rafraichirEcran() // l'adresse IP a pu changer (autre Wi-Fi)
    }

    override fun onPause() {
        super.onPause()
        // CameraX s'arrête tout seul quand l'app passe en arrière-plan, pas la caméra rapide.
        cameraRapide?.let {
            it.fermer()
            cameraRapide = null
            relancerCameraRapide = true
        }
        // En arrière-plan, Android coupe le micro : on s'arrête comme la caméra.
        micro?.arreter()
    }

    override fun onDestroy() {
        super.onDestroy()
        micro?.arreter()
        serveur?.arreter()
        decouverte?.arreter()
        streamer?.fermer()
        cameraRapide?.fermer()
        executeurAnalyse.shutdown()
    }

    // ---------------------------------------------------------------------
    // Plantages : si l'application se ferme à cause d'une erreur, la cause
    // est notée et affichée au lancement suivant (utile sans câble ni adb).
    // ---------------------------------------------------------------------

    private fun installerJournalPlantage() {
        val reglages = getSharedPreferences(FICHIER_REGLAGES, MODE_PRIVATE)

        // Plantage lors du lancement précédent ? On l'affiche une fois.
        reglages.getString(CLE_PLANTAGE, null)?.let {
            notePlantage = getString(R.string.etat_plantage, it)
            reglages.edit().remove(CLE_PLANTAGE).apply()
        }

        if (journalPlantageInstalle) return
        journalPlantageInstalle = true
        val gestionnaireAndroid = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, erreur ->
            try {
                // L'erreur et la ligne de notre code où elle est survenue.
                val ligne = erreur.stackTrace.firstOrNull { it.className.startsWith("fr.visiodroid") }
                val texte = if (ligne != null) "$erreur\n(${ligne.fileName}:${ligne.lineNumber})" else erreur.toString()
                reglages.edit().putString(CLE_PLANTAGE, texte).commit() // commit : écrit tout de suite
            } catch (_: Throwable) {}
            gestionnaireAndroid?.uncaughtException(thread, erreur) // puis Android ferme l'app comme d'habitude
        }
    }

    // ---------------------------------------------------------------------
    // Réglages mémorisés d'un lancement à l'autre
    // ---------------------------------------------------------------------

    private fun groupesReglages() = mapOf(
        "camera" to groupeCamera,
        "resolution" to groupeResolution,
        "fps" to groupeFps,
        "qualite" to groupeQualite,
        "orientation" to groupeOrientation,
        "format" to groupeFormat,
    )

    /** Coche les boutons enregistrés lors du dernier lancement. */
    private fun chargerReglages() {
        val reglages = getSharedPreferences(FICHIER_REGLAGES, MODE_PRIVATE)
        for ((cle, groupe) in groupesReglages()) {
            val valeur = reglages.getString(cle, null) ?: continue
            val idBouton = VALEURS_BOUTONS.entries.firstOrNull { it.value == valeur }?.key ?: continue
            groupe.check(idBouton)
        }
        caseSon.isChecked = reglages.getBoolean(CLE_SON, false)
    }

    /** Enregistre les boutons cochés. */
    private fun enregistrerReglages() {
        val editeur = getSharedPreferences(FICHIER_REGLAGES, MODE_PRIVATE).edit()
        for ((cle, groupe) in groupesReglages()) {
            VALEURS_BOUTONS[groupe.checkedRadioButtonId]?.let { editeur.putString(cle, it) }
        }
        editeur.putBoolean(CLE_SON, caseSon.isChecked)
        editeur.apply()
    }

    // ---------------------------------------------------------------------
    // Permission caméra
    // ---------------------------------------------------------------------

    private fun permissionAccordee(permission: String): Boolean =
        ContextCompat.checkSelfPermission(this, permission) == PackageManager.PERMISSION_GRANTED

    private fun permissionCameraAccordee(): Boolean = permissionAccordee(Manifest.permission.CAMERA)

    /**
     * Permissions à demander : la caméra, et sur Android 17+ l'accès au
     * réseau local (sinon le PC ne peut pas se connecter en Wi-Fi).
     */
    private fun permissionsManquantes(): Array<String> {
        val voulues = mutableListOf(Manifest.permission.CAMERA)
        if (Build.VERSION.SDK_INT >= 37) voulues += PERMISSION_RESEAU_LOCAL
        return voulues.filterNot(::permissionAccordee).toTypedArray()
    }

    /** Redemande la permission, ou ouvre les réglages si Android ne veut plus la redemander. */
    private fun redemanderPermission() {
        if (shouldShowRequestPermissionRationale(Manifest.permission.CAMERA)) {
            demandePermission.launch(permissionsManquantes())
        } else {
            // L'utilisateur a coché "Ne plus demander" : seuls les réglages peuvent la donner.
            val intention = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null))
            startActivity(intention)
        }
    }

    // ---------------------------------------------------------------------
    // Caméra
    // ---------------------------------------------------------------------

    /** Prépare CameraX (une seule fois), puis affiche l'aperçu. */
    private fun demarrerCamera() {
        if (fournisseurCamera != null || chargementCamera) return
        chargementCamera = true
        val futur = ProcessCameraProvider.getInstance(this)
        futur.addListener({
            fournisseurCamera = futur.get()
            chargementCamera = false
            lierCamera()
        }, ContextCompat.getMainExecutor(this))
    }

    /**
     * (Re)branche la caméra choisie : l'aperçu toujours, et l'envoi des
     * images au PC seulement pendant la diffusion.
     */
    private fun lierCamera() {
        val fournisseur = fournisseurCamera ?: return

        // Le téléphone a-t-il une caméra avant ?
        aCameraAvant = try { fournisseur.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA) } catch (e: Exception) { false }
        val selecteur = if (groupeCamera.checkedRadioButtonId == R.id.camera_avant && aCameraAvant) {
            CameraSelector.DEFAULT_FRONT_CAMERA
        } else {
            CameraSelector.DEFAULT_BACK_CAMERA
        }

        // Aperçu à l'écran
        val previsualisation = Preview.Builder().build()
        previsualisation.setSurfaceProvider(apercu.surfaceProvider)

        // Envoi des images au PC, à la résolution choisie
        val analyse = ImageAnalysis.Builder()
            .setResolutionSelector(selecteurResolution())
            // Si l'envoi est trop lent, on garde seulement l'image la plus récente.
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            // H.264 : format YUV, celui qu'attend l'encodeur vidéo. JPEG : pixels RGBA.
            .setOutputImageFormat(
                if (formatChoisi() == TcpServer.FORMAT_H264) ImageAnalysis.OUTPUT_IMAGE_FORMAT_YUV_420_888
                else ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888
            )
            // CameraX redresse lui-même les images (paysage ou portrait selon la tenue du téléphone).
            .setOutputImageRotationEnabled(true)
            .build()

        // Plages d'images/seconde possibles avec cette caméra ET cette résolution,
        // ex. [15-30], [30-30], [60-60]. (Le 60 img/s n'existe souvent qu'en 720p.)
        val plagesCamera: List<Range<Int>> = try {
            fournisseur.getCameraInfo(selecteur)
                .getSupportedFrameRateRanges(SessionConfig(listOf(previsualisation, analyse)))
                .toList()
        } catch (e: Exception) {
            emptyList()
        }
        fpsDisponibles = if (plagesCamera.isEmpty()) {
            setOf(15, 30) // caméra muette sur ses capacités : on laisse choisir les valeurs courantes
        } else {
            BOUTONS_FPS.values.filter { plagePourFps(plagesCamera, it) != null }.toSet()
        }

        // 60 img/s : seulement par le mode « haute vitesse » de la caméra, et en H.264.
        val rapide = reglageRapide(selecteur)
        val note60 = rapide != null && 60 !in fpsDisponibles && formatChoisi() != TcpServer.FORMAT_H264
        if (rapide != null && formatChoisi() == TcpServer.FORMAT_H264) fpsDisponibles = fpsDisponibles + 60
        val plage = plageFpsChoisie(plagesCamera)
        if (note60 && noteFps != null) noteFps = getString(R.string.etat_60_h264)

        fournisseur.unbindAll()
        streamer?.fermer() // l'ancien streamer et ses threads ne servent plus
        streamer = null
        cameraRapide?.fermer()
        cameraRapide = null

        val srv = serveur
        val diffusionRapide = enDiffusion && srv != null && rapide != null &&
            BOUTONS_FPS[groupeFps.checkedRadioButtonId] == 60 && 60 in fpsDisponibles
        apercu.visibility = if (diffusionRapide) View.GONE else View.VISIBLE
        apercuRapide.visibility = if (diffusionRapide) View.VISIBLE else View.GONE
        srv?.quartsDeTour = if (diffusionRapide) rapide!!.quartsDeTour else 0
        if (diffusionRapide) {
            demarrerCameraRapide(srv!!, rapide!!)
            rafraichirEcran()
            return
        }

        try {
            val casUtilisation = if (enDiffusion && srv != null) {
                val nouveauStreamer: Diffuseur = if (formatChoisi() == TcpServer.FORMAT_H264) {
                    // Cadence : celle demandée à la caméra.
                    EncodeurH264(srv, niveauQualite(), plage?.upper ?: 30, ::afficherStatistiques)
                } else {
                    CameraStreamer(srv, BOUTONS_QUALITE[groupeQualite.checkedRadioButtonId] ?: 80, ::afficherStatistiques)
                }
                streamer = nouveauStreamer
                analyse.setAnalyzer(executeurAnalyse, nouveauStreamer)
                listOf(previsualisation, analyse)
            } else {
                listOf(previsualisation) // hors diffusion : seulement l'aperçu
            }

            val configuration = SessionConfig.Builder(casUtilisation)
            if (plage != null) configuration.setFrameRateRange(plage)
            fournisseur.bindToLifecycle(this, selecteur, configuration.build())
            messageErreur = null
        } catch (e: Exception) {
            messageErreur = getString(R.string.etat_erreur_camera, e.message)
        }
        rafraichirEcran()
    }

    /** Réglages de la caméra « haute vitesse » (60 img/s). */
    private class ReglageRapide(
        val idCamera: String,
        val taille: Size,
        val plages: List<Range<Int>>,
        val rotationEcran: Int,
        val quartsDeTour: Int,
    )

    /**
     * La caméra choisie sait-elle filmer à 60 img/s (au moins) à la résolution
     * choisie, en mode haute vitesse ? Renvoie ses réglages, ou null.
     */
    @androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
    private fun reglageRapide(selecteur: CameraSelector): ReglageRapide? = try {
        val id = Camera2CameraInfo.from(fournisseurCamera!!.getCameraInfo(selecteur)).cameraId
        val caracteristiques = (getSystemService(CAMERA_SERVICE) as CameraManager).getCameraCharacteristics(id)
        val hauteur = when (groupeResolution.checkedRadioButtonId) {
            R.id.res_480 -> 480
            R.id.res_1080 -> 1080
            else -> 720
        }
        val taille = CameraRapide.tailleRapide(caracteristiques, hauteur)
        val plages = taille?.let { CameraRapide.plagesPour(caracteristiques, it, 60) }.orEmpty()
        if (taille == null || plages.isEmpty()) {
            null
        } else {
            val rotationEcran = when (ContextCompat.getDisplayOrDefault(this).rotation) {
                Surface.ROTATION_90 -> 90
                Surface.ROTATION_180 -> 180
                Surface.ROTATION_270 -> 270
                else -> 0
            }
            ReglageRapide(id, taille, plages, rotationEcran, CameraRapide.quartsDeTour(caracteristiques, rotationEcran))
        }
    } catch (e: Exception) {
        null
    }

    /** Diffusion à 60 img/s : la caméra rapide remplace CameraX. */
    private fun demarrerCameraRapide(srv: TcpServer, reglage: ReglageRapide) {
        val encodeur = EncodeurH264(srv, niveauQualite(), 60, ::afficherStatistiques)
        val camera = CameraRapide(
            this, reglage.idCamera, reglage.taille, reglage.plages, reglage.rotationEcran,
            apercuRapide, encodeur, 60,
        ) { raison ->
            runOnUiThread {
                messageErreur = getString(R.string.etat_erreur_rapide, raison)
                rafraichirEcran()
            }
        }
        encodeur.surTropDImages = camera::passerAuRelais
        cameraRapide = camera
        messageErreur = null
        camera.demarrer()
    }

    /** Qualité choisie : 0 = basse, 1 = normale, 2 = haute. */
    private fun niveauQualite(): Int =
        listOf(R.id.qualite_basse, R.id.qualite_normale, R.id.qualite_haute)
            .indexOf(groupeQualite.checkedRadioButtonId).coerceAtLeast(0)

    /** Appelé par l'encodeur environ chaque seconde (depuis un thread secondaire). */
    private fun afficherStatistiques(largeur: Int, hauteur: Int, imagesParSeconde: Int) {
        runOnUiThread {
            statistiques = getString(R.string.etat_envoi, largeur, hauteur, imagesParSeconde)
            rafraichirEcran()
        }
    }

    /**
     * Renvoie la plage d'images/seconde à demander à la caméra pour le choix
     * de l'utilisateur. Si ce choix n'est pas possible avec cette caméra, coche
     * la valeur possible la plus proche et l'explique à l'écran.
     */
    private fun plageFpsChoisie(plagesCamera: List<Range<Int>>): Range<Int>? {
        val demande = BOUTONS_FPS[groupeFps.checkedRadioButtonId] ?: 30
        if (demande in fpsDisponibles) return plagePourFps(plagesCamera, demande)

        // Valeur possible la plus proche de celle demandée.
        val remplacement = fpsDisponibles.minByOrNull { kotlin.math.abs(it - demande) }
            ?: return null // caméra inconnue : on laisse Android choisir
        miseAJourEnCours = true
        groupeFps.check(BOUTONS_FPS.entries.first { it.value == remplacement }.key)
        miseAJourEnCours = false
        noteFps = getString(R.string.etat_fps_ajuste, demande, remplacement)
        return plagePourFps(plagesCamera, remplacement)
    }

    /**
     * Cherche, parmi les plages de la caméra, celle qui convient pour `fps`
     * images/seconde : de préférence une plage fixe [fps-fps] (débit régulier),
     * sinon une plage qui monte jusqu'à fps (ex. [15-30] pour 30 : la caméra
     * ralentit un peu si la pièce est sombre). Renvoie null si aucune.
     */
    private fun plagePourFps(plages: List<Range<Int>>, fps: Int): Range<Int>? =
        plages.firstOrNull { it.lower == fps && it.upper == fps }
            ?: plages.filter { it.upper == fps }.maxByOrNull { it.lower }

    /** Format choisi : vidéo H.264 ou images JPEG. */
    private fun formatChoisi(): Int =
        if (groupeFormat.checkedRadioButtonId == R.id.format_jpeg) TcpServer.FORMAT_JPEG else TcpServer.FORMAT_H264

    /** Taille d'image demandée à la caméra (format 16:9, la plus proche possible). */
    private fun selecteurResolution(): ResolutionSelector {
        val taille = when (groupeResolution.checkedRadioButtonId) {
            R.id.res_480 -> Size(854, 480)
            R.id.res_1080 -> Size(1920, 1080)
            else -> Size(1280, 720)
        }
        return ResolutionSelector.Builder()
            .setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY)
            .setResolutionStrategy(ResolutionStrategy(taille, ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER))
            .build()
    }

    // ---------------------------------------------------------------------
    // Diffusion
    // ---------------------------------------------------------------------

    private fun demarrerDiffusion() {
        // Sans l'accès au réseau local (Android 17+), seul l'USB fonctionne :
        // on le redemande, sans bloquer la diffusion.
        val manquantes = permissionsManquantes()
        if (manquantes.isNotEmpty()) demandePermission.launch(manquantes)

        // Son : seulement si la case est cochée et le micro autorisé.
        val avecSon = caseSon.isChecked && permissionAccordee(Manifest.permission.RECORD_AUDIO)
        noteSon = if (caseSon.isChecked && !avecSon) getString(R.string.etat_son_refuse) else null
        frequenceSon = if (avecSon) Micro.frequenceDisponible() else 0

        val nouveauServeur = TcpServer(PORT, formatChoisi(), frequenceSon) { ip ->
            runOnUiThread {
                ipClient = ip
                if (ip == null) statistiques = null
                rafraichirEcran()
            }
        }
        try {
            nouveauServeur.demarrer()
        } catch (e: IOException) {
            messageErreur = getString(R.string.etat_port_occupe, PORT)
            rafraichirEcran()
            return
        }
        serveur = nouveauServeur
        decouverte = Decouverte(this, PORT).also { it.demarrer() } // le PC peut trouver le téléphone seul
        if (avecSon) {
            micro = Micro(nouveauServeur, frequenceSon) { raison ->
                runOnUiThread {
                    noteSon = getString(R.string.etat_erreur_micro, raison)
                    rafraichirEcran()
                }
            }.also { it.demarrer() }
        }
        enDiffusion = true
        statistiques = null
        notePlantage = null // message vu : on le retire
        // Garde l'écran allumé pendant la diffusion.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        lierCamera()
    }

    private fun arreterDiffusion() {
        micro?.arreter()
        micro = null
        frequenceSon = 0
        serveur?.arreter()
        serveur = null
        decouverte?.arreter()
        decouverte = null
        enDiffusion = false
        ipClient = null
        statistiques = null
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        lierCamera() // garde seulement l'aperçu
    }

    // ---------------------------------------------------------------------
    // Affichage
    // ---------------------------------------------------------------------

    /** Met à jour textes et boutons selon l'état actuel. */
    private fun rafraichirEcran() {
        val permission = permissionCameraAccordee()

        boutonDiffusion.text = getString(
            when {
                !permission -> R.string.bouton_autoriser
                enDiffusion -> R.string.bouton_arreter
                else -> R.string.bouton_demarrer
            }
        )

        // Pas de changement de réglage pendant la diffusion (plus simple et plus sûr),
        // et les choix impossibles avec cette caméra sont grisés.
        findViewById<TextView>(R.id.camera_arriere).isEnabled = !enDiffusion
        findViewById<TextView>(R.id.camera_avant).isEnabled = !enDiffusion && aCameraAvant
        for (groupe in listOf(groupeResolution, groupeQualite, groupeOrientation, groupeFormat)) {
            for (i in 0 until groupe.childCount) {
                groupe.getChildAt(i).isEnabled = !enDiffusion
            }
        }
        caseSon.isEnabled = !enDiffusion
        for ((idBouton, fps) in BOUTONS_FPS) {
            findViewById<TextView>(idBouton).isEnabled = !enDiffusion && fps in fpsDisponibles
        }

        val ip = ipClient
        val etat = when {
            messageErreur != null -> messageErreur
            !permission -> getString(R.string.etat_permission)
            !enDiffusion -> getString(R.string.etat_pret)
            ip == null -> getString(R.string.etat_attente)
            else -> {
                val connexion = if (ip == "127.0.0.1") getString(R.string.etat_connecte_usb)
                                else getString(R.string.etat_connecte_wifi, ip)
                if (statistiques != null) connexion + "\n" + statistiques else connexion
            }
        }
        var texte = if (noteFps != null && messageErreur == null) etat + "\n" + noteFps else etat
        // Son : problème éventuel, sinon ce qui est envoyé (pendant la diffusion).
        val ligneSon = noteSon ?: when {
            !enDiffusion || frequenceSon == 0 -> null
            ip != null -> getString(R.string.etat_son, if (frequenceSon == 44100) "44,1" else "${frequenceSon / 1000}")
            else -> getString(R.string.etat_son_ancien_pc)
        }
        if (ligneSon != null) texte += "\n" + ligneSon
        notePlantage?.let { texte = it + "\n\n" + texte }
        texteEtat.text = texte

        val ipWifi = adresseIpLocale()
        val ligneWifi = if (ipWifi != null) getString(R.string.adresse_wifi, "$ipWifi:$PORT")
                        else getString(R.string.adresse_wifi_absente)
        texteAdresse.text = ligneWifi + "\n" + getString(R.string.adresse_usb, PORT) + "\n\n" +
            getString(R.string.version_app, versionApp())
    }

    /** Numéro de version de l'app (le même que celui du programme PC et de la release). */
    private fun versionApp(): String = try {
        packageManager.getPackageInfo(packageName, 0).versionName ?: "?"
    } catch (e: Exception) {
        "?"
    }

    /**
     * Cherche l'adresse IP du téléphone sur le réseau local (Wi-Fi, ou point
     * d'accès si le téléphone partage sa connexion). Renvoie null si aucune.
     */
    private fun adresseIpLocale(): String? {
        val candidates = mutableListOf<Pair<String, String>>() // (nom de l'interface, IP)
        try {
            for (interfaceReseau in NetworkInterface.getNetworkInterfaces()) {
                if (!interfaceReseau.isUp || interfaceReseau.isLoopback) continue
                for (adresse in interfaceReseau.inetAddresses) {
                    if (adresse is Inet4Address && adresse.isSiteLocalAddress) {
                        candidates.add(interfaceReseau.name to (adresse.hostAddress ?: continue))
                    }
                }
            }
        } catch (e: Exception) {
            return null
        }
        // On préfère le Wi-Fi ("wlan…") ou le point d'accès ("ap…", "swlan…").
        val prefere = candidates.firstOrNull { (nom, _) ->
            nom.startsWith("wlan") || nom.startsWith("ap") || nom.startsWith("swlan")
        }
        return (prefere ?: candidates.firstOrNull())?.second
    }
}
