package fr.visiodroid

import android.graphics.Bitmap
import android.graphics.Matrix
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import java.io.ByteArrayOutputStream

/**
 * Reçoit chaque image de la caméra (via CameraX), la compresse en JPEG
 * et la confie au serveur TCP pour l'envoyer au PC.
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

    // Zone mémoire réutilisée pour chaque image JPEG.
    private val tamponJpeg = ByteArrayOutputStream(512 * 1024)

    // Comptage des images envoyées, pour afficher le débit réel.
    private var imagesComptees = 0
    private var debutComptage = System.nanoTime()

    override fun analyze(image: ImageProxy) {
        try {
            // Personne ne regarde : inutile de compresser l'image.
            if (!serveur.clientConnecte) {
                imagesComptees = 0
                debutComptage = System.nanoTime()
                return
            }

            // 1. Convertit l'image de la caméra en Bitmap (image Android classique).
            var bitmap = image.toBitmap()

            // 2. Redresse l'image si le capteur est tourné par rapport à l'écran.
            val rotation = image.imageInfo.rotationDegrees
            if (rotation != 0) {
                val matrice = Matrix().apply { postRotate(rotation.toFloat()) }
                val redressee = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrice, true)
                bitmap.recycle()
                bitmap = redressee
            }

            val largeur = bitmap.width
            val hauteur = bitmap.height

            // 3. Compresse en JPEG.
            tamponJpeg.reset()
            bitmap.compress(Bitmap.CompressFormat.JPEG, qualiteJpeg, tamponJpeg)
            bitmap.recycle()

            // 4. Envoie au PC (attend que l'envoi soit fini).
            serveur.envoyerImage(tamponJpeg)

            // 5. Toutes les secondes, prévient l'écran du débit réel.
            imagesComptees++
            val ecouleNs = System.nanoTime() - debutComptage
            if (ecouleNs >= 1_000_000_000L) {
                val imagesParSeconde = (imagesComptees * 1_000_000_000L / ecouleNs).toInt()
                surStatistiques(largeur, hauteur, imagesParSeconde)
                imagesComptees = 0
                debutComptage = System.nanoTime()
            }
        } finally {
            // Indispensable : rend l'image à CameraX pour recevoir la suivante.
            image.close()
        }
    }
}
