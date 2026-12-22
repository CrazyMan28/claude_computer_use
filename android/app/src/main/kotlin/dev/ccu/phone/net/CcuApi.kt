package dev.ccu.phone.net

import dev.ccu.phone.core.ApprovalRequest
import dev.ccu.phone.core.BadRequest
import dev.ccu.phone.core.Decision
import dev.ccu.phone.core.Json
import dev.ccu.phone.core.JsonError
import dev.ccu.phone.core.Names
import dev.ccu.phone.core.PairingLink
import dev.ccu.phone.core.Signing
import dev.ccu.phone.core.VisibleText
import dev.ccu.phone.core.Waiting
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.IOException
import java.security.cert.CertificateException
import java.util.Base64
import java.util.concurrent.TimeUnit

/** Holds a private key and signs with it. Nothing else in this file sees one. */
interface Signer {
    /** Base64 of the DER SubjectPublicKeyInfo. */
    val publicKey: String

    /** DER ECDSA with SHA-256. */
    fun sign(data: ByteArray): ByteArray
}

data class Endpoint(val host: String, val port: Int, val pin: String)

data class Reply(val status: Int, val text: String)

/** Something went wrong. The message is plain words, safe to show. */
class CcuError(val reason: Reason, message: String) : Exception(message) {
    enum class Reason { OFFLINE, WRONG_COMPUTER, REMOVED, REFUSED }
}

private const val MAX_REPLY = 8L * 1024 * 1024
private val JSON = "application/json".toMediaType()

/** One pinned connection to one computer. */
private class Http(private val endpoint: Endpoint) {
    private val client: OkHttpClient = pinnedClient(endpoint.pin)

    // The server sends a comment every 25 seconds, so a minute of silence means the link is dead.
    private val streams = client.newBuilder().readTimeout(60, TimeUnit.SECONDS).build()

    suspend fun send(method: String, path: String, body: String?, token: String?): Reply =
        open(client, method, path, body, token) { r ->
            val source = r.body.source()
            if (source.request(MAX_REPLY + 1)) throw CcuError(CcuError.Reason.REFUSED, "The computer sent too much.")
            Reply(r.code, source.readByteArray().decodeToString())
        }

    /** [read] returns the status when it isn't 200, otherwise it runs until the stream ends. */
    suspend fun stream(path: String, token: String, onEvent: suspend (String) -> Unit): Int =
        open(streams, "GET", path, null, token) { r ->
            if (r.code == 200) {
                val source = r.body.source()
                while (true) {
                    val line = source.readUtf8LineStrict(8192)
                    if (line.startsWith("event:")) onEvent(line.removePrefix("event:").trim())
                }
            }
            r.code
        }

    private suspend fun <T> open(client: OkHttpClient, method: String, path: String, body: String?, token: String?,
                                 read: suspend (Response) -> T): T {
        val base = HttpUrl.Builder().scheme("https").host(endpoint.host).port(endpoint.port).build()
        val url = base.resolve(path)?.takeIf { it.host == base.host && it.port == base.port && it.isHttps }
            ?: throw CcuError(CcuError.Reason.REFUSED, "Bad address.")
        val request = Request.Builder().url(url).method(method, if (method == "POST") (body ?: "{}").toRequestBody(JSON) else null)
        if (token != null) request.header("Authorization", "Bearer $token")
        val call = client.newCall(request.build())
        return call.cancellable { call.execute().use { read(it) } }
    }

    /** Runs blocking network work; cancelling the coroutine closes the socket. */
    private suspend fun <T> Call.cancellable(work: suspend () -> T): T = coroutineScope {
        val hangUp = launch(start = CoroutineStart.UNDISPATCHED) {
            try {
                awaitCancellation()
            } finally {
                cancel()
            }
        }
        try {
            withContext(Dispatchers.IO) { work() }
        } catch (e: IOException) {
            coroutineContext.ensureActive()
            throw explain(e)
        } finally {
            hangUp.cancel()
        }
    }

    private fun explain(e: IOException): CcuError =
        if (generateSequence<Throwable>(e) { it.cause }.take(8).any { it is CertificateException })
            CcuError(CcuError.Reason.WRONG_COMPUTER,
                "Something else is answering at your computer's address. If you reinstalled ccu there, pair again.")
        else CcuError(CcuError.Reason.OFFLINE, "Can't reach your computer. Check that it is on and Tailscale is connected on both.")
}

private fun damaged(): Nothing = throw CcuError(CcuError.Reason.REFUSED, "The computer sent an answer this app can't read.")

private fun Reply.obj(): Map<*, *> = try {
    Json.parse(text) as? Map<*, *> ?: damaged()
} catch (_: JsonError) {
    damaged()
}

private fun Map<*, *>.str(key: String): String = this[key] as? String ?: damaged()

/** The answer's fields, or the server's own words about why not. */
private fun Reply.ok(): Map<*, *> {
    if (status in 200..299) return obj()
    val words = runCatching { obj()["error"] as? String }.getOrNull()
    throw CcuError(CcuError.Reason.REFUSED, words?.let { VisibleText.plain(it).take(300) } ?: "The computer refused ($status).")
}

/** Talks to one paired computer, signing in with the session key when needed. */
class CcuApi(endpoint: Endpoint, private val computer: String, private val device: String, private val session: Signer,
             private val clock: () -> Double = { System.currentTimeMillis() / 1000.0 }) {
    private val http = Http(endpoint)
    private val login = Mutex()
    private var token: String? = null

    /** How far the computer's clock is ahead of this phone's, in seconds. */
    @Volatile private var ahead = 0.0

    /** The computer's time, because that is what every request runs out by. A phone can be minutes off. */
    fun now(): Double = clock() + ahead

    /** Any status can come back here, except 401: that means this phone was removed. */
    suspend fun call(method: String, path: String, body: String? = null): Reply =
        signedIn({ it.status == 401 }) { http.send(method, path, body, it) }

    /**
     * Here [Waiting.expires] is by this phone's own clock, which is what its notifications go by. The title comes from the
     * bytes that get signed, like on the screen that shows them. What can't be read there has none here.
     */
    suspend fun waiting(): List<Waiting> = requests().map { r ->
        val id = r.str("id")
        val title = try {
            Names.title(ApprovalRequest.parse(Base64.getDecoder().decode(r.str("raw")), computer, id, now()))
        } catch (_: BadRequest) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }
        Waiting(id, title ?: "A request is waiting", ((r["expires"] as? Number)?.toDouble() ?: damaged()) - ahead)
    }

    /** The exact bytes of a waiting request, or null if it is no longer waiting. */
    suspend fun raw(id: String): ByteArray? {
        val found = requests().filter { it.str("id") == id }
        if (found.size > 1) damaged()
        return found.firstOrNull()?.let {
            try {
                Base64.getDecoder().decode(it.str("raw"))
            } catch (_: IllegalArgumentException) {
                damaged()
            }
        }
    }

    /** How a request ended, or null if the computer no longer knows it. */
    suspend fun outcome(id: String): String? =
        call("GET", "/v1/requests/$id").takeIf { it.status != 404 }?.ok()?.str("status")

    suspend fun resolve(id: String, decision: Decision, signature: ByteArray): String =
        call("POST", "/v1/requests/$id/resolve", Json.write(mapOf(
            "decision" to decision.wire, "signature" to Base64.getEncoder().encodeToString(signature)))).ok().str("status")

    /** Turns the code from the browser into the request it belongs to. */
    suspend fun lookUpSignIn(code: String): String =
        call("POST", "/v1/signin/lookup", Json.write(mapOf("code" to code))).ok().str("request")

    /** Returns how many parts failed to stop. */
    suspend fun stopEverything(): Int = (call("POST", "/v1/stop").ok()["failed"] as? Long ?: 0L).toInt()

    /** Stays connected and reports each event name. Only ever ends by throwing. */
    suspend fun events(onEvent: suspend (String) -> Unit) {
        val status = signedIn({ it == 401 }) { http.stream("/v1/events", it, onEvent) }
        throw CcuError(CcuError.Reason.OFFLINE, "The computer refused the connection ($status).")
    }

    private suspend fun requests(): List<Map<*, *>> {
        val state = call("GET", "/v1/state").ok()
        ahead = (state["now"] as? Number)?.toDouble()?.let { it - clock() } ?: 0.0
        val list = state["requests"] as? List<*> ?: damaged()
        return list.map { it as? Map<*, *> ?: damaged() }
    }

    private suspend fun <T> signedIn(ended: (T) -> Boolean, block: suspend (String) -> T): T {
        val first = tokenOtherThan(null)
        val answer = block(first)
        if (!ended(answer)) return answer
        return block(tokenOtherThan(first)).also { if (ended(it)) removed() }
    }

    private suspend fun tokenOtherThan(old: String?): String = login.withLock {
        token?.takeIf { it != old } ?: signIn().also { token = it }
    }

    private suspend fun signIn(): String {
        val c = http.send("POST", "/v1/login/challenge", Json.write(mapOf("device" to device)), null).ok()
        if (c.str("computer") != computer) {
            throw CcuError(CcuError.Reason.WRONG_COMPUTER, "A different computer answered. If you set ccu up again there, pair again.")
        }
        val challenge = c.str("challenge")
        val signature = withContext(Dispatchers.IO) { session.sign(Signing.loginInput(computer, device, challenge)) }
        val answer = http.send("POST", "/v1/login", Json.write(mapOf(
            "device" to device, "challenge" to challenge, "signature" to Base64.getEncoder().encodeToString(signature))), null)
        if (answer.status == 401) removed()
        return answer.ok().str("token")
    }

    private fun removed(): Nothing =
        throw CcuError(CcuError.Reason.REMOVED, "This phone is no longer paired with that computer. Pair again.")
}

sealed interface Paired {
    data class Done(val device: String) : Paired

    /** Another phone has to approve this one first. The owner compares [mark] on both. */
    data class Waiting(val poll: String, val mark: String) : Paired
}

/** The two calls a phone can make before it is paired. */
class PairingApi(endpoint: Endpoint, private val code: String, private val computer: String) {
    constructor(link: PairingLink) : this(Endpoint(link.host, link.port, link.pin), link.code, link.computer)

    private val http = Http(endpoint)

    suspend fun pair(name: String, approvalKey: String, sessionKey: String): Paired {
        val reply = http.send("POST", "/v1/pair", Json.write(mapOf(
            "code" to code, "name" to name, "approval_key" to approvalKey, "session_key" to sessionKey)), null)
        val o = reply.ok()
        if (o.str("computer") != computer) {
            throw CcuError(CcuError.Reason.WRONG_COMPUTER, "A different computer answered. Make a new code and try again.")
        }
        if (reply.status != 202) return Paired.Done(o.str("device"))
        // Worked out here, not taken from the computer, so it says which key is really being added.
        return Paired.Waiting(o.str("poll"), Signing.mark(approvalKey))
    }

    /** The request's status, and this phone's id once it is approved. */
    suspend fun status(poll: String): Pair<String, String?> =
        http.send("POST", "/v1/pair/status", Json.write(mapOf("poll" to poll)), null).ok()
            .let { it.str("status") to it["device"] as? String }
}
