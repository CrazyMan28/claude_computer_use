package dev.ccu.phone.core

/** [title] is the one from [Names.title], so it is safe to show. */
data class Waiting(val id: String, val title: String, val expires: Double)

/** Works out which requests to announce and which notifications to take back. */
class RequestTracker {
    data class Diff(val fresh: List<Waiting>, val gone: List<String>)

    private var known = emptySet<String>()

    @Synchronized
    fun update(now: List<Waiting>): Diff {
        val ids = now.map { it.id }.toSet()
        return Diff(now.filter { it.id !in known }, (known - ids).toList()).also { known = ids }
    }
}
