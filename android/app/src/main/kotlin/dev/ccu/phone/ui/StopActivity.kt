package dev.ccu.phone.ui

import android.app.Application
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.ccu.phone.CcuApp
import dev.ccu.phone.net.CcuError
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

data class StopState(val busy: Boolean = false, val done: Boolean = false, val problem: String? = null)

class StopModel(application: Application) : AndroidViewModel(application) {
    private val app = CcuApp.of(application)
    val state = MutableStateFlow(StopState())

    fun stop() {
        if (state.value.busy) return
        state.value = StopState(busy = true)
        app.scope.launch { // keeps going if the screen closes
            state.value = try {
                val c = app.store.computers.value.active ?: throw CcuError(CcuError.Reason.REMOVED, "This phone isn't paired with a computer.")
                when (val failed = app.api(c).stopEverything()) {
                    0 -> StopState(done = true)
                    else -> StopState(done = true, problem = "Locked, but $failed ${if (failed == 1) "part" else "parts"} did not stop. Check the computer.")
                }
            } catch (e: CcuError) {
                StopState(problem = "Not stopped. ${e.message} You can also run \"ccu lock\" on the computer.")
            }
        }
    }
}

class StopActivity : SecureActivity() {
    private val model: StopModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CcuTheme {
                val state by model.state.collectAsStateWithLifecycle()
                StopScreen(state, model::stop, ::finish)
            }
        }
    }
}

@Composable
fun StopScreen(state: StopState, stop: () -> Unit, close: () -> Unit) = Page {
    if (state.done) {
        SignalMark(Signal.OFF, 72.dp)
        Title("Everything is stopped")
        state.problem?.let { Problem(it) }
        Body("Agents stay stopped until you approve letting them work again.")
        MainButton("Close", close, Modifier.fillMaxWidth())
    } else {
        Title("Stop everything?")
        Body("This ends every run, turns off remote access and screen control, and cancels waiting requests. Agents stay stopped until you let them work again, which needs your fingerprint.")
        state.problem?.let { Problem(it) }
        MainButton(if (state.busy) "Stopping" else "Stop everything now", stop, Modifier.fillMaxWidth(), enabled = !state.busy,
            color = palette.stop, textColor = Color.White)
        QuietButton("Go back", close, Modifier.fillMaxWidth())
    }
}
