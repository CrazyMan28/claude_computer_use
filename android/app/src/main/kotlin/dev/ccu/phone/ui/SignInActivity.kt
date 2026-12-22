package dev.ccu.phone.ui

import android.app.Application
import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import dev.ccu.phone.CcuApp
import dev.ccu.phone.net.CcuError
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

data class SignInState(val busy: Boolean = false, val problem: String? = null, val request: String? = null)

class SignInModel(application: Application) : AndroidViewModel(application) {
    private val app = CcuApp.of(application)
    val state = MutableStateFlow(SignInState())

    fun lookUp(code: String) {
        val computer = app.store.computers.value.active
        if (code.isBlank() || state.value.busy || computer == null) return
        state.value = SignInState(busy = true)
        viewModelScope.launch {
            state.value = try {
                val id = app.api(computer).lookUpSignIn(code.trim())
                app.signInChecked += id
                SignInState(request = id)
            } catch (e: CcuError) {
                SignInState(problem = e.message)
            }
        }
    }
}

/** The owner types the code their own browser shows, which picks out their own sign-in. */
class SignInActivity : SecureActivity() {
    private val model: SignInModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CcuTheme {
                val state by model.state.collectAsStateWithLifecycle()
                LaunchedEffect(state.request) {
                    state.request?.let {
                        startActivity(Intent(this@SignInActivity, ApprovalActivity::class.java).putExtra(ApprovalActivity.ID, it))
                        finish()
                    }
                }
                SignInScreen(state, model::lookUp, ::finish)
            }
        }
    }
}

@Composable
fun SignInScreen(state: SignInState, lookUp: (String) -> Unit, close: () -> Unit) = Page {
    var code by rememberSaveable { mutableStateOf("") }
    Title("Enter Grok's code")
    Body("Type the code shown in the browser window where you are signing Grok in.", color = palette.soft)
    Field(code, { code = it.take(64) }, "Code from your browser",
        MessageStyle.copy(fontSize = 23.sp, lineHeight = 30.sp, fontWeight = FontWeight.Medium, letterSpacing = 0.1.em, textAlign = TextAlign.Center),
        placeholder = "BCDF-GHJK", isError = state.problem != null,
        keys = KeyboardOptions(KeyboardCapitalization.Characters, autoCorrectEnabled = false, keyboardType = KeyboardType.Ascii, imeAction = ImeAction.Go),
        onKey = KeyboardActions(onGo = { lookUp(code) }))
    state.problem?.let { Problem(it) }
    Body("If nobody is signing in on your own screen right now, close this. A code someone sends you is a trick.", color = palette.soft)
    MainButton(if (state.busy) "Looking" else "Continue", { lookUp(code) }, Modifier.fillMaxWidth(), enabled = code.isNotBlank() && !state.busy, tone = Tone.YES)
    QuietButton("Close", close, Modifier.fillMaxWidth())
}
