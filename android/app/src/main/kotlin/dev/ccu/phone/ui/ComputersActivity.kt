package dev.ccu.phone.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.ccu.phone.CcuApp
import dev.ccu.phone.bg.Link
import dev.ccu.phone.bg.PingService
import dev.ccu.phone.data.Computer
import dev.ccu.phone.data.Computers

class ComputersActivity : SecureActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = CcuApp.of(this)
        setContent {
            CcuTheme {
                val computers by app.store.computers.collectAsStateWithLifecycle()
                val status by app.link.status.collectAsStateWithLifecycle()
                ComputersScreen(computers, status,
                    use = { c -> app.store.update { it.activate(c.key) } },
                    remove = app::remove,
                    pings = { on -> app.store.update { it.copy(pings = on) }; PingService.sync(app) },
                    pair = { startActivity(Intent(this, PairActivity::class.java)) },
                    stop = { startActivity(Intent(this, StopActivity::class.java)) },
                    close = ::finish) { Reachable(); if (!status.connected && status.reason != null) LocalNetworkRow() }
            }
        }
    }
}

@Composable
fun ComputersScreen(computers: Computers, status: Link.Status, use: (Computer) -> Unit, remove: (Computer) -> Unit, pings: (Boolean) -> Unit,
                    pair: () -> Unit, stop: () -> Unit, close: () -> Unit, phoneSettings: @Composable () -> Unit) = Page {
    var removing by remember { mutableStateOf<Computer?>(null) }
    Title("Computers")
    if (computers.list.isEmpty()) Body("This phone isn't paired with a computer yet.")
    Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        for (c in computers.list) {
            val active = c.key == computers.activeKey
            Plate {
                Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).selectable(active, role = Role.RadioButton) { use(c) },
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    RadioButton(active, null)
                    Column {
                        Text(c.label, color = palette.ink, style = MaterialTheme.typography.titleMedium)
                        Body(when {
                            !active -> "Not in use, so it can't ring here"
                            status.connected -> "Connected"
                            else -> status.reason ?: "Connecting"
                        }, color = palette.soft)
                        Body(c.host, color = palette.soft)
                    }
                }
                QuietButton("Remove", { removing = c }, color = palette.bad)
            }
        }
    }
    MainButton("Pair with a computer", pair, Modifier.fillMaxWidth())
    if (computers.list.isNotEmpty()) {
        Heading("Hearing about requests")
        Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).toggleable(computers.pings, role = Role.Switch, onValueChange = pings),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            Column(Modifier.weight(1f)) {
                Body("Ring when a request comes in")
                Body("Keeps a connection open over Tailscale, also after a restart. Nothing goes through a push service.", color = palette.soft)
            }
            Switch(computers.pings, null)
        }
        phoneSettings()
        Heading("Emergency")
        MainButton("Stop everything", stop, Modifier.fillMaxWidth(), color = palette.stop, textColor = Color.White)
    }
    QuietButton("Close", close, Modifier.fillMaxWidth())

    removing?.let { c ->
        AlertDialog(onDismissRequest = { removing = null },
            title = { Text("Remove ${c.label}?") },
            text = { Text("This deletes this phone's keys for it, so it can't approve anything there any more. If it is the computer's only phone, nothing can be approved until you pair one again. Also remove this phone in ccu on the computer.",
                style = MaterialTheme.typography.bodyLarge) },
            confirmButton = { MainButton("Remove", { remove(c); removing = null }, color = palette.stop, textColor = Color.White) },
            dismissButton = { QuietButton("Keep it", { removing = null }) })
    }
}
