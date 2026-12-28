package com.pipo.kidtv.guard

import java.util.UUID

/**
 * Watched seconds the server has not acknowledged yet, plus the last quota it told us.
 * Nothing is dropped when a request fails: a report keeps its id until acknowledged, so
 * the server can ignore retries. Not thread-safe, use from the main thread only.
 */
class UsageLedger(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    data class Report(val id: String, val date: String, val childId: String, val seconds: Int)

    private data class Quota(val date: String, val remainingSec: Int)

    private val pending = LinkedHashMap<Pair<String, String>, Int>()
    private val quotas = LinkedHashMap<String, Quota>()
    private var inFlight: Report? = null

    fun addUsed(date: String, childId: String, seconds: Int = 1) {
        val key = date to childId
        pending[key] = (pending[key] ?: 0) + seconds
    }

    /** The unacknowledged report if there is one, otherwise the next batch to send. */
    fun nextReport(): Report? {
        inFlight?.let { return it }
        val (key, seconds) = pending.entries.firstOrNull()?.toPair() ?: return null
        pending.remove(key)
        return Report(newId(), key.first, key.second, seconds).also { inFlight = it }
    }

    fun acknowledge(reportId: String) {
        if (inFlight?.id == reportId) inFlight = null
    }

    fun setServerRemaining(date: String, childId: String, remainingSec: Int) {
        quotas[childId] = Quota(date, remainingSec)
    }

    /** Best local estimate of today's quota; [fullDaySec] applies if the server has not spoken today. */
    fun remainingSec(date: String, childId: String, fullDaySec: Int): Int {
        val known = quotas[childId]?.takeIf { it.date == date }?.remainingSec ?: fullDaySec
        val unsent = (pending[date to childId] ?: 0) +
            (inFlight?.takeIf { it.date == date && it.childId == childId }?.seconds ?: 0)
        return (known - unsent).coerceAtLeast(0)
    }

    fun encode(): String = buildList {
        inFlight?.let { add("R|${it.id}|${it.date}|${it.childId}|${it.seconds}") }
        pending.forEach { (k, sec) -> add("P|${k.first}|${k.second}|$sec") }
        quotas.forEach { (child, q) -> add("Q|${q.date}|$child|${q.remainingSec}") }
    }.joinToString("\n")

    fun restore(text: String) {
        pending.clear()
        quotas.clear()
        inFlight = null
        text.lineSequence().forEach { line ->
            val p = line.split("|")
            val num = p.last().toIntOrNull() ?: return@forEach
            when {
                p[0] == "R" && p.size == 5 -> inFlight = Report(p[1], p[2], p[3], num)
                p[0] == "P" && p.size == 4 -> pending[p[1] to p[2]] = num
                p[0] == "Q" && p.size == 4 -> quotas[p[2]] = Quota(p[1], num)
            }
        }
    }
}
