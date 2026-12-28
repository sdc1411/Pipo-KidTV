package com.pipo.kidtv.guard

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import android.view.KeyEvent
import androidx.core.app.NotificationCompat
import com.pipo.kidtv.BuildConfig
import com.pipo.kidtv.MainActivity
import com.pipo.kidtv.R
import com.pipo.kidtv.data.JsonParsers
import com.pipo.kidtv.data.KidTvApi
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.TvMode
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import okhttp3.WebSocket
import org.json.JSONObject
import java.util.Calendar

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
    private var usedDeltaAccumSec = 0

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                Intent.ACTION_SCREEN_OFF -> {
                    val st = GuardStateHolder.current
                    if (st.adultMode && st.settings.adultAutoLock == "standby") {
                        lockNow()
                    }
                }
                Intent.ACTION_SCREEN_ON -> {
                    val st = GuardStateHolder.current
                    if (st.mode == TvMode.LOCK || st.mode == TvMode.TIMEOUT || st.mode == TvMode.BEDTIME) {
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
        tts = TvTtsSpeaker(this)
        sfx = KidTvSfxPlayer(this)
        overlay = TvOverlayManager(this)
        api = KidTvApi(
            baseUrlProvider = { GuardStateHolder.current.serverUrl },
            tokenProvider = { GuardStateHolder.current.tvToken }
        )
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
        GuardStateHolder.update { it.copy(serverUrl = url, tvToken = token) }

        if (token.isBlank()) {
            GuardStateHolder.update { it.copy(mode = TvMode.SETUP, online = false) }
            return
        }

        // Load cached bootstrap first (offline failsafe)
        store.getBootstrapJson()?.let { cached ->
            runCatching {
                val parsed = JsonParsers.parseBootstrap(cached)
                GuardStateHolder.offlineQuestionsMap = parsed.offlineQuestions
                GuardStateHolder.update { st ->
                    st.copy(
                        profiles = parsed.profiles,
                        subjects = parsed.subjects,
                        settings = parsed.settings,
                        mode = if (st.mode == TvMode.SETUP) TvMode.LOCK else st.mode
                    )
                }
            }
        }

        refreshBootstrapFromServer()
        connectWebSocket()
        syncInstalledApps()
    }

    suspend fun refreshBootstrapFromServer() {
        if (GuardStateHolder.current.tvToken.isBlank()) return
        runCatching {
            val raw = api.fetchBootstrapRaw()
            store.saveBootstrapJson(raw)
            val parsed = JsonParsers.parseBootstrap(raw)
            GuardStateHolder.offlineQuestionsMap = parsed.offlineQuestions
            GuardStateHolder.update { st ->
                st.copy(
                    online = true,
                    profiles = parsed.profiles,
                    subjects = parsed.subjects,
                    settings = parsed.settings,
                    mode = if (st.mode == TvMode.SETUP) TvMode.LOCK else st.mode,
                    statusBanner = null
                )
            }
        }.onFailure {
            GuardStateHolder.update { st ->
                st.copy(online = false, mode = if (st.mode == TvMode.SETUP) TvMode.LOCK else st.mode)
            }
        }
    }

    private fun connectWebSocket() {
        ws?.close(1000, "reconnect")
        val token = GuardStateHolder.current.tvToken
        if (token.isBlank()) return
        ws = api.openWebSocket(
            onEvent = { event, payload -> handleWsEvent(event, payload) },
            onOpen = { GuardStateHolder.update { it.copy(online = true) } },
            onClosed = {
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
                "overtime_decided" -> {
                    val status = payload.optString("status")
                    val approvedMin = payload.optInt("approved_minutes", 0)
                    val reqMin = payload.optInt("requested_minutes", 0)
                    if (status == "approved" && approvedMin > 0) {
                        warn1Fired = false
                        warn2Fired = false
                        GuardStateHolder.update { st ->
                            st.copy(
                                sessionRemainingSec = st.sessionRemainingSec + approvedMin * 60,
                                overtime = OvertimeStatus(
                                    state = "approved",
                                    requestedMinutes = reqMin,
                                    approvedMinutes = approvedMin
                                )
                            )
                        }
                        sfx.playUnlock()
                        scope.launch {
                            delay(450)
                            tts.speakVietnamese("Bố mẹ đã đồng ý cho con xem thêm $approvedMin phút!")
                        }
                        overlay.showBanner("🎉 Bố Mẹ đã duyệt +$approvedMin phút!", "#48B158", 8)
                    } else {
                        GuardStateHolder.update { st ->
                            st.copy(
                                overtime = OvertimeStatus(
                                    state = "denied",
                                    requestedMinutes = reqMin,
                                    approvedMinutes = 0
                                )
                            )
                        }
                        sfx.playTimeout()
                        scope.launch {
                            delay(350)
                            tts.speakVietnamese("Hôm nay mình nghỉ mắt thôi con nhé!")
                        }
                    }
                }
                "control_command" -> {
                    when (payload.optString("command")) {
                        "lock" -> lockNow()
                        "add_minutes" -> {
                            val mins = payload.optInt("minutes", 15)
                            warn1Fired = false
                            warn2Fired = false
                            GuardStateHolder.update { st ->
                                val nextRem = st.sessionRemainingSec + mins * 60
                                st.copy(
                                    sessionRemainingSec = nextRem,
                                    mode = if (st.mode == TvMode.TIMEOUT) TvMode.WATCH else st.mode
                                )
                            }
                            overlay.showBanner("➕ Bố Mẹ vừa cộng thêm +$mins phút!", "#48B158", 6)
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
                    val delta = usedDeltaAccumSec
                    usedDeltaAccumSec = 0
                    api.sendHeartbeat(
                        mode = st.mode.name.lowercase(),
                        activeChildId = st.activeChildId,
                        activeAppPkg = st.activeAppPackage,
                        activeAppLabel = st.activeAppLabel,
                        usedDeltaSec = delta,
                        sessionRemainingSec = st.sessionRemainingSec,
                        adultMode = st.adultMode,
                        apkVersion = BuildConfig.VERSION_NAME
                    )
                }
            }
        }
    }

    private fun tickOneSecond() {
        val st = GuardStateHolder.current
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
                val cal = Calendar.getInstance()
                val mon0 = (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7
                val blocked = ScheduleEvaluator.isProfileInBedtime(
                    profile,
                    cal.get(Calendar.HOUR_OF_DAY),
                    cal.get(Calendar.MINUTE),
                    mon0
                )
                if (blocked != null) {
                    pauseBackgroundMedia()
                    overlay.updateMiniTimer(false, "", false)
                    GuardStateHolder.update {
                        it.copy(mode = TvMode.BEDTIME, bedtimeLabel = blocked.label, standbyCountdownSec = it.settings.standbySec)
                    }
                    bringMainToFront()
                    return
                }
            }

            val nextSec = (st.sessionRemainingSec - 1).coerceAtLeast(0)
            usedDeltaAccumSec += 1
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
                GuardStateHolder.update {
                    it.copy(
                        mode = TvMode.TIMEOUT,
                        standbyCountdownSec = it.settings.standbySec,
                        overtime = OvertimeStatus(state = "idle")
                    )
                }
                bringMainToFront()
            }
        } else {
            overlay.updateMiniTimer(false, "", false)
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

    fun lockNow() {
        overlay.updateMiniTimer(false, "", false)
        GuardStateHolder.update {
            it.copy(
                mode = TvMode.LOCK,
                adultMode = false,
                adultExpiresAtMs = 0L,
                overtime = OvertimeStatus()
            )
        }
        bringMainToFront()
    }

    fun enterAdultMode(durationMin: Int? = null) {
        val dur = durationMin ?: GuardStateHolder.current.settings.adultAutoLock.toIntOrNull() ?: 0
        val expMs = if (dur > 0) System.currentTimeMillis() + dur * 60_000L else 0L
        overlay.updateMiniTimer(false, "", false)
        GuardStateHolder.update {
            it.copy(mode = TvMode.ADULT, adultMode = true, adultExpiresAtMs = expMs)
        }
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

    fun speakEnglish(text: String) = tts.speakEnglish(text)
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
            val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LEANBACK_LAUNCHER)
            val leanback = pm.queryIntentActivities(intent, PackageManager.MATCH_ALL)
            val apps = leanback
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
