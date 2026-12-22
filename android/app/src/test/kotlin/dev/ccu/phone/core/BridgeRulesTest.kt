package dev.ccu.phone.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BridgeRulesTest {
    @Test fun `the page can use the shared routes`() {
        for ((m, p) in listOf("GET" to "/v1/state", "GET" to "/v1/audit", "GET" to "/v1/audit?limit=200",
            "POST" to "/v1/change", "GET" to "/v1/requests/req_aB-9", "POST" to "/v1/stop",
            "GET" to "/v1/runs/run_x/output", "GET" to "/v1/runs/run_x/output?after=c1", "GET" to "/v1/runs/run_x/output?after=",
            "POST" to "/v1/runs/run_x/stop", "POST" to "/v1/remote", "POST" to "/v1/screen",
            "POST" to "/v1/remote/pairing", "POST" to "/v1/remote/disconnect"))
            assertTrue("$m $p", BridgeRules.allows(m, p))
    }

    @Test fun `the page can never approve, pair, sign in or listen itself`() {
        for ((m, p) in listOf("POST" to "/v1/requests/req_x/resolve", "GET" to "/v1/requests/req_x/resolve",
            "POST" to "/v1/requests/req_x/deny", "POST" to "/v1/pair", "POST" to "/v1/pair/status", "POST" to "/v1/pair/start",
            "POST" to "/v1/login", "POST" to "/v1/login/challenge", "POST" to "/v1/signin/lookup", "GET" to "/v1/events",
            "POST" to "/v1/devices/dev_x/remove", "GET" to "/v1/setup", "POST" to "/v1/setup/x",
            "GET" to "/v1/remote/pairing", "POST" to "/v1/remote/pairing/status", "POST" to "/v1/remote/pair",
            "POST" to "/v1/remote/disconnect/../../pair", "POST" to "/v1/remote/",
            // Only the computer itself connects other agents and hands out changes.
            "POST" to "/v1/connect", "GET" to "/v1/runs/run_x/patch", "POST" to "/v1/hooks", "GET" to "/v1/hooks/codex/check",
            "POST" to "/host/patch/save", "POST" to "/host/copy"))
            assertFalse("$m $p", BridgeRules.allows(m, p))
    }

    @Test fun `no trick spelling gets through`() {
        for ((m, p) in listOf("POST" to "/v1/state", "GET" to "/v1/change", "get" to "/v1/state", "DELETE" to "/v1/state", "" to "",
            "GET" to "/v1/requests/../pair", "GET" to "/v1/requests/x%2Fresolve", "POST" to "/v1/stop/../requests/r/resolve",
            "POST" to "//v1/stop", "POST" to "/v1/stop/", "POST" to "/v1/stop?x=1", "POST" to "/v1/stop#x", "POST" to "/v1/stop\n",
            "POST" to "/v1/runs/x/stop\r\nX: y", "POST" to "/V1/stop", "GET" to "https://evil.example/v1/state", "GET" to "@evil/v1/state",
            "GET" to "/v1/audit?limit=99999", "GET" to "/v1/audit?limit=5&x=1", "GET" to "/v1/runs/a/b/output",
            "GET" to "/v1/runs/run_x/output?after=a%0d", "GET" to "/v1/requests/" + "a".repeat(65), "GET" to "/v1/requests/",
            "POST" to "/v1\\stop", "GET" to " /v1/state", "GET" to "/v1/state\u0000"))
            assertFalse("$m $p", BridgeRules.allows(m, p))
    }
}
