package com.pipo.kidtv

import com.pipo.kidtv.data.AppUpdateInfo
import com.pipo.kidtv.data.JsonParsers
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.PinEntryRules
import com.pipo.kidtv.data.TvLicenseInfo
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.guard.GuardUiState
import com.pipo.kidtv.guard.OtaUpdater
import com.pipo.kidtv.guard.SessionRules
import com.pipo.kidtv.guard.UsageLedger
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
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

    @Test
    fun otaUpdaterChecksVersionAndResolvesUrl() {
        val same = AppUpdateInfo(10, "1.0.9", true, "/api/tv/app-apk")
        val older = AppUpdateInfo(9, "1.0.8", true, "/api/tv/app-apk")
        val unavailable = AppUpdateInfo(11, "1.1.0", false, "/api/tv/app-apk")
        val newer = AppUpdateInfo(11, "1.1.0", true, "/api/tv/app-apk")

        assertFalse(OtaUpdater.shouldOfferUpdate(10, same))
        assertFalse(OtaUpdater.shouldOfferUpdate(10, older))
        assertFalse(OtaUpdater.shouldOfferUpdate(10, unavailable))
        assertTrue(OtaUpdater.shouldOfferUpdate(10, newer))

        assertEquals(
            "http://192.168.1.22:8091/api/tv/app-apk",
            OtaUpdater.resolveDownloadUrl("http://192.168.1.22:8091/", "/api/tv/app-apk")
        )
        assertEquals(
            "https://example.com/app.apk",
            OtaUpdater.resolveDownloadUrl("http://192.168.1.22:8091", "https://example.com/app.apk")
        )
    }

    @Test
    fun parsersReadAppVersionAndStarRewardFields() {
        val info = JsonParsers.parseAppVersion(
            """{"version_code":12,"version_name":"1.2.0","apk_available":true,"download_url":"/api/tv/app-apk","apk_size_bytes":1234,"apk_sha256":"abcd"}"""
        )
        assertEquals(12, info.versionCode)
        assertEquals("1.2.0", info.versionName)
        assertTrue(info.apkAvailable)
        assertEquals(1234L, info.apkSizeBytes)
        assertEquals("abcd", info.apkSha256)

        val boot = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-29T10:00:00","profiles":[{"id":"na","name":"Bé Na","star_reward_target":40,"star_reward_min":12,"child_pin_enabled":true,"child_pin":"","child_pin_set":true,"child_pin_length":4,"child_pin_hash":"pbkdf2_sha256${'$'}120000${'$'}salt${'$'}deadbeef"}],"subjects":[],"settings":{},"offline_questions":{}}"""
        )
        assertEquals(40, boot.profiles.first().starRewardTarget)
        assertEquals(12, boot.profiles.first().starRewardMin)
        assertTrue(boot.profiles.first().childPinSet)
        assertEquals(4, boot.profiles.first().childPinLength)
        assertTrue(boot.profiles.first().childPinHash.startsWith("pbkdf2_sha256$"))
    }

    @Test
    fun restoreWatchSessionAndPinEntryCountWorkCorrectly() {
        val now = 1_000_000L
        // 100s elapsed out of 600s -> 500s remaining
        assertEquals(500, SessionRules.restoreWatchRemainingSec("na", 600, now - 100_000L, now))
        // Session already expired
        assertEquals(0, SessionRules.restoreWatchRemainingSec("na", 60, now - 120_000L, now))
        // Clock jumped backwards or too old
        assertEquals(0, SessionRules.restoreWatchRemainingSec("na", 600, now + 5_000L, now))
        assertEquals(0, SessionRules.restoreWatchRemainingSec("na", 600, now - 13L * 3600L * 1000L, now))
        // Empty childId
        assertEquals(0, SessionRules.restoreWatchRemainingSec(null, 600, now - 10_000L, now))

        assertEquals(4, PinEntryRules.autoSubmitLengthByCount(4, false))
        assertNull(PinEntryRules.autoSubmitLengthByCount(4, true))
        assertNull(PinEntryRules.autoSubmitLengthByCount(0, false))

        val bootExplainOff = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-29T10:00:00","profiles":[],"subjects":[],"settings":{"tts_read_explain":false},"offline_questions":{}}"""
        )
        assertFalse(bootExplainOff.settings.ttsReadExplain)
        val bootExplainDefault = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-29T10:00:00","profiles":[],"subjects":[],"settings":{},"offline_questions":{}}"""
        )
        assertTrue(bootExplainDefault.settings.ttsReadExplain)
    }

    @Test
    fun defaultServerUrlPointsToPublicHost() {
        assertEquals("https://kidtv.pipotools.io.vn", LocalStore.DEFAULT_SERVER_URL)
    }

    @Test
    fun parsersReadLicenseFromBootstrapAndHeartbeat() {
        val activeBoot = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-30T10:00:00","license":{"status":"active","family_name":"Nhà Minh","expires_at":"2027-12-30","can_unlock_with_pin":true,"message":""},"profiles":[],"subjects":[],"settings":{},"offline_questions":{}}"""
        )
        assertTrue(activeBoot.license.isActive)
        assertEquals("Nhà Minh", activeBoot.license.familyName)
        assertEquals("2027-12-30", activeBoot.license.expiresAt)

        val expiredBoot = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-30T10:00:00","license":{"status":"expired","family_name":"Nhà Lan","expires_at":"2026-12-01","can_unlock_with_pin":true,"message":"Đã hết hạn"},"profiles":[],"subjects":[],"settings":{},"offline_questions":{}}"""
        )
        assertFalse(expiredBoot.license.isActive)
        assertEquals("expired", expiredBoot.license.status)
        assertEquals("Đã hết hạn", expiredBoot.license.message)

        val suspendedBoot = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-30T10:00:00","license":{"status":"suspended","family_name":"Nhà Tuấn","expires_at":null,"can_unlock_with_pin":false,"message":"Tạm khóa"},"profiles":[],"subjects":[],"settings":{},"offline_questions":{}}"""
        )
        assertFalse(suspendedBoot.license.isActive)
        assertEquals("suspended", suspendedBoot.license.status)
        assertNull(suspendedBoot.license.expiresAt)
        assertFalse(suspendedBoot.license.canUnlockWithPin)

        // Older server omitting license defaults to active
        val legacyBoot = JsonParsers.parseBootstrap(
            """{"server_time":"2026-12-30T10:00:00","profiles":[],"subjects":[],"settings":{},"offline_questions":{}}"""
        )
        assertTrue(legacyBoot.license.isActive)
        assertEquals("active", legacyBoot.license.status)

        val hbLic = JsonParsers.parseHeartbeatLicense(
            """{"ok":true,"license":{"status":"expired","family_name":"Nhà Lan","expires_at":"2026-12-01","can_unlock_with_pin":true,"message":"Hết hạn"}}"""
        )
        assertEquals("expired", hbLic?.status)
        assertNull(JsonParsers.parseHeartbeatLicense("""{"ok":true}"""))
        assertNull(JsonParsers.parseHeartbeatLicense("not-json"))
    }

    @Test
    fun applyLicenseAndShouldEnforceGuardHandleSoftModeTransitions() {
        val expired = TvLicenseInfo(status = "expired", familyName = "Nhà Lan", message = "Hết hạn")
        val suspended = TvLicenseInfo(status = "suspended", familyName = "Nhà Tuấn", message = "Tạm khóa")
        val active = TvLicenseInfo(status = "active", familyName = "Nhà Lan")

        val lockSt = GuardUiState(mode = TvMode.LOCK, isTvDevice = true)
        val softFromLock = SessionRules.applyLicense(lockSt, expired)
        assertEquals(TvMode.LICENSE_SOFT, softFromLock.mode)
        assertFalse(softFromLock.license.isActive)
        assertFalse(SessionRules.shouldEnforceGuard(softFromLock))

        val softFromWatch = SessionRules.applyLicense(watchingNa, suspended)
        assertEquals(TvMode.LICENSE_SOFT, softFromWatch.mode)
        assertEquals(0, softFromWatch.sessionRemainingSec)
        assertFalse(SessionRules.shouldEnforceGuard(softFromWatch))

        // Do not kick out parent already in ADULT mode or interrupt SETUP
        val adultSt = GuardUiState(mode = TvMode.ADULT, adultMode = true, isTvDevice = true)
        val adultUpdated = SessionRules.applyLicense(adultSt, expired)
        assertEquals(TvMode.ADULT, adultUpdated.mode)
        assertFalse(adultUpdated.license.isActive)
        assertFalse(SessionRules.shouldEnforceGuard(adultUpdated))

        val setupSt = GuardUiState(mode = TvMode.SETUP, isTvDevice = true)
        val setupUpdated = SessionRules.applyLicense(setupSt, suspended)
        assertEquals(TvMode.SETUP, setupUpdated.mode)
        assertFalse(SessionRules.shouldEnforceGuard(setupUpdated))

        // Renewal returns LICENSE_SOFT -> LOCK and re-enables guard
        val renewed = SessionRules.applyLicense(softFromLock, active)
        assertEquals(TvMode.LOCK, renewed.mode)
        assertTrue(renewed.license.isActive)
        assertTrue(SessionRules.shouldEnforceGuard(renewed))
    }
}
