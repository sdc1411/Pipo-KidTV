package com.pipo.kidtv.data

import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Wrong parent PINs entered while the server is unreachable. Survives app restarts. */
data class PinAttemptState(
    val fails: Int = 0,
    val lockSec: Int = 0,
    val lockedAtElapsedMs: Long = 0L
)

/**
 * Pure rules. Times come from SystemClock.elapsedRealtime(), so changing the device clock cannot end a lock.
 */
object PinAttemptRules {
    const val FAILS_PER_LOCK = 5
    private val LOCK_STEPS_SEC = listOf(60, 300, 900)

    fun remainingLockSec(state: PinAttemptState, nowElapsedMs: Long): Int {
        if (state.lockSec <= 0) return 0
        val leftMs = state.lockSec * 1000L - (nowElapsedMs - state.lockedAtElapsedMs)
        return ((leftMs + 999L) / 1000L).toInt().coerceIn(0, state.lockSec)
    }

    /** After a reboot elapsedRealtime restarts from zero: count the lock again from now. */
    fun afterReboot(state: PinAttemptState, nowElapsedMs: Long): PinAttemptState =
        if (state.lockSec > 0 && nowElapsedMs < state.lockedAtElapsedMs) {
            state.copy(lockedAtElapsedMs = nowElapsedMs)
        } else {
            state
        }

    fun recordFailure(state: PinAttemptState, nowElapsedMs: Long): PinAttemptState {
        val fails = state.fails + 1
        if (fails % FAILS_PER_LOCK != 0) return PinAttemptState(fails = fails)
        val step = (fails / FAILS_PER_LOCK - 1).coerceIn(0, LOCK_STEPS_SEC.lastIndex)
        return PinAttemptState(fails, LOCK_STEPS_SEC[step], nowElapsedMs)
    }
}

data class PinCheckResult(val ok: Boolean, val lockedSec: Int = 0)

class PinAttemptLimiter(
    private val load: suspend () -> PinAttemptState,
    private val save: suspend (PinAttemptState) -> Unit,
    private val nowElapsedMs: () -> Long
) {
    private val mutex = Mutex()

    suspend fun check(verify: suspend () -> Boolean): PinCheckResult = mutex.withLock {
        val stored = load()
        val state = PinAttemptRules.afterReboot(stored, nowElapsedMs())
        if (state != stored) save(state)
        val locked = PinAttemptRules.remainingLockSec(state, nowElapsedMs())
        if (locked > 0) return@withLock PinCheckResult(false, locked)

        // Counted before checking, so closing the app midway does not give a free try.
        val failed = PinAttemptRules.recordFailure(state, nowElapsedMs())
        save(failed)
        if (verify()) {
            save(PinAttemptState())
            PinCheckResult(true)
        } else {
            PinCheckResult(false, PinAttemptRules.remainingLockSec(failed, nowElapsedMs()))
        }
    }

    suspend fun reset() = mutex.withLock {
        if (load() != PinAttemptState()) save(PinAttemptState())
    }
}
