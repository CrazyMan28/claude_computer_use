package dev.ccu.phone.net

import dev.ccu.phone.core.ApprovalRequest
import dev.ccu.phone.core.Decision
import dev.ccu.phone.core.Json
import dev.ccu.phone.core.Kind
import dev.ccu.phone.core.Signing
import dev.ccu.phone.core.Warning
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/** The Kotlin client against the real Python server code, over real TLS, in a throwaway home. */
class InteropTest {
    @get:Rule val tmp = TemporaryFolder()
    private lateinit var python: Process
    private lateinit var endpoint: Endpoint
    private lateinit var computer: String

    @Before fun start() {
        val repo = File(System.getProperty("ccu.repo")!!)
        val exe = System.getenv("CCU_PYTHON")?.let(::File)
            ?: listOf(".venv/Scripts/python.exe", ".venv/bin/python").map(repo::resolve).firstOrNull { it.exists() }
            ?: error("no Python with ccu's packages: make .venv in the repo or set CCU_PYTHON")
        python = ProcessBuilder(exe.path, "-B", repo.resolve("android/tools/interop_server.py").path).apply {
            environment()["CCU_HOME"] = tmp.newFolder("home").path
            environment()["CCU_DATA_DIR"] = tmp.newFolder("data").path
            environment()["PYTHONUTF8"] = "1"
            redirectError(tmp.root.resolve("stderr.txt"))
        }.start()
        val hello = read()
        endpoint = Endpoint("127.0.0.1", (hello["port"] as Long).toInt(), hello["fingerprint"] as String)
        computer = hello["computer"] as String
    }

    @After fun stop() {
        python.outputStream.close()
        if (!python.waitFor(10, java.util.concurrent.TimeUnit.SECONDS)) python.destroyForcibly().waitFor()
    }

    private fun read(): Map<*, *> {
        while (true) {
            val line = reader().readLine()
                ?: error("server ended: ${tmp.root.resolve("stderr.txt").readText()}")
            if (line.startsWith("{")) return Json.parse(line) as Map<*, *>
        }
    }

    private var lines: java.io.BufferedReader? = null
    private fun reader() = lines ?: python.inputStream.bufferedReader().also { lines = it }

    private fun pc(vararg cmd: Pair<String, Any?>): Map<*, *> {
        python.outputStream.write((Json.write(mapOf(*cmd)) + "\n").toByteArray())
        python.outputStream.flush()
        return read().also { check("error" !in it) { it } }
    }

    private inner class Phone(val name: String) {
        val approval = SoftKey()
        val session = SoftKey()
        lateinit var device: String
        val api by lazy { CcuApi(endpoint, computer, device, session) }

        suspend fun pair(code: String = pc("do" to "pair")["code"] as String) =
            PairingApi(endpoint, code, computer).pair(name, approval.publicKey, session.publicKey)
                .also { if (it is Paired.Done) device = it.device }
    }

    private suspend fun first() = Phone("Pixel é").also { assertTrue(it.pair() is Paired.Done) }

    private fun ask(message: String, kind: String = "agent_start") = pc("do" to "ask", "kind" to kind, "actor" to "grok",
        "target" to "claude", "project" to "music-app", "message" to message, "ttl" to 600, "limits" to mapOf("minutes" to 30))["id"] as String

    @Test fun `pair, log in, read, approve`() = runBlocking {
        val phone = first()
        assertEquals(listOf("Pixel é"), pc("do" to "phones")["phones"])
        val message = "Fix é 漢 😀\n\"quoted\" \\ \u202E \u0000 end"
        val id = ask(message)

        val waiting = phone.api.waiting().single()
        assertEquals(listOf(id, "Grok bot wants to message the agent claude"), listOf(waiting.id, waiting.title))
        val raw = phone.api.raw(id)!!
        val r = ApprovalRequest.parse(raw, computer, id, System.currentTimeMillis() / 1000.0)
        assertEquals(message, r.message)
        assertEquals(Kind.AGENT_START, r.kind)
        assertEquals("music-app", r.project)

        assertEquals("approved", phone.api.resolve(id, Decision.APPROVE, phone.approval.sign(Signing.approvalInput(Decision.APPROVE, raw))))
        assertEquals("approved", pc("do" to "outcome", "id" to id)["status"])
        assertEquals("approved", phone.api.outcome(id))
        assertNull(phone.api.raw(id))
        assertTrue(phone.api.waiting().isEmpty())
    }

    /** The computer's own request code, with the names of docs/api.md. What makes these requests is tested over there. */
    @Test fun `messages between agents, window tools and hooks arrive whole and can be answered`() = runBlocking {
        val phone = first()
        val text = "C:\\Users\\you\\.claude\\settings.json\n\"PreToolUse\": [\u202E]"
        for ((kind, actor, target) in listOf(Triple("agent_message", "@grok", "@claude-code"), Triple("window_tool", "claude-code", "Bash"),
            Triple("hook_on", "desktop", "claude-code/check"), Triple("hook_off", "desktop", "codex/check"))) {
            val id = pc("do" to "ask", "kind" to kind, "actor" to actor, "target" to target, "project" to "", "message" to text, "ttl" to 600,
                "limits" to mapOf("from" to "run_7", "to" to "win_3"))["id"] as String
            val l = phone.api.load(id, computer) as Loaded.Ready
            assertEquals(listOf(kind, actor, target, text), listOf(l.request.kind.wire, l.request.actor, l.request.target, l.request.message))
            assertEquals(mapOf("from" to "run_7", "to" to "win_3"), l.request.limits)
            assertEquals("approved", phone.api.resolve(id, Decision.APPROVE, phone.approval.sign(Signing.approvalInput(Decision.APPROVE, l.raw))))
        }
    }

    @Test fun `deny uses the session key, and only for deny`() = runBlocking {
        val phone = first()
        val id = ask("rm -rf")
        val raw = phone.api.raw(id)!!
        val e = assertThrows(CcuError::class.java) {
            runBlocking { phone.api.resolve(id, Decision.APPROVE, phone.session.sign(Signing.approvalInput(Decision.APPROVE, raw))) }
        }
        assertEquals(CcuError.Reason.REFUSED, e.reason)
        assertEquals("bad signature", e.message)
        assertEquals("denied", phone.api.resolve(id, Decision.DENY, phone.session.sign(Signing.approvalInput(Decision.DENY, raw))))
        assertEquals("denied", pc("do" to "outcome", "id" to id)["status"])
    }

    @Test fun `a real unlock works end to end and stop locks again`() = runBlocking {
        val phone = first()
        assertEquals(0, phone.api.stopEverything())
        assertEquals(true, pc("do" to "locked")["locked"])
        val asked = Json.parse(phone.api.call("POST", "/v1/change", """{"op":"unlock"}""").text) as Map<*, *>
        assertEquals("awaiting_approval", asked["status"])
        val id = asked["id"] as String
        assertEquals("Unlock ccu, so agents can work again", phone.api.waiting().single().title)
        val raw = phone.api.raw(id)!!
        assertEquals("change", ApprovalRequest.parse(raw, computer, id, System.currentTimeMillis() / 1000.0).kind.wire)
        phone.api.resolve(id, Decision.APPROVE, phone.approval.sign(Signing.approvalInput(Decision.APPROVE, raw)))
        assertEquals(false, pc("do" to "locked")["locked"])
    }

    /** The red warning is found by the computer's words, so this uses its own. */
    @Test fun `a change that ends the asking is called what it does, and warns`() = runBlocking {
        val phone = first()
        fun change(vararg fields: Pair<String, Any?>) = runBlocking { Json.parse(phone.api.call("POST", "/v1/change", Json.write(mapOf(*fields))).text) as Map<*, *> }
        assertEquals("done", change("op" to "window_rules", "app" to "claude-code", "run" to "ask")["status"])
        val id = change("op" to "window_rules", "app" to "claude-code", "run" to "allow")["id"] as String
        val r = (phone.api.load(id, computer) as Loaded.Ready).request
        assertEquals("Let your Claude Code windows run commands and everything else WITHOUT asking you", phone.api.waiting().single().title)
        assertEquals(1L, r.changes)
        assertEquals(listOf(Warning.WITHOUT_ASKING), r.warnings)
    }

    @Test fun `a second phone waits for the first one`() = runBlocking {
        val one = first()
        val two = Phone("Tablet")
        val wait = two.pair() as Paired.Waiting
        assertEquals(Signing.mark(two.approval.publicKey), wait.mark)
        val pairing = PairingApi(endpoint, "x", computer)
        assertEquals("awaiting_approval" to null, pairing.status(wait.poll))
        val id = one.api.waiting().single().id
        val raw = one.api.raw(id)!!
        assertTrue(ApprovalRequest.parse(raw, computer, id, System.currentTimeMillis() / 1000.0).message.contains("(check code ${wait.mark})"))
        one.api.resolve(id, Decision.APPROVE, one.approval.sign(Signing.approvalInput(Decision.APPROVE, raw)))
        val (status, device) = pairing.status(wait.poll)
        assertEquals("approved", status)
        two.device = device!!
        assertEquals(200, two.api.call("GET", "/v1/state").status)
    }

    @Test fun `a used code, a wrong computer id, a wrong pin and a removed phone are told apart`() {
        runBlocking {
            val code = pc("do" to "pair")["code"] as String
            val phone = Phone("a").also { it.pair(code) }
            fun reason(block: suspend () -> Unit) = assertThrows(CcuError::class.java) { runBlocking { block() } }.reason
            assertEquals(CcuError.Reason.REFUSED, reason { Phone("b").pair(code) })
            assertEquals(CcuError.Reason.WRONG_COMPUTER,
                reason { CcuApi(endpoint, "pc_other", phone.device, phone.session).call("GET", "/v1/state") })
            assertEquals(CcuError.Reason.WRONG_COMPUTER,
                reason { CcuApi(endpoint.copy(pin = "ab".repeat(32)), computer, phone.device, phone.session).call("GET", "/v1/state") })
            assertEquals(200, phone.api.call("GET", "/v1/state").status)
            pc("do" to "unpair")
            assertEquals(CcuError.Reason.REMOVED, reason { phone.api.call("GET", "/v1/state") })
        }
    }

    @Test fun `events arrive while connected, and cancelling hangs up`() = runBlocking {
        val phone = first()
        val seen = Channel<String>(Channel.UNLIMITED)
        val job = launch(Dispatchers.IO) { phone.api.events { seen.send(it) } }
        withTimeout(10_000) {
            assertEquals("ready", seen.receive())
            ask("hello")
            assertEquals("changed", seen.receive())
            job.cancel()
            job.join()
        }
        assertFalse(job.isActive)
    }

    @Test fun `Grok signs in with a typed code while nothing is waiting`() = runBlocking {
        val phone = first()
        pc("do" to "open_remote")
        val browser = pc("do" to "browser", "code" to "BCDFGHJK", "peer" to "203.0.113.7")["id"] as String
        assertTrue(phone.api.waiting().isEmpty())
        val wrong = assertThrows(CcuError::class.java) { runBlocking { phone.api.lookUpSignIn("ZZZZ-ZZZZ") } }
        assertEquals("That code is wrong, used or too old. Start again from Grok", wrong.message)
        assertTrue(phone.api.waiting().isEmpty())

        val id = phone.api.lookUpSignIn("bcdf-ghjk")
        assertEquals(id, phone.api.waiting().single().id)
        val raw = phone.api.raw(id)!!
        val r = ApprovalRequest.parse(raw, computer, id, System.currentTimeMillis() / 1000.0)
        assertEquals(Kind.GROK_SIGN_IN, r.kind)
        assertEquals("internet", r.actor)
        assertTrue(r.message.contains("https://grok.example/cb"))
        assertTrue(r.message, r.message.contains("203.0.113.7"))
        assertEquals("waiting", pc("do" to "browser_status", "id" to browser)["status"])
        phone.api.resolve(id, Decision.APPROVE, phone.approval.sign(Signing.approvalInput(Decision.APPROVE, raw)))
        assertEquals("approved", pc("do" to "browser_status", "id" to browser)["status"])
    }

    @Test fun `the page can allow connecting and sign Grok out, with or without a body`() = runBlocking {
        val phone = first()
        assertEquals("Open internet access first", (Json.parse(phone.api.call("POST", "/v1/remote/pairing").text) as Map<*, *>)["error"])
        pc("do" to "open_remote")
        for (body in listOf(null, "{}")) assertEquals(200, phone.api.call("POST", "/v1/remote/pairing", body).status)
        assertEquals(true, pc("do" to "remote_state")["pairing"])
        for (body in listOf(null, "{}")) assertEquals(200, phone.api.call("POST", "/v1/remote/disconnect", body).status)
        assertEquals(2L, pc("do" to "remote_state")["epoch"])
    }

    @Test fun `the exact bytes are what gets signed`() = runBlocking {
        val phone = first()
        val id = ask("x")
        val a = phone.api.raw(id)!!
        assertArrayEquals(a, phone.api.raw(id)!!)
        // One changed byte and the computer refuses.
        val changed = a.clone().also { it[it.size - 2] = ' '.code.toByte() }
        assertThrows(CcuError::class.java) {
            runBlocking { phone.api.resolve(id, Decision.APPROVE, phone.approval.sign(Signing.approvalInput(Decision.APPROVE, changed))) }
        }
        Unit
    }
}
