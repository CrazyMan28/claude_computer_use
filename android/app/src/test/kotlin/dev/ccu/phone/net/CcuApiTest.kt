package dev.ccu.phone.net

import dev.ccu.phone.core.Json
import kotlinx.coroutines.runBlocking
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Before
import org.junit.Test
import dev.ccu.phone.core.Signing

/** What the client does when the server misbehaves or its session ends. */
class CcuApiTest {
    private val cert = HeldCertificate.Builder().commonName("ccu").build()
    private val server = MockWebServer()
    private val routes = HashMap<String, (RecordedRequest) -> MockResponse>()
    private var logins = 0
    private lateinit var api: CcuApi
    private var phoneClock = 5.0

    @Before fun start() {
        server.useHttps(HandshakeCertificates.Builder().heldCertificate(cert).build().sslSocketFactory())
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) =
                routes["${request.method} ${request.url.encodedPath}"]?.invoke(request) ?: MockResponse(code = 404, body = "{}")
        }
        server.start()
        routes["POST /v1/login/challenge"] = { MockResponse(body = """{"challenge":"c","computer":"pc_x"}""") }
        routes["POST /v1/login"] = { logins++; MockResponse(body = """{"token":"t$logins","expires":9e9}""") }
        api = CcuApi(Endpoint("127.0.0.1", server.port, Signing.sha256Hex(cert.certificate.encoded)), "pc_x", "dev_x", SoftKey()) { phoneClock }
    }

    @After fun stop() = server.close()

    private fun refused(block: suspend () -> Unit) = assertThrows(CcuError::class.java) { runBlocking { block() } }

    @Test fun `logs in once, and again when the session ends`() = runBlocking {
        var good = "Bearer t1"
        routes["GET /v1/state"] = { if (it.headers["Authorization"] == good) MockResponse(body = "{}") else MockResponse(code = 401, body = "{}") }
        repeat(3) { assertEquals(200, api.call("GET", "/v1/state").status) }
        assertEquals(1, logins)
        good = "Bearer t2"
        assertEquals(200, api.call("GET", "/v1/state").status)
        assertEquals(2, logins)
    }

    @Test fun `a server error passes through, a refusal keeps its words`() = runBlocking {
        routes["POST /v1/change"] = { MockResponse(code = 400, body = """{"error":"no such client"}""") }
        assertEquals(400, api.call("POST", "/v1/change", "{}").status)
        routes["POST /v1/signin/lookup"] = { MockResponse(code = 400, body = """{"error":"That code is wrong"}""") }
        assertEquals("That code is wrong", refused { api.lookUpSignIn("AB12") }.message)
    }

    @Test fun `sign-in lookup sends the code and returns the request id`() = runBlocking {
        routes["POST /v1/signin/lookup"] = {
            assertEquals(mapOf("code" to "AB\"12"), Json.parse(it.body!!.utf8()))
            MockResponse(body = """{"request":"req_9"}""")
        }
        assertEquals("req_9", api.lookUpSignIn("AB\"12"))
    }

    @Test fun `huge, broken or duplicate-key answers are refused`() {
        for (body in listOf("x".repeat(9 shl 20), "nope", """{"requests":[],"requests":[]}""", """{"requests":[{"id":5}]}""", "[]")) {
            routes["GET /v1/state"] = { MockResponse(body = body) }
            refused { api.waiting() }
        }
    }

    @Test fun `a request listed twice or with bad base64 is refused`() {
        val one = """{"id":"r","kind":"tool","actor":"g","target":"t","expires":9e9,"raw":"e30="}"""
        routes["GET /v1/state"] = { MockResponse(body = """{"requests":[$one,$one]}""") }
        refused { api.raw("r") }
        routes["GET /v1/state"] = { MockResponse(body = """{"requests":[${one.replace("e30=", "e3 0=")}]}""") }
        refused { api.raw("r") }
    }

    @Test fun `nobody answering is offline`() {
        server.close()
        assertEquals(CcuError.Reason.OFFLINE, refused { api.call("GET", "/v1/state") }.reason)
    }

    @Test fun `loading a request gives its exact bytes, a reason it can't be read, or how it ended`() = runBlocking {
        val good = """{"v":1,"computer":"pc_x","id":"r","nonce":"n","policy_revision":"p","kind":"tool","actor":"g","target":"t","project":"","message":"m","limits":{},"created":1,"expires":100}"""
        fun serve(raw: String) {
            val b64 = java.util.Base64.getEncoder().encodeToString(raw.toByteArray())
            routes["GET /v1/state"] = { MockResponse(body = """{"requests":[{"id":"r","kind":"tool","actor":"g","target":"t","expires":100,"raw":"$b64"}]}""") }
        }
        serve(good)
        val ready = api.load("r", "pc_x") as Loaded.Ready
        assertEquals(good, ready.raw.decodeToString())
        assertEquals("m", ready.request.message)

        for ((raw, now) in listOf(good.replace("pc_x", "pc_y") to 5.0, good.replace("\"id\":\"r\"", "\"id\":\"q\"") to 5.0, good to 100.0, "junk" to 5.0)) {
            serve(raw)
            phoneClock = now
            assertEquals(raw, (api.load("r", "pc_x") as Loaded.Unreadable).raw.decodeToString())
        }

        routes["GET /v1/state"] = { MockResponse(body = """{"requests":[]}""") }
        assertEquals(Loaded.Over(null), api.load("r", "pc_x"))
        routes["GET /v1/requests/r"] = { MockResponse(body = """{"status":"voided"}""") }
        assertEquals(Loaded.Over("voided"), api.load("r", "pc_x"))
    }

    /** Read from the signed bytes, like on the screen that approves. What the state says next to them isn't signed. */
    @Test fun `a notification has the title of the request itself`() = runBlocking {
        suspend fun title(raw: String): String {
            val b64 = java.util.Base64.getEncoder().encodeToString(raw.toByteArray())
            routes["GET /v1/state"] = { MockResponse(body = """{"requests":[{"id":"r","kind":"tool","actor":"desktop","target":"x","expires":100,"raw":"$b64"}]}""") }
            return api.waiting().single().title
        }
        val good = """{"v":1,"computer":"pc_x","id":"r","nonce":"n","policy_revision":"p","kind":"agent_start","actor":"codex","target":"codex-1","project":"","message":"m","limits":{"labels":{"codex-1":"Codex (work)"}},"created":1,"expires":100}"""
        assertEquals("Codex wants to message Codex (work)", title(good))
        for (odd in listOf(good.replace("agent_start", "brand_new"), good.replace("pc_x", "pc_y"), "junk", "")) assertEquals(odd, "A request is waiting", title(odd))
    }

    @Test fun `the computer's clock decides, not this phone's`() = runBlocking {
        val raw = java.util.Base64.getEncoder().encodeToString(
            """{"v":1,"computer":"pc_x","id":"r","nonce":"n","policy_revision":"p","kind":"tool","actor":"g","target":"t","project":"","message":"m","limits":{},"created":10000,"expires":10600}""".toByteArray())
        fun serve(now: String) {
            routes["GET /v1/state"] = { MockResponse(body = """{$now"requests":[{"id":"r","kind":"tool","actor":"g","target":"t","expires":10600,"raw":"$raw"}]}""") }
        }
        // Ten minutes fast, or two hours slow: the request is a hundred seconds old either way.
        for (phone in listOf(10700.0, 2900.0)) {
            phoneClock = phone
            serve("\"now\":10100,")
            assertEquals("m", (api.load("r", "pc_x") as Loaded.Ready).request.message)
            assertEquals(10100.0, api.now(), 0.001)
            assertEquals(phone + 500, api.waiting().single().expires, 0.001) // by this phone's clock, for its notifications
            phoneClock = phone + 30
            assertEquals(10130.0, api.now(), 0.001)
        }
        // An older ccu says no time, and nonsense counts as none.
        phoneClock = 10200.0
        for (now in listOf("", "\"now\":\"soon\",", "\"now\":null,")) {
            serve(now)
            assertEquals(10600.0, api.waiting().single().expires, 0.001)
            assertEquals(10200.0, api.now(), 0.001)
        }
    }
}
