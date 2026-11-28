package fr.visiodroid

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.graphics.RectF
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraConstrainedHighSpeedCaptureSession
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.hardware.camera2.TotalCaptureResult
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.hardware.HardwareBuffer
import android.media.ImageReader
import android.media.ImageWriter
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.util.Range
import android.util.Size
import android.view.Surface
import android.view.TextureView
import kotlin.math.abs
import kotlin.math.min

/**
 * La caméra en mode « haute vitesse », pour envoyer 60 images/s.
 *
 * Pourquoi un mode à part ? En mode normal, la plupart des téléphones
 * plafonnent à 30 img/s. Le mode haute vitesse (celui des ralentis) filme à
 * 120 img/s, mais avec des règles strictes : deux destinations seulement
 * (l'aperçu à l'écran et l'encodeur vidéo), à la même taille, et pas
 * d'analyse d'images. CameraX ne sait pas le brancher sur notre encodeur :
 * on passe donc directement par Camera2, l'outil caméra de base d'Android.
 *
 * Les images de la caméra passent par un petit relais qui n'en transmet
 * qu'une sur deux à l'encodeur H.264 (60 img/s). Les images sortent du capteur sans être
 * tournées : c'est le PC qui les redresse (TcpServer.quartsDeTour).
 *
 * @param idCamera identifiant Camera2 de la caméra (« 0 », « 1 »…)
 * @param taille taille des images (une des tailles « haute vitesse »)
 * @param plages plages d'images/s à essayer dans l'ordre, ex. [60-120] puis [120-120]
 * @param rotationEcran rotation de l'écran en degrés (0 = portrait, 90 = paysage…)
 * @param apercu la vue où afficher l'aperçu
 * @param surErreur appelé (depuis un thread secondaire) si la caméra ne peut pas démarrer
 */
class CameraRapide(
    contexte: Context,
    private val idCamera: String,
    private val taille: Size,
    private val plages: List<Range<Int>>,
    private val rotationEcran: Int,
    private val apercu: TextureView,
    private val encodeur: EncodeurH264,
    private val imagesParSeconde: Int,
    private val surErreur: (String) -> Unit,
) {
    companion object {
        private const val JOURNAL = "Visiodroid"

        /**
         * Taille « haute vitesse » au format 16:9 et de hauteur `hauteur`
         * (ex. 1280x720), ou null si la caméra n'en a pas.
         */
        fun tailleRapide(caracteristiques: CameraCharacteristics, hauteur: Int): Size? {
            // En dessous d'Android 10, l'encodeur ne sait pas jeter les images en trop.
            if (Build.VERSION.SDK_INT < 29) return null
            val capacites = caracteristiques.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES) ?: return null
            if (CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_CONSTRAINED_HIGH_SPEED_VIDEO !in capacites) return null
            val tailles = caracteristiques.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
                ?.highSpeedVideoSizes ?: return null
            return tailles.firstOrNull { it.height == hauteur && it.width * 9 == it.height * 16 }
        }

        /**
         * Plages d'images/s à essayer, dans l'ordre, pour obtenir `fps` img/s à
         * cette taille (liste vide si impossible).
         *
         * D'abord [60-120] si la caméra la propose (Redmi) : dans une pièce
         * sombre, le capteur peut ralentir jusqu'à 60 img/s et poser plus
         * longtemps, d'où une image plus claire. Puis une cadence fixe, ex.
         * [120-120], acceptée partout. (Les autres plages variables, ex.
         * [30-120], sont réservées à l'aperçu seul : le Mi 10T les refuse.)
         */
        fun plagesPour(caracteristiques: CameraCharacteristics, taille: Size, fps: Int): List<Range<Int>> {
            val plages = try {
                caracteristiques.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
                    ?.getHighSpeedVideoFpsRangesFor(taille)?.toList()
            } catch (e: IllegalArgumentException) {
                null
            } ?: return emptyList()
            val possibles = plages.filter { it.upper >= fps }
            val variable = possibles.filter { it.lower == fps && it.upper > fps }.minByOrNull { it.upper }
            val fixe = possibles.filter { it.lower == it.upper }.minByOrNull { it.upper }
            return listOfNotNull(variable, fixe)
        }

        /**
         * Quarts de tour (sens des aiguilles d'une montre) pour redresser une
         * image du capteur, selon la tenue du téléphone. Même calcul que CameraX.
         */
        fun quartsDeTour(caracteristiques: CameraCharacteristics, rotationEcran: Int): Int {
            val capteur = caracteristiques.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90
            val avant = caracteristiques.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_FRONT
            val degres = if (avant) (capteur + rotationEcran) % 360 else (capteur - rotationEcran + 360) % 360
            return degres / 90
        }
    }

    private val gestionnaire = contexte.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    private val caracteristiques = gestionnaire.getCameraCharacteristics(idCamera)
    private val orientationCapteur = caracteristiques.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90

    // Réglage automatique de la luminosité (voir reglageLumiere).
    private val compensationMax = caracteristiques.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_RANGE)?.upper ?: 0
    private val compensationMin = caracteristiques.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_RANGE)?.lower ?: 0
    private val demiCran = caracteristiques.get(CameraCharacteristics.CONTROL_AE_COMPENSATION_STEP)
        ?.let { (0.5 / it.toDouble()).toInt().coerceAtLeast(1) } ?: 1 // un demi « IL » (un demi-cran d'exposition)
    @Volatile private var compensation = 0
    private val miniature = Bitmap.createBitmap(48, 48, Bitmap.Config.ARGB_8888)
    private val pixels = IntArray(48 * 48)
    private var zoneImage = RectF(0f, 0f, 1f, 1f) // où est l'image dans l'aperçu (fractions de la vue)

    // Tout ce qui touche à la caméra se passe dans ce thread.
    private val threadCamera = HandlerThread("visiodroid-camera-rapide").apply { start() }
    private val fil = Handler(threadCamera.looper)

    @Volatile private var actif = true
    private var essai = 0                // plage essayée (indice dans plages)
    private val plage get() = plages[essai]
    private var imagesRecues = false     // la caméra a-t-elle déjà livré des images ?
    private var camera: CameraDevice? = null
    private var session: CameraConstrainedHighSpeedCaptureSession? = null
    private var texteApercu: SurfaceTexture? = null
    private var surfaceApercu: Surface? = null
    private var surfaceEncodeur: Surface? = null

    // Relais entre la caméra (120 img/s) et l'encodeur, qui ne transmet
    // qu'une image sur deux. D'habitude inutile : l'encodeur jette lui-même
    // les images en trop (KEY_MAX_FPS_TO_ENCODER), et la caméra dessine
    // directement dedans. Mais celui du Redmi encode tout (120 img/s) : on
    // passe alors au relais (passerAuRelais). Pas d'office, car la caméra du
    // Mi 10T se bloque avec lui. Les images passent sans être copiées.
    private var modeRelais = false
    private var relaisEntree: ImageReader? = null
    private var relaisSortie: ImageWriter? = null
    private var derniereTransmise = 0L // horodatage (ns) de la dernière image transmise
    private var transmises = 0
    private var jetees = 0
    private var debutRelais = 0L
    // Le relais a son propre thread : s'il attend l'encodeur, la caméra continue.
    private val threadRelais = HandlerThread("visiodroid-relais").apply { start() }

    /** Ouvre la caméra dès que la vue d'aperçu est prête (à appeler depuis l'écran). */
    fun demarrer() {
        apercu.surfaceTextureListener = object : TextureView.SurfaceTextureListener {
            override fun onSurfaceTextureAvailable(texture: SurfaceTexture, l: Int, h: Int) = ouvrir(texture)
            override fun onSurfaceTextureSizeChanged(texture: SurfaceTexture, l: Int, h: Int) {
                // La vue a changé de taille : Android remet alors la taille de ses
                // images à celle de la vue. On impose de nouveau celle de la vidéo.
                texture.setDefaultBufferSize(taille.width, taille.height)
                ajusterApercu()
            }
            override fun onSurfaceTextureDestroyed(texture: SurfaceTexture) = true
            override fun onSurfaceTextureUpdated(texture: SurfaceTexture) {}
        }
        apercu.surfaceTexture?.let { ouvrir(it) } // déjà prête ?
        apercu.postDelayed(reglageLumiere, 1000)
    }

    /** Arrête la caméra puis l'encodeur (à appeler depuis l'écran). */
    fun fermer() {
        if (!actif) return
        actif = false
        apercu.surfaceTextureListener = null
        apercu.removeCallbacks(reglageLumiere)
        fil.post {
            try { session?.close() } catch (_: Exception) {}
            try { camera?.close() } catch (_: Exception) {}
            session = null
            camera = null
            surfaceApercu?.release()
            relaisEntree?.close()
            relaisSortie?.close()
            encodeur.fermer() // libère aussi la surface de l'encodeur
            threadCamera.quitSafely()
            threadRelais.quitSafely()
        }
    }

    // ---------------------------------------------------------------------

    @SuppressLint("MissingPermission") // la permission caméra est vérifiée avant d'arriver ici
    private fun ouvrir(texture: SurfaceTexture) {
        if (!actif || surfaceApercu != null) return
        ajusterApercu()
        texteApercu = texture
        surfaceApercu = Surface(texture)
        try {
            surfaceEncodeur = encodeur.creerSurface(taille.width, taille.height)
            gestionnaire.openCamera(idCamera, rappelsCamera, fil)
        } catch (e: Exception) {
            echec("ouverture impossible ($e)")
        }
    }

    /**
     * L'encodeur reçoit trop d'images (il ignore la consigne des 60 img/s) :
     * on intercale le relais entre la caméra et lui. Appelé par l'encodeur.
     */
    fun passerAuRelais() {
        fil.post {
            val appareil = camera
            if (!actif || modeRelais || appareil == null) return@post
            Log.i(JOURNAL, "Caméra rapide : l'encodeur reçoit trop d'images, passage au relais")
            modeRelais = true
            try {
                session?.close()
                session = null
                creerRelais()
                // Encodeur neuf : l'ancien refuse souvent toute image une fois lâché par la caméra.
                surfaceEncodeur = encodeur.nouvelleSurface()
                relaisSortie = ImageWriter.newInstance(surfaceEncodeur!!, 4, ImageFormat.PRIVATE)
                creerSession(appareil)
            } catch (e: Exception) {
                echec("relais impossible ($e)")
            }
        }
    }

    /** Prépare l'entrée du relais (sa sortie vers l'encodeur est branchée plus tard). */
    private fun creerRelais() {
        val entree = ImageReader.newInstance(
            taille.width, taille.height, ImageFormat.PRIVATE, 6, HardwareBuffer.USAGE_VIDEO_ENCODE,
        )
        val intervalle = 1_000_000_000L / imagesParSeconde - 2_000_000L // 2 ms de marge
        entree.setOnImageAvailableListener({ lecteur ->
            val image = try { lecteur.acquireNextImage() } catch (e: IllegalStateException) { null }
                ?: return@setOnImageAvailableListener
            val sortie = relaisSortie
            if (sortie != null && image.timestamp - derniereTransmise >= intervalle) {
                derniereTransmise = image.timestamp
                try {
                    sortie.queueInputImage(image) // transmet (et rend) l'image
                    transmises++
                } catch (e: Exception) {
                    Log.w(JOURNAL, "Relais : $e")
                    image.close()
                }
            } else {
                image.close() // image en trop : jetée
                jetees++
            }
            val maintenant = System.nanoTime()
            if (maintenant - debutRelais > 3_000_000_000L) {
                Log.d(JOURNAL, "Relais : $transmises transmises, $jetees jetées en 3 s")
                transmises = 0; jetees = 0; debutRelais = maintenant
            }
        }, Handler(threadRelais.looper))
        relaisEntree = entree
    }

    /** Destination des images vidéo de la caméra : l'encodeur, ou le relais. */
    private fun sortieVideo(): Surface = if (modeRelais) relaisEntree!!.surface else surfaceEncodeur!!

    /**
     * Crée la session « haute vitesse » : l'aperçu et la vidéo. La requête est
     * donnée dès la création (« paramètres de session ») : sinon certaines
     * caméras (Mi 10T) se reconfigurent à la première image et la refusent.
     */
    private fun creerSession(appareil: CameraDevice) {
        // Même taille que la vidéo (obligatoire en haute vitesse). Redit ici car
        // la vue peut avoir changé de taille depuis (Redmi en portrait).
        texteApercu?.setDefaultBufferSize(taille.width, taille.height)
        val sorties = listOf(OutputConfiguration(surfaceApercu!!), OutputConfiguration(sortieVideo()))
        val configuration = SessionConfiguration(
            SessionConfiguration.SESSION_HIGH_SPEED, sorties, { fil.post(it) }, rappelsSession,
        )
        configuration.sessionParameters = requete(appareil)
        appareil.createCaptureSession(configuration)
    }

    @SuppressLint("MissingPermission")
    private fun rouvrir() {
        if (!actif) return
        try {
            gestionnaire.openCamera(idCamera, rappelsCamera, fil)
        } catch (e: Exception) {
            echec("ouverture impossible ($e)")
        }
    }

    private val rappelsCamera = object : CameraDevice.StateCallback() {
        override fun onOpened(appareil: CameraDevice) {
            if (!actif) { appareil.close(); return }
            camera = appareil
            try {
                creerSession(appareil)
            } catch (e: Exception) {
                echec("mode haute vitesse refusé ($e)")
            }
        }

        override fun onDisconnected(appareil: CameraDevice) {
            appareil.close()
            if (camera == appareil) camera = null
        }

        override fun onError(appareil: CameraDevice, erreur: Int) {
            appareil.close()
            if (camera == appareil) camera = null
            echec("erreur $erreur")
        }
    }

    private val rappelsSession = object : CameraCaptureSession.StateCallback() {
        override fun onConfigured(nouvelle: CameraCaptureSession) {
            if (!actif) { nouvelle.close(); return }
            session = nouvelle as CameraConstrainedHighSpeedCaptureSession
            Log.i(JOURNAL, "Caméra rapide $idCamera : ${taille.width}x${taille.height}, capteur ${plage.lower}-${plage.upper} img/s" +
                if (modeRelais) ", avec relais" else "")
            lancerFlux()
        }

        override fun onConfigureFailed(nouvelle: CameraCaptureSession) {
            echec("réglages refusés par la caméra")
        }
    }

    /**
     * Lance le flux d'images vers l'aperçu et l'encodeur. (Toujours les deux :
     * certains téléphones, comme le Mi 10T, refusent en haute vitesse un flux
     * vers l'aperçu seul. Sans PC connecté, la vidéo est simplement jetée.)
     */
    private fun lancerFlux() {
        val s = session ?: return
        try {
            // Le mode haute vitesse envoie ses demandes par paquets (createHighSpeedRequestList).
            s.setRepeatingBurst(s.createHighSpeedRequestList(requete(s.device)), suiviExposition, fil)
        } catch (e: Exception) {
            echec("flux refusé ($e)")
        }
    }

    private var dernierSuivi = 0L

    /** Note dans le journal, toutes les 3 s, le réglage d'exposition choisi par la caméra. */
    private val suiviExposition = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, resultat: TotalCaptureResult) {
            imagesRecues = true
            val maintenant = System.nanoTime()
            if (maintenant - dernierSuivi < 3_000_000_000L) return
            dernierSuivi = maintenant
            Log.d(JOURNAL, "Caméra rapide : pose ${resultat.get(CaptureResult.SENSOR_EXPOSURE_TIME)?.div(1000)} µs, " +
                "ISO ${resultat.get(CaptureResult.SENSOR_SENSITIVITY)}, AE ${resultat.get(CaptureResult.CONTROL_AE_STATE)}, " +
                "plage ${resultat.get(CaptureResult.CONTROL_AE_TARGET_FPS_RANGE)}, correction $compensation")
        }
    }

    /** La demande d'images : vers l'aperçu et l'encodeur, à la cadence voulue. */
    private fun requete(appareil: CameraDevice): CaptureRequest =
        appareil.createCaptureRequest(CameraDevice.TEMPLATE_RECORD).apply {
            addTarget(surfaceApercu!!)
            addTarget(sortieVideo())
            set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, plage)
            set(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION, compensation)
        }.build()

    /**
     * Réglage automatique de la luminosité, deux fois par seconde.
     *
     * En mode haute vitesse, chaque image dispose de peu de lumière (1/120 s),
     * et l'exposition automatique de certains téléphones (Mi 10T) se contente
     * alors d'une image très sombre. On mesure donc nous-mêmes la clarté de
     * l'aperçu, et on corrige l'exposition (comme le réglage +/- d'un appareil
     * photo) : plus fort si l'image est sombre, moins si elle est trop claire.
     */
    private val reglageLumiere = object : Runnable {
        override fun run() {
            if (!actif) return
            apercu.postDelayed(this, 500)
            if (!imagesRecues || !apercu.isAvailable) return
            val clarte = clarteApercu() ?: return
            val voulue = when {
                clarte < 85 -> compensation + demiCran    // trop sombre
                clarte > 140 -> compensation - demiCran   // trop clair
                else -> compensation
            }.coerceIn(maxOf(compensationMin, -2 * demiCran), compensationMax)
            if (voulue != compensation) {
                compensation = voulue
                Log.d(JOURNAL, "Caméra rapide : clarté $clarte, correction d'exposition $voulue")
                fil.post { lancerFlux() }
            }
        }
    }

    /** Clarté moyenne de l'image affichée (0 = noir, 255 = blanc), ou null. */
    private fun clarteApercu(): Int? {
        val image = apercu.getBitmap(miniature) ?: return null // l'aperçu, réduit à 48 x 48
        image.getPixels(pixels, 0, 48, 0, 0, 48, 48)
        var somme = 0L
        var nombre = 0
        // Seulement la zone de l'image (pas les bandes noires autour).
        for (y in (zoneImage.top * 48).toInt() until (zoneImage.bottom * 48).toInt().coerceAtMost(48)) {
            for (x in (zoneImage.left * 48).toInt() until (zoneImage.right * 48).toInt().coerceAtMost(48)) {
                val p = pixels[y * 48 + x]
                somme += (299 * Color.red(p) + 587 * Color.green(p) + 114 * Color.blue(p)) / 1000
                nombre++
            }
        }
        return if (nombre == 0) null else (somme / nombre).toInt()
    }

    private fun echec(raison: String) {
        Log.w(JOURNAL, "Caméra rapide : $raison")
        // Refusée avant la première image ? On réessaie avec la plage suivante.
        if (actif && !imagesRecues && essai < plages.lastIndex) {
            essai++
            Log.i(JOURNAL, "Caméra rapide : nouvel essai avec ${plage.lower}-${plage.upper} img/s")
            try { session?.close() } catch (_: Exception) {}
            try { camera?.close() } catch (_: Exception) {}
            session = null
            camera = null
            fil.postDelayed({ rouvrir() }, 300) // laisse la caméra se fermer
            return
        }
        if (actif) surErreur(raison)
    }

    /**
     * Cadre l'aperçu : Android tourne déjà l'image comme si le téléphone
     * était tenu droit, mais l'étire sur toute la vue. On remet les bonnes
     * proportions, on compense la tenue du téléphone, et on l'affiche en
     * entier (comme l'image reçue par le PC).
     */
    private fun ajusterApercu() {
        apercu.post {
            val vl = apercu.width.toFloat()
            val vh = apercu.height.toFloat()
            if (vl == 0f || vh == 0f) return@post
            // Taille de l'image une fois tournée « téléphone tenu droit ».
            val droit = orientationCapteur % 180 == 90
            val il = (if (droit) taille.height else taille.width).toFloat()
            val ih = (if (droit) taille.width else taille.height).toFloat()
            val cx = vl / 2
            val cy = vh / 2
            val m = Matrix()
            m.setScale(il / vl, ih / vh, cx, cy)           // annule l'étirement
            m.postRotate(-rotationEcran.toFloat(), cx, cy)  // compense la tenue du téléphone
            val tourne = rotationEcran % 180 == 90
            val dl = if (tourne) ih else il
            val dh = if (tourne) il else ih
            val echelle = min(vl / dl, vh / dh)              // l'image entière, la plus grande possible
            m.postScale(echelle, echelle, cx, cy)
            apercu.setTransform(m)
            // Zone occupée par l'image, en fractions de la vue (avec une petite marge).
            val fl = dl * echelle / vl
            val fh = dh * echelle / vh
            zoneImage = RectF(0.5f - fl / 2 + 0.02f, 0.5f - fh / 2 + 0.02f, 0.5f + fl / 2 - 0.02f, 0.5f + fh / 2 - 0.02f)
        }
    }
}
