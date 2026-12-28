package com.pipo.kidtv

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.inputmethod.InputMethodManager
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.setContent
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.lifecycleScope
import com.pipo.kidtv.data.ApiHttpException
import com.pipo.kidtv.data.KidTvApi
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.PinVerifier
import com.pipo.kidtv.data.QuizQuestion
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.guard.GuardStateHolder
import com.pipo.kidtv.guard.KidTvGuardService
import com.pipo.kidtv.guard.ScheduleEvaluator
import com.pipo.kidtv.guard.SessionRules
import com.pipo.kidtv.ui.screens.LockHomeScreen
import java.util.Calendar
import com.pipo.kidtv.ui.screens.QuizGateScreen
import com.pipo.kidtv.ui.screens.SetupScreen
import com.pipo.kidtv.ui.screens.TimeoutScreen
import com.pipo.kidtv.ui.screens.WatchingScreen
import com.pipo.kidtv.ui.theme.PipoKidTvTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    companion object {
        const val EXTRA_SERVER_URL = "server_url"
        const val EXTRA_TV_TOKEN = "tv_token"
    }

    private lateinit var store: LocalStore
    private lateinit var api: KidTvApi

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = LocalStore(this)
        api = KidTvApi(
            baseUrlProvider = { GuardStateHolder.current.serverUrl },
            tokenProvider = { GuardStateHolder.current.tvToken }
        )

        // Block Back button while in locked / quiz / timeout modes
        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    val m = GuardStateHolder.current.mode
                    if (m == TvMode.QUIZ) {
                        GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                    }
                    if (m == TvMode.WATCH) KidTvGuardService.instance?.continueWatching()
                    // LOCK, TIMEOUT, BEDTIME deliberately ignore Back
                }
            }
        )

        applyProvisioningExtras(intent)
        KidTvGuardService.start(this)

        setContent {
            PipoKidTvTheme {
                val ui by GuardStateHolder.state.collectAsState()
                var setupError by remember { mutableStateOf<String?>(null) }
                var quizQuestions by remember { mutableStateOf<List<QuizQuestion>>(emptyList()) }
                var quizSessionKey by remember { mutableIntStateOf(0) }

                LaunchedEffect(ui.mode) {
                    if (ui.mode != TvMode.SETUP) {
                        hideSoftKeyboard()
                    }
                }

                fun initialQuizFetchCount(questionsToUnlock: Int): Int =
                    (questionsToUnlock * 3).coerceIn(15, 30)

                suspend fun openQuiz(profile: TvProfile) {
                    quizQuestions = runCatching {
                        api.startQuiz(profile.id, initialQuizFetchCount(profile.questionsToUnlock))
                    }.getOrDefault(GuardStateHolder.offlineQuestionsMap[profile.id].orEmpty())
                    quizSessionKey += 1
                    GuardStateHolder.update { it.copy(mode = TvMode.QUIZ) }
                }

                fun watchOrTimeout(profile: TvProfile, grantedSec: Int, timeoutNotice: String = "") {
                    if (grantedSec > 0) {
                        KidTvGuardService.instance?.speakVietnamese("Chúc ${profile.name} xem tivi vui vẻ nhé!")
                        KidTvGuardService.instance?.startWatching(profile.id, grantedSec)
                    } else {
                        KidTvGuardService.playTimeout()
                        GuardStateHolder.update { SessionRules.toTimeout(it, timeoutNotice) }
                    }
                }

                fun offlineGrantSec(profile: TvProfile): Int =
                    KidTvGuardService.instance?.offlineGrantSec(profile) ?: 0

                when (ui.mode) {
                    TvMode.SETUP -> SetupScreen(
                        initialUrl = ui.serverUrl,
                        initialToken = ui.tvToken,
                        errorMessage = setupError,
                        onConnect = { url, token ->
                            if (url.isBlank() || token.isBlank()) {
                                setupError = "Vui lòng nhập đủ Server URL và TV Token."
                            } else {
                                setupError = null
                                lifecycleScope.launch {
                                    store.saveCredentials(url, token)
                                    GuardStateHolder.update {
                                        it.copy(serverUrl = url, tvToken = token, mode = TvMode.LOCK)
                                    }
                                    startService(
                                        Intent(this@MainActivity, KidTvGuardService::class.java).apply {
                                            action = KidTvGuardService.ACTION_REFRESH
                                        }
                                    )
                                }
                            }
                        }
                    )

                    TvMode.QUIZ -> {
                        val active = ui.activeProfile ?: ui.profiles.firstOrNull()
                        if (active != null) {
                            QuizGateScreen(
                                profile = active,
                                subjects = ui.subjects,
                                questions = quizQuestions,
                                sessionKey = quizSessionKey,
                                serverBaseUrl = ui.serverUrl,
                                autoReadQuestions = ui.settings.ttsReadQuestions,
                                onSpeakEnglish = { text -> KidTvGuardService.instance?.speakEnglish(text) },
                                onSpeakVietnamese = { text -> KidTvGuardService.instance?.speakVietnamese(text) },
                                onNeedMoreQuestions = { excludeIds ->
                                    runCatching {
                                        api.startQuiz(active.id, 15, excludeIds)
                                    }.getOrDefault(emptyList())
                                },
                                onBack = {
                                    KidTvGuardService.instance?.stopSpeaking()
                                    GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                                },
                                onComplete = { results ->
                                    lifecycleScope.launch {
                                        val resp = runCatching { api.completeQuiz(active.id, results) }.getOrNull()
                                        val stars = resp?.optInt("stars_earned", 0) ?: 0
                                        val done = if (stars > 0) "Giỏi lắm, con được +$stars ⭐! " else "Giỏi lắm! "
                                        watchOrTimeout(
                                            active,
                                            resp?.optInt("granted_seconds", 0) ?: offlineGrantSec(active),
                                            timeoutNotice = done + "Nhưng hôm nay con đã xem hết giờ rồi."
                                        )
                                    }
                                }
                            )
                        }
                    }

                    TvMode.TIMEOUT, TvMode.BEDTIME -> TimeoutScreen(
                        isBedtime = ui.mode == TvMode.BEDTIME,
                        bedtimeLabel = ui.bedtimeLabel,
                        standbyCountdownSec = ui.standbyCountdownSec,
                        hdmiCecEnabled = ui.settings.hdmiCecEnabled,
                        allowEarnByQuiz = ui.activeProfile?.allowEarnByQuiz ?: true,
                        overtimeStatus = ui.overtime,
                        onEarnMoreByQuiz = {
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            lifecycleScope.launch { openQuiz(active) }
                        },
                        onSendOvertimeRequest = { mins, reason ->
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            GuardStateHolder.update {
                                it.copy(
                                    overtime = OvertimeStatus(
                                        state = "waiting",
                                        requestedMinutes = mins,
                                        reason = reason
                                    )
                                )
                            }
                            lifecycleScope.launch {
                                // Only touch the screen that is still waiting: the child may have left it,
                                // or the decision may already be in.
                                runCatching { api.requestOvertime(active.id, mins, reason) }
                                    .onSuccess { resp ->
                                        GuardStateHolder.update {
                                            if (it.overtime.state != "waiting") it
                                            else it.copy(overtime = it.overtime.copy(requestId = resp.optString("id")))
                                        }
                                    }
                                    .onFailure { err ->
                                        GuardStateHolder.update {
                                            if (it.overtime.state != "waiting") it
                                            else it.copy(
                                                overtime = OvertimeStatus(
                                                    state = "error",
                                                    detail = err.message ?: "Không gửi được yêu cầu."
                                                )
                                            )
                                        }
                                    }
                            }
                        },
                        onResumeApproved = {
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            KidTvGuardService.instance?.startWatching(active.id, ui.sessionRemainingSec)
                        },
                        onBackToLock = {
                            GuardStateHolder.update { SessionRules.toLock(it) }
                        }
                    )

                    TvMode.WATCH -> WatchingScreen(
                        childName = ui.activeProfile?.name ?: "Con",
                        sessionRemainingSec = ui.sessionRemainingSec,
                        needsQuizNextTime = ui.activeProfile?.let {
                            it.requireQuizToUnlock && it.unlockMode != "daily"
                        } ?: true,
                        onContinue = { KidTvGuardService.instance?.continueWatching() },
                        onStop = { KidTvGuardService.instance?.stopWatching() }
                    )

                    else -> LockHomeScreen(
                        profiles = ui.profiles,
                        online = ui.online,
                        parentPinLength = ui.settings.parentPinLength,
                        onSelectProfile = { profile ->
                            GuardStateHolder.update { it.copy(activeChildId = profile.id) }
                            val cal = Calendar.getInstance()
                            val mon0 = (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7
                            val bedtime = ScheduleEvaluator.isProfileInBedtime(
                                profile,
                                cal.get(Calendar.HOUR_OF_DAY),
                                cal.get(Calendar.MINUTE),
                                mon0
                            )
                            if (bedtime != null) {
                                KidTvGuardService.playTimeout()
                                GuardStateHolder.update { SessionRules.toBedtime(it, bedtime.label) }
                                return@LockHomeScreen
                            }
                            lifecycleScope.launch {
                                // The server decides whether a quiz is due: in "daily" mode only the first
                                // unlock of the day needs one. HTTP 400 means "quiz first".
                                if (!profile.requireQuizToUnlock || profile.unlockMode == "daily") {
                                    val direct = runCatching { api.unlockDirect(profile.id) }
                                    val err = direct.exceptionOrNull()
                                    val quizDue = err != null &&
                                        (profile.requireQuizToUnlock || (err as? ApiHttpException)?.code == 400)
                                    if (!quizDue) {
                                        val grantedSec = direct.getOrNull()?.optInt("granted_seconds", 0)
                                            ?: offlineGrantSec(profile)
                                        if (grantedSec > 0) KidTvGuardService.playUnlock()
                                        watchOrTimeout(profile, grantedSec)
                                        return@launch
                                    }
                                }
                                openQuiz(profile)
                            }
                        },
                        onVerifyParentPin = { pin, onResult ->
                            lifecycleScope.launch {
                                val ok = runCatching { api.verifyPin(pin) }
                                    .getOrElse {
                                        PinVerifier.verifyPbkdf2Sha256(pin, ui.settings.parentPinHash)
                                    }
                                onResult(ok)
                                if (ok) {
                                    KidTvGuardService.instance?.enterAdultMode()
                                }
                            }
                        }
                    )
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        if (GuardStateHolder.current.mode != TvMode.SETUP) {
            hideSoftKeyboard()
        }
    }

    private fun hideSoftKeyboard() {
        val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager ?: return
        window.decorView.post {
            imm.hideSoftInputFromWindow(window.decorView.windowToken, 0)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        applyProvisioningExtras(intent)
    }

    private fun applyProvisioningExtras(intent: Intent?) {
        val url = intent?.getStringExtra(EXTRA_SERVER_URL)?.trim()
        val token = intent?.getStringExtra(EXTRA_TV_TOKEN)?.trim()
        if (!url.isNullOrBlank() && !token.isNullOrBlank()) {
            lifecycleScope.launch {
                store.saveCredentials(url, token)
                GuardStateHolder.update { it.copy(serverUrl = url, tvToken = token) }
                startService(
                    Intent(this@MainActivity, KidTvGuardService::class.java).apply {
                        action = KidTvGuardService.ACTION_REFRESH
                    }
                )
            }
        }
    }
}
