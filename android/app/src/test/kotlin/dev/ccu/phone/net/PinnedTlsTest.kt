package dev.ccu.phone.net

import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLException

/** Real TLS handshakes against a real socket. */
class PinnedTlsTest {
    private val server = MockWebServer()
    private val mine = cert("ccu")
    private val other = cert("ccu")

    private fun cert(cn: String) = HeldCertificate.Builder().commonName(cn).addSubjectAlternativeName("ccu.internal").build()
    private fun pin(c: X509Certificate) = MessageDigest.getInstance("SHA-256").digest(c.encoded).joinToString("") { "%02x".format(it) }

    private fun serve(c: HeldCertificate, vararg chain: X509Certificate) {
        server.useHttps(HandshakeCertificates.Builder().heldCertificate(c, *chain).build().sslSocketFactory())
        server.enqueue(MockResponse(body = "hi"))
        server.start()
    }

    private fun get(client: OkHttpClient, scheme: String = "https") =
        client.newCall(Request.Builder().url("$scheme://127.0.0.1:${server.port}/").build()).execute().use { it.body.string() }

    @After fun stop() = server.close()

    @Test fun `the pinned certificate connects, whatever its name says`() {
        serve(mine)
        assertEquals("hi", get(pinnedClient(pin(mine.certificate))))
    }

    @Test fun `another certificate with the same name does not connect`() {
        serve(other)
        assertThrows(SSLException::class.java) { get(pinnedClient(pin(mine.certificate))) }
        assertEquals(0, server.requestCount)
    }

    @Test fun `the pinned certificate must be the one that answers, not just in the chain`() {
        val leaf = HeldCertificate.Builder().commonName("x").signedBy(mine).build()
        serve(leaf, mine.certificate)
        assertThrows(SSLException::class.java) { get(pinnedClient(pin(mine.certificate))) }
    }

    @Test fun `plain http is never used`() {
        server.enqueue(MockResponse(body = "hi"))
        server.start()
        assertThrows(java.io.IOException::class.java) { get(pinnedClient(pin(mine.certificate)), "http") }
        assertEquals(0, server.requestCount)
    }

    @Test fun `redirects are not followed`() {
        server.useHttps(HandshakeCertificates.Builder().heldCertificate(mine).build().sslSocketFactory())
        server.enqueue(MockResponse(code = 302, headers = okhttp3.Headers.headersOf("Location", "/elsewhere")))
        server.start()
        assertEquals("", get(pinnedClient(pin(mine.certificate))))
        assertEquals(1, server.requestCount)
    }

    @Test fun `empty chains, client certificates and bad pins are refused`() {
        val t = PinnedTrust(pin(mine.certificate))
        assertThrows(CertificateException::class.java) { t.checkServerTrusted(emptyArray(), "x") }
        assertThrows(CertificateException::class.java) { t.checkServerTrusted(null, "x") }
        assertThrows(CertificateException::class.java) { t.checkClientTrusted(arrayOf(mine.certificate), "x") }
        assertEquals(0, t.acceptedIssuers.size)
        for (p in listOf("", "ab", "zz".repeat(32))) assertThrows(IllegalArgumentException::class.java) { PinnedTrust(p) }
    }
}
