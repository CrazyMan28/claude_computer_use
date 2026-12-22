package dev.ccu.phone.ui

import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.view.LifecycleCameraController
import androidx.camera.view.PreviewView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.ccu.phone.core.QrDecoder
import java.util.concurrent.Executors

/** The camera, reading QR codes on the phone. No picture is kept or sent anywhere. */
@Composable
fun Scanner(onCode: (String) -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val found by rememberUpdatedState(onCode)
    val controller = remember { LifecycleCameraController(context) }
    DisposableEffect(owner) {
        val worker = Executors.newSingleThreadExecutor()
        controller.cameraSelector = CameraSelector.DEFAULT_BACK_CAMERA
        controller.setEnabledUseCases(LifecycleCameraController.IMAGE_ANALYSIS)
        controller.setImageAnalysisAnalyzer(worker, ImageAnalysis.Analyzer { frame ->
            frame.use {
                val plane = it.planes[0]
                val luma = ByteArray(plane.buffer.remaining()).also(plane.buffer::get)
                // The last row may come without its padding; the decoder expects whole rows.
                val whole = if (luma.size >= plane.rowStride * it.height) luma else luma.copyOf(plane.rowStride * it.height)
                QrDecoder.decode(whole, plane.rowStride, it.width, it.height)
                    ?.let { text -> context.mainExecutor.execute { found(text) } }
            }
        })
        controller.bindToLifecycle(owner)
        onDispose {
            controller.unbind()
            worker.shutdown()
        }
    }
    AndroidView({ PreviewView(it).apply { this.controller = controller } },
        modifier.semantics { contentDescription = "Camera. Point it at the pairing code on your computer." })
}
