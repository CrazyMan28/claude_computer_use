package dev.ccu.phone.ui

import android.app.Application
import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricPrompt
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.core.content.ContextCompat
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import dev.ccu.phone.CcuApp
import dev.ccu.phone.core.Decision
import dev.ccu.phone.core.Kind
import dev.ccu.phone.core.Names
import dev.ccu.phone.core.Signing
import dev.ccu.phone.keys.KeyProblem
import dev.ccu.phone.net.CcuError
import dev.ccu.phone.net.Loaded
import dev.ccu.phone.net.load
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.security.GeneralSecurityException
import java.security.ProviderException
import java.security.Signature

fun nowSeconds(): Double = System.currentTimeMillis() / 1000.0

/** Holds one request. Its bytes come from the computer, are shown, and are the bytes that get signed. */
class ApprovalModel(application: Application) : AndroidViewModel(application) {
    private val app = CcuApp.of(application)
    private val computer = app.store.computers.value.active
    private val state = MutableStateFlow<ApprovalState>(ApprovalState.Loading)
    private var id = ""
    private var raw: ByteArray? = null

    val ui: StateFlow<ApprovalState> = state
    val key: String? get() = computer?.key

    fun now(): Double = computer?.let { app.api(it).now() } ?: nowSeconds()

    fun open(request: String) {
        if (id.isNotEmpty()) return // kept across rotation
        id = request
        reload()
    }

    fun reload() {
        if (raw != null) return // what is on screen never changes underneath the owner
        state.value = ApprovalState.Loading
        viewModelScope.launch {
            state.value = try {
                val c = computer ?: throw CcuError(CcuError.Reason.REMOVED, "This phone isn't paired with a computer.")
                when (val l = app.api(c).load(id, c.computer)) {
                    is Loaded.Ready -> ApprovalState.Ready(l.request, c.label, needsCode(l.request.kind)).also { raw = l.raw }
                    is Loaded.Unreadable -> ApprovalState.Unreadable(l.why).also { raw = l.raw }
                    is Loaded.Over -> over(l.outcome)
                }
            } catch (e: CcuError) {
                ApprovalState.Failed(trouble(e))
            }
        }
    }

    /** The owner may come back from typing in the code. */
    fun recheckCode() = state.update { if (it is ApprovalState.Ready) it.copy(needsCode = needsCode(it.request.kind)) else it }

    // Anyone who can reach the sign-in page can make a request appear here. The code
    // in the owner's own browser is what proves this one is theirs.
    private fun needsCode(kind: Kind) = kind == Kind.GROK_SIGN_IN && id !in app.signInChecked

    fun show(trouble: Trouble?) = state.update {
        when (it) {
            is ApprovalState.Ready -> it.copy(trouble = trouble, busy = false)
            is ApprovalState.Unreadable -> it.copy(trouble = trouble, busy = false)
            else -> it
        }
    }

    /** [unlocked] was unlocked by a fingerprint a moment ago, for one signature. */
    fun approve(unlocked: Signature) {
        val shown = state.value as? ApprovalState.Ready ?: return
        val bytes = raw ?: return
        if (shown.busy || needsCode(shown.request.kind) || now() >= shown.request.expires) return
        send {
            val signature = try {
                unlocked.run { update(Signing.approvalInput(Decision.APPROVE, bytes)); sign() }
            } catch (_: GeneralSecurityException) {
                throw CcuError(CcuError.Reason.REFUSED, "The fingerprint didn't unlock the key. Nothing was approved. Try again.")
            } catch (_: ProviderException) {
                throw CcuError(CcuError.Reason.REFUSED, "This phone's key storage didn't answer. Nothing was approved. Try again.")
            }
            app.api(computer!!).resolve(id, Decision.APPROVE, signature)
        }
    }

    fun deny() {
        val bytes = raw ?: return
        send { app.deny(computer!!, id, bytes) }
    }

    private fun send(answer: suspend () -> String) {
        state.update {
            when (it) {
                is ApprovalState.Ready -> it.copy(busy = true, trouble = null)
                is ApprovalState.Unreadable -> it.copy(busy = true, trouble = null)
                else -> it
            }
        }
        // Not tied to this screen: once an answer is on its way, closing the screen must not cut it off.
        app.scope.launch {
            try {
                state.value = over(answer())
            } catch (e: CcuError) {
                // The answer may have arrived even though its reply didn't, so ask how it ended.
                val outcome = runCatching { app.api(computer!!).outcome(id) }.getOrNull()
                if (outcome != null && outcome != "awaiting_approval") state.value = over(outcome) else show(trouble(e))
            }
        }
    }

    private fun over(outcome: String?): ApprovalState.Over {
        app.notices.clear(id)
        app.signInChecked.remove(id)
        return ApprovalState.Over(outcome)
    }

    private fun trouble(e: CcuError) = Trouble(e.message.orEmpty(),
        Fix.PAIR.takeIf { e.reason == CcuError.Reason.REMOVED || e.reason == CcuError.Reason.WRONG_COMPUTER })
}

/** The only place in the app that can approve anything. */
class ApprovalActivity : SecureActivity() {
    private val model: ApprovalModel by viewModels()
    private lateinit var prompt: BiometricPrompt

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val id = intent.getStringExtra(ID)?.takeIf { Regex("[A-Za-z0-9_-]{1,64}").matches(it) } ?: return finish()
        model.open(id)
        prompt = BiometricPrompt(this, ContextCompat.getMainExecutor(this), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                result.cryptoObject?.signature?.let(model::approve)
            }

            override fun onAuthenticationError(code: Int, message: CharSequence) {
                val cancelled = code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON || code == BiometricPrompt.ERROR_CANCELED
                model.show(if (cancelled) null else Trouble("$message Nothing was approved."))
            }
        })
        val actions = ApprovalActions(
            approve = ::askForFingerprint, deny = model::deny, retry = model::reload, close = ::finish,
            enterCode = { startActivity(Intent(this, SignInActivity::class.java)) },
            fix = {
                when (it) {
                    Fix.FINGERPRINT -> openBiometricSettings(this)
                    Fix.PAIR -> startActivity(Intent(this, PairActivity::class.java))
                }
            })
        setContent {
            CcuTheme {
                val state by model.ui.collectAsStateWithLifecycle()
                val now by produceState(model.now()) { while (true) { delay(500); value = model.now() } }
                ApprovalScreen(state, now, actions)
            }
        }
    }

    override fun onResume() {
        super.onResume()
        model.recheckCode()
    }

    private fun askForFingerprint() {
        val shown = model.ui.value as? ApprovalState.Ready ?: return
        val key = model.key ?: return
        biometricTrouble(this)?.let { return model.show(it) }
        val locked = try {
            CcuApp.of(this).vault.lockedApprovalSignature(key)
        } catch (e: KeyProblem) {
            return model.show(Trouble(e.message.orEmpty(), Fix.PAIR))
        }
        model.show(null)
        prompt.authenticate(BiometricPrompt.PromptInfo.Builder()
            .setTitle("Approve this?")
            .setSubtitle(Names.title(shown.request.kind, shown.request.actor, shown.request.target))
            .setNegativeButtonText("Cancel")
            .setAllowedAuthenticators(BIOMETRIC_STRONG)
            .setConfirmationRequired(true)
            .build(), BiometricPrompt.CryptoObject(locked))
    }

    companion object {
        const val ID = "id"
    }
}
