package com.pipo.kidtv.guard

import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.TvLicenseInfo
import com.pipo.kidtv.data.TvMode

/** Pure state transitions, kept out of the service so they can be unit tested. */
object SessionRules {
    /**
     * Extra minutes only change the running session of the child they were given to. For anyone
     * else (or on the lock screen) the server quota already holds them for the next unlock.
     */
    fun addMinutes(st: GuardUiState, childId: String, minutes: Int): GuardUiState {
        if (minutes <= 0 || childId != st.activeChildId) return st
        return when (st.mode) {
            TvMode.WATCH -> st.copy(sessionRemainingSec = st.sessionRemainingSec + minutes * 60)
            TvMode.TIMEOUT -> {
                // The clock waits until the child presses "Tiếp tục xem TV"
                val stacked = st.overtime.state == "approved"
                st.copy(
                    sessionRemainingSec = (if (stacked) st.sessionRemainingSec else 0) + minutes * 60,
                    overtime = OvertimeStatus(
                        state = "approved",
                        requestedMinutes = st.overtime.requestedMinutes,
                        approvedMinutes = (if (stacked) st.overtime.approvedMinutes ?: 0 else 0) + minutes
                    )
                )
            }
            else -> st
        }
    }

    fun denyOvertime(st: GuardUiState, childId: String): GuardUiState =
        if (childId == st.activeChildId && st.mode == TvMode.TIMEOUT && st.overtime.state == "waiting") {
            st.copy(overtime = OvertimeStatus(state = "denied"))
        } else {
            st
        }

    fun toTimeout(st: GuardUiState, notice: String = ""): GuardUiState = st.copy(
        mode = TvMode.TIMEOUT,
        sessionRemainingSec = 0,
        standbyCountdownSec = st.settings.standbySec,
        overtime = OvertimeStatus(state = if (notice.isBlank()) "idle" else "notice", detail = notice)
    )

    fun toBedtime(st: GuardUiState, label: String): GuardUiState = st.copy(
        mode = TvMode.BEDTIME,
        bedtimeLabel = label,
        standbyCountdownSec = st.settings.standbySec,
        overtime = OvertimeStatus()
    )

    fun toLock(st: GuardUiState): GuardUiState =
        st.copy(mode = TvMode.LOCK, sessionRemainingSec = 0, overtime = OvertimeStatus())

    /** Applies a family license update without hard-locking TV or kicking parents out of Adult mode. */
    fun applyLicense(st: GuardUiState, license: TvLicenseInfo): GuardUiState {
        if (st.mode == TvMode.SETUP) return st.copy(license = license)
        return if (!license.isActive) {
            if (st.mode == TvMode.ADULT || st.adultMode) {
                st.copy(license = license)
            } else {
                st.copy(
                    license = license,
                    mode = TvMode.LICENSE_SOFT,
                    sessionRemainingSec = 0,
                    adultMode = false,
                    adultExpiresAtMs = 0L,
                    overtime = OvertimeStatus()
                )
            }
        } else {
            if (st.mode == TvMode.LICENSE_SOFT) {
                st.copy(
                    license = license,
                    mode = TvMode.LOCK,
                    sessionRemainingSec = 0,
                    overtime = OvertimeStatus()
                )
            } else {
                st.copy(license = license)
            }
        }
    }

    /** Whether accessibility / UsageStats guards should actively lock apps or bring the app forward. */
    fun shouldEnforceGuard(st: GuardUiState): Boolean {
        if (!st.license.isActive) return false
        if (st.adultMode) return false
        if (st.mode == TvMode.SETUP || st.mode == TvMode.ADULT || st.mode == TvMode.LICENSE_SOFT) return false
        if (!st.isTvDevice && st.phoneStudyOnlyMode) return false
        return true
    }

    /** Session length when the server cannot be reached; never more than today's remaining quota. */
    fun offlineGrantSec(unlockMode: String, sessionDurationMin: Int, remainingTodaySec: Int): Int =
        if (unlockMode == "daily") remainingTodaySec else minOf(sessionDurationMin * 60, remainingTodaySec)

    /** Compute remaining seconds of a persisted watching session across a service restart. */
    fun restoreWatchRemainingSec(
        savedChildId: String?,
        savedRemainingSec: Int,
        savedAtMs: Long,
        nowMs: Long
    ): Int {
        if (savedChildId.isNullOrBlank() || savedRemainingSec <= 0 || savedAtMs <= 0L) return 0
        val elapsedMs = nowMs - savedAtMs
        if (elapsedMs < 0L || elapsedMs > 12L * 3600L * 1000L) return 0
        return (savedRemainingSec - (elapsedMs / 1000L).toInt()).coerceAtLeast(0)
    }
}
