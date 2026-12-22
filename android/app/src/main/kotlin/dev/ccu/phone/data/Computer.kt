package dev.ccu.phone.data

import dev.ccu.phone.core.Json
import dev.ccu.phone.core.JsonError
import dev.ccu.phone.core.Tailnet

/** A paired computer. No secrets: the private keys stay in Android Keystore under [key]. */
data class Computer(
    val key: String, val label: String, val host: String, val port: Int, val pin: String,
    val computer: String, val device: String,
) {
    init {
        require(Tailnet.isTailscale(host)) { "not a Tailscale address" }
        require(port in 1..65535 && Regex("[0-9a-f]{64}").matches(pin)) { "damaged" }
    }
}

/** Every paired computer, the one in use, and whether requests may ring in the background. */
data class Computers(val list: List<Computer> = emptyList(), val activeKey: String? = null, val pings: Boolean = true) {
    val active: Computer? get() = list.find { it.key == activeKey }

    /** Pairing the same computer again replaces the old entry. */
    fun add(c: Computer): Computers = copy(list = list.filter { it.computer != c.computer } + c, activeKey = c.key)

    fun remove(key: String): Computers {
        val left = list.filter { it.key != key }
        return copy(list = left, activeKey = if (activeKey == key) left.firstOrNull()?.key else activeKey)
    }

    fun activate(key: String): Computers = if (list.any { it.key == key }) copy(activeKey = key) else this

    fun toJson(): String = Json.write(mapOf("active" to activeKey, "pings" to pings, "computers" to list.map {
        mapOf("key" to it.key, "label" to it.label, "host" to it.host, "port" to it.port, "pin" to it.pin,
            "computer" to it.computer, "device" to it.device)
    }))

    companion object {
        /** Throws IllegalArgumentException if anything is off. */
        fun fromJson(text: String): Computers {
            fun bad(): Nothing = throw IllegalArgumentException("damaged")
            val o = try {
                Json.parse(text) as? Map<*, *> ?: bad()
            } catch (_: JsonError) {
                bad()
            }
            val list = (o["computers"] as? List<*> ?: bad()).map { item ->
                val c = item as? Map<*, *> ?: bad()
                fun s(k: String) = c[k] as? String ?: bad()
                Computer(s("key"), s("label"), s("host"), (c["port"] as? Long ?: bad()).toInt(), s("pin"), s("computer"), s("device"))
            }
            return Computers(list, o["active"] as? String, o["pings"] as? Boolean ?: bad())
        }
    }
}
