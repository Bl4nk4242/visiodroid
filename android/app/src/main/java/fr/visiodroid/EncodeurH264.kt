package fr.visiodroid

import android.media.Image
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.os.Bundle
import android.util.Log
import androidx.camera.core.ImageProxy
import java.nio.ByteBuffer
import kotlin.concurrent.thread

/**
 * Compresse les images de la caméra en vidéo H.264 avec l'encodeur matériel
 * du téléphone, et envoie la vidéo au PC.
 *
 * Avantage sur le JPEG : 3 à 10 fois moins de données, car seules les
 * différences d'une image à l'autre sont envoyées. Le flux est donc plus
 * fluide en Wi-Fi, et l'encodeur matériel fatigue moins le téléphone.
 *
 * Organisation :
 *   1. thread de CameraX : copie chaque image (format YUV) dans l'encodeur ;
 *   2. thread « sortie »  : récupère la vidéo compressée et l'envoie au PC.
 * Une « image clé » (image complète, que le PC sait décoder seule) part
 * chaque seconde, et tout de suite quand un nouveau PC se connecte.
 *
 * @param serveur le serveur qui envoie la vidéo au PC
 * @param qualite 0 = basse, 1 = normale, 2 = haute (règle le débit)
 * @param imagesParSeconde cadence de la caméra (15, 30…)
 * @param surStatistiques appelé environ une fois par seconde (depuis un thread secondaire)
 */
class EncodeurH264(
    private val serveur: TcpServer,
    private val qualite: Int,
    private val imagesParSeconde: Int,
    private val surStatistiques: (largeur: Int, hauteur: Int, imagesParSeconde: Int) -> Unit,
) : Diffuseur {

    private companion object {
        const val TYPE = MediaFormat.MIMETYPE_VIDEO_AVC // H.264
        // Bits par pixel et par image : règle le débit selon la qualité.
        // Ex. en 1080p à 30 img/s, « normale » donne environ 7 Mbit/s.
        val BITS_PAR_PIXEL = floatArrayOf(0.06f, 0.12f, 0.20f)
    }

    @Volatile private var actif = true
    private var codec: MediaCodec? = null
    private var largeur = 0
    private var hauteur = 0

    // Thread de CameraX seulement
    private var dernierClient = -1
    private var ligne = ByteArray(0) // tampon pour copier une ligne de pixels

    // Statistiques (thread « sortie » seulement)
    private var imagesComptees = 0
    private var octetsComptes = 0L
    private var debutComptage = System.nanoTime()
    private var secondes = 0

    override fun analyze(image: ImageProxy) {
        try {
            if (!actif || !serveur.clientConnecte) return // personne ne regarde : on n'encode pas
            val encodeur = codec ?: demarrerEncodeur(image.width, image.height)
            if (image.width != largeur || image.height != hauteur) return // (ne devrait pas arriver)

            // Nouveau PC : il lui faut une image clé tout de suite.
            val numero = serveur.numeroClient
            if (numero != dernierClient) {
                dernierClient = numero
                encodeur.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
            }

            // Une place libre dans l'encodeur ? Sinon (réseau ou encodeur trop
            // lents), on saute cette image : le flux reste en direct.
            val index = encodeur.dequeueInputBuffer(0)
            if (index < 0) return
            val entree = encodeur.getInputImage(index)
            if (entree == null) {
                encodeur.queueInputBuffer(index, 0, 0, 0, 0)
                return
            }
            copierYuv(image, entree)
            val tailleYuv = largeur * hauteur * 3 / 2
            encodeur.queueInputBuffer(index, 0, tailleYuv, image.imageInfo.timestamp / 1000, 0)
        } catch (e: Throwable) {
            // Une image ratée (ou l'encodeur qui s'arrête) ne doit pas fermer l'application.
            if (actif) Log.w("Visiodroid", "Image H.264 sautée après une erreur : $e")
        } finally {
            image.close() // indispensable : rend l'image à CameraX
        }
    }

    override fun fermer() {
        actif = false // le thread « sortie » arrête et libère l'encodeur
    }

    /** Crée et lance l'encodeur matériel, à la taille des images de la caméra. */
    private fun demarrerEncodeur(l: Int, h: Int): MediaCodec {
        largeur = l
        hauteur = h
        val debit = (l.toLong() * h * imagesParSeconde * BITS_PAR_PIXEL[qualite.coerceIn(0, 2)]).toInt()
        val format = MediaFormat.createVideoFormat(TYPE, l, h).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible)
            setInteger(MediaFormat.KEY_BIT_RATE, debit)
            setInteger(MediaFormat.KEY_FRAME_RATE, imagesParSeconde)
            setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1) // une image clé par seconde
            setInteger(MediaFormat.KEY_PRIORITY, 0)          // 0 = temps réel
        }
        val nouveau = MediaCodec.createEncoderByType(TYPE)
        nouveau.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        nouveau.start()
        codec = nouveau
        Log.i("Visiodroid", "Encodeur H.264 « ${nouveau.name} » : ${l}x$h, $imagesParSeconde img/s, ${debit / 1000} kbit/s")
        thread(name = "visiodroid-h264-sortie", isDaemon = true) { boucleSortie(nouveau) }
        return nouveau
    }

    /** Récupère la vidéo compressée et l'envoie au PC, jusqu'à fermer(). */
    private fun boucleSortie(encodeur: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        var configuration = ByteArray(0) // paramètres de la vidéo (SPS/PPS), à joindre aux images clés
        var attendreImageCle = true
        var clientPrecedent = -1
        try {
            while (actif) {
                val index = encodeur.dequeueOutputBuffer(info, 20_000) // attend au plus 20 ms
                if (index < 0) continue // rien de prêt, ou changement de format
                val tampon = encodeur.getOutputBuffer(index)
                val donnees = ByteArray(info.size)
                if (tampon != null) {
                    tampon.position(info.offset)
                    tampon.get(donnees)
                }
                encodeur.releaseOutputBuffer(index, false)

                if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                    configuration = donnees
                    continue
                }
                val imageCle = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0

                // Un nouveau PC doit commencer par une image clé (sinon il ne peut rien décoder).
                val numero = serveur.numeroClient
                if (numero != clientPrecedent) {
                    clientPrecedent = numero
                    attendreImageCle = true
                }
                if (attendreImageCle && !imageCle) continue
                attendreImageCle = false

                // Chaque image clé est précédée des paramètres : un PC peut prendre le flux en route.
                val aEnvoyer = if (imageCle) configuration + donnees else donnees
                serveur.envoyerDonnees(aEnvoyer)
                compter(aEnvoyer.size)
            }
        } catch (e: Exception) {
            if (actif) Log.w("Visiodroid", "Encodeur H.264 arrêté : $e")
        } finally {
            try { encodeur.stop() } catch (_: Exception) {}
            encodeur.release()
        }
    }

    /** Statistiques à l'écran (chaque seconde) et dans le journal (toutes les 5 s). */
    private fun compter(octets: Int) {
        imagesComptees++
        octetsComptes += octets
        val ecouleNs = System.nanoTime() - debutComptage
        if (ecouleNs >= 1_000_000_000L) {
            val ips = (imagesComptees * 1_000_000_000L / ecouleNs).toInt()
            surStatistiques(largeur, hauteur, ips)
            if (++secondes % 5 == 0) { // lisible depuis le PC : adb logcat -s Visiodroid
                Log.d("Visiodroid", "H.264 ${largeur}x$hauteur : $ips img/s, " +
                        "${octetsComptes * 8 * 1_000_000_000L / ecouleNs / 1000} kbit/s")
            }
            imagesComptees = 0
            octetsComptes = 0
            debutComptage = System.nanoTime()
        }
    }

    /** Copie les 3 plans (Y, U, V) de l'image de la caméra dans l'image d'entrée de l'encodeur. */
    private fun copierYuv(source: ImageProxy, destination: Image) {
        for (i in 0..2) {
            val l = if (i == 0) largeur else largeur / 2
            val h = if (i == 0) hauteur else hauteur / 2
            val src = source.planes[i]
            val dst = destination.planes[i]
            copierPlan(src.buffer, src.rowStride, src.pixelStride, dst.buffer, dst.rowStride, dst.pixelStride, l, h)
        }
    }

    /**
     * Copie un plan de pixels, quelle que soit l'organisation de chaque côté
     * (octets par ligne, octets entre deux pixels).
     */
    private fun copierPlan(
        src: ByteBuffer, srcLigne: Int, srcPas: Int,
        dst: ByteBuffer, dstLigne: Int, dstPas: Int,
        l: Int, h: Int,
    ) {
        if (srcPas == 1 && dstPas == 1) {
            // Cas courant (plan Y) : on copie des lignes entières d'un coup.
            if (ligne.size < l) ligne = ByteArray(l)
            for (y in 0 until h) {
                src.position(y * srcLigne)
                src.get(ligne, 0, l)
                dst.position(y * dstLigne)
                dst.put(ligne, 0, l)
            }
            return
        }
        // Pixels espacés (plans U et V souvent entrelacés) : pixel par pixel,
        // en passant par des tableaux (bien plus rapide que pixel par pixel
        // directement dans les tampons).
        val longueurSrc = (l - 1) * srcPas + 1
        val longueurDst = (l - 1) * dstPas + 1
        if (ligne.size < longueurSrc + longueurDst) ligne = ByteArray(longueurSrc + longueurDst)
        for (y in 0 until h) {
            src.position(y * srcLigne)
            src.get(ligne, 0, longueurSrc)
            dst.position(y * dstLigne)
            dst.get(ligne, longueurSrc, longueurDst) // garde les octets de l'autre couleur, entrelacés
            var s = 0
            var d = longueurSrc
            for (x in 0 until l) {
                ligne[d] = ligne[s]
                s += srcPas
                d += dstPas
            }
            dst.position(y * dstLigne)
            dst.put(ligne, longueurSrc, longueurDst)
        }
    }
}
