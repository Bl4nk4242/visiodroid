package fr.visiodroid

import java.io.BufferedOutputStream
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.IOException
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import kotlin.concurrent.thread

/**
 * Petit serveur TCP : le téléphone attend que le PC se connecte, lui envoie
 * un en-tête qui annonce le format (JPEG ou H.264), puis les images une par
 * une (voir docs/protocole.md).
 *
 * Un seul PC à la fois : si un deuxième PC se connecte, il remplace le premier.
 *
 * @param port port d'écoute (4747 par défaut)
 * @param format FORMAT_JPEG ou FORMAT_H264 (annoncé au PC dans l'en-tête)
 * @param frequenceSon fréquence du son du micro (ex. 48000), ou 0 sans son.
 *        Avec du son, l'en-tête passe au protocole 3 (« VSD3 »).
 * @param surChangementClient appelé quand un PC se connecte (avec son adresse IP)
 *        ou se déconnecte (avec null). Attention : appelé depuis un thread
 *        secondaire, pas depuis l'écran.
 */
class TcpServer(
    private val port: Int,
    private val format: Int,
    private val frequenceSon: Int = 0,
    private val surChangementClient: (String?) -> Unit,
) {
    companion object {
        const val FORMAT_JPEG = 0
        const val FORMAT_H264 = 1

        /** Début de l'en-tête : « VSD2 » (protocole 2, sans son) ou « VSD3 » (protocole 3, avec son). */
        private val MAGIE = "VSD2".toByteArray(Charsets.US_ASCII)
        private val MAGIE_SON = "VSD3".toByteArray(Charsets.US_ASCII)

        /** Protocole 3 : bit de poids fort de la taille = ce morceau est du son, pas de la vidéo. */
        private const val MARQUE_SON = 0x80000000.toInt()
    }

    @Volatile private var socketServeur: ServerSocket? = null
    @Volatile private var client: Socket? = null
    @Volatile private var sortie: DataOutputStream? = null

    /** Vrai si un PC est connecté et attend des images. */
    val clientConnecte: Boolean
        get() = client != null

    /**
     * Augmente de 1 à chaque nouveau PC. Permet à l'encodeur H.264 de savoir
     * qu'il doit envoyer une image complète (« image clé ») au nouveau venu.
     */
    @Volatile var numeroClient = 0
        private set

    /**
     * Quarts de tour (dans le sens des aiguilles d'une montre, 0 à 3) que le
     * PC doit appliquer aux images pour les redresser. 0 sauf en 60 img/s :
     * la vidéo sort alors de la caméra sans être tournée (voir CameraRapide).
     * Envoyé dans l'en-tête : à régler avant que le PC se connecte.
     */
    @Volatile var quartsDeTour = 0

    /**
     * Ouvre le port et commence à attendre le PC (en arrière-plan).
     * @throws IOException si le port est déjà utilisé.
     */
    fun demarrer() {
        val socket = ServerSocket()
        socket.reuseAddress = true
        socket.bind(InetSocketAddress(port)) // écoute sur toutes les interfaces (Wi-Fi et USB)
        socketServeur = socket
        thread(name = "visiodroid-attente-pc", isDaemon = true) { boucleAttente(socket) }
    }

    /** Ferme la connexion avec le PC et le port d'écoute. */
    fun arreter() {
        // Fermer les sockets débloque aussi un envoi en cours dans un autre thread.
        try { socketServeur?.close() } catch (_: IOException) {}
        try { client?.close() } catch (_: IOException) {}
        socketServeur = null
        client = null
        sortie = null
    }

    /** Attend les connexions du PC, tant que le serveur est ouvert. */
    private fun boucleAttente(socket: ServerSocket) {
        while (!socket.isClosed) {
            val nouveauClient = try {
                socket.accept()
            } catch (e: IOException) {
                break // le serveur a été fermé avec arreter()
            }
            val nouvelleSortie = try {
                nouveauClient.tcpNoDelay = true // envoie chaque image sans attendre
                nouveauClient.sendBufferSize = 1 shl 20 // tampon d'envoi de 1 Mo : absorbe les à-coups du Wi-Fi
                DataOutputStream(BufferedOutputStream(nouveauClient.getOutputStream(), 64 * 1024)).apply {
                    if (frequenceSon > 0) {
                        // Protocole 3 : « VSD3 », le format, la rotation, le son (1 = PCM
                        // 16 bits mono), un octet réservé, puis la fréquence du son.
                        write(MAGIE_SON)
                        write(byteArrayOf(format.toByte(), quartsDeTour.toByte(), 1, 0))
                        writeInt(frequenceSon)
                    } else {
                        // Protocole 2 : « VSD2 », le format, la rotation, puis 2 octets réservés (à zéro).
                        write(MAGIE)
                        write(byteArrayOf(format.toByte(), quartsDeTour.toByte(), 0, 0))
                    }
                    flush()
                }
            } catch (e: IOException) {
                // Le PC a raccroché aussitôt (simple test du port, reconnexion
                // interrompue…) : on l'ignore. Sans ce garde-fou, l'erreur
                // fermerait toute l'application.
                try { nouveauClient.close() } catch (_: IOException) {}
                continue
            }
            synchronized(this) {
                fermerClient() // un seul PC à la fois
                client = nouveauClient
                sortie = nouvelleSortie
                numeroClient++
            }
            surChangementClient(nouveauClient.inetAddress.hostAddress)
        }
    }

    /** Envoie une image JPEG au PC (voir envoyerDonnees). */
    fun envoyerImage(jpeg: ByteArrayOutputStream) = envoyer(jpeg.size()) { jpeg.writeTo(it) }

    /** Envoie un morceau de vidéo H.264 au PC (voir envoyerDonnees). */
    fun envoyerDonnees(donnees: ByteArray) = envoyer(donnees.size) { it.write(donnees) }

    /**
     * Envoie un morceau de son au PC (protocole 3) : `taille` octets de
     * `donnees`, en PCM 16 bits little-endian. Ne fait rien sans PC connecté.
     */
    fun envoyerSon(donnees: ByteArray, taille: Int) = envoyer(taille or MARQUE_SON) { it.write(donnees, 0, taille) }

    /**
     * Envoie au PC une taille sur 4 octets (big-endian), puis les octets.
     * Ne fait rien si aucun PC n'est connecté.
     *
     * Cet appel est bloquant : si le réseau est lent, la caméra attend et
     * saute des images, ce qui évite d'accumuler du retard.
     */
    private inline fun envoyer(taille: Int, ecrire: (DataOutputStream) -> Unit) {
        var deconnecte = false
        synchronized(this) {
            val flux = sortie ?: return
            try {
                flux.writeInt(taille) // writeInt écrit toujours en big-endian
                ecrire(flux)
                flux.flush()
            } catch (e: IOException) {
                // Le PC s'est déconnecté (programme fermé, Wi-Fi coupé…).
                fermerClient()
                deconnecte = true
            }
        }
        if (deconnecte) surChangementClient(null)
    }

    /** Ferme la connexion avec le PC actuel (à appeler sous synchronized). */
    private fun fermerClient() {
        try { client?.close() } catch (_: IOException) {}
        client = null
        sortie = null
    }
}
