package dev.ccu.phone.core

/** Remembers whether the owner has scrolled to the end. Approve stays off until then. */
class ReadGate {
    private var open = false

    /** Before the first layout, [max] is unknown and [viewport] is 0; that never counts as read. */
    fun update(scrolled: Int, max: Int, viewport: Int): Boolean {
        if (viewport > 0 && max != Int.MAX_VALUE && scrolled >= max - SLACK_PX) open = true
        return open
    }

    private companion object {
        const val SLACK_PX = 4
    }
}
