package dev.ccu.phone.core

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

class SigningTest {
    private fun String.unhex() = chunked(2).map { it.toInt(16).toByte() }.toByteArray()

    @Test fun `approval input is the prefix, the decision and the raw hash`() {
        val hash = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad".unhex() // SHA-256("abc")
        assertArrayEquals("ccu-approval-v1\napprove\n".toByteArray() + hash, Signing.approvalInput(Decision.APPROVE, "abc".toByteArray()))
        assertArrayEquals("ccu-approval-v1\ndeny\n".toByteArray() + hash, Signing.approvalInput(Decision.DENY, "abc".toByteArray()))
    }

    @Test fun `login input matches the contract`() =
        assertEquals("ccu-login-v1\npc_x\ndev_y\nc", Signing.loginInput("pc_x", "dev_y", "c").decodeToString())

    @Test fun `the key mark matches the one the computer shows`() =
        assertEquals("ba7816bf", Signing.mark("abc"))
}
