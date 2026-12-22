package dev.ccu.phone.core

import java.security.MessageDigest

enum class Decision(val wire: String) { APPROVE("approve"), DENY("deny") }

/** The exact bytes the phone signs. Must match signing.py and device_api.py. */
object Signing {
    fun approvalInput(decision: Decision, raw: ByteArray): ByteArray =
        "ccu-approval-v1\n${decision.wire}\n".toByteArray() + sha256(raw)

    fun loginInput(computer: String, device: String, challenge: String): ByteArray =
        "ccu-login-v1\n$computer\n$device\n$challenge".toByteArray()

    /** Shown on both phones while a second one is added, so the owner can compare. */
    fun mark(approvalKeyB64: String): String = sha256Hex(approvalKeyB64.toByteArray()).take(8)

    fun sha256Hex(data: ByteArray): String = sha256(data).joinToString("") { "%02x".format(it) }

    private fun sha256(data: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(data)
}
