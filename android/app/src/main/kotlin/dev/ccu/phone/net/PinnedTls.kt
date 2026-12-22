package dev.ccu.phone.net

import dev.ccu.phone.core.Signing
import okhttp3.ConnectionPool
import okhttp3.ConnectionSpec
import okhttp3.Dns
import okhttp3.OkHttpClient
import okhttp3.Protocol
import java.net.Proxy
import java.net.UnknownHostException
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

/**
 * Trusts one exact certificate, by the SHA-256 of its DER bytes, and nothing else.
 *
 * The computer's certificate is self-signed, so there is no authority to ask and
 * the name in it means nothing. The pin came from the QR code on the computer's
 * own screen, and TLS itself proves the other side holds that certificate's key.
 */
@Suppress("CustomX509TrustManager") // stricter than the default: one certificate, no authorities
class PinnedTrust(pinHex: String) : X509TrustManager {
    private val pin: ByteArray = pinHex.also { require(Regex("[0-9a-f]{64}").matches(it)) { "bad pin" } }.toByteArray()

    private fun matches(cert: X509Certificate?): Boolean =
        cert != null && MessageDigest.isEqual(pin, Signing.sha256Hex(cert.encoded).toByteArray())

    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        // Only the certificate the server proved it owns. The rest of the chain is just claims.
        if (!matches(chain?.firstOrNull())) throw CertificateException("not the paired computer")
    }

    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?): Unit =
        throw CertificateException("not a server")

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()

    /** Checks the pin again instead of the name. */
    val hostnames = HostnameVerifier { _, session ->
        runCatching { matches(session.peerCertificates.firstOrNull() as? X509Certificate) }.getOrDefault(false)
    }
}

/** A client that can only talk to the computer with this certificate. */
fun pinnedClient(pinHex: String): OkHttpClient {
    val trust = PinnedTrust(pinHex)
    val tls = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
    return OkHttpClient.Builder()
        .sslSocketFactory(tls.socketFactory, trust)
        .hostnameVerifier(trust.hostnames)
        .connectionSpecs(listOf(ConnectionSpec.RESTRICTED_TLS)) // leaves out plain http
        .protocols(listOf(Protocol.HTTP_1_1))
        .followRedirects(false)
        .followSslRedirects(false)
        .proxy(Proxy.NO_PROXY)
        .dns(object : Dns {
            override fun lookup(hostname: String) = throw UnknownHostException("names are never looked up")
        })
        .retryOnConnectionFailure(false) // never send a change twice
        .connectionPool(ConnectionPool(2, 3, TimeUnit.SECONDS)) // the server hangs up after 5
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()
}
