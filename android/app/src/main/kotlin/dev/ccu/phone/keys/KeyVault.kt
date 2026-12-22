package dev.ccu.phone.keys

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import dev.ccu.phone.BuildConfig
import dev.ccu.phone.net.CcuError
import dev.ccu.phone.net.Signer
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.ProviderException
import java.security.Signature
import java.security.UnrecoverableKeyException
import java.security.spec.ECGenParameterSpec
import java.util.Base64

/** An emulator has no key hardware, so a debug build may do without it there. A real phone never may. */
internal fun hardwareOrEmulator(inHardware: Boolean, debug: Boolean, machine: String) =
    inHardware || debug && machine in setOf("ranchu", "goldfish")

/** The keys can't be used any more, or can't be made. The message is plain words. */
class KeyProblem(message: String, cause: Throwable? = null) : Exception(message, cause)

/**
 * Two P-256 keys per computer, in Android Keystore. They never leave it.
 *
 * - approval: needs a strong biometric for every single signature, and dies when a
 *   new fingerprint or face is added to the phone.
 * - session: signs in, denies and nothing else. The computer refuses it for approving.
 */
class KeyVault {
    private val store = KeyStore.getInstance(PROVIDER).apply { load(null) }

    data class PublicKeys(val approval: String, val session: String)

    fun create(key: String): PublicKeys = try {
        PublicKeys(generate(approvalAlias(key), approval = true), generate(sessionAlias(key), approval = false))
            .also { checkApprovalKey(key) }
    } catch (e: GeneralSecurityException) {
        delete(key)
        throw KeyProblem("This phone couldn't make its keys. Check that a fingerprint is set up, then try again.", e)
    } catch (e: ProviderException) {
        delete(key)
        throw KeyProblem("This phone's key storage isn't working. Restart the phone and try again.", e)
    } catch (e: KeyProblem) {
        delete(key)
        throw e
    }

    fun delete(key: String) {
        for (alias in listOf(approvalAlias(key), sessionAlias(key))) runCatching { store.deleteEntry(alias) }
    }

    /** Not usable until BiometricPrompt has unlocked it, and then for one signature. */
    fun lockedApprovalSignature(key: String): Signature = try {
        Signature.getInstance(ALGORITHM).apply { initSign(privateKey(approvalAlias(key))) }
    } catch (e: KeyPermanentlyInvalidatedException) {
        throw KeyProblem(INVALIDATED, e)
    } catch (e: UnrecoverableKeyException) {
        throw KeyProblem(INVALIDATED, e)
    } catch (e: GeneralSecurityException) {
        throw KeyProblem("This phone's approval key can't be used. Pair with the computer again.", e)
    } catch (e: ProviderException) {
        throw KeyProblem("This phone's key storage isn't answering. Try again.", e)
    }

    fun session(key: String): Signer = object : Signer {
        override val publicKey: String get() = publicKey(sessionAlias(key))
        override fun sign(data: ByteArray): ByteArray = try {
            Signature.getInstance(ALGORITHM).run { initSign(privateKey(sessionAlias(key))); update(data); sign() }
        } catch (_: GeneralSecurityException) {
            unusable()
        } catch (_: ProviderException) {
            unusable()
        } catch (_: KeyProblem) {
            unusable()
        }

        private fun unusable(): Nothing =
            throw CcuError(CcuError.Reason.REMOVED, "This phone's sign-in key can't be used. Pair with the computer again.")
    }

    private fun privateKey(alias: String): PrivateKey = store.getKey(alias, null) as? PrivateKey
        ?: throw KeyProblem("This phone's key for that computer is gone. Pair with the computer again.")

    private fun publicKey(alias: String): String = Base64.getEncoder().encodeToString(store.getCertificate(alias).publicKey.encoded)

    private fun generate(alias: String, approval: Boolean): String {
        fun make(strongBox: Boolean) = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, PROVIDER)
            .apply { initialize(spec(alias, approval, strongBox)) }.generateKeyPair()
        try {
            make(strongBox = true)
        } catch (_: ProviderException) { // StrongBoxUnavailableException, or a StrongBox that is there but broken
            make(strongBox = false)
        }
        return publicKey(alias)
    }

    private fun spec(alias: String, approval: Boolean, strongBox: Boolean) =
        KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setIsStrongBoxBacked(strongBox)
            .apply {
                if (approval) {
                    setUserAuthenticationRequired(true)
                    setInvalidatedByBiometricEnrollment(true)
                    // Every use, strong biometrics only: no PIN, and no grace period after unlocking.
                    // Before Android 11 that is what "required" with no validity time already means.
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
                    }
                }
            }
            .build()

    /** Reads the rules back, so a phone that quietly drops them is caught before pairing. */
    private fun checkApprovalKey(key: String) {
        val k = privateKey(approvalAlias(key))
        val info = KeyFactory.getInstance(k.algorithm, PROVIDER).getKeySpec(k, KeyInfo::class.java)
        val perUse = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            info.userAuthenticationValidityDurationSeconds <= 0 && info.userAuthenticationType == KeyProperties.AUTH_BIOMETRIC_STRONG
        } else {
            info.userAuthenticationValidityDurationSeconds <= 0
        }
        val hardware = hardwareOrEmulator(info.isUserAuthenticationRequirementEnforcedBySecureHardware, BuildConfig.DEBUG, Build.HARDWARE)
        if (!info.isUserAuthenticationRequired || !info.isInvalidatedByBiometricEnrollment || !perUse || !hardware) {
            throw KeyProblem("This phone can't protect an approval key with your fingerprint in hardware, so it can't be used for approving.")
        }
    }

    companion object {
        const val INVALIDATED = "Your fingerprints or face changed on this phone, so its approval key was destroyed. " +
            "That is a safety measure. Pair with the computer again to keep approving."
        private const val PROVIDER = "AndroidKeyStore"
        private const val ALGORITHM = "SHA256withECDSA"
        private fun approvalAlias(key: String) = "ccu.$key.approval"
        private fun sessionAlias(key: String) = "ccu.$key.session"
    }
}
