package com.pipo.kidtv.guard

import android.app.AppOpsManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.app.UiModeManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build
import android.os.IBinder
import android.os.Process
import android.os.SystemClock
import android.provider.Settings
import android.view.KeyEvent
import androidx.core.app.NotificationCompat
import com.pipo.kidtv.BuildConfig
import com.pipo.kidtv.MainActivity
import com.pipo.kidtv.R
import com.pipo.kidtv.data.ApiHttpException
import com.pipo.kidtv.data.JsonParsers
import com.pipo.kidtv.data.KidTvApi
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.PendingQuizQueue
import com.pipo.kidtv.data.PendingQuizSubmission
import com.pipo.kidtv.data.QuestionImageLoader
import com.pipo.kidtv.data.BlockedSchedule
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.data.TvProfile
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.WebSocket
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

class KidTvGuardService : Service() {
    companion object {
        private const val CHANNEL_ID = "pipo_kidtv_guard"
        private const val NOTIF_ID = 1001
        const val ACTION_REFRESH = "com.pipo.kidtv.ACTION_REFRESH"
        const val ACTION_START_WATCH = "com.pipo.kidtv.ACTION_START_WATCH"
        const val ACTION_LOCK_NOW = "com.pipo.kidtv.ACTION_LOCK_NOW"

        @Volatile
        var instance: KidTvGuardService? = null

        fun playFocus() = instance?.sfx?.playFocus()
        fun playClick() = instance?.sfx?.playClick()
        fun playCorrect() = instance?.sfx?.playCorrect()
        fun playWrong() = instance?.sfx?.playWrong()
        fun playUnlock() = instance?.sfx?.playUnlock()
        fun playNotify() = instance?.sfx?.playNotify()
        fun playTimeout() = instance?.sfx?.playTimeout()

        fun start(context: Context) {
            val intent = Intent(context, KidTvGuardService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun showBlockedToast(message: String) {
            instance?.overlay?.showBanner("🛡️ $message", "#F97316", 6)
        }
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var store: LocalStore
    private lateinit var api: KidTvApi
    private lateinit var tts: TvTtsSpeaker
    lateinit var sfx: KidTvSfxPlayer
        private set
    lateinit var overlay: TvOverlayManager
        private set

    private var ws: WebSocket? = null
    private var tickJob: Job? = null
    private var heartbeatJob: Job? = null
    private var wsReconnectJob: Job? = null

    private var warn1Fired = false
    private var warn2Fired = false

    private val ledger = UsageLedger()
    private var ledgerLoaded = false
    private var savedLedger = ""
    private var flushingUsage = false
    private var flushingQuizzes = false
    private val quizQueueMutex = Mutex()
    private var updatingApk = false
    private var usageFallbackTick = 0
    private var appWatchDeltaSec = 0
    private var lastTrackedAppPkg: String? = null
    private val handledOvertimeIds = mutableSetOf<String>()

    @Volatile
    private var wsGeneration = 0

    @Volatile
    private var missedEvents = false

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                Intent.ACTION_SCREEN_OFF -> {
                    val st = GuardStateHolder.current
                    if (st.mode == TvMode.WATCH) {
                        // TV switched off mid-session: keep the unwatched minutes for later today
                        lockNow()
                    } else if (st.adultMode && st.settings.adultAutoLock == "standby") {
                        lockNow()
                    }
                }
                Intent.ACTION_SCREEN_ON -> {
                    val st = GuardStateHolder.current
                    if (st.license.isActive &&
                        (st.mode == TvMode.LOCK || st.mode == TvMode.TIMEOUT || st.mode == TvMode.BEDTIME)
                    ) {
                        bringMainToFront()
                    }
                }
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        instance = this
        store = LocalStore(this)
        QuestionImageLoader.init(this)
        tts = TvTtsSpeaker(this)
        sfx = KidTvSfxPlayer(this)
        overlay = TvOverlayManager(this)
        api = KidTvApi(
            baseUrlProvider = { GuardStateHolder.current.serverUrl },
            tokenProvider = { GuardStateHolder.current.tvToken }
        )
        api.onUnauthorized = { scope.launch { refreshBootstrapFromServer() } }
        createNotificationChannel()
        startForeground(NOTIF_ID, buildNotification("PIPO KidTV đang bảo vệ TV"))

        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_ON)
            addAction(Intent.ACTION_SCREEN_OFF)
        }
        registerReceiver(screenReceiver, filter)

        scope.launch { initFromStoreAndConnect() }
        startTimers()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_REFRESH -> scope.launch { initFromStoreAndConnect() }
            ACTION_LOCK_NOW -> lockNow()
            ACTION_START_WATCH -> {
                warn1Fired = false
                warn2Fired = false
            }
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        if (instance === this) instance = null
        runCatching { unregisterReceiver(screenReceiver) }
        ws?.close(1000, "service stop")
        overlay.clearAll()
        sfx.release()
        tts.shutdown()
        tickJob?.cancel()
        heartbeatJob?.cancel()
        wsReconnectJob?.cancel()
        scope.cancel()
        super.onDestroy()
    }

    private suspend fun initFromStoreAndConnect() {
        val url = store.getServerUrl()
        val token = store.getTvToken()
        val isTv = detectDeviceType() == "tv"
        val studyOnly = if (isTv) false else store.getPhoneStudyOnlyMode()
        GuardStateHolder.update {
            it.copy(
                serverUrl = url,
                tvToken = token,
                isTvDevice = isTv,
                phoneStudyOnlyMode = studyOnly
            )
        }

        if (token.isBlank()) {
            GuardStateHolder.update { it.copy(mode = TvMode.SETUP, online = false) }
            return
        }

        if (!ledgerLoaded) {
            ledgerLoaded = true
            savedLedger = store.getUsageLedger()
            ledger.restore(savedLedger)
        }

        // Load cached bootstrap first (offline failsafe)
        store.getBootstrapJson()?.let { cached ->
            runCatching {
                val parsed = JsonParsers.parseBootstrap(cached)
                GuardStateHolder.offlineQuestionsMap = parsed.offlineQuestions
                GuardStateHolder.update { st ->
                    val next = st.copy(
                        profiles = parsed.profiles,
                        subjects = parsed.subjects,
                        rewards = parsed.rewards,
                        redemptions = parsed.redemptions,
                        settings = parsed.settings,
                        mode = if (st.mode == TvMode.SETUP) TvMode.LOCK else st.mode
                    )
                    SessionRules.applyLicense(next, parsed.license)
                }
            }
        }

        // Restore an in-progress WATCH session across service restart
        val savedChild = store.getActiveChildId()
        val savedRem = store.getSessionRemainingSec()
        val savedAt = store.getSessionSavedAtMs()
        if (GuardStateHolder.current.license.isActive &&
            GuardStateHolder.current.mode == TvMode.LOCK &&
            savedChild != null
        ) {
            val restoredSec = SessionRules.restoreWatchRemainingSec(
                savedChildId = savedChild,
                savedRemainingSec = savedRem,
                savedAtMs = savedAt,
                nowMs = System.currentTimeMillis()
            )
            val profile = GuardStateHolder.current.profiles.firstOrNull { it.id == savedChild }
            if (restoredSec > 0 && profile != null && currentBlock(profile) == null) {
                warn1Fired = restoredSec <= GuardStateHolder.current.settings.warn1Min * 60
                warn2Fired = restoredSec <= GuardStateHolder.current.settings.warn2Min * 60
                GuardStateHolder.update {
                    it.copy(
                        mode = TvMode.WATCH,
                        activeChildId = savedChild,
                        sessionRemainingSec = restoredSec,
                        adultMode = false
                    )
                }
            } else {
                store.saveSessionState(null, 0, 0L)
            }
        }

        refreshBootstrapFromServer()
        runCatching { checkAppUpdate() }
        connectWebSocket()
        syncInstalledApps()
    }

    suspend fun refreshBootstrapFromServer() {
        val token = GuardStateHolder.current.tvToken
        if (token.isBlank()) return
        runCatching {
            val raw = api.fetchBootstrapRaw()
            store.saveBootstrapJson(raw)
            val parsed = JsonParsers.parseBootstrap(raw)
            parsed.profiles.forEach {
                ledger.setServerRemaining(parsed.serverDate, it.id, it.todayLimitMin * 60 - it.todayUsedSec)
            }
            GuardStateHolder.offlineQuestionsMap = parsed.offlineQuestions
            val mediaToPrefetch = buildList<String?> {
                parsed.profiles.forEach { add(it.avatarUrl) }
                parsed.offlineQuestions.values.forEach { qs ->
                    qs.forEach { add(it.imageUrl) }
                }
            }
            val baseUrl = GuardStateHolder.current.serverUrl
            val tok = GuardStateHolder.current.tvToken
            scope.launch {
                QuestionImageLoader.prefetch(baseUrl, mediaToPrefetch, tok)
            }
            GuardStateHolder.update { st ->
                val next = st.copy(
                    online = true,
                    profiles = parsed.profiles,
                    subjects = parsed.subjects,
                    rewards = parsed.rewards,
                    redemptions = parsed.redemptions,
                    settings = parsed.settings,
                    mode = if (st.mode == TvMode.SETUP) TvMode.LOCK else st.mode,
                    statusBanner = null
                )
                SessionRules.applyLicense(next, parsed.license)
            }
            if (!parsed.license.isActive) {
                overlay.updateMiniTimer(false, "", false)
                store.saveSessionState(null, 0, 0L)
            }
        }.onFailure { err ->
            if (err is ApiHttpException && err.code == 401) {
                onTokenRevoked(token)
                return
            }
            GuardStateHolder.update { st ->
                st.copy(online = false, mode = if (st.mode == TvMode.SETUP) TvMode.LOCK else st.mode)
            }
        }
    }

    /** A parent revoked this device: open the pairing screen again. */
    private suspend fun onTokenRevoked(token: String) {
        // The device may have been paired again while the request was running.
        if (GuardStateHolder.current.tvToken != token) return
        store.saveCredentials(GuardStateHolder.current.serverUrl, "")
        store.saveSessionState(null, 0, 0L)
        GuardStateHolder.update {
            it.copy(
                tvToken = "",
                mode = TvMode.SETUP,
                adultMode = false,
                online = false,
                sessionRemainingSec = 0
            )
        }
        overlay.updateMiniTimer(false, "", false)
        connectWebSocket() // closes the socket, as there is no token any more
        bringMainToFront()
    }

    suspend fun checkAppUpdate() {
        if (GuardStateHolder.current.tvToken.isBlank()) return
        runCatching {
            val info = api.fetchAppVersion()
            val offer = if (OtaUpdater.shouldOfferUpdate(BuildConfig.VERSION_CODE, info)) info else null
            GuardStateHolder.update { it.copy(availableUpdate = offer) }
        }
    }

    fun downloadAndInstallUpdate() {
        if (updatingApk) return
        updatingApk = true
        scope.launch {
            try {
                if (GuardStateHolder.current.availableUpdate == null) {
                    checkAppUpdate()
                }
                val info = GuardStateHolder.current.availableUpdate
                if (info == null) {
                    overlay.showBanner("✅ Ứng dụng đã ở bản mới nhất (v${BuildConfig.VERSION_NAME})", "#48B158", 6)
                    return@launch
                }
                GuardStateHolder.update {
                    it.copy(updateProgress = "Đang tải v${info.versionName}...")
                }
                val apkFile = File(cacheDir, "ota/pipo-kidtv-tv.apk")
                val url = OtaUpdater.resolveDownloadUrl(GuardStateHolder.current.serverUrl, info.downloadUrl)
                var lastBucket = -1
                api.downloadApk(
                    downloadUrl = url,
                    destFile = apkFile,
                    expectedSha256 = info.apkSha256,
                    onProgress = { pct ->
                        val bucket = pct / 10
                        if (bucket != lastBucket) {
                            lastBucket = bucket
                            GuardStateHolder.update {
                                it.copy(updateProgress = "Đang tải v${info.versionName} (${pct}%)...")
                            }
                        }
                    }
                )
                GuardStateHolder.update { it.copy(updateProgress = null) }
                // Temporarily enter Adult Mode so KidTvAccessibilityService does not block packageinstaller
                enterAdultMode(durationMin = 5)
                val started = OtaUpdater.launchApkInstaller(this@KidTvGuardService, apkFile)
                if (!started) {
                    overlay.showBanner("⚠️ Không mở được trình cài đặt APK.", "#F97316", 8)
                }
            } catch (exc: Exception) {
                GuardStateHolder.update { it.copy(updateProgress = null) }
                overlay.showBanner(
                    "⚠️ Lỗi cập nhật APK: ${exc.message ?: "không rõ"}",
                    "#E41E66",
                    8
                )
            } finally {
                updatingApk = false
            }
        }
    }

    private fun connectWebSocket() {
        // Closing the old socket reports onClosed later; without this check that would
        // schedule a reconnect which closes the new socket, and so on forever.
        val generation = ++wsGeneration
        wsReconnectJob?.cancel()
        ws?.close(1000, "reconnect")
        val token = GuardStateHolder.current.tvToken
        if (token.isBlank()) return
        ws = api.openWebSocket(
            onEvent = { event, payload -> handleWsEvent(event, payload) },
            onOpen = onOpen@{
                if (generation != wsGeneration) return@onOpen
                GuardStateHolder.update { it.copy(online = true) }
                if (missedEvents) {
                    missedEvents = false
                    scope.launch {
                        flushPendingQuizzes()
                        refreshBootstrapFromServer()
                        checkWaitingOvertime()
                    }
                } else {
                    scope.launch { flushPendingQuizzes() }
                }
            },
            onClosed = onClosed@{
                if (generation != wsGeneration) return@onClosed
                missedEvents = true
                GuardStateHolder.update { it.copy(online = false) }
                wsReconnectJob?.cancel()
                wsReconnectJob = scope.launch {
                    delay(5000)
                    connectWebSocket()
                }
            }
        )
    }

    private fun handleWsEvent(event: String, payload: JSONObject) {
        scope.launch {
            when (event) {
                "tv_message" -> {
                    val msg = JsonParsers.parseIncomingMessage(payload)
                    sfx.playNotify()
                    if (msg.displayType == "popup") {
                        pauseBackgroundMedia()
                        if (msg.tts) {
                            scope.launch {
                                delay(350)
                                tts.speakVietnamese("${msg.sender} nhắn: ${msg.text}")
                            }
                        }
                        overlay.showUrgentPopup(msg) {
                            sfx.playClick()
                            scope.launch { api.ackMessage(msg.id) }
                        }
                    } else {
                        if (msg.tts) {
                            scope.launch {
                                delay(350)
                                tts.speakVietnamese("${msg.sender} nhắn: ${msg.text}")
                            }
                        }
                        overlay.showBanner("💬 ${msg.sender}: ${msg.text}", "#E41E66", msg.durationSec)
                    }
                }
                "overtime_decided" -> onOvertimeDecided(payload)
                "reward_decided" -> {
                    val statusVal = payload.optString("status")
                    val title = payload.optString("reward_title", "quà")
                    val refunded = payload.optInt("refunded_stars", 0)
                    refreshBootstrapFromServer()
                    if (statusVal == "fulfilled") {
                        sfx.playUnlock()
                        overlay.showBanner("🎁 Bố Mẹ đã trao quà: $title!", "#48B158", 7)
                    } else if (statusVal == "rejected") {
                        overlay.showBanner("↩ Đã hủy đổi “$title” và hoàn +$refunded ⭐", "#F97316", 7)
                    }
                }
                "reward_redeemed" -> refreshBootstrapFromServer()
                "control_command" -> {
                    when (payload.optString("command")) {
                        "lock" -> lockNow()
                        "add_minutes" -> {
                            val mins = payload.optInt("minutes", 0)
                            val childId = payload.optString("child_id")
                            applyExtraMinutes(childId, mins)
                            overlay.showBanner("➕ Bố Mẹ vừa cộng thêm +$mins phút cho ${childName(childId)}!", "#48B158", 6)
                        }
                        "adult_mode" -> {
                            val enabled = payload.optBoolean("enabled", false)
                            val durMin = payload.optInt("duration_min", 120)
                            if (enabled) {
                                enterAdultMode(durMin)
                            } else {
                                lockNow()
                            }
                        }
                        "standby" -> triggerStandby()
                        "check_update" -> scope.launch {
                            checkAppUpdate()
                            GuardStateHolder.current.availableUpdate?.let { info ->
                                overlay.showBanner("⬇ Đã có bản cập nhật v${info.versionName}!", "#0284C7", 8)
                            }
                        }
                        "install_update" -> downloadAndInstallUpdate()
                    }
                }
                "config_updated" -> refreshBootstrapFromServer()
            }
        }
    }

    private fun startTimers() {
        tickJob?.cancel()
        tickJob = scope.launch {
            while (true) {
                delay(1000)
                tickOneSecond()
            }
        }
        heartbeatJob?.cancel()
        heartbeatJob = scope.launch {
            while (true) {
                delay(15000)
                val st = GuardStateHolder.current
                if (st.tvToken.isNotBlank() && st.mode != TvMode.SETUP) {
                    if (st.mode == TvMode.WATCH && st.activeChildId != null) {
                        runCatching {
                            store.saveSessionState(
                                st.activeChildId,
                                st.sessionRemainingSec,
                                System.currentTimeMillis()
                            )
                        }
                    }
                    runCatching { flushUsage() }
                    runCatching { flushPendingQuizzes() }
                    checkWaitingOvertime()
                    sendHeartbeat()
                }
            }
        }
    }

    private fun tickOneSecond() {
        val st = GuardStateHolder.current
        if (SessionRules.shouldEnforceGuard(st)) {
            usageFallbackTick += 1
            if (usageFallbackTick % 2 == 0 && !isAccessibilityActive() && isUsageStatsActive()) {
                enforceForegroundViaUsageStats(st)
            }
        }
        if (st.adultMode) {
            overlay.updateMiniTimer(false, "", false)
            if (st.adultExpiresAtMs > 0 && System.currentTimeMillis() >= st.adultExpiresAtMs) {
                lockNow()
            }
            return
        }

        if (st.mode == TvMode.WATCH) {
            // Check bedtime schedule
            st.activeProfile?.let { profile ->
                val blocked = currentBlock(profile)
                if (blocked != null) {
                    pauseBackgroundMedia()
                    overlay.updateMiniTimer(false, "", false)
                    GuardStateHolder.update { SessionRules.toBedtime(it, blocked.label) }
                    scope.launch { store.saveSessionState(null, 0, 0L) }
                    bringMainToFront()
                    onWatchEnded()
                    return
                }
            }

            val nextSec = (st.sessionRemainingSec - 1).coerceAtLeast(0)
            st.activeChildId?.let { ledger.addUsed(todayStr(), it) }
            val curPkg = st.activeAppPackage
            if (!curPkg.isNullOrBlank() && curPkg != packageName && curPkg != "com.android.systemui") {
                if (lastTrackedAppPkg == curPkg) {
                    appWatchDeltaSec = (appWatchDeltaSec + 1).coerceAtMost(300)
                } else {
                    lastTrackedAppPkg = curPkg
                    appWatchDeltaSec = 1
                }
            }
            GuardStateHolder.update { it.copy(sessionRemainingSec = nextSec) }

            val warn1Sec = st.settings.warn1Min * 60
            val warn2Sec = st.settings.warn2Min * 60
            if (nextSec == warn1Sec && !warn1Fired && warn1Sec > 0) {
                warn1Fired = true
                sfx.playNotify()
                overlay.showBanner("⏰ Còn ${st.settings.warn1Min} phút nữa là hết giờ xem TV!", "#F97316", 10)
                if (st.settings.ttsWarning) {
                    scope.launch {
                        delay(350)
                        tts.speakVietnamese("Còn ${st.settings.warn1Min} phút nữa là hết giờ xem TV nhé!")
                    }
                }
            }
            if (nextSec == warn2Sec && !warn2Fired && warn2Sec > 0) {
                warn2Fired = true
                sfx.playNotify()
                overlay.showBanner("⏰ Chỉ còn ${st.settings.warn2Min} phút cuối!", "#E41E66", 12)
                if (st.settings.ttsWarning) {
                    scope.launch {
                        delay(350)
                        tts.speakVietnamese("Còn ${st.settings.warn2Min} phút nữa là hết giờ xem TV nhé!")
                    }
                }
            }

            val mins = nextSec / 60
            val secs = nextSec % 60
            val showTimer = st.settings.showMiniTimer || nextSec <= warn2Sec
            val label = String.format("⏱ %02d:%02d", mins, secs)
            overlay.updateMiniTimer(showTimer, label, nextSec <= warn2Sec)

            if (nextSec == 0) {
                pauseBackgroundMedia()
                sfx.playTimeout()
                if (st.settings.ttsWarning) {
                    scope.launch {
                        delay(450)
                        tts.speakVietnamese("Hết giờ xem tivi rồi, mình nghỉ mắt một chút nhé!")
                    }
                }
                overlay.updateMiniTimer(false, "", false)
                GuardStateHolder.update { SessionRules.toTimeout(it) }
                scope.launch { store.saveSessionState(null, 0, 0L) }
                bringMainToFront()
                onWatchEnded()
            }
        } else {
            overlay.updateMiniTimer(false, "", false)
            if (st.mode == TvMode.BEDTIME && st.activeProfile?.let { currentBlock(it) } == null) {
                // The blocked window is over (or was removed by the parents)
                GuardStateHolder.update { SessionRules.toLock(it) }
                return
            }
            if ((st.mode == TvMode.TIMEOUT || st.mode == TvMode.BEDTIME) &&
                st.settings.hdmiCecEnabled &&
                st.overtime.state != "waiting" &&
                st.overtime.state != "approved"
            ) {
                val next = (st.standbyCountdownSec - 1).coerceAtLeast(0)
                GuardStateHolder.update { it.copy(standbyCountdownSec = next) }
                if (next == 0) {
                    triggerStandby()
                    GuardStateHolder.update { it.copy(standbyCountdownSec = it.settings.standbySec) }
                }
            }
        }
    }

    private fun todayStr(): String = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

    private fun currentBlock(profile: TvProfile): BlockedSchedule? {
        val cal = Calendar.getInstance()
        return ScheduleEvaluator.isProfileInBedtime(
            profile,
            cal.get(Calendar.HOUR_OF_DAY),
            cal.get(Calendar.MINUTE),
            (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7
        )
    }

    /** Session length to use when the server did not answer an unlock request. */
    fun offlineGrantSec(profile: TvProfile): Int = SessionRules.offlineGrantSec(
        profile.unlockMode,
        profile.sessionDurationMin,
        remainingTodaySec(profile)
    )

    private fun remainingTodaySec(profile: TvProfile): Int {
        val day = Calendar.getInstance().get(Calendar.DAY_OF_WEEK)
        val weekend = day == Calendar.SATURDAY || day == Calendar.SUNDAY
        val fullDaySec = (if (weekend) profile.weekendLimitMin else profile.weekdayLimitMin) * 60
        return ledger.remainingSec(todayStr(), profile.id, fullDaySec)
    }

    private suspend fun saveLedger() {
        val encoded = ledger.encode()
        if (encoded != savedLedger) {
            store.saveUsageLedger(encoded)
            savedLedger = encoded
        }
    }

    private suspend fun flushUsage() {
        if (flushingUsage) return
        flushingUsage = true
        try {
            while (true) {
                val report = ledger.nextReport() ?: break
                saveLedger() // keep the report id across a power cut
                val resp = runCatching {
                    api.reportUsage(report.id, report.childId, report.date, report.seconds)
                }.getOrNull() ?: break
                ledger.acknowledge(report.id)
                if (!resp.isNull("remaining_daily_sec")) {
                    ledger.setServerRemaining(resp.getString("date"), report.childId, resp.getInt("remaining_daily_sec"))
                }
            }
            saveLedger()
        } finally {
            flushingUsage = false
        }
    }

    private fun isAccessibilityActive(): Boolean {
        if (KidTvAccessibilityService.instance != null) return true
        val enabled = runCatching {
            Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)
        }.getOrNull().orEmpty()
        return enabled.contains("$packageName/")
    }

    private fun isOverlayActive(): Boolean = Settings.canDrawOverlays(this)

    private fun isUsageStatsActive(): Boolean = runCatching {
        val appOps = getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            appOps.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), packageName)
        } else {
            @Suppress("DEPRECATION")
            appOps.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), packageName)
        }
        mode == AppOpsManager.MODE_ALLOWED
    }.getOrDefault(false)

    private fun pollForegroundPackageViaUsageStats(): String? = runCatching {
        val usm = getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        val now = System.currentTimeMillis()
        val events = usm.queryEvents(now - 6_000L, now)
        val ev = UsageEvents.Event()
        var lastPkg: String? = null
        while (events.hasNextEvent()) {
            events.getNextEvent(ev)
            if (ev.eventType == UsageEvents.Event.ACTIVITY_RESUMED) {
                lastPkg = ev.packageName
            }
        }
        lastPkg
    }.getOrNull()

    private fun enforceForegroundViaUsageStats(st: GuardUiState) {
        val pkg = pollForegroundPackageViaUsageStats() ?: return
        if (pkg == "com.android.systemui" || pkg == packageName) return
        val label = runCatching {
            val ai = packageManager.getApplicationInfo(pkg, 0)
            packageManager.getApplicationLabel(ai).toString()
        }.getOrDefault(pkg)
        GuardStateHolder.update { it.copy(activeAppPackage = pkg, activeAppLabel = label) }
        when (st.mode) {
            TvMode.LOCK, TvMode.QUIZ, TvMode.QUIZ_SUMMARY, TvMode.REWARD_STORE, TvMode.TIMEOUT, TvMode.BEDTIME -> {
                if (st.isTvDevice || !st.phoneStudyOnlyMode) bringMainToFront()
            }
            TvMode.WATCH -> {
                if ((st.isTvDevice || !st.phoneStudyOnlyMode) &&
                    ScheduleEvaluator.isPackageBlocked(pkg, st.activeProfile, st.adultMode, packageName)
                ) {
                    openHomeLauncher()
                    overlay.showBanner("🛡️ Ứng dụng \"$label\" đang bị bố mẹ khóa.", "#F97316", 6)
                }
            }
            TvMode.SETUP, TvMode.ADULT, TvMode.LICENSE_SOFT -> Unit
        }
    }

    fun enqueueOfflineQuiz(submission: PendingQuizSubmission) {
        scope.launch {
            updatePendingQuizzes { PendingQuizQueue.enqueue(it, submission) }
        }
    }

    /** Always starts from what is stored now, so a quiz added during a sync is not lost. */
    private suspend fun updatePendingQuizzes(
        change: (List<PendingQuizSubmission>) -> List<PendingQuizSubmission>
    ) = quizQueueMutex.withLock {
        val current = PendingQuizQueue.parse(store.getPendingQuizzesJson())
        store.savePendingQuizzesJson(PendingQuizQueue.encode(change(current)))
    }

    private suspend fun flushPendingQuizzes() {
        if (flushingQuizzes || GuardStateHolder.current.tvToken.isBlank()) return
        flushingQuizzes = true
        try {
            val queue = PendingQuizQueue.parse(store.getPendingQuizzesJson())
            if (queue.isEmpty()) return
            var syncedAny = false
            for (item in queue) {
                val sent = runCatching {
                    api.completeQuiz(
                        childId = item.childId,
                        results = item.results,
                        earnBonus = item.earnBonus,
                        grantSession = false,
                        baseGoal = item.baseGoal,
                        submissionId = item.submissionId
                    )
                }
                if (sent.isFailure && !PendingQuizQueue.isPermanentRejection(sent.exceptionOrNull())) break
                updatePendingQuizzes { PendingQuizQueue.removeById(it, item.submissionId) }
                if (sent.isSuccess) syncedAny = true
            }
            if (syncedAny) {
                refreshBootstrapFromServer()
            }
        } finally {
            flushingQuizzes = false
        }
    }

    fun setPhoneStudyOnlyMode(studyOnly: Boolean) {
        scope.launch {
            store.setPhoneStudyOnlyMode(studyOnly)
            GuardStateHolder.update { it.copy(phoneStudyOnlyMode = studyOnly) }
        }
    }

    private fun detectDeviceType(): String = runCatching {
        val uiMode = getSystemService(Context.UI_MODE_SERVICE) as UiModeManager
        if (uiMode.currentModeType == Configuration.UI_MODE_TYPE_TELEVISION) {
            "tv"
        } else if (resources.configuration.smallestScreenWidthDp >= 600) {
            "tablet"
        } else {
            "phone"
        }
    }.getOrDefault("tv")

    private suspend fun sendHeartbeat() {
        val st = GuardStateHolder.current
        val deltaToSend = appWatchDeltaSec
        appWatchDeltaSec = 0
        val hbLicense = api.sendHeartbeat(
            mode = st.mode.name.lowercase(),
            activeChildId = st.activeChildId,
            activeAppPkg = st.activeAppPackage,
            activeAppLabel = st.activeAppLabel,
            sessionRemainingSec = st.sessionRemainingSec,
            adultMode = st.adultMode,
            apkVersion = BuildConfig.VERSION_NAME,
            accessibilityEnabled = isAccessibilityActive(),
            overlayEnabled = isOverlayActive(),
            usageStatsEnabled = isUsageStatsActive(),
            appDeltaSec = deltaToSend,
            deviceType = detectDeviceType()
        )
        if (hbLicense != null && hbLicense != GuardStateHolder.current.license) {
            val wasInactive = !GuardStateHolder.current.license.isActive
            GuardStateHolder.update { cur -> SessionRules.applyLicense(cur, hbLicense) }
            if (!hbLicense.isActive) {
                overlay.updateMiniTimer(false, "", false)
                store.saveSessionState(null, 0, 0L)
            } else if (wasInactive) {
                refreshBootstrapFromServer()
            }
        }
    }

    private fun onWatchEnded() {
        scope.launch {
            runCatching { flushUsage() }
            sendHeartbeat() // the box may go to sleep before the next regular one
            refreshBootstrapFromServer()
        }
    }

    /** Recovers a decision that was made while the WebSocket was down. */
    private suspend fun checkWaitingOvertime() {
        val ot = GuardStateHolder.current.overtime
        val requestId = ot.requestId
        if (ot.state != "waiting" || requestId == null) return
        val row = runCatching { api.fetchOvertimeStatus(requestId) }.getOrNull() ?: return
        if (row.optString("status") != "pending") onOvertimeDecided(row)
    }

    private fun childName(childId: String): String =
        GuardStateHolder.current.profiles.firstOrNull { it.id == childId }?.name ?: "bé"

    /** Applies extra minutes; returns true if they changed what this child is seeing now. */
    private fun applyExtraMinutes(childId: String, minutes: Int): Boolean {
        var applied = false
        GuardStateHolder.update { st ->
            SessionRules.addMinutes(st, childId, minutes).also { applied = it !== st }
        }
        if (applied) {
            warn1Fired = false
            warn2Fired = false
        }
        scope.launch { refreshBootstrapFromServer() }
        return applied
    }

    private fun onOvertimeDecided(payload: JSONObject) {
        // The same decision can arrive by WebSocket and by polling
        val requestId = payload.optString("id")
        if (requestId.isNotBlank() && !handledOvertimeIds.add(requestId)) return

        val childId = payload.optString("child_id")
        val approvedMin = payload.optInt("approved_minutes", 0)
        if (payload.optString("status") == "approved" && approvedMin > 0) {
            if (applyExtraMinutes(childId, approvedMin)) {
                sfx.playUnlock()
                scope.launch {
                    delay(450)
                    tts.speakVietnamese("Bố mẹ đã đồng ý cho con xem thêm $approvedMin phút!")
                }
            }
            overlay.showBanner("🎉 Bố Mẹ đã duyệt +$approvedMin phút cho ${childName(childId)}!", "#48B158", 8)
        } else {
            var applied = false
            GuardStateHolder.update { st ->
                SessionRules.denyOvertime(st, childId).also { applied = it !== st }
            }
            if (applied) {
                sfx.playTimeout()
                scope.launch {
                    delay(350)
                    tts.speakVietnamese("Hôm nay mình nghỉ mắt thôi con nhé!")
                }
            }
        }
    }

    /** The child ends the session early; unwatched minutes stay in today's quota. */
    fun stopWatching() {
        val st = GuardStateHolder.current
        if (st.mode != TvMode.WATCH) return
        lockNow()
        st.activeProfile?.let {
            overlay.showBanner("⏸ Đã cất giờ! Hôm nay ${it.name} còn ${(remainingTodaySec(it) + 59) / 60} phút.", "#48B158", 8)
        }
    }

    fun continueWatching() = openHomeLauncher()

    fun lockNow() {
        val current = GuardStateHolder.current
        val wasWatching = current.mode == TvMode.WATCH
        overlay.updateMiniTimer(false, "", false)
        if (!current.license.isActive) {
            GuardStateHolder.update {
                it.copy(
                    mode = TvMode.LICENSE_SOFT,
                    sessionRemainingSec = 0,
                    adultMode = false,
                    adultExpiresAtMs = 0L,
                    overtime = OvertimeStatus()
                )
            }
            scope.launch { store.saveSessionState(null, 0, 0L) }
            if (wasWatching) onWatchEnded()
            return
        }
        GuardStateHolder.update {
            SessionRules.toLock(it).copy(adultMode = false, adultExpiresAtMs = 0L)
        }
        scope.launch { store.saveSessionState(null, 0, 0L) }
        bringMainToFront()
        if (wasWatching) onWatchEnded()
    }

    fun enterAdultMode(durationMin: Int? = null) {
        val dur = durationMin ?: GuardStateHolder.current.settings.adultAutoLock.toIntOrNull() ?: 0
        val expMs = if (dur > 0) System.currentTimeMillis() + dur * 60_000L else 0L
        overlay.updateMiniTimer(false, "", false)
        GuardStateHolder.update {
            it.copy(mode = TvMode.ADULT, adultMode = true, adultExpiresAtMs = expMs)
        }
        scope.launch { store.saveSessionState(null, 0, 0L) }
        openHomeLauncher()
    }

    fun startWatching(childId: String, grantedSec: Int) {
        warn1Fired = false
        warn2Fired = false
        GuardStateHolder.update {
            it.copy(
                mode = TvMode.WATCH,
                activeChildId = childId,
                sessionRemainingSec = grantedSec,
                adultMode = false,
                overtime = OvertimeStatus()
            )
        }
        scope.launch { store.saveSessionState(childId, grantedSec) }
        openHomeLauncher()
    }

    fun speakEnglish(text: String, slow: Boolean = false) = tts.speakEnglish(text, slow)
    fun speakVietnamese(text: String) = tts.speakVietnamese(text)
    fun stopSpeaking() = tts.stop()

    private fun triggerStandby() {
        pauseBackgroundMedia()
        val ok = KidTvAccessibilityService.instance?.requestStandby() ?: false
        if (!ok) {
            bringMainToFront()
        }
    }

    private fun pauseBackgroundMedia() {
        val am = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val eventTime = SystemClock.uptimeMillis()
        am.dispatchMediaKeyEvent(KeyEvent(eventTime, eventTime, KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_MEDIA_PAUSE, 0))
        am.dispatchMediaKeyEvent(KeyEvent(eventTime, eventTime, KeyEvent.ACTION_UP, KeyEvent.KEYCODE_MEDIA_PAUSE, 0))
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val focusReq = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                .build()
            am.requestAudioFocus(focusReq)
        }
    }

    private fun bringMainToFront() {
        val intent = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        }
        runCatching { startActivity(intent) }
    }

    private fun openHomeLauncher() {
        val home = Intent(Intent.ACTION_MAIN).apply {
            addCategory(Intent.CATEGORY_HOME)
            flags = Intent.FLAG_ACTIVITY_NEW_TASK
        }
        runCatching { startActivity(home) }
    }

    private suspend fun syncInstalledApps() {
        runCatching {
            val pm = packageManager
            val leanback = pm.queryIntentActivities(
                Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LEANBACK_LAUNCHER),
                PackageManager.MATCH_ALL
            )
            val launcher = pm.queryIntentActivities(
                Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER),
                PackageManager.MATCH_ALL
            )
            val apps = (leanback + launcher)
                .map { it.activityInfo.packageName to it.loadLabel(pm).toString() }
                .distinctBy { it.first }
                .filter { it.first != packageName }
            if (apps.isNotEmpty()) {
                api.syncApps(apps)
            }
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                CHANNEL_ID,
                "PIPO KidTV Guard",
                NotificationManager.IMPORTANCE_LOW
            )
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(ch)
        }
    }

    private fun buildNotification(text: String): Notification =
        NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_launcher_pipo)
            .setContentTitle("PIPO KidTV")
            .setContentText(text)
            .setOngoing(true)
            .build()
}
