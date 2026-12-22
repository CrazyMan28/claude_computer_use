package dev.ccu.phone.bg

import dev.ccu.phone.core.Reconnect
import dev.ccu.phone.core.RequestTracker
import dev.ccu.phone.core.Signing
import dev.ccu.phone.data.Computer
import dev.ccu.phone.net.CcuApi
import dev.ccu.phone.net.Endpoint
import dev.ccu.phone.net.SoftKey
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/** The background connection against a real TLS server. */
class LinkTest {
    private val cert = HeldCertificate.Builder().commonName("ccu").build()
    private val server = MockWebServer()
    private val streams = AtomicInteger()
    @Volatile private var loginStatus = 200
    @Volatile private var stream: () -> MockResponse = { open() }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val active = MutableStateFlow<Computer?>(Computer("k", "Desk", "100.64.0.1", 8834, "ab".repeat(32), "pc_x", "dev_x"))
    private val rings = Channel<RequestTracker.Diff>(Channel.UNLIMITED)
    private lateinit var link: Link

    /** Says ready, then stays open without a word. */
    private fun open() = MockResponse.Builder().addHeader("Content-Type", "text/event-stream").body("event: ready\ndata: {}\n\n" + ":".repeat(500_000))
        .throttleBody(100, 1, TimeUnit.SECONDS).build()

    @Before fun start() {
        server.useHttps(HandshakeCertificates.Builder().heldCertificate(cert).build().sslSocketFactory())
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) = when (request.url.encodedPath) {
                "/v1/login/challenge" -> MockResponse(body = """{"challenge":"c","computer":"pc_x"}""")
                "/v1/login" -> MockResponse(code = loginStatus, body = """{"token":"t"}""")
                "/v1/state" -> MockResponse(body = """{"requests":[{"id":"r","kind":"tool","actor":"grok","target":"t","expires":9e9,"raw":""}]}""")
                "/v1/events" -> { streams.incrementAndGet(); stream() }
                else -> MockResponse(code = 404)
            }
        }
        server.start()
        val api = CcuApi(Endpoint("127.0.0.1", server.port, Signing.sha256Hex(cert.certificate.encoded)), "pc_x", "dev_x", SoftKey())
        link = Link(scope, active, { api }, { rings.trySend(it) }, {}, { Reconnect { 0.5 } })
    }

    @After fun stop() {
        scope.cancel()
        server.close()
    }

    private fun soon(block: suspend () -> Unit) = runBlocking { withTimeout(15_000) { block() } }

    @Test fun `connects only while something holds it, and rings once`() = soon {
        Thread.sleep(300)
        assertEquals(0, streams.get())
        link.hold("screen")
        link.status.first { it.connected }
        assertEquals("r", rings.receive().fresh.single().id)
        link.release("screen")
        link.status.first { !it.connected }
    }

    @Test fun `a new network drops the old connection and connects at once`() = soon {
        link.hold("pings")
        link.status.first { it.connected }
        rings.receive()
        link.retryNow()
        assertTrue(rings.receive().fresh.isEmpty()) // connected again, and the same request does not ring twice
        assertEquals(2, streams.get())
    }

    @Test fun `comes back by itself after the computer hangs up`() = soon {
        stream = { stream = ::open; MockResponse(body = "event: ready\ndata: {}\n\n") }
        link.hold("pings")
        rings.receive()
        rings.receive()
        link.status.first { it.connected }
        assertEquals(2, streams.get())
    }

    @Test fun `a removed phone says so and stops hammering, but still listens for a retry`() = soon {
        loginStatus = 401
        link.hold("pings")
        val s = link.status.first { it.reason != null }
        assertFalse(s.connected)
        assertTrue(s.reason!!, s.reason!!.contains("no longer paired"))
        val before = server.requestCount
        Thread.sleep(2_500)
        assertEquals(before, server.requestCount)
        loginStatus = 200
        link.retryNow()
        link.status.first { it.connected }
    }
}
