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
 * Petit serveur TCP : le téléphone attend que le PC se connecte, puis lui
 * envoie les images une par une (voir docs/protocole.md).
 *
 * Un seul PC à la fois : si un deuxième PC se connecte, il remplace le premier.
 *
 * @param port port d'écoute (4747 par défaut)
 * @param surChangementClient appelé quand un PC se connecte (avec son adresse IP)
 *        ou se déconnecte (avec null). Attention : appelé depuis un thread
 *        secondaire, pas depuis l'écran.
 */
class TcpServer(
    private val port: Int,
    private val surChangementClient: (String?) -> Unit,
) {
    @Volatile private var socketServeur: ServerSocket? = null
    @Volatile private var client: Socket? = null
    @Volatile private var sortie: DataOutputStream? = null

    /** Vrai si un PC est connecté et attend des images. */
    val clientConnecte: Boolean
        get() = client != null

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
                DataOutputStream(BufferedOutputStream(nouveauClient.getOutputStream(), 64 * 1024))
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
            }
            surChangementClient(nouveauClient.inetAddress.hostAddress)
        }
    }

    /**
     * Envoie une image JPEG au PC : sa taille sur 4 octets (big-endian),
     * puis les octets de l'image. Ne fait rien si aucun PC n'est connecté.
     *
     * Cet appel est bloquant : si le réseau est lent, la caméra attend et
     * saute des images, ce qui évite d'accumuler du retard.
     */
    fun envoyerImage(jpeg: ByteArrayOutputStream) {
        var deconnecte = false
        synchronized(this) {
            val flux = sortie ?: return
            try {
                flux.writeInt(jpeg.size()) // writeInt écrit toujours en big-endian
                jpeg.writeTo(flux)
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
