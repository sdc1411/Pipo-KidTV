package com.pipo.kidtv.guard

import com.pipo.kidtv.data.BlockedSchedule
import com.pipo.kidtv.data.TvProfile

object ScheduleEvaluator {
    val ALWAYS_LOCKED_PACKAGES = setOf(
        "com.android.settings",
        // Android TV boxes ship their settings screen under its own package name.
        "com.android.tv.settings",
        "com.google.android.packageinstaller",
        "com.android.packageinstaller"
    )

    /**
     * Checks if local time falls inside a blocked schedule.
     * dayOfWeekMon0: Monday=0 .. Sunday=6
     * daysMask bitmask: Monday=1 (1<<0) .. Sunday=64 (1<<6)
     */
    fun isInSchedule(
        hour: Int,
        minute: Int,
        dayOfWeekMon0: Int,
        schedule: BlockedSchedule
    ): Boolean {
        if (!schedule.enabled || schedule.daysMask <= 0) return false
        val startMin = parseHhmm(schedule.startHhmm) ?: return false
        val endMin = parseHhmm(schedule.endHhmm) ?: return false
        val curMin = hour * 60 + minute
        val todayBit = 1 shl dayOfWeekMon0

        if (startMin == endMin) return (schedule.daysMask and todayBit) != 0
        if (startMin < endMin) {
            return (schedule.daysMask and todayBit) != 0 && curMin in startMin until endMin
        }
        // Overnight window e.g. 21:00 -> 07:00
        if (curMin >= startMin) return (schedule.daysMask and todayBit) != 0
        if (curMin < endMin) {
            val prevBit = 1 shl ((dayOfWeekMon0 + 6) % 7)
            return (schedule.daysMask and prevBit) != 0
        }
        return false
    }

    fun isProfileInBedtime(
        profile: TvProfile,
        hour: Int,
        minute: Int,
        dayOfWeekMon0: Int
    ): BlockedSchedule? = profile.blockedSchedules.firstOrNull {
        isInSchedule(hour, minute, dayOfWeekMon0, it)
    }

    fun isPackageBlocked(
        packageName: String,
        profile: TvProfile?,
        adultMode: Boolean,
        ownPackage: String = "com.pipo.kidtv"
    ): Boolean {
        if (adultMode) return false
        if (packageName == ownPackage) return false
        if (packageName == "com.android.systemui") return false
        if (packageName in ALWAYS_LOCKED_PACKAGES) return true
        if (profile == null) return false
        val rule = profile.apps.firstOrNull { it.packageName == packageName }
        return rule != null && !rule.allowed
    }

    private fun parseHhmm(hhmm: String): Int? {
        val parts = hhmm.trim().split(":")
        if (parts.size != 2) return null
        val h = parts[0].toIntOrNull() ?: return null
        val m = parts[1].toIntOrNull() ?: return null
        if (h !in 0..23 || m !in 0..59) return null
        return h * 60 + m
    }
}
