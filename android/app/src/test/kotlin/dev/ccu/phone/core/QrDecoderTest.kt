package dev.ccu.phone.core

import com.google.zxing.BarcodeFormat
import com.google.zxing.MultiFormatWriter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class QrDecoderTest {
    private val link = "ccu://pair?h=100.101.2.3&p=8834&f=${"ab".repeat(32)}&c=abcDEF_-0123456789abcdEF&i=pc_x"

    private fun frame(format: BarcodeFormat, text: String, invert: Boolean, stride: Int = 700): ByteArray {
        val m = MultiFormatWriter().encode(text, format, 480, 480)
        return ByteArray(stride * 600) { i ->
            val x = i % stride - 80
            val y = i / stride - 60
            val dark = x in 0 until 480 && y in 0 until 480 && m[x, y]
            (if (dark != invert) 20 else 235).toByte()
        }
    }

    @Test fun `reads a camera frame with row padding, dark on light or light on dark`() {
        for (invert in listOf(false, true)) assertEquals(link, QrDecoder.decode(frame(BarcodeFormat.QR_CODE, link, invert), 700, 640, 600))
    }

    @Test fun `ignores other barcodes and empty frames`() {
        assertNull(QrDecoder.decode(frame(BarcodeFormat.CODE_128, "ccu", false), 700, 640, 600))
        assertNull(QrDecoder.decode(ByteArray(700 * 600), 700, 640, 600))
    }
}
