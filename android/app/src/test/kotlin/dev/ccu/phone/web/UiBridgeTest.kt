package dev.ccu.phone.web

import dev.ccu.phone.core.Json
import dev.ccu.phone.net.CcuError
import dev.ccu.phone.net.Reply
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UiBridgeTest {
    private val calls = ArrayList<List<String?>>()
    private val opened = ArrayList<UiBridge.Screen>()
    private var answer: () -> Reply = { Reply(200, """{"ok":true,"t":1790000000.5}""") }
    private val copied = ArrayList<String>()
    private val dims = ArrayList<Boolean>()
    private val bridge = UiBridge({ m, p, b -> calls += listOf(m, p, b); answer() }, { opened += it }, { copied += it }, { dims += it })

    private fun send(vararg m: Pair<String, Any?>) = runBlocking { bridge.handle(Json.write(mapOf(*m))) }?.let { Json.parse(it) as Map<*, *> }
    private fun call(method: String, path: String, body: Any? = null) = send("do" to "call", "id" to 7, "method" to method, "path" to path, "body" to body)!!

    @Test fun `passes an allowed call on and answers with the same id`() {
        val r = call("POST", "/v1/change", mapOf("op" to "unlock"))
        assertEquals(listOf(listOf("POST", "/v1/change", """{"op":"unlock"}""")), calls)
        assertEquals(mapOf("id" to 7L, "status" to 200L, "body" to mapOf("ok" to true, "t" to 1790000000.5)), r)
    }

    @Test fun `a page can't approve, pair or sign in, whatever it sends`() {
        for (p in listOf("/v1/requests/req_x/resolve", "/v1/pair", "/v1/login", "/v1/login/challenge", "/v1/signin/lookup")) {
            val r = call("POST", p, mapOf("decision" to "approve", "signature" to "x"))
            assertEquals(403L, r["status"])
        }
        assertTrue(calls.isEmpty())
    }

    @Test fun `a page can't ask for a change that has no switch on the phone`() {
        for (body in listOf(mapOf("op" to "client_add", "name" to "x"), mapOf("changes" to listOf(mapOf("op" to "hub", "enabled" to true), mapOf("op" to "client_add", "name" to "x"))), null))
            assertEquals(403L, call("POST", "/v1/change", body)["status"])
        assertTrue(calls.isEmpty())
    }

    @Test fun `a GET carries no body, and big or odd bodies are refused`() {
        call("GET", "/v1/state", mapOf("a" to 1))
        assertEquals(listOf("GET", "/v1/state", null), calls.single())
        assertEquals(413L, call("POST", "/v1/change", mapOf("op" to "hub", "a" to "x".repeat(70_000)))["status"])
        assertEquals(400L, call("POST", "/v1/stop", listOf(1))["status"])
        assertEquals(1, calls.size)
    }

    @Test fun `no connection is status 0 with a plain reason`() {
        answer = { throw CcuError(CcuError.Reason.OFFLINE, "Can't reach your computer.") }
        val r = call("GET", "/v1/state")
        assertEquals(0L, r["status"])
        assertEquals(mapOf("error" to "Can't reach your computer.", "reason" to "Can't reach your computer."), r["body"])
    }

    @Test fun `an unreadable answer has no body`() {
        answer = { Reply(500, "<html>") }
        assertEquals(mapOf("id" to 7L, "status" to 500L, "body" to null), call("GET", "/v1/state"))
    }

    @Test fun `darkens the line above the page, and takes nothing but yes and no for it`() {
        for (on in listOf(true, "yes", 1, null, false)) assertNull(send("do" to "dim", "on" to on))
        assertEquals(listOf(true, false), dims)
    }

    @Test fun `opens native screens by id only`() {
        assertNull(send("do" to "openApproval", "id" to "req_a-1", "raw" to "e30="))
        send("do" to "openSignIn")
        send("do" to "pair")
        for (bad in listOf("", "../x", "a b", "x".repeat(65))) send("do" to "openApproval", "id" to bad)
        send("do" to "openApproval", "id" to 5)
        assertEquals(listOf(UiBridge.Screen.Approval("req_a-1"), UiBridge.Screen.SignIn, UiBridge.Screen.Pair), opened)
    }

    @Test fun `copies one line of plain text, and nothing a terminal would run`() {
        assertNull(send("do" to "copy", "text" to "https://desk.tail1234.ts.net/mcp"))
        for (bad in listOf("", "a\nb", "a\rb", "a\u0000b", "a\u001bb", "x".repeat(2001))) send("do" to "copy", "text" to bad)
        send("do" to "copy", "text" to 5)
        send("do" to "copy")
        assertEquals(listOf("https://desk.tail1234.ts.net/mcp"), copied)
    }

    @Test fun `junk is ignored`() = runBlocking {
        for (m in listOf("", "{", "[]", "5", """{"do":"call"}""", """{"do":"sign","id":1}""", """{"do":"call","id":"x","method":"GET","path":"/v1/state"}"""))
            assertNull(m, bridge.handle(m))
        assertTrue(calls.isEmpty() && opened.isEmpty())
    }
}
