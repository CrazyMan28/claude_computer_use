package dev.ccu.phone.ui

import android.Manifest
import android.app.Application
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import dev.ccu.phone.CcuApp
import dev.ccu.phone.core.BadLink
import dev.ccu.phone.core.PairingLink
import dev.ccu.phone.data.Computer
import dev.ccu.phone.keys.KeyProblem
import dev.ccu.phone.net.CcuError
import dev.ccu.phone.net.Paired
import dev.ccu.phone.net.PairingApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.security.SecureRandom

sealed interface PairState {
    data class Find(val problem: Trouble? = null) : PairState
    data class Check(val link: PairingLink, val busy: Boolean = false, val problem: Trouble? = null, val offline: Boolean = false) : PairState

    /** Waiting for a phone that is already paired. */
    data class Other(val mark: String) : PairState
    data class Done(val label: String) : PairState
}

class PairModel(application: Application) : AndroidViewModel(application) {
    private val app = CcuApp.of(application)
    val state = MutableStateFlow<PairState>(PairState.Find())

    fun found(text: String) {
        if (state.value !is PairState.Find) return
        state.value = try {
            PairState.Check(PairingLink.parse(text))
        } catch (e: BadLink) {
            PairState.Find(Trouble(e.message.orEmpty()))
        }
    }

    fun back() {
        state.value = PairState.Find()
    }

    fun show(problem: Trouble) {
        (state.value as? PairState.Check)?.let { state.value = it.copy(problem = problem, busy = false) }
    }

    fun pair(phone: String, label: String) {
        val check = state.value as? PairState.Check ?: return
        if (check.busy) return
        state.value = check.copy(busy = true, problem = null)
        val link = check.link
        val key = ByteArray(12).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
        fun computer(device: String) = Computer(key, label.trim().ifEmpty { "My computer" }.take(40), link.host, link.port, link.pin, link.computer, device)
        fun failed(text: String, offline: Boolean = false) {
            app.vault.delete(key)
            state.value = check.copy(busy = false, problem = Trouble(text), offline = offline)
        }
        val api = PairingApi(link)
        // Not tied to this screen: once the computer has accepted the keys, they must be
        // saved here, or it would be left trusting a phone that forgot it.
        app.scope.launch {
            try {
                val keys = withContext(Dispatchers.IO) { app.vault.create(key) }
                when (val r = api.pair(phone.trim().ifEmpty { "Phone" }.take(60), keys.approval, keys.session)) {
                    is Paired.Done -> {
                        app.add(computer(r.device))
                        state.value = PairState.Done(label)
                    }
                    is Paired.Waiting -> {
                        state.value = PairState.Other(r.mark)
                        when (val end = waitForOther(api, r.poll)) {
                            is Ended.Approved -> {
                                app.add(computer(end.device))
                                state.value = PairState.Done(label)
                            }
                            is Ended.No -> failed(end.why)
                        }
                    }
                }
            } catch (e: KeyProblem) {
                failed(e.message.orEmpty())
            } catch (e: CcuError) {
                failed(e.message.orEmpty(), e.reason == CcuError.Reason.OFFLINE)
            }
        }
    }

    private sealed interface Ended {
        data class Approved(val device: String) : Ended
        data class No(val why: String) : Ended
    }

    private suspend fun waitForOther(api: PairingApi, poll: String): Ended {
        repeat(200) { // the request itself lasts 5 minutes
            delay(2_000)
            val (status, device) = try {
                api.status(poll)
            } catch (e: CcuError) {
                if (e.reason == CcuError.Reason.OFFLINE) return@repeat
                throw e
            }
            when (status) {
                "awaiting_approval" -> Unit
                "approved" -> return device?.let(Ended::Approved) ?: Ended.No("The computer didn't finish adding this phone. Make a new code and try again.")
                "denied" -> return Ended.No("Your other phone said no.")
                else -> return Ended.No("Nobody approved it in time. Make a new code and try again.")
            }
        }
        return Ended.No("Nobody approved it in time. Make a new code and try again.")
    }
}

class PairActivity : SecureActivity() {
    private val model: PairModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CcuTheme {
                val state by model.state.collectAsStateWithLifecycle()
                PairScreen(state, model::found, model::back, ::finish,
                    pair = { phone, label ->
                        val trouble = biometricTrouble(this)
                        if (trouble != null) model.show(trouble) else model.pair(phone, label)
                    },
                    fixFingerprint = { openBiometricSettings(this) })
            }
        }
    }
}

@Composable
fun PairScreen(state: PairState, found: (String) -> Unit, back: () -> Unit, close: () -> Unit,
               pair: (phone: String, label: String) -> Unit, fixFingerprint: () -> Unit) = Page {
    when (state) {
        is PairState.Find -> Find(state, found, close)
        is PairState.Check -> Check(state, pair, back, fixFingerprint)
        is PairState.Other -> {
            SignalMark(Signal.ASK, 72.dp)
            Title("Approve it on your other phone")
            Body("A phone you already paired has to let this one in. Its screen shows a key. Only approve if it is exactly this one:")
            Text(state.mark, color = palette.ink, style = MessageStyle.copy(fontSize = MaterialTheme.typography.headlineLarge.fontSize,
                lineHeight = MaterialTheme.typography.headlineLarge.lineHeight))
            Body("Waiting. This page moves on by itself.", color = palette.soft)
        }
        is PairState.Done -> {
            SignalMark(Signal.ALLOW, 72.dp)
            Title("Paired with ${state.label}")
            Body("Requests from your agents show up here, and only your fingerprint on this phone can approve them.")
            Reachable()
            MainButton("Done", close, Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun Find(state: PairState.Find, found: (String) -> Unit, close: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    var camera by rememberSaveable { mutableStateOf(context.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) }
    var refused by rememberSaveable { mutableStateOf(false) }
    var link by rememberSaveable { mutableStateOf("") }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { camera = it; refused = !it }

    Title("Pair with a computer")
    Body("On the computer, open ccu, go to Setup and choose Pair a phone. Or run \"ccu pair-phone\". Tailscale has to be on, here and there.")
    if (camera) Scanner(found, Modifier.fillMaxWidth().aspectRatio(1f).clip(MaterialTheme.shapes.small))
    else {
        MainButton("Scan the code with the camera", {
            if (!refused) ask.launch(Manifest.permission.CAMERA)
            else openSettings(context, Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
        }, Modifier.fillMaxWidth())
        if (refused) Body("The camera is off for ccu. Turn it on in settings, or paste the link instead.", color = palette.soft)
    }
    state.problem?.let { Problem(it.text) }
    Heading("Or paste the link")
    OutlinedTextField(link, { link = it.take(1000) }, Modifier.fillMaxWidth(), label = { Text("Link that starts with ccu://") },
        maxLines = 4, textStyle = MessageStyle.copy(color = palette.ink),
        keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Uri))
    QuietButton("Use this link", { found(link) }, Modifier.fillMaxWidth(), enabled = link.isNotBlank())
    QuietButton("Close", close, Modifier.fillMaxWidth())
}

@Composable
private fun Check(state: PairState.Check, pair: (String, String) -> Unit, back: () -> Unit, fixFingerprint: () -> Unit) {
    var phone by rememberSaveable { mutableStateOf(Build.MODEL.orEmpty()) }
    var label by rememberSaveable { mutableStateOf("My computer") }
    Title("Pair with this computer?")
    Body("Only continue if you made this code on your own computer just now.")
    Plate {
        Body("Address", color = palette.soft)
        Text("${state.link.host}, port ${state.link.port}", color = palette.ink, style = MessageStyle)
        Body("Certificate", color = palette.soft)
        Text(state.link.pin.chunked(4).joinToString(" "), color = palette.ink, style = MessageStyle)
    }
    OutlinedTextField(label, { label = it.take(40) }, Modifier.fillMaxWidth(), label = { Text("Name for this computer") }, singleLine = true)
    OutlinedTextField(phone, { phone = it.take(60) }, Modifier.fillMaxWidth(), label = { Text("Name for this phone") }, singleLine = true)
    state.problem?.let {
        Problem(it.text)
        if (it.fix == Fix.FINGERPRINT) QuietButton(it.fix.label, fixFingerprint, Modifier.fillMaxWidth())
    }
    if (state.offline) LocalNetworkRow()
    MainButton(if (state.busy) "Pairing" else "Pair", { pair(phone, label) }, Modifier.fillMaxWidth(), enabled = !state.busy)
    QuietButton("Start over", back, Modifier.fillMaxWidth(), enabled = !state.busy)
}
