package fr.visiodroid

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlin.concurrent.thread

/**
 * Son du micro du téléphone, envoyé au PC par petits morceaux de 20 ms
 * (protocole 3, voir docs/protocole.md) : PCM 16 bits, mono, non compressé.
 *
 * Le micro est ouvert en mode « communication » : Android y applique, si le
 * téléphone le permet, la réduction du bruit de fond et le réglage
 * automatique du volume, comme pour un appel.
 *
 * La permission RECORD_AUDIO doit déjà être accordée.
 *
 * @param serveur où envoyer le son (rien n'est envoyé tant qu'aucun PC n'est connecté)
 * @param frequence fréquence d'échantillonnage (voir [frequenceDisponible])
 * @param surErreur appelé (depuis un thread secondaire) si le micro ne peut pas être ouvert
 */
class Micro(
    private val serveur: TcpServer,
    private val frequence: Int,
    private val surErreur: (String) -> Unit,
) {
    companion object {
        /** Durée de chaque morceau envoyé. */
        private const val DUREE_MORCEAU_MS = 20

        /**
         * Fréquence à utiliser : 48 kHz (celle des logiciels de visio) si le
         * téléphone la permet, sinon 44,1 kHz (garantie par Android).
         */
        fun frequenceDisponible(): Int {
            val taille48 = AudioRecord.getMinBufferSize(48000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            return if (taille48 > 0) 48000 else 44100
        }
    }

    @Volatile private var actif = false
    private var fil: Thread? = null

    /** Ouvre le micro et commence l'envoi (en arrière-plan). Sans effet s'il tourne déjà. */
    fun demarrer() {
        if (actif) return
        actif = true
        fil = thread(name = "visiodroid-micro", isDaemon = true) { boucle() }
    }

    /** Arrête l'envoi et libère le micro. */
    fun arreter() {
        actif = false
        fil?.join(500)
        fil = null
    }

    @SuppressLint("MissingPermission") // vérifiée par MainActivity avant de créer le micro
    private fun boucle() {
        val octetsParMorceau = frequence * DUREE_MORCEAU_MS / 1000 * 2 // 2 octets par échantillon
        val tailleMin = AudioRecord.getMinBufferSize(frequence, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        // Réserve d'environ 0,5 s : si le réseau bloque un instant, le son attend au lieu d'être perdu.
        val reserve = maxOf(tailleMin, frequence) // frequence octets = 0,5 s en 16 bits
        val enregistreur = try {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_COMMUNICATION, frequence,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, reserve,
            )
        } catch (e: Exception) {
            surErreur(e.message ?: e.toString())
            actif = false
            return
        }
        try {
            if (enregistreur.state != AudioRecord.STATE_INITIALIZED) {
                surErreur("micro indisponible")
                return
            }
            enregistreur.startRecording()
            if (enregistreur.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
                surErreur("micro déjà utilisé par une autre application ?")
                return
            }
            val morceau = ByteArray(octetsParMorceau)
            while (actif) {
                // Lecture bloquante : rend la main quand 20 ms de son sont prêtes.
                var lus = 0
                while (lus < octetsParMorceau && actif) {
                    val n = enregistreur.read(morceau, lus, octetsParMorceau - lus)
                    if (n < 0) {
                        surErreur("erreur de lecture du micro ($n)")
                        return
                    }
                    lus += n
                }
                if (lus == octetsParMorceau && serveur.clientConnecte) serveur.envoyerSon(morceau, lus)
            }
        } finally {
            actif = false
            try { enregistreur.stop() } catch (_: Exception) {}
            enregistreur.release()
        }
    }
}
