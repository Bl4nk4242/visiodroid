package fr.visiodroid

import android.content.Context
import android.net.wifi.WifiManager
import android.os.Build
import android.provider.Settings
import android.util.Log
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress
import kotlin.concurrent.thread

/**
 * Permet au PC de trouver le téléphone tout seul sur le Wi-Fi, sans taper
 * son adresse IP (voir docs/protocole.md, « Découverte automatique »).
 *
 * Le PC envoie à tout le réseau local un petit message UDP « VISIODROID? » ;
 * le téléphone lui répond « VISIODROID 1 <port> <nom du téléphone> ».
 * Le PC connaît alors l'adresse du téléphone (celle d'où vient la réponse).
 *
 * @param portEcoute port UDP d'écoute (le même numéro que le port TCP des images)
 */
class Decouverte(private val contexte: Context, private val portEcoute: Int) {

    companion object {
        const val QUESTION = "VISIODROID?"
        const val VERSION_PROTOCOLE = 1
    }

    @Volatile private var socket: DatagramSocket? = null

    // Certains téléphones ignorent les messages envoyés « à tout le réseau »
    // pour économiser la batterie : ce verrou les laisse passer.
    private var verrouWifi: WifiManager.MulticastLock? = null

    /** Commence à répondre au PC (en arrière-plan). */
    fun demarrer() {
        val nouveauSocket = try {
            DatagramSocket(null).apply {
                reuseAddress = true
                bind(InetSocketAddress(portEcoute)) // (pas « port » : ici, ce serait celui du socket)
            }
        } catch (e: Exception) { // quelle que soit l'erreur, la diffusion doit continuer
            Log.w("Visiodroid", "Découverte automatique indisponible : $e")
            return // pas grave : on peut toujours taper l'adresse IP sur le PC
        }
        socket = nouveauSocket
        try {
            val wifi = contexte.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            verrouWifi = wifi.createMulticastLock("visiodroid-decouverte").apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (e: Exception) {
            // sans le verrou, la découverte marche quand même sur la plupart des téléphones
        }
        thread(name = "visiodroid-decouverte", isDaemon = true) { boucle(nouveauSocket) }
    }

    /** Arrête de répondre au PC. */
    fun arreter() {
        socket?.close()
        socket = null
        verrouWifi?.release()
        verrouWifi = null
    }

    /** Attend les questions du PC et y répond, tant que le socket est ouvert. */
    private fun boucle(socket: DatagramSocket) {
        val tampon = ByteArray(256)
        val reponse = "VISIODROID $VERSION_PROTOCOLE $portEcoute ${nomTelephone()}".toByteArray(Charsets.UTF_8)
        while (!socket.isClosed) {
            try {
                val question = DatagramPacket(tampon, tampon.size)
                socket.receive(question)
                val texte = String(question.data, 0, question.length, Charsets.UTF_8).trim()
                if (texte == QUESTION) {
                    socket.send(DatagramPacket(reponse, reponse.size, question.socketAddress))
                    Log.d("Visiodroid", "Découverte : réponse envoyée à ${question.socketAddress}")
                }
            } catch (e: IOException) {
                if (socket.isClosed) break // arreter() a été appelé
            }
        }
    }

    /** Nom du téléphone choisi dans les réglages Android (sinon son modèle). */
    private fun nomTelephone(): String {
        val nom = try {
            Settings.Global.getString(contexte.contentResolver, Settings.Global.DEVICE_NAME)
        } catch (e: Exception) {
            null
        }
        return (nom?.takeIf { it.isNotBlank() } ?: Build.MODEL).replace('\n', ' ').take(60)
    }
}
