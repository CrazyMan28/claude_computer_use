package dev.ccu.phone.keys

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class KeyVaultTest {
    @Test fun `only an emulator running a debug build may do without hardware`() {
        assertTrue(hardwareOrEmulator(inHardware = false, debug = true, machine = "ranchu"))
        assertTrue(hardwareOrEmulator(inHardware = true, debug = false, machine = "tensor"))
        assertFalse("a debug build on a real phone", hardwareOrEmulator(inHardware = false, debug = true, machine = "tensor"))
        assertFalse("a release build in an emulator", hardwareOrEmulator(inHardware = false, debug = false, machine = "ranchu"))
    }
}
