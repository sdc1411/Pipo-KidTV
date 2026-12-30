package com.pipo.kidtv.guard

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.view.accessibility.AccessibilityEvent
import com.pipo.kidtv.MainActivity
import com.pipo.kidtv.data.TvMode

class KidTvAccessibilityService : AccessibilityService() {
    companion object {
        @Volatile
        var instance: KidTvAccessibilityService? = null
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null || event.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = event.packageName?.toString() ?: return
        if (pkg == "com.android.systemui") return

        val label = resolveAppLabel(pkg)
        GuardStateHolder.update {
            it.copy(activeAppPackage = pkg, activeAppLabel = label)
        }

        val st = GuardStateHolder.current
        if (!SessionRules.shouldEnforceGuard(st)) return
        when (st.mode) {
            TvMode.LOCK, TvMode.QUIZ, TvMode.QUIZ_SUMMARY, TvMode.REWARD_STORE, TvMode.TIMEOUT, TvMode.BEDTIME -> {
                if (pkg != packageName) {
                    bringMainToFront()
                }
            }
            TvMode.WATCH -> {
                if (ScheduleEvaluator.isPackageBlocked(pkg, st.activeProfile, st.adultMode, packageName)) {
                    performGlobalAction(GLOBAL_ACTION_HOME)
                    KidTvGuardService.showBlockedToast("Ứng dụng \"$label\" đang bị bố mẹ khóa.")
                }
            }
            TvMode.SETUP, TvMode.ADULT, TvMode.LICENSE_SOFT -> Unit
        }
    }

    override fun onInterrupt() {
        // no-op
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    fun requestStandby(): Boolean {
        return runCatching {
            performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN)
        }.getOrDefault(false)
    }

    fun bringMainToFront() {
        val intent = Intent(this, MainActivity::class.java).apply {
            addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP or
                    Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
            )
        }
        runCatching { startActivity(intent) }
    }

    private fun resolveAppLabel(pkg: String): String {
        return runCatching {
            val ai = packageManager.getApplicationInfo(pkg, 0)
            packageManager.getApplicationLabel(ai).toString()
        }.getOrDefault(pkg)
    }
}
