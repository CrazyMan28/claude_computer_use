package dev.ccu.phone.data

import android.content.Context
import android.util.AtomicFile
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.io.File
import java.io.FileNotFoundException

/** The list of paired computers, in a private file that is never backed up. */
class ComputerStore(context: Context) {
    private val file = AtomicFile(File(context.noBackupFilesDir, "computers.json"))
    private val state = MutableStateFlow(read())

    val computers: StateFlow<Computers> = state

    @Synchronized
    fun update(change: (Computers) -> Computers) {
        val next = change(state.value)
        val out = file.startWrite()
        try {
            out.write(next.toJson().toByteArray())
            file.finishWrite(out)
        } catch (e: Exception) {
            file.failWrite(out)
            throw e
        }
        state.value = next
    }

    private fun read(): Computers = try {
        Computers.fromJson(file.readFully().decodeToString())
    } catch (_: FileNotFoundException) {
        Computers()
    } catch (_: IllegalArgumentException) {
        Computers() // damaged: pair again
    }
}
