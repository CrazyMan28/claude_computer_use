package dev.ccu.phone.ui

import android.app.Application
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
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

class StopActivity : SecureActivity(ignoreCovered = false) {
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
        Emblem(Glyph.NO, palette.soft)
        Title("Everything is stopped")
        state.problem?.let { Problem(it) }
        Body("Everything stays stopped until you unlock ccu. Only your phone can do that.", color = palette.soft)
        MainButton("Close", close, Modifier.fillMaxWidth())
    } else {
        Title("Stop everything?")
        Body("Every agent that ccu started stops, and waiting requests are cancelled. Grok bot's internet and screen access close.", color = palette.soft)
        Body("Claude Code and Codex windows with the Permission check hook can't use their tools either, until you unlock ccu.", color = palette.soft)
        Body("Only your phone can unlock it.", color = palette.soft)
        state.problem?.let { Problem(it) }
        MainButton(if (state.busy) "Stopping" else "Stop everything now", stop, Modifier.fillMaxWidth(), enabled = !state.busy,
            tone = Tone.STOP)
        QuietButton("Go back", close, Modifier.fillMaxWidth())
    }
}
