package fr.visiodroid

import androidx.camera.core.ImageAnalysis

/**
 * Ce qui reçoit les images de la caméra et les envoie au PC :
 * CameraStreamer (images JPEG) ou EncodeurH264 (vidéo H.264).
 */
interface Diffuseur : ImageAnalysis.Analyzer {
    /** Arrête les threads et libère l'encodeur. */
    fun fermer()
}
