package fr.visiodroid

import android.graphics.Bitmap
import android.graphics.Matrix
import android.graphics.PixelFormat
import android.util.Log
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.Semaphore

/**
 * Reçoit chaque image de la caméra (via CameraX), la compresse en JPEG
 * et la confie au serveur TCP pour l'envoyer au PC.
 *
 * Organisation, pour tenir 30 images/s même en 1080p :
 *   1. thread de CameraX  : copie les pixels de l'image (≈ 4 ms) puis la relâche ;
 *   2. 2 threads « JPEG » : compressent EN MÊME TEMPS deux images différentes
 *      (la compression, ≈ 25 ms en 1080p, est l'étape la plus lente) ;
 *   3. 1 thread « envoi » : envoie les images au PC, toujours dans l'ordre.
 * Au plus IMAGES_EN_COURS images sont en route : au-delà (réseau ou téléphone
 * trop lents), les nouvelles images sont sautées pour que le flux reste en direct.
 *
 * Appeler fermer() quand on n'en a plus besoin (libère les threads).
 *
 * @param serveur le serveur qui envoie les images au PC
 * @param qualiteJpeg qualité de compression, de 0 (très compressé) à 100
 * @param surStatistiques appelé environ une fois par seconde avec la taille des
 *        images et le nombre d'images réellement envoyées par seconde
 *        (depuis un thread secondaire)
 */
class CameraStreamer(
    private val serveur: TcpServer,
    private val qualiteJpeg: Int = 80,
    private val surStatistiques: (largeur: Int, hauteur: Int, imagesParSeconde: Int) -> Unit,
) : ImageAnalysis.Analyzer {

    private companion object {
        const val IMAGES_EN_COURS = 3   // images copiées mais pas encore envoyées
        const val THREADS_JPEG = 2      // compressions en parallèle
        const val BITMAPS_GARDES = IMAGES_EN_COURS + 1 // taille maximale de la réserve de Bitmaps
    }

    /** Pixels copiés depuis la caméra ; `reutilisable` : le Bitmap peut retourner dans la réserve. */
    private class Copie(val bitmap: Bitmap, val reutilisable: Boolean)

    /** Une image compressée, prête à partir, avec ses temps de traitement. */
    private class ImageJpeg(
        val jpeg: ByteArrayOutputStream,
        val largeur: Int,
        val hauteur: Int,
        val conversionNs: Long,
        val compressionNs: Long,
    )

    private val compresseurs = Executors.newFixedThreadPool(THREADS_JPEG)
    private val expediteur = Executors.newSingleThreadExecutor()
    private val placesLibres = Semaphore(IMAGES_EN_COURS)

    // Bitmaps réutilisés d'une image à l'autre : en créer un nouveau de
    // plusieurs Mo, 30 fois par seconde, occupe inutilement le ramasse-miettes
    // d'Android et peut faire saccader le flux.
    private val bitmapsLibres = ConcurrentLinkedQueue<Bitmap>()

    // Statistiques (utilisées seulement par le thread d'envoi).
    private var imagesComptees = 0
    private var debutComptage = System.nanoTime()
    private var tempsConversionNs = 0L
    private var tempsCompressionNs = 0L
    private var tempsEnvoiNs = 0L
    private var imagesMesurees = 0
    private var imagesSautees = 0
    private var formatNote = false

    override fun analyze(image: ImageProxy) {
        try {
            // Personne ne regarde : inutile de compresser l'image.
            if (!serveur.clientConnecte) return

            // Trop d'images déjà en route : on saute celle-ci (le flux reste en direct).
            if (!placesLibres.tryAcquire()) {
                imagesSautees++
                return
            }

            try {
                // 1. Copie les pixels dans un Bitmap (l'image est déjà redressée par CameraX).
                val t0 = System.nanoTime()
                val copie = versBitmap(image)
                val bitmap = copie.bitmap
                val conversionNs = System.nanoTime() - t0

                // 2. Compression dans un des threads « JPEG », sans attendre la fin.
                val futur: Future<ImageJpeg> = compresseurs.submit<ImageJpeg> {
                    val t1 = System.nanoTime()
                    val jpeg = ByteArrayOutputStream(256 * 1024)
                    bitmap.compress(Bitmap.CompressFormat.JPEG, qualiteJpeg, jpeg)
                    val resultat = ImageJpeg(jpeg, bitmap.width, bitmap.height, conversionNs, System.nanoTime() - t1)
                    // Le Bitmap peut resservir, mais la réserve reste petite : sans
                    // cette limite, elle grossirait de plusieurs Mo par image jusqu'à
                    // remplir la mémoire du téléphone (et Android fermerait l'app).
                    if (copie.reutilisable && bitmapsLibres.size < BITMAPS_GARDES) bitmapsLibres.add(bitmap)
                    resultat
                }

                // 3. Envoi par le thread « envoi », dans l'ordre d'arrivée des images.
                expediteur.execute {
                    try {
                        envoyer(futur.get())
                    } catch (e: Throwable) {
                        // fermeture en cours, ou erreur de compression : on passe
                        // (une erreur ici ne doit jamais fermer l'application)
                    } finally {
                        placesLibres.release()
                    }
                }
            } catch (e: Throwable) {
                // Une image ratée ne doit pas fermer l'application : on la saute.
                placesLibres.release() // l'image n'ira pas plus loin : on libère sa place
                if (e is OutOfMemoryError) bitmapsLibres.clear() // rend de la mémoire au téléphone
                if (e !is java.util.concurrent.RejectedExecutionException) { // (sinon : fermeture en cours)
                    Log.w("Visiodroid", "Image sautée après une erreur : $e")
                }
            }
        } finally {
            // Indispensable : rend l'image à CameraX pour recevoir la suivante.
            image.close()
        }
    }

    /** Arrête les threads (les images en route sont abandonnées). */
    fun fermer() {
        compresseurs.shutdownNow()
        expediteur.shutdownNow()
    }

    /** Envoie une image au PC et tient les statistiques à jour (thread d'envoi). */
    private fun envoyer(image: ImageJpeg) {
        val t2 = System.nanoTime()
        serveur.envoyerImage(image.jpeg)
        val envoiNs = System.nanoTime() - t2

        // Après une pause (aucun PC pendant un moment), on repart de zéro.
        if (t2 - debutComptage > 3_000_000_000L) {
            imagesComptees = 0
            debutComptage = t2
        }
        imagesComptees++
        val ecouleNs = System.nanoTime() - debutComptage
        if (ecouleNs >= 1_000_000_000L) {
            surStatistiques(image.largeur, image.hauteur, (imagesComptees * 1_000_000_000L / ecouleNs).toInt())
            imagesComptees = 0
            debutComptage = System.nanoTime()
        }
        mesurer(image, envoiNs)
    }

    /**
     * Copie les pixels de la caméra dans un Bitmap libre (ou en crée un).
     * Si CameraX n'a pas pu redresser l'image, on la tourne ici (cas de secours).
     */
    private fun versBitmap(image: ImageProxy): Copie {
        val plan = image.planes[0]
        val largeur = image.width
        val hauteur = image.height
        val rotation = image.imageInfo.rotationDegrees
        if (!formatNote) { // une seule fois : utile pour comprendre un souci depuis le PC
            formatNote = true
            Log.i("Visiodroid", "Image caméra : ${largeur}x$hauteur, format ${image.format}, " +
                    "octets par ligne ${plan.rowStride} (sans marge : ${largeur * 4}), rotation $rotation")
        }
        // Copie directe possible seulement si l'image est droite, en RGBA.
        if (rotation != 0 || image.format != PixelFormat.RGBA_8888 || plan.pixelStride != 4) {
            // Cas rare : méthode standard, plus lente. Ces Bitmaps ne vont pas
            // dans la réserve (ils ne servent qu'une fois).
            val standard = image.toBitmap()
            if (rotation == 0) return Copie(standard, reutilisable = false)
            val matrice = Matrix().apply { postRotate(rotation.toFloat()) }
            return Copie(Bitmap.createBitmap(standard, 0, 0, standard.width, standard.height, matrice, true), reutilisable = false)
        }
        var bitmap = bitmapsLibres.poll()
        while (bitmap != null && (bitmap.width != largeur || bitmap.height != hauteur)) {
            bitmap.recycle() // taille différente (résolution changée) : on le jette
            bitmap = bitmapsLibres.poll()
        }
        if (bitmap == null) bitmap = Bitmap.createBitmap(largeur, hauteur, Bitmap.Config.ARGB_8888)
        bitmap.copyPixelsFromBuffer(pixelsSansMarge(plan, largeur, hauteur))
        return Copie(bitmap, reutilisable = true)
    }

    /** Tampon réutilisé par pixelsSansMarge() (thread de CameraX seulement). */
    private var tamponLignes: ByteBuffer? = null

    /**
     * Renvoie les pixels de l'image, lignes collées les unes aux autres.
     * Certains téléphones ajoutent une petite marge au bout de chaque ligne
     * (selon la résolution ou la tenue) : on recopie alors les lignes sans
     * cette marge dans un tampon réutilisé.
     */
    private fun pixelsSansMarge(plan: ImageProxy.PlaneProxy, largeur: Int, hauteur: Int): ByteBuffer {
        val source = plan.buffer
        source.rewind()
        val octetsLigne = largeur * 4
        if (plan.rowStride == octetsLigne) return source // déjà collées : rien à faire

        val taille = octetsLigne * hauteur
        val tampon = tamponLignes?.takeIf { it.capacity() == taille }
            ?: ByteBuffer.allocateDirect(taille).also { tamponLignes = it }
        tampon.clear()
        val ligne = source.duplicate()
        for (y in 0 until hauteur) {
            val debut = y * plan.rowStride
            ligne.limit(debut + octetsLigne)
            ligne.position(debut)
            tampon.put(ligne)
        }
        tampon.rewind()
        return tampon
    }

    /**
     * Toutes les 150 images (~5 s), écrit dans le journal Android le temps moyen
     * de chaque étape. Lisible depuis le PC avec : adb logcat -s Visiodroid
     */
    private fun mesurer(image: ImageJpeg, envoiNs: Long) {
        tempsConversionNs += image.conversionNs
        tempsCompressionNs += image.compressionNs
        tempsEnvoiNs += envoiNs
        if (++imagesMesurees >= 150) {
            fun ms(totalNs: Long) = "%.1f".format(totalNs / imagesMesurees / 1e6)
            Log.d("Visiodroid", "${image.largeur}x${image.hauteur}, qualité $qualiteJpeg, moyenne par image : " +
                    "copie ${ms(tempsConversionNs)} ms, JPEG ${ms(tempsCompressionNs)} ms (sur $THREADS_JPEG threads), " +
                    "envoi ${ms(tempsEnvoiNs)} ms, ${image.jpeg.size() / 1024} Ko, sautées : $imagesSautees")
            tempsConversionNs = 0; tempsCompressionNs = 0; tempsEnvoiNs = 0; imagesMesurees = 0; imagesSautees = 0
        }
    }
}
