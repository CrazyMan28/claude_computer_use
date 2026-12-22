package dev.ccu.phone.core

import java.io.File

/** ui/test/titles.json: what each request is called. The tests of the pages read it too, so all of them say the same. */
object SharedTitles {
    class Row(val title: String, val exact: String, val request: ApprovalRequest)

    fun file(path: String): String = File(System.getProperty("ccu.repo")!!).resolve(path).readText()

    val rows: List<Row> = ((Json.parse(file("ui/test/titles.json")) as Map<*, *>)["titles"] as List<*>).map { row ->
        val r = row as Map<*, *>
        val raw = Json.write(mapOf("v" to 1, "computer" to "pc_x", "id" to "req_1", "nonce" to "n0", "policy_revision" to "ab12", "kind" to r["kind"],
            "actor" to r["actor"], "target" to r["target"], "project" to "", "message" to (r["message"] ?: "Fix the build"), "limits" to r["limits"],
            "created" to 1000.0, "expires" to 1600.0))
        val title = r["title"] as String
        Row(title, r["exact"] as String? ?: title, ApprovalRequest.parse(raw.toByteArray(), "pc_x", "req_1", 1100.0))
    }
}
