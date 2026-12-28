package com.pipo.kidtv

import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.PinEntryRules
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.guard.GuardUiState
import com.pipo.kidtv.guard.SessionRules
import com.pipo.kidtv.guard.UsageLedger
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Test

class SessionRulesTest {
    private val watchingNa = GuardUiState(mode = TvMode.WATCH, activeChildId = "na", sessionRemainingSec = 300)
    private val waitingNa = GuardUiState(
        mode = TvMode.TIMEOUT,
        activeChildId = "na",
        overtime = OvertimeStatus(state = "waiting", requestId = "ot_1", requestedMinutes = 15)
    )

    @Test
    fun extraMinutesExtendOnlyTheChildTheyWereGivenTo() {
        assertEquals(900, SessionRules.addMinutes(watchingNa, "na", 10).sessionRemainingSec)
        assertSame(watchingNa, SessionRules.addMinutes(watchingNa, "minh", 10))
        assertSame(waitingNa, SessionRules.addMinutes(waitingNa, "minh", 10))
        assertSame(waitingNa, SessionRules.denyOvertime(waitingNa, "minh"))
    }

    @Test
    fun extraMinutesAfterTimeoutWaitForTheChildToResume() {
        // Leftover seconds of a previous child must not leak into the grant
        val next = SessionRules.addMinutes(waitingNa.copy(sessionRemainingSec = 1200), "na", 10)
        assertEquals(TvMode.TIMEOUT, next.mode)
        assertEquals("approved", next.overtime.state)
        assertEquals(10, next.overtime.approvedMinutes)
        assertEquals(600, next.sessionRemainingSec)

        val more = SessionRules.addMinutes(next, "na", 5)
        assertEquals(15, more.overtime.approvedMinutes)
        assertEquals(900, more.sessionRemainingSec)
    }

    @Test
    fun extraMinutesNeverOpenALockedOrSleepingTv() {
        for (mode in listOf(TvMode.LOCK, TvMode.QUIZ, TvMode.BEDTIME, TvMode.ADULT)) {
            val st = watchingNa.copy(mode = mode)
            assertSame(st, SessionRules.addMinutes(st, "na", 10))
        }
    }

    @Test
    fun stoppingEarlyKeepsUnwatchedMinutesForToday() {
        // 60 min/day, 30 min/session, stops after 15 min: 45 min left, next session is a full 30
        val l = ledger()
        l.setServerRemaining(day, "na", 3600)
        repeat(900) { l.addUsed(day, "na") }
        assertEquals(0, SessionRules.toLock(watchingNa).sessionRemainingSec)
        val left = l.remainingSec(day, "na", 3600)
        assertEquals(2700, left)
        assertEquals(1800, SessionRules.offlineGrantSec("session", 30, left))
    }

    @Test
    fun denialOnlyShowsWhileStillWaiting() {
        assertEquals("denied", SessionRules.denyOvertime(waitingNa, "na").overtime.state)
        val left = SessionRules.toLock(waitingNa)
        assertEquals(TvMode.LOCK, left.mode)
        assertEquals("idle", left.overtime.state)
        assertSame(left, SessionRules.denyOvertime(left, "na"))
    }

    @Test
    fun bedtimeDropsAnApprovedOvertimeScreen() {
        val approved = SessionRules.addMinutes(waitingNa, "na", 10)
        val bed = SessionRules.toBedtime(approved, "Giờ đi ngủ")
        assertEquals(TvMode.BEDTIME, bed.mode)
        assertEquals("idle", bed.overtime.state)
    }

    @Test
    fun offlineGrantNeverExceedsTodaysQuota() {
        assertEquals(1800, SessionRules.offlineGrantSec("session", 30, 3600))
        assertEquals(120, SessionRules.offlineGrantSec("session", 30, 120))
        assertEquals(3600, SessionRules.offlineGrantSec("daily", 30, 3600))
        assertEquals(0, SessionRules.offlineGrantSec("daily", 30, 0))
    }

    @Test
    fun pinKeypadSupportsFourToSixDigits() {
        assertEquals(4, PinEntryRules.autoSubmitLength(null, 4, false))
        assertEquals(6, PinEntryRules.autoSubmitLength(null, 6, false))
        assertNull(PinEntryRules.autoSubmitLength(null, 0, false)) // unknown: OK key
        assertNull(PinEntryRules.autoSubmitLength(null, 4, true)) // PIN may have changed
        assertEquals(5, PinEntryRules.autoSubmitLength("12345", 4, true))
        assertEquals(2, PinEntryRules.autoSubmitLength("12", 4, false)) // saved by an old server
    }

    private val day = "2026-12-28"
    private var ids = 0
    private fun ledger() = UsageLedger { "id-${++ids}" }

    @Test
    fun failedUsageReportsAreRetriedWithTheSameId() {
        val l = ledger()
        l.addUsed(day, "na", 15)
        val first = l.nextReport()!!
        l.addUsed(day, "na", 15)
        assertEquals(first, l.nextReport()) // no acknowledgement: same report again

        l.acknowledge(first.id)
        val second = l.nextReport()!!
        assertEquals(15, second.seconds)
        assertNotEquals(first.id, second.id)
        l.acknowledge(second.id)
        assertNull(l.nextReport())
    }

    @Test
    fun localQuotaCountsTimeTheServerHasNotSeen() {
        val l = ledger()
        assertEquals(3600, l.remainingSec(day, "na", 3600)) // server silent today: full day
        l.setServerRemaining(day, "na", 600)
        l.addUsed(day, "na", 100)
        l.nextReport()
        l.addUsed(day, "na", 50)
        l.addUsed(day, "minh", 999)
        assertEquals(450, l.remainingSec(day, "na", 3600))
        l.addUsed(day, "na", 9999)
        assertEquals(0, l.remainingSec(day, "na", 3600))
        assertEquals(3600, l.remainingSec("2026-12-29", "na", 3600)) // new day, new quota
    }

    @Test
    fun ledgerSurvivesARestart() {
        val l = ledger()
        l.setServerRemaining(day, "na", 600)
        l.addUsed(day, "na", 100)
        val report = l.nextReport()
        l.addUsed(day, "na", 50)

        val restored = ledger().apply { restore(l.encode()) }
        assertEquals(report, restored.nextReport())
        assertEquals(450, restored.remainingSec(day, "na", 3600))
        ledger().restore("") // first launch
    }
}
