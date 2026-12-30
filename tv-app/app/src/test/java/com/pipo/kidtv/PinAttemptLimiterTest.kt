package com.pipo.kidtv

import com.pipo.kidtv.data.PinAttemptLimiter
import com.pipo.kidtv.data.PinAttemptState
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PinAttemptLimiterTest {
    private var stored = PinAttemptState()
    private var now = 1_000_000L
    private fun limiter() = PinAttemptLimiter({ stored }, { stored = it }, { now })

    @Test
    fun fifthWrongPinLocksEvenForTheRightPinAndAcrossRestarts() = runBlocking {
        repeat(4) { assertEquals(0, limiter().check { false }.lockedSec) }
        assertEquals(60, limiter().check { false }.lockedSec)
        var verified = false
        val blocked = limiter().check { verified = true; true }
        assertFalse(blocked.ok)
        assertFalse(verified)
        now += 60_000L
        assertTrue(limiter().check { true }.ok)
        assertEquals(PinAttemptState(), stored)
    }

    @Test
    fun locksGetLonger() = runBlocking {
        val locks = (1..4).map {
            repeat(4) { limiter().check { false } }
            val sec = limiter().check { false }.lockedSec
            now += sec * 1000L
            sec
        }
        assertEquals(listOf(60, 300, 900, 900), locks)
    }

    @Test
    fun rebootDoesNotEndTheLock() = runBlocking {
        repeat(5) { limiter().check { false } }
        now = 5_000L
        assertEquals(60, limiter().check { true }.lockedSec)
        now += 60_000L
        assertTrue(limiter().check { true }.ok)
    }

    @Test
    fun interruptedCheckStillCounts() = runBlocking {
        runCatching { limiter().check { error("app closed") } }
        assertEquals(1, stored.fails)
    }
}
