package dev.ccu.phone

import android.app.Application
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import dev.ccu.phone.bg.Link
import dev.ccu.phone.bg.Notices
import dev.ccu.phone.bg.PingService
import dev.ccu.phone.core.Decision
import dev.ccu.phone.core.Signing
import dev.ccu.phone.data.Computer
import dev.ccu.phone.data.ComputerStore
import dev.ccu.phone.keys.KeyVault
import dev.ccu.phone.net.CcuApi
import dev.ccu.phone.net.Endpoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import java.util.concurrent.ConcurrentHashMap

/** The few things the whole app shares. */
class CcuApp : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    val vault by lazy { KeyVault() }
    val store by lazy { ComputerStore(this) }
    val notices by lazy { Notices(this) }
    val link by lazy {
        Link(scope, store.computers.map { it.active }, ::api, notices::show, notices::clearRequests).also(::watchNetwork)
    }

    /** Grok sign-in requests whose code the owner typed in on this phone. Only these can be approved. */
    val signInChecked: MutableSet<String> = ConcurrentHashMap.newKeySet()

    private val apis = ConcurrentHashMap<String, CcuApi>()

    fun api(c: Computer): CcuApi = apis.getOrPut(c.key) {
        CcuApi(Endpoint(c.host, c.port, c.pin), c.computer, c.device, vault.session(c.key))
    }

    fun add(c: Computer) {
        val old = store.computers.value.list.filter { it.computer == c.computer }
        store.update { it.add(c) }
        old.forEach(::forget)
        PingService.sync(this)
    }

    fun remove(c: Computer) {
        store.update { it.remove(c.key) }
        forget(c)
        PingService.sync(this)
    }

    /** Signs a refusal with the session key. No fingerprint: saying no is always allowed. */
    suspend fun deny(c: Computer, id: String, raw: ByteArray): String {
        val signature = withContext(Dispatchers.IO) { vault.session(c.key).sign(Signing.approvalInput(Decision.DENY, raw)) }
        return api(c).resolve(id, Decision.DENY, signature)
    }

    private fun watchNetwork(link: Link) = getSystemService(ConnectivityManager::class.java)
        .registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
            private var last: Network? = null

            // Also called when Tailscale goes up or down, because a VPN is a network of its own.
            override fun onAvailable(network: Network) {
                if (last != null && last != network) link.retryNow()
                last = network
            }
        })

    private fun forget(c: Computer) {
        apis.remove(c.key)
        vault.delete(c.key)
    }

    companion object {
        fun of(context: Context): CcuApp = context.applicationContext as CcuApp
    }
}
